import re

from sqlalchemy import Text, cast, func, literal_column, null, union_all
from sqlalchemy.dialects.postgresql import TSQUERY

from app.config import settings
from app.models.document import Document
from app.models.document_chunk import DocumentChunk, chunk_search_vector
from app.services.embedding_service import EmbeddingService
from app.services.vector_store import candidate_query, evidence_columns, pack_evidence, vector_candidates

IDENTIFIER = re.compile(r"\b(?=[\w-]*\d)[a-z][a-z0-9]*(?:[-_][a-z0-9]+)+\b", re.IGNORECASE)


def reciprocal_rank_fusion(ranked_lists, constant: int) -> list[dict]:
    entries, scores, first_rank = {}, {}, {}
    for ranked in ranked_lists:
        for rank, chunk in enumerate(ranked, 1):
            identifier = chunk["chunk_id"]
            if identifier not in entries or entries[identifier]["distance"] is None:
                entries[identifier] = chunk
            scores[identifier] = scores.get(identifier, 0.0) + 1 / (constant + rank)
            first_rank[identifier] = min(first_rank.get(identifier, rank), rank)
    return [{**entries[key], "fusion_score": scores[key]}
            for key in sorted(scores, key=lambda key: (-scores[key], first_rank[key], key))]


def lexical_query(query: str):
    # Let Postgres tokenize and escape input before changing canonical ANDs to ORs.
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+(?:[-_][^\W_]+)*", query.casefold())))[:32]
    config = literal_column("'english'::regconfig")
    exact = func.plainto_tsquery(config, " ".join(terms))
    broad = cast(func.replace(cast(exact, Text), " & ", " | "), TSQUERY)
    return exact, broad


def matches_identifiers(chunk, identifiers):
    candidate = " ".join(chunk.get(key) or "" for key in ("filename", "section", "content")).casefold()
    return not identifiers or any(re.search(rf"(?<![\w-]){re.escape(identifier)}(?![\w-])", candidate)
                                  for identifier in identifiers)


def hybrid_statement(db, question, original, document_id, chat_id, user_id, filters, threshold, vector,
                     workspace_id=None):
    authorized = candidate_query(db, user_id, document_id, chat_id, filters, workspace_id)
    distance = DocumentChunk.embedding.cosine_distance(vector)
    exact, broad = lexical_query(question if original == question else f"{original} {question}")
    fts = chunk_search_vector()
    lexical_score = func.ts_rank_cd(fts, broad, literal_column("32"))
    # A lone weak term is insufficient for a lexical-only hit. Allow full queries and identifiers.
    lexical_min = 0.22 if IDENTIFIER.search(original) else 0.30
    semantic = (vector_candidates(authorized).with_entities(DocumentChunk.id.label("hit_id"),
                distance.label("distance"), null().label("lexical")).filter(distance <= threshold)
                .order_by(distance, DocumentChunk.id).limit(settings.RAG_VECTOR_CANDIDATES))
    keyword = (authorized.with_entities(DocumentChunk.id.label("hit_id"), null().label("distance"),
               lexical_score.label("lexical")).filter(fts.bool_op("@@")(broad),
                                                      (lexical_score >= lexical_min) | fts.bool_op("@@")(exact))
               .order_by(lexical_score.desc(), DocumentChunk.id).limit(settings.RAG_TEXT_CANDIDATES))
    # Share one statement snapshot so an index swap cannot mix versions between arms.
    candidates = union_all(semantic.statement, keyword.statement).subquery()
    return (db.query(DocumentChunk, Document, candidates.c.distance, candidates.c.lexical)
            .select_from(candidates).join(DocumentChunk, DocumentChunk.id == candidates.c.hit_id)
            .join(Document, Document.id == DocumentChunk.document_id).options(*evidence_columns()))


def hybrid_search(db, question, original, document_id, chat_id, user_id, filters, threshold, workspace_id=None):
    vector = EmbeddingService.embed_query(question, user_id)
    rows = hybrid_statement(db, question, original, document_id, chat_id, user_id, filters, threshold,
                            vector, workspace_id).all()
    vector_hits, text_hits = [], []
    for chunk, document, similarity_distance, lexical in rows:
        packed = pack_evidence(chunk, document, float(similarity_distance) if similarity_distance is not None else None)
        if lexical is None:
            vector_hits.append(packed)
        else:
            text_hits.append({**packed, "lexical_score": float(lexical)})
    vector_hits.sort(key=lambda hit: (hit["distance"], hit["chunk_id"]))
    text_hits.sort(key=lambda hit: (-hit["lexical_score"], hit["chunk_id"]))
    return reciprocal_rank_fusion((vector_hits, text_hits), settings.RAG_RRF_K)
