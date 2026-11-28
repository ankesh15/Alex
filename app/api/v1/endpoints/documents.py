import uuid
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, Query, HTTPException, status, Depends, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer
from app.config import settings
from app.api.dependencies import get_db
from app.core.auth import AuthContext, get_current_user, throttle_operation
from app.core.telemetry import event
from app.services.authorization import owned_conversation, owned_document, documents_in_active_conversations, personal_documents
from app.services.document_processor import PdfPreviewBusy
from app.services.document_sandbox import render_pdf_page
from app.services.document_storage import (
    cleanup_document_files, inspect_upload, safe_file_path, stage_document_deletion,
)
from datetime import datetime, timezone
from app.models.document import Document
from app.models.conversation import Conversation
from app.api.schemas import DocumentResponse, DocumentListResponse, DocumentDetailResponse

router = APIRouter()
logger = logging.getLogger(__name__)


def _store_upload(db: Session, document: Document, file: UploadFile, file_path: Path) -> None:
    db.add(document)
    db.flush()
    created_file = False
    commit_started = False
    try:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file.file.seek(0)
        with file_path.open("xb") as stored_file:
            created_file = True
            shutil.copyfileobj(file.file, stored_file)
            stored_file.flush()
            os.fsync(stored_file.fileno())
        if os.name == "posix":
            directory = os.open(file_path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        commit_started = True
        db.commit()
    except Exception as exc:
        db.rollback()
        if created_file and not commit_started:
            try:
                file_path.unlink(missing_ok=True)
            except OSError:
                logger.error("Failed to clean up incomplete upload %s", document.id)
        if isinstance(exc, OSError):
            raise HTTPException(status_code=500, detail="Failed to save uploaded file to storage.") from exc
        raise


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def upload_document(
    response: Response,
    file: UploadFile = File(...),
    chat_id: Optional[str] = Form(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    db: Session = Depends(get_db),
    user: AuthContext = Depends(get_current_user),
):
    throttle_operation(db, user.user_id, "document", settings.DOCUMENT_REQUESTS_PER_MINUTE)
    try:
        extension, size, digest = inspect_upload(file.file, file.filename, settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024)
    except OverflowError as exc:
        raise HTTPException(413, f"File exceeds the maximum upload size of {settings.MAX_UPLOAD_SIZE_MB} MB.") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    conversation = owned_conversation(db, chat_id, user.user_id, create=True, lock=True) if chat_id else None
    duplicates = (db.query(Document).filter_by(chat_id=chat_id, user_id=user.user_id, content_sha256=digest)
                  .filter(Document.status != "DELETING").options(defer(Document.extracted_text)))
    existing = duplicates.first()
    if existing is None:
        identifier = str(uuid.uuid4())
        stored_filename = f"{identifier}.{extension}"
        file_path = safe_file_path(stored_filename)
        if file_path is None:
            raise HTTPException(500, "Document storage is unavailable.")
        document = Document(id=identifier, chat_id=chat_id, user_id=user.user_id, filename=file.filename,
                            stored_filename=stored_filename, file_type=extension, file_size=size,
                            content_sha256=digest, status="PENDING")
        if conversation:
            conversation.updated_at = datetime.now(timezone.utc)
        try:
            _store_upload(db, document, file, file_path)
        except IntegrityError:
            db.rollback()
            existing = duplicates.first()
            if existing is None:
                raise
        else:
            event("document_enqueued", job_id=identifier)
            return document

    response.status_code = status.HTTP_200_OK
    return DocumentResponse.model_validate(existing).model_copy(update={"duplicate": True})


@router.post("/{document_id}/retry", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
def retry_document(document_id: str, db: Session = Depends(get_db),
                   user: AuthContext = Depends(get_current_user)):
    throttle_operation(db, user.user_id, "document", settings.DOCUMENT_REQUESTS_PER_MINUTE)
    document = owned_document(db, document_id, user.user_id, lock=True)
    if document.status == "FAILED":
        path = safe_file_path(document.stored_filename)
        if path is None or not path.is_file():
            raise HTTPException(409, "The original file is unavailable. Delete this entry and upload the file again.")
        document.status = "PENDING"
        document.processing_progress = document.processing_attempts = 0
        document.processing_lease = document.processing_lease_until = None
        document.error_message = None
        db.flush()
        response = DocumentResponse.model_validate(document)
        db.commit()
        return response
    if document.status in {"PENDING", "PROCESSING"}:
        return document
    raise HTTPException(409, "Only failed documents can be retried.")


@router.post("/{document_id}/reindex", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
def reindex_document(document_id: str, db: Session = Depends(get_db),
                     user: AuthContext = Depends(get_current_user)):
    throttle_operation(db, user.user_id, "document", settings.DOCUMENT_REQUESTS_PER_MINUTE)
    document = owned_document(db, document_id, user.user_id, lock=True)
    if document.status != "READY":
        raise HTTPException(409, "Only ready documents can be re-indexed.")
    if document.reindex_status in {"PENDING", "PROCESSING"}:
        return document
    path = safe_file_path(document.stored_filename)
    if path is None or not path.is_file():
        raise HTTPException(409, "The original document is unavailable for re-indexing.")
    document.reindex_status = "PENDING"
    document.processing_progress = document.processing_attempts = 0
    document.processing_lease = document.processing_lease_until = None
    document.error_message = None
    db.flush()
    response = DocumentResponse.model_validate(document)
    db.commit()
    return response


@router.get("/{document_id}/pages/{page_number}", response_class=Response)
def pdf_page(document_id: str, page_number: int, db: Session = Depends(get_db),
             user: AuthContext = Depends(get_current_user)):
    throttle_operation(db, user.user_id, "render", settings.PDF_REQUESTS_PER_MINUTE)
    document = owned_document(db, document_id, user.user_id)
    if document.status != "READY" or document.file_type != "pdf" or page_number < 1:
        raise HTTPException(404, "PDF page not found.")
    path = safe_file_path(document.stored_filename)
    if path is None or not path.is_file():
        raise HTTPException(404, "PDF page not found.")
    db.commit()
    try:
        image = render_pdf_page(path, page_number)
    except PdfPreviewBusy as exc:
        raise HTTPException(503, "PDF processing is busy. Please retry.", headers={"Retry-After": "1"}) from exc
    except (IndexError, FileNotFoundError) as exc:
        raise HTTPException(404, "PDF page not found.") from exc
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(422, "The PDF page could not be displayed.") from exc
    return Response(image, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.get("", response_model=DocumentListResponse)
def list_documents(
    chat_id: Optional[str] = Query(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    db: Session = Depends(get_db),
    user: AuthContext = Depends(get_current_user)
):
    query = db.query(Document).filter(Document.user_id == user.user_id, documents_in_active_conversations(user.user_id))
    if chat_id:
        existing = db.get(Conversation, chat_id)
        if existing is not None:
            owned_conversation(db, chat_id, user.user_id)
        query = query.filter(Document.chat_id == chat_id)
    else:
        query = query.filter(personal_documents(user.user_id))
    documents = query.options(defer(Document.extracted_text)).order_by(Document.created_at.desc()).all()
    return DocumentListResponse(
        documents=documents,
        total=len(documents),
        max_upload_size_mb=settings.MAX_UPLOAD_SIZE_MB
    )


@router.get("/{document_id}", response_model=DocumentDetailResponse)
def get_document(document_id: str, preview: bool = False, db: Session = Depends(get_db),
                 user: AuthContext = Depends(get_current_user)):
    doc = owned_document(db, document_id, user.user_id)
    page_count = 0
    preview_text = None
    if doc.extracted_text:
        try:
            pages = json.loads(doc.extracted_text)
        except (ValueError, TypeError):
            pages = []
        if isinstance(pages, list):
            page_count = len(pages)
            if preview and doc.status == "READY" and doc.file_type in {"txt", "docx"}:
                remaining = 6000
                for page in pages:
                    part = page.get("text") if isinstance(page, dict) else None
                    if not isinstance(part, str) or not part.strip():
                        continue
                    if preview_text:
                        remaining -= 2
                        preview_text += "\n\n"
                    preview_text = (preview_text or "") + part[:remaining]
                    remaining -= len(part)
                    if remaining <= 2:
                        break

    return DocumentDetailResponse(
        id=doc.id,
        chat_id=doc.chat_id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size=doc.file_size,
        status=doc.status,
        processing_progress=doc.processing_progress,
        index_version=doc.index_version,
        reindex_status=doc.reindex_status,
        source_metadata=doc.source_metadata,
        error_message=doc.error_message,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        page_count=page_count,
        preview_text=preview_text,
    )


@router.delete("/chat/{chat_id}")
def delete_chat_documents(chat_id: str, db: Session = Depends(get_db),
                          user: AuthContext = Depends(get_current_user)):
    """
    Deletes all temporary documents, physical files, chunks, and embeddings
    associated with a specific chat session.
    """
    existing = db.get(Conversation, chat_id)
    if existing is not None:
        owned_conversation(db, chat_id, user.user_id, lock=True)
    query = db.query(Document).filter_by(chat_id=chat_id, user_id=user.user_id)
    ids = stage_document_deletion(db, query.order_by(Document.id).with_for_update().all())
    db.commit()
    if cleanup_document_files(db, query.filter(Document.id.in_(ids))):
        raise HTTPException(status_code=503, detail="Some document files could not be removed. Retry deletion.")
    deleted_count = len(ids)
    return {
        "message": f"Successfully deleted {deleted_count} documents for chat '{chat_id}'.",
        "deleted_count": deleted_count
    }


@router.delete("/{document_id}")
def delete_document(document_id: str, db: Session = Depends(get_db),
                    user: AuthContext = Depends(get_current_user)):
    doc = owned_document(db, document_id, user.user_id, include_deleting=True, lock=True)
    stage_document_deletion(db, [doc])
    db.commit()
    if cleanup_document_files(db, db.query(Document).filter_by(id=document_id, user_id=user.user_id)):
        raise HTTPException(status_code=503, detail="The document file could not be removed. Retry deletion.")
    return {"message": "Document deleted successfully", "id": document_id}
