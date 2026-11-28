"""Evaluate one working tree against an isolated, disposable PostgreSQL schema."""
import argparse
import json
import os
from pathlib import Path
from re import findall, split, sub
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.db import Base, normalize_database_url
from app.models.document import Document
from app.models.user import User
from app.services.document_ingestion import process_next
from app.services.rag_service import RAGService


def normalize(value):
    return " ".join(findall(r"\w+", value.casefold()))


def matches(chunk, evidence):
    return chunk["filename"] == evidence["file"] and normalize(evidence["quote"]) in normalize(chunk["content"])


def evaluate_retrieval(chunks, evidence):
    if not evidence:
        return {"abstained": not chunks}
    ranks = [index for index, chunk in enumerate(chunks, 1) if any(matches(chunk, item) for item in evidence)]
    recalled = sum(any(matches(chunk, item) for chunk in chunks) for item in evidence)
    return {"recall": recalled / len(evidence), "reciprocal_rank": 1 / min(ranks) if ranks else 0}


def evaluate_answer(result, case, source_text):
    """Deterministic, lexical proxies for this gold dataset, not an LLM judge."""
    plain = sub(r"\[S\d+\]", "", result["answer"], flags=2)
    answer = normalize(plain)
    evidence = case["evidence"]
    citation_texts = [source_text.get(cite["chunk_id"], "") for cite in result["citations"]]
    reference_terms = [normalize(term) for term in case["answer_terms"]]
    relevance = (sum(term in answer for term in reference_terms) / len(reference_terms)
                 if reference_terms else float("enough relevant" in answer or "insufficient evidence" in answer))
    sentences = [normalize(s) for s in split(r"[.!?]\s+|\n+", plain)]
    claims = [s for s in sentences if len(s.split()) >= 3]
    words = [set(normalize(value).split()) for value in citation_texts]
    supported = sum(any(len(set(claim.split()) & source) / len(set(claim.split())) >= 0.67
                        for source in words) for claim in claims)
    correct = sum(any(cite["filename"] == item["file"] and normalize(item["quote"]) in normalize(text)
                      for item in evidence) for cite, text in zip(result["citations"], citation_texts))
    return {"answer_relevance": relevance, "faithfulness": supported / len(claims) if claims and evidence else None,
            "citation_correctness": (correct / len(citation_texts) if citation_texts else (0.0 if evidence else None)),
            "token_usage": result.get("token_usage") or {}}


def seed(factory, directory, documents):
    with factory() as db:
        db.add(User(id="evaluation-owner", email="rag-eval@example.test", password_hash="test-only"))
        db.commit()
        for item in documents:
            identifier = str(uuid4())
            filename = f"{identifier}.txt"
            content = item["text"].encode()
            (Path(directory) / filename).write_bytes(content)
            db.add(Document(id=identifier, user_id="evaluation-owner", filename=item["file"],
                            stored_filename=filename, file_type="txt", file_size=len(content), status="PENDING"))
        db.commit()
    while process_next(factory):
        pass
    with factory() as db:
        states = [status for status, in db.query(Document.status)]
        if not states or any(status != "READY" for status in states):
            raise RuntimeError(f"Evaluation fixture ingestion failed: {states}")


def mean(rows, key):
    values = [row[key] for row in rows if row.get(key) is not None]
    return round(sum(values) / len(values), 4) if values else None


def run_cases(factory, cases, repeats, answers):
    rows, latencies = [], []
    if answers:
        from app.models.document_chunk import DocumentChunk
        with factory() as db:
            source_text = dict(db.query(DocumentChunk.id, DocumentChunk.content).all())
    for case in cases:
        question = case["question"]
        with factory() as db:
            RAGService.retrieve_context(db, question, user_id="evaluation-owner")
            db.commit()
        with factory() as db:
            for _ in range(repeats):
                started = perf_counter()
                chunks = RAGService.retrieve_context(db, question, user_id="evaluation-owner")
                latencies.append((perf_counter() - started) * 1000)
                db.commit()
            row = {"id": case["id"], "returned": [chunk["filename"] for chunk in chunks],
                   **evaluate_retrieval(chunks, case["evidence"])}
            if answers:
                result = RAGService.run_rag(db, question, user_id="evaluation-owner")
                if RAGService.is_generation_error(result["answer"]):
                    row["generation_error"] = True
                else:
                    row.update(evaluate_answer(result, case, source_text))
        rows.append(row)
    return rows, sorted(latencies)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--answers", action="store_true", help="Call the configured Gemini model on synthetic prompts.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    url = make_url(os.environ["ALEX_EVAL_DATABASE_URL"])
    if url.get_backend_name() != "postgresql" or not (url.database or "").startswith("alex_memory_test"):
        parser.error("Use an explicitly disposable PostgreSQL database named alex_memory_test*.")
    if args.repeats < 1:
        parser.error("--repeats must be positive.")
    fixture = json.loads(Path(__file__).with_name("rag_cases.json").read_text(encoding="utf-8"))
    dsn = normalize_database_url(url.render_as_string(hide_password=False))
    admin = create_engine(dsn)
    schema = "rag_eval_" + uuid4().hex
    with admin.begin() as db:
        db.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        db.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_engine(dsn, connect_args={"options": f"-csearch_path={schema},public"})
    try:
        with engine.begin() as connection:
            Base.metadata.create_all(connection.execution_options(schema_translate_map={None: schema}))
        factory = sessionmaker(bind=engine)
        with TemporaryDirectory(prefix="alex-rag-eval-") as storage:
            settings.STORAGE_DIR = storage
            seed(factory, storage, fixture["documents"])
            rows, timings = run_cases(factory, fixture["cases"], args.repeats, args.answers)
        metrics = {key: mean(rows, key) for key in
                   ("recall", "reciprocal_rank", "abstained", "answer_relevance", "faithfulness", "citation_correctness")}
        token_reports = [row["token_usage"] for row in rows
                         if row.get("token_usage", {}).get("total_tokens", 0) > 0]
        answer_samples = sum("answer_relevance" in row for row in rows)
        report = {"label": args.label, "top_k": settings.RAG_TOP_K, "questions": len(rows), "samples": len(timings),
                  "metrics": metrics, "retrieval_p50_ms": round(median(timings), 3),
                  "retrieval_p95_ms": round(timings[max(0, (len(timings) * 95 + 99) // 100 - 1)], 3),
                  "generation_errors": sum(bool(row.get("generation_error")) for row in rows),
                  "answer_samples": answer_samples, "token_samples": len(token_reports),
                  "total_model_tokens": (sum(usage["total_tokens"] for usage in token_reports)
                                         if token_reports else None), "cases": rows}
        output = json.dumps(report, indent=2)
        if args.output:
            args.output.write_text(output + "\n", encoding="utf-8")
        print(output)
    finally:
        engine.dispose()
        with admin.begin() as db:
            db.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


if __name__ == "__main__":
    main()
