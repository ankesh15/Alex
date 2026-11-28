from unittest.mock import patch
from uuid import uuid4

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker

from app.api.main import app
from app.config import settings
from app.core.db import Base
from app.core.migrate import migrate_phase2
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.services.chunking_service import ChunkingService
from app.services.context_selection import estimate_tokens, select_context
from app.services.document_ingestion import process_next
from app.services import document_processor
from app.services.document_processor import DocumentProcessor
from app.services.grounding import CitationStream, INSUFFICIENT_CONTEXT_MESSAGE, render_source, validate_answer
from app.services.hybrid_retrieval import reciprocal_rank_fusion
from app.services.query_processing import parse_rewrite, without_history
from app.services.rag_service import RAGService
from app.services.retrieval_types import RetrievalFilters
from evaluation.run_rag import evaluate_answer, evaluate_retrieval
from test_auth import env, signup
from tests.test_memory_postgres import pg_engine  # noqa: F401

pytestmark = pytest.mark.real_auth


def test_text_headings_preserve_hierarchy_and_chunk_configuration(tmp_path):
    path = tmp_path / "handbook.txt"
    path.write_text("# Handbook\n\n## Cooling\n\nChiller A maintains the chamber. "
                    + "Check gauges when the coolant rises. Record readings every hour.\n\n"
                    + "## Access\n\nEscorts are required.\n\n```text\n# not a heading\n```")
    pages = DocumentProcessor.extract_text(path, "txt")
    chunks = ChunkingService.split_pages(pages, chunk_size=56, chunk_overlap=10)
    assert all(len(chunk["content"]) <= 56 for chunk in chunks)
    assert [chunk["chunk_index"] for chunk in chunks] == list(range(len(chunks)))
    assert all("Handbook › Cooling" == c["section"] for c in chunks if "gauges" in c["content"])
    assert next(c for c in chunks if "not a heading" in c["content"])["section"] == "Handbook › Access"
    assert not any("Escorts" in c["content"] and "gauges" in c["content"] for c in chunks)


def test_docx_preserves_headings_table_order_and_source_metadata(tmp_path):
    path = tmp_path / "manual.docx"
    document = docx.Document()
    document.core_properties.author = "Research Team"
    document.add_heading("Checkout", 1)
    document.add_paragraph("Scan the label.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Limit", "Three"
    document.add_paragraph("Confirm the receipt.")
    document.save(path)
    pages = DocumentProcessor.extract_text(path, "docx")
    assert pages[0]["metadata"]["author"] == "Research Team"
    chunks = ChunkingService.split_pages(pages)
    assert chunks[0]["section"] == "Checkout"
    assert chunks[0]["content"].index("Limit | Three") < chunks[0]["content"].index("Confirm")
    assert chunks[0]["page_number"] is None and chunks[0]["location"] is None


def pdf_bytes():
    with pymupdf.open() as pdf:
        pdf.set_metadata({"title": "Field Procedure", "author": "Research Team"})
        page = pdf.new_page()
        page.insert_text((72, 72), "Inspect the pressure gauge every Friday.")
        page.set_rotation(90)
        pdf.new_page().insert_text((72, 72), "Report results to the office.")
        pdf.set_toc([[1, "Inspection", 1], [1, "Reporting", 2]])
        return pdf.tobytes()


def test_pdf_outline_preserves_same_page_headings_and_carries_section_forward(tmp_path):
    path = tmp_path / "field.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for y, line in [(50, "Intake"), (80, "Use the north entrance."), (110, "Dispatch"),
                        (140, "Send the sealed packet.")]:
            page.insert_text((72, y), line)
        pdf.new_page().insert_text((72, 72), "Log the delivery time.")
        pdf.set_toc([[1, "Intake", 1], [1, "Dispatch", 1]])
        pdf.save(path)
    chunks = ChunkingService.split_pages(DocumentProcessor.extract_text(path, "pdf"))
    assert [(chunk["page_number"], chunk["section"], chunk["content"]) for chunk in chunks] == [
        (1, "Intake", "Use the north entrance."),
        (1, "Dispatch", "Send the sealed packet."),
        (2, "Dispatch", "Log the delivery time."),
    ]


