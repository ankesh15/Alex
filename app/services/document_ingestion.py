import json
import logging
from datetime import datetime, timedelta, timezone
from threading import Event, Thread
from uuid import uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.chunking_service import ChunkingService
from app.services.document_processor import DocumentProcessor
from app.services.document_storage import safe_file_path
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
EMBEDDING_BATCH_SIZE = 64


def _lease_deadline(now):
    return now + timedelta(seconds=settings.DOCUMENT_LEASE_SECONDS)


def _claim(session_factory):
    now = datetime.now(timezone.utc)
    eligible = or_(Document.status == "PENDING", and_(Document.status == "PROCESSING", or_(
        Document.processing_lease_until <= now,
        and_(Document.processing_lease_until.is_(None),
             Document.updated_at <= now - timedelta(seconds=settings.DOCUMENT_LEASE_SECONDS)),
    )))
    active_chat = select(Conversation.id).where(
        Conversation.id == Document.chat_id,
        Conversation.user_id == Document.user_id,
        Conversation.deleted_at.is_(None),
    ).exists()
    with session_factory() as db:
        candidate = (db.query(Document).filter(eligible, Document.user_id.is_not(None),
                                               or_(Document.chat_id.is_(None), active_chat))
                     .order_by(Document.updated_at, Document.id).with_for_update(skip_locked=True).first())
        if candidate is None:
            return None
        if candidate.processing_attempts >= MAX_ATTEMPTS:
            candidate.status = "FAILED"
            candidate.error_message = "Processing was interrupted repeatedly. Retry the document when ready."
            candidate.processing_lease = candidate.processing_lease_until = None
            db.commit()
            return None
        lease = str(uuid4())
        candidate.status = "PROCESSING"
        candidate.processing_progress = 10
        candidate.processing_attempts += 1
        candidate.processing_lease = lease
        candidate.processing_lease_until = _lease_deadline(now)
        candidate.error_message = None
        job = (candidate.id, lease, candidate.stored_filename, candidate.file_type)
        db.commit()
        return job


def _leased(db: Session, document_id: str, lease: str):
    return db.query(Document).filter_by(id=document_id, processing_lease=lease, status="PROCESSING")


def _progress(session_factory, document_id: str, lease: str, percent: int) -> bool:
    with session_factory() as db:
        count = _leased(db, document_id, lease).update({
            "processing_progress": percent,
            "processing_lease_until": _lease_deadline(datetime.now(timezone.utc)),
        }, synchronize_session=False)
        db.commit()
        return count == 1


def _finish(session_factory, document_id, lease, pages, chunks, embeddings):
    with session_factory() as db:
        document = _leased(db, document_id, lease).with_for_update().first()
        if document is None:
            return
        db.query(DocumentChunk).filter_by(document_id=document_id).delete(synchronize_session=False)
        db.add_all([
            DocumentChunk(document_id=document_id, chunk_index=item["chunk_index"], content=item["content"],
                          page_number=item["page_number"], embedding=embedding)
            for item, embedding in zip(chunks, embeddings, strict=True)
        ])
        document.extracted_text = json.dumps(pages)
        document.status = "READY"
        document.processing_progress = 100
        document.processing_lease = document.processing_lease_until = None
        db.commit()


def _process(session_factory, document_id, lease, stored_filename, file_type):
    path = safe_file_path(stored_filename)
    if path is None:
        raise ValueError("Invalid document storage path.")
    pages = DocumentProcessor.extract_text(str(path), file_type)
    if sum(len(page["text"]) for page in pages) > settings.DOCUMENT_MAX_TEXT_CHARS:
        raise ValueError("Document exceeds the extracted text limit.")
    for page in pages:
        page["text"] = page["text"].replace("\x00", "")
    if not _progress(session_factory, document_id, lease, 35):
        return
    chunks = ChunkingService.split_pages(pages)
    if not chunks:
        raise ValueError("No searchable text.")
    embeddings = []
    for index in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
        if not _progress(session_factory, document_id, lease, 50 + 45 * index // len(chunks)):
            return
        texts = [item["content"] for item in chunks[index:index + EMBEDDING_BATCH_SIZE]]
        vectors = EmbeddingService.embed_texts(texts)
        if len(texts) != len(vectors):
            raise ValueError("Embedding batch was incomplete.")
        embeddings.extend(vectors)
    _finish(session_factory, document_id, lease, pages, chunks, embeddings)


def process_next(session_factory) -> bool:
    job = _claim(session_factory)
    if job is None:
        return False
    document_id, lease, *_ = job
    try:
        _process(session_factory, *job)
    except Exception as exc:
        logger.warning("Document processing failed for %s (%s)", document_id, type(exc).__name__)
        with session_factory() as db:
            _leased(db, document_id, lease).update({
                "status": "FAILED", "processing_lease": None, "processing_lease_until": None,
                "error_message": "Could not extract and index this file. Check its contents or retry processing.",
            }, synchronize_session=False)
            db.commit()
    return True


class DocumentWorker:
    def __init__(self, session_factory):
        self._session_factory = session_factory
        self._stop = Event()
        self._thread = Thread(target=self._run, name="alex-document-worker", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=3)

    def _run(self):
        while not self._stop.is_set():
            try:
                if process_next(self._session_factory):
                    continue
            except Exception as exc:
                logger.warning("Document worker unavailable (%s); retrying", type(exc).__name__)
                self._stop.wait(5)
            self._stop.wait(1)
