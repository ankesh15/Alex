import math

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session, load_only

from app.config import settings
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.authorization import documents_in_active_conversations, personal_documents, workspace_chat_ids
from app.services.embedding_service import EmbeddingService
from app.services.retrieval_types import RetrievalFilters


def candidate_query(db: Session, user_id: str, document_id: str | None, chat_id: str | None,
                    filters: RetrievalFilters | None, workspace_id: str | None = None):
    """One ownership predicate shared by both retrieval arms."""
    if not user_id:
        raise HTTPException(401, "Authentication required.")
    query = (db.query(DocumentChunk, Document).join(Document, DocumentChunk.document_id == Document.id)
             .filter(Document.status == "READY", Document.user_id == user_id,
                     documents_in_active_conversations(user_id)))
    if chat_id:
        query = query.filter(Document.chat_id == chat_id)
    if workspace_id:
        query = query.filter(Document.chat_id.in_(workspace_chat_ids(workspace_id, user_id)))
    elif not chat_id and not document_id:
        query = query.filter(personal_documents(user_id))
    if document_id:
        query = query.filter(Document.id == document_id)
    if filters:
        if filters.document_ids:
            query = query.filter(Document.id.in_(filters.document_ids))
        if filters.file_types:
            query = query.filter(Document.file_type.in_(filters.file_types))
        if filters.filename:
            query = query.filter(Document.filename.icontains(filters.filename, autoescape=True))
        if filters.section:
            query = query.filter(DocumentChunk.section.icontains(filters.section, autoescape=True))
        if filters.author:
            author = Document.source_metadata["author"].as_string()
            query = query.filter(author.icontains(filters.author, autoescape=True))
        if filters.page_from is not None:
            query = query.filter(DocumentChunk.page_number >= filters.page_from)
        if filters.page_to is not None:
            query = query.filter(DocumentChunk.page_number <= filters.page_to)
    return query


def evidence_columns():
    return (
        load_only(Document.filename, Document.file_type, Document.source_metadata),
        load_only(DocumentChunk.document_id, DocumentChunk.content, DocumentChunk.page_number, DocumentChunk.section,
                  DocumentChunk.location, DocumentChunk.index_version),
    )


def pack_evidence(chunk, document, distance):
    return {"chunk_id": chunk.id, "document_id": chunk.document_id, "filename": document.filename,
            "file_type": document.file_type, "content": chunk.content, "page_number": chunk.page_number,
            "section": chunk.section, "location": chunk.location, "index_version": chunk.index_version,
            "metadata": document.source_metadata or {}, "distance": distance,
            "similarity_score": max(0.0, round(1 - distance, 4)) if distance is not None else 0.0}


def vector_candidates(query):
    return query.filter(DocumentChunk.embedding.is_not(None),
                        or_(Document.index_model.is_(None), Document.index_model == settings.EMBEDDING_MODEL))


def _cosine_distance_python(left, right) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm = math.sqrt(sum(a * a for a in left) * sum(b * b for b in right))
    return max(0.0, 1.0 - dot / norm) if norm else 1.0


class VectorStoreService:
    @classmethod
    def search(cls, db: Session, query: str, document_id: str | None = None, chat_id: str | None = None,
               top_k: int | None = None, *, user_id: str, filters: RetrievalFilters | None = None,
               workspace_id: str | None = None) -> list[dict]:
        authorized = vector_candidates(candidate_query(db, user_id, document_id, chat_id, filters, workspace_id))
        if not query.strip():
            return []
        limit = settings.RAG_TOP_K if top_k is None else top_k
        vector = EmbeddingService.embed_query(query, user_id)
        if db.get_bind().dialect.name == "postgresql":
            distance = DocumentChunk.embedding.cosine_distance(vector)
            results = (authorized.options(*evidence_columns()).add_columns(distance)
                       .order_by(distance, DocumentChunk.id).limit(limit).all())
        else:
            documents = load_only(Document.filename, Document.file_type, Document.source_metadata)
            results = [(chunk, doc, _cosine_distance_python(vector, chunk.embedding))
                       for chunk, doc in authorized.options(documents).all()]
            results.sort(key=lambda row: (row[2], row[0].id))
            results = results[:limit]
        return [pack_evidence(chunk, document, float(distance)) for chunk, document, distance in results
                if distance is not None and math.isfinite(distance)]