def test_pdf_locations_and_authenticated_viewer(env):
    alice, _ = signup()
    bob, _ = signup("other@example.test")
    document = alice.post("/api/v1/documents/upload", files={"file": ("field.pdf", pdf_bytes(), "application/pdf")})
    assert document.status_code == 201
    identifier = document.json()["id"]
    assert process_next(env[0])
    detail = alice.get(f"/api/v1/documents/{identifier}").json()
    assert detail["source_metadata"] == {"title": "Field Procedure", "author": "Research Team"}
    assert detail["page_count"] == 2 and detail["index_version"] == 1
    with env[0]() as db:
        first = db.query(DocumentChunk).filter_by(document_id=identifier, page_number=1).one()
        assert first.section == "Inspection"
        x0, y0, x1, y1 = first.location["boxes"][0]
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
        assert y1 - y0 > x1 - x0  # The rendered page and stored rectangle share the rotation.
    page = f"/api/v1/documents/{identifier}/pages/1"
    assert TestClient(app).get(page).status_code == 401
    assert bob.get(page).status_code == 404
    image = alice.get(page)
    assert image.headers["content-type"] == "image/png" and image.content.startswith(b"\x89PNG")
    assert "no-store" in image.headers["cache-control"]
    assert alice.get(f"/api/v1/documents/{identifier}/pages/3").status_code == 404
    with document_processor._pdf_lock:
        busy = alice.get(page)
        assert busy.status_code == 503 and busy.headers["retry-after"] == "1"
    assert alice.get(page).status_code == 200


