import json
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from threading import Event, Thread
from time import monotonic
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, defer

from app.config import settings
from app.core.telemetry import event, job_id, metrics
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.user import AuthRateLimit, UserSession
from app.services.chunking_service import ChunkingService
from app.services.document_processor import PdfPreviewBusy
from app.services.document_sandbox import extract_upload
from app.services.document_storage import safe_file_path
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)
EMBEDDING_BATCH_SIZE = 64


class TransientIngestionError(Exception):
    pass


def _lease_deadline(now):
    return now + timedelta(seconds=settings.DOCUMENT_LEASE_SECONDS)


def _claim(session_factory):
    now = datetime.now(timezone.utc)
    pending = or_(Document.status == "PENDING",
                  and_(Document.status == "READY", Document.reindex_status == "PENDING"))
    processing = or_(Document.status == "PROCESSING",
                     and_(Document.status == "READY", Document.reindex_status == "PROCESSING"))
    eligible = or_(pending, and_(processing, or_(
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
        candidate = (db.query(Document).options(defer(Document.extracted_text))
                     .filter(eligible, Document.user_id.is_not(None),
                                               or_(Document.chat_id.is_(None), active_chat))
                     .order_by(Document.updated_at, Document.id).with_for_update(skip_locked=True).first())
        if candidate is None:
            return None
        if candidate.processing_attempts >= settings.DOCUMENT_RETRY_LIMIT:
            _fail(candidate, "Processing was interrupted repeatedly. Retry the document when ready.")
            db.commit()
            metrics.increment("alex_document_jobs_total", outcome="retry_exhausted")
            event("document_retry_exhausted", job_id=candidate.id)
            return None
        lease = str(uuid4())
        if candidate.status == "READY":
            candidate.reindex_status = "PROCESSING"
        else:
            candidate.status = "PROCESSING"
        candidate.processing_progress = 10
        candidate.processing_attempts += 1
        candidate.processing_lease = lease
        candidate.processing_lease_until = _lease_deadline(now)
        candidate.error_message = None
        job = (candidate.id, lease, candidate.stored_filename, candidate.file_type, candidate.content_sha256)
        db.commit()
        return job


def _leased(db: Session, document_id: str, lease: str):
    return db.query(Document).options(defer(Document.extracted_text)).filter_by(id=document_id, processing_lease=lease).filter(or_(
        Document.status == "PROCESSING", and_(Document.status == "READY", Document.reindex_status == "PROCESSING"),
    ))


def _fail(document, message):
    if document.status == "READY":
        document.reindex_status = "FAILED"
    else:
        document.status = "FAILED"
    document.processing_lease = document.processing_lease_until = None
    document.error_message = message


def _progress(session_factory, document_id: str, lease: str, percent: int) -> bool:
    with session_factory() as db:
        count = _leased(db, document_id, lease).update({
            "processing_progress": percent,
            "processing_lease_until": _lease_deadline(datetime.now(timezone.utc)),
        }, synchronize_session=False)
        db.commit()
        return count == 1


def _finish(session_factory, document_id, lease, pages, chunks, embeddings, fingerprint):
    with session_factory() as db:
        document = _leased(db, document_id, lease).with_for_update().first()
        if document is None:
            return False
        version = document.index_version + 1
        db.query(DocumentChunk).filter_by(document_id=document_id).delete(synchronize_session=False)
        db.add_all([
            DocumentChunk(id=_chunk_id(document_id, fingerprint, item), document_id=document_id,
                          chunk_index=item["chunk_index"], content=item["content"], page_number=item["page_number"],
                          section=item["section"], location=item["location"], index_version=version, embedding=embedding)
            for item, embedding in zip(chunks, embeddings, strict=True)
        ])
        document.extracted_text = json.dumps([{key: page[key] for key in ("text", "page_number")} for page in pages])
        document.status = "READY"
        document.source_metadata = pages[0].get("metadata") or {}
        document.index_version = version
        document.index_fingerprint = fingerprint
        document.index_model = settings.EMBEDDING_MODEL
        document.reindex_status = None
        document.processing_progress = 100
        document.processing_lease = document.processing_lease_until = None
        db.commit()
        return True


def _chunk_id(document_id, fingerprint, chunk):
    source = json.dumps([document_id, fingerprint, chunk["chunk_index"], chunk["page_number"],
                         chunk["section"], chunk["content"]], ensure_ascii=False)
    return str(uuid5(NAMESPACE_URL, source))


def _process(session_factory, document_id, lease, stored_filename, file_type, known_digest):
    path = safe_file_path(stored_filename)
    if path is None:
        raise ValueError("Invalid document storage path.")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if known_digest and known_digest != digest:
        raise ValueError("The stored file no longer matches the original upload.")
    profile = [2, digest, file_type, settings.EMBEDDING_MODEL, settings.EMBEDDING_DIMENSION,
               settings.CHUNK_SIZE, settings.CHUNK_OVERLAP]
    fingerprint = hashlib.sha256(json.dumps(profile).encode()).hexdigest()
    pages = extract_upload(str(path), file_type)
    if sum(len(page["text"]) for page in pages) > settings.DOCUMENT_MAX_TEXT_CHARS:
        raise ValueError("Document exceeds the extracted text limit.")
    for page in pages:
        page["text"] = page["text"].replace("\x00", "")
    if not _progress(session_factory, document_id, lease, 35):
        return False
    chunks = ChunkingService.split_pages(pages)
    if not chunks:
        raise ValueError("No searchable text.")
    embeddings = []
    for index in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
        if not _progress(session_factory, document_id, lease, 50 + 45 * index // len(chunks)):
            return False
        texts = [f"{item['section']}\n{item['content']}" if item["section"] else item["content"]
                 for item in chunks[index:index + EMBEDDING_BATCH_SIZE]]
        try:
            vectors = EmbeddingService.embed_texts(texts)
        except (OSError, RuntimeError, TimeoutError) as exc:
            raise TransientIngestionError from exc
        if len(texts) != len(vectors):
            raise ValueError("Embedding batch was incomplete.")
        embeddings.extend(vectors)
    return _finish(session_factory, document_id, lease, pages, chunks, embeddings, fingerprint)


def process_next(session_factory) -> bool:
    job = _claim(session_factory)
    if job is None:
        return False
    document_id, lease, *_ = job
    token = job_id.set(document_id)
    start = monotonic()
    try:
        outcome = "processed" if _process(session_factory, *job) else "lease_lost"
        metrics.increment("alex_document_jobs_total", outcome=outcome)
        event("document_job_finished", outcome=outcome)
    except Exception as exc:
        outcome = "failed"
        with session_factory() as db:
            document = _leased(db, document_id, lease).with_for_update().first()
            if document is None:
                outcome = "lease_lost"
            else:
                retryable = isinstance(exc, (PdfPreviewBusy, TransientIngestionError, SQLAlchemyError))
                if retryable and document.processing_attempts < settings.DOCUMENT_RETRY_LIMIT:
                    delay = min(900, settings.DOCUMENT_RETRY_BASE_SECONDS * 2**(document.processing_attempts - 1))
                    document.processing_lease = None
                    document.processing_lease_until = datetime.now(timezone.utc) + timedelta(seconds=delay)
                    document.error_message = None
                    outcome = "retry_scheduled"
                else:
                    _fail(document, "Could not extract and index this file. Check its contents or retry processing.")
                db.commit()
        metrics.increment("alex_document_jobs_total", outcome=outcome)
        event("document_job_error", outcome=outcome, error_type=type(exc).__name__)
    finally:
        metrics.observe("alex_document_job_duration_seconds", monotonic() - start)
        job_id.reset(token)
    return True


def _prune_auth_state(session_factory):
    now = datetime.now(timezone.utc)
    with session_factory() as db:
        for model, key, expired_at, cutoff in (
            (AuthRateLimit, AuthRateLimit.key, AuthRateLimit.window_start, now - timedelta(days=1)),
            (UserSession, UserSession.token_hash, UserSession.expires_at, now),
        ):
            batch = (select(key).where(expired_at < cutoff).order_by(expired_at).limit(1000)
                     .with_for_update(skip_locked=True))
            db.execute(delete(model).where(key.in_(batch)).execution_options(synchronize_session=False))
        db.commit()


class DocumentWorker:
    def __init__(self, session_factory):
        self._session_factory = session_factory
        self._stop = Event()
        self._thread = Thread(target=self._run, name="alex-document-worker", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self.request_stop()
        self._thread.join(timeout=3)

    def request_stop(self):
        self._stop.set()

    def run_foreground(self):
        self._run()

    def _run(self):
        next_prune = monotonic()
        while not self._stop.is_set():
            if monotonic() >= next_prune:
                try:
                    _prune_auth_state(self._session_factory)
                except SQLAlchemyError as exc:
                    event("auth_cleanup_unavailable", level=logging.WARNING, error_type=type(exc).__name__)
                next_prune = monotonic() + 60
            try:
                if process_next(self._session_factory):
                    continue
            except Exception as exc:
                logger.warning("Document worker unavailable (%s); retrying", type(exc).__name__)
                self._stop.wait(5)
            self._stop.wait(1)