def test_reindex_keeps_old_chunks_visible_on_failure_and_reuses_ids(env):
    client, _ = signup()
    other, _ = signup("reindex-other@example.test")
    blob = ("notes.txt", b"# Field manual\n\nPreserve temperature readings for 36 hours.", "text/plain")
    identifier = client.post("/api/v1/documents/upload", files={"file": blob}).json()["id"]
    assert process_next(env[0])
    route = f"/api/v1/documents/{identifier}"
    with env[0]() as db:
        chunks_before = [row.id for row in db.query(DocumentChunk).filter_by(document_id=identifier)]
        fingerprint = db.get(Document, identifier).index_fingerprint

    assert other.post(route + "/reindex").status_code == 404
    assert client.post(route + "/reindex", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert client.post(route + "/reindex").json()["reindex_status"] == "PENDING"
    assert client.get(route).json()["status"] == "READY"
    with patch.object(DocumentProcessor, "extract_text", side_effect=ValueError("cannot parse")):
        assert process_next(env[0])
    assert client.get(route).json()["reindex_status"] == "FAILED"
    with env[0]() as db:
        assert [row.id for row in db.query(DocumentChunk).filter_by(document_id=identifier)] == chunks_before
        assert db.get(Document, identifier).index_version == 1
    assert client.post(route + "/reindex").status_code == 202
    assert process_next(env[0])
    with env[0]() as db:
        latest = db.get(Document, identifier)
        assert latest.index_version == 2 and latest.index_fingerprint == fingerprint
        assert [row.id for row in db.query(DocumentChunk).filter_by(document_id=identifier)] == chunks_before


def test_fusion_deduplicates_ids_and_prefers_agreement():
    a, b, c = ({"chunk_id": key, "distance": 0.2} for key in "abc")
    fused = reciprocal_rank_fusion(([a, b], [{**b, "distance": None}, c]), 60)
    assert [hit["chunk_id"] for hit in fused] == ["b", "a", "c"]
    assert fused[0]["distance"] == 0.2
    assert fused[0]["fusion_score"] == pytest.approx(1 / 61 + 1 / 62)


def test_context_budget_rank_and_fallback(monkeypatch):
    import app.services.context_selection as selection

    passages = [
        {"chunk_id": "oversize", "content": "Very long passage " * 200},
        {"chunk_id": "a", "content": "The chamber gauge displays pressure in pounds."},
        {"chunk_id": "repeat", "content": "The chamber gauge displays pressure in pounds."},
        {"chunk_id": "b", "content": "The line valve must stay shut until inspection."},
    ]
    class CrossEncoder:
        def rerank(self, *_args, **_kwargs):
            return [1, 2, 0, 5]
    monkeypatch.setattr(settings, "RAG_CONTEXT_TOKENS", 128)
    monkeypatch.setattr(settings, "RAG_RERANK_MODEL", "test")
    monkeypatch.setattr(selection, "_reranker", lambda _: CrossEncoder())
    ranked = select_context("pressure", passages, 4, render_source)
    assert [hit["chunk_id"] for hit in ranked] == ["b", "a"]
    assert sum(estimate_tokens(render_source(hit, number)) + 4 for number, hit in enumerate(ranked, 1)) <= 128
    monkeypatch.setattr(selection, "_reranker", lambda _: None)
    assert [h["chunk_id"] for h in select_context("pressure", passages, 4, render_source)] == ["a", "b"]


def test_research_reranker_receives_resolved_follow_up(env, monkeypatch):
    from app.services.vector_store import VectorStoreService

    monkeypatch.setattr(VectorStoreService, "search", lambda *args, **kwargs: [])
    with env[0]() as db, patch("app.services.rag_service.select_context", return_value=[]) as choose:
        RAGService.retrieve_context(db, "How does the recorder reset?", original_question="How does it reset?",
                                    user_id="fixture")
    assert choose.call_args.args[0] == "How does the recorder reset?"


def test_deduplication_keeps_passages_that_disagree(monkeypatch):
    monkeypatch.setattr(settings, "RAG_RERANK_MODEL", "")
    shared = ("Record the temperature on the field sheet. Include equipment ID and calibration details. "
              "Check the gauge after setup and use the current procedure to confirm its reading. ")
    first = {"document_id": "old", "content": shared + "The maximum temperature is 40 degrees."}
    second = {"document_id": "new", "content": shared + "The maximum temperature is 60 degrees."}
    assert select_context("maximum temperature", [first, second], 2, render_source) == [first, second]


def test_rewrite_preserves_identifiers_and_marks_ambiguity():
    original = 'How does it reset QZ-42 using "manual mode"?'
    assert parse_rewrite(original, '{"status":"rewritten","query":"How do we reset another controller?"}').text == original
    result = parse_rewrite(original, '{"status":"rewritten","query":"How does the belt reset QZ-42 using manual mode?"}')
    assert not result.ambiguous and result.text.startswith("How does the belt")
    assert parse_rewrite(original, '{"status":"ambiguous","query":"unresolved"}').ambiguous
    assert parse_rewrite(original, "not JSON").text == original
    assert without_history("What about it?").ambiguous


def test_invented_or_unfinished_citations_are_never_returned_as_evidence():
    source = {"label": "S1", "chunk_id": "real"}
    sanitizer = CitationStream([source])
    text = sanitizer.push("Evidence [S")
    text += sanitizer.push("9] and [S")
    text += sanitizer.push("1, S2].", final=True)
    answer, citations, status = sanitizer.finalize(text)
    assert "[S9]" not in answer and "[S2]" not in answer and "[S1]" in answer
    assert citations == [source] and status == "SUCCESS"
    assert validate_answer("Invented answer [S77].", [source]) == (INSUFFICIENT_CONTEXT_MESSAGE, [], "NO_CONTEXT")


@pytest.mark.parametrize("reference", ["`[S1]`", "```\n[S1]\n```", "[S1](https://example.test)"])
def test_literal_or_linked_markers_do_not_ground_a_research_answer(reference):
    source = {"label": "S1", "chunk_id": "real"}
    result = validate_answer(f"An unsupported answer.\n\n{reference}", [source])
    assert result == (INSUFFICIENT_CONTEXT_MESSAGE, [], "NO_CONTEXT")


def test_evaluator_scores_retrieved_evidence_citations_and_token_usage():
    case = {"evidence": [{"file": "guide.txt", "quote": "The amber fuse protects the rail."}],
            "answer_terms": ["amber fuse", "protects the rail"]}
    sources = {"right": "The amber fuse protects the rail.", "wrong": "The switch closes the gate."}
    chunks = [{"filename": "other.txt", "content": sources["wrong"]},
              {"filename": "guide.txt", "content": sources["right"]}]
    assert evaluate_retrieval(chunks, case["evidence"]) == {"recall": 1.0, "reciprocal_rank": 0.5}
    result = {"answer": "The amber fuse protects the rail [S1].",
              "citations": [{"chunk_id": "right", "filename": "guide.txt"},
                            {"chunk_id": "wrong", "filename": "other.txt"}],
              "token_usage": {"total_tokens": 12}}
    assert evaluate_answer(result, case, sources) == {
        "answer_relevance": 1.0, "faithfulness": 1.0, "citation_correctness": 0.5,
        "token_usage": {"total_tokens": 12},
    }


def test_postgres_hybrid_lexical_recovery_and_shared_authorization(pg_engine, monkeypatch):
    from app.services.embedding_service import EmbeddingService

    with pg_engine.begin() as conn:
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(pg_engine)
    assert "ix_document_chunks_fts" in {row["name"] for row in inspect(pg_engine).get_indexes("document_chunks")}
    migrate_phase2(pg_engine)
    factory = sessionmaker(bind=pg_engine)
    alice, bob = str(uuid4()), str(uuid4())
    target, own_other, foreign, pending = [str(uuid4()) for _ in range(4)]
    first_chat, other_chat = str(uuid4()), str(uuid4())
    vector = [1.0, 0.0] + [0.0] * (settings.EMBEDDING_DIMENSION - 2)
    orthogonal = [0.0, 1.0] + [0.0] * (settings.EMBEDDING_DIMENSION - 2)
    monkeypatch.setattr(EmbeddingService, "embed_text", lambda _: vector)
    with factory() as db:
        db.add_all([User(id=key, email=f"{key}@example.test", password_hash="test") for key in (alice, bob)])
        db.flush()
        db.add_all([Conversation(id=key, user_id=alice) for key in (first_chat, other_chat)])
        db.flush()
        for identifier, owner, chat, status in [(target, alice, first_chat, "READY"),
                                                (own_other, alice, other_chat, "READY"),
                                                (foreign, bob, None, "READY"),
                                                (pending, alice, first_chat, "PENDING")]:
            db.add(Document(id=identifier, user_id=owner, chat_id=chat, filename="manual.txt",
                            stored_filename=identifier, file_type="txt", file_size=1, status=status,
                            source_metadata={"author": "Operations"}))
            db.flush()
            db.add(DocumentChunk(document_id=identifier, chunk_index=0, section="Controls › Fuses",
                                 page_number=4, content="The QX-217 controller uses an amber fuse.",
                                 embedding=orthogonal))
        db.flush()
        filters = RetrievalFilters(author="operations", section="fuses", page_from=4,
                                   file_types=["txt"], filename="manual", document_ids=[target, own_other, foreign, pending])
        args = dict(chat_id=first_chat, user_id=alice, filters=filters)
        hits = RAGService.retrieve_context(db, "Which fuse is in the QX-217 controller?", **args)
        assert [hit["document_id"] for hit in hits] == [target]
        assert hits[0]["distance"] is None and hits[0]["lexical_score"] > 0
        assert not RAGService.retrieve_context(db, "What about QX-999?", **args)
        monkeypatch.setattr(settings, "RAG_RETRIEVAL_MODE", "vector")
        assert not RAGService.retrieve_context(db, "Which fuse is in the QX-217 controller?", **args)
