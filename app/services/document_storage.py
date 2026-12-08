import codecs
import hashlib
import os
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from sqlalchemy.orm import Query, Session

from app.config import settings
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.document_processor import DocumentProcessor


def _validate_docx(stream, max_bytes: int) -> None:
    try:
        with ZipFile(stream) as archive:
            archive.getinfo("[Content_Types].xml")
            archive.getinfo("word/document.xml")
            files = archive.infolist()
            if len(files) > 10000 or sum(entry.file_size for entry in files) > min(max_bytes * 10, 200 << 20):
                raise ValueError("The expanded DOCX exceeds the processing limit.")
    except (BadZipFile, KeyError) as exc:
        raise ValueError("The file is not a valid DOCX document.") from exc


def inspect_upload(stream, filename: str | None, max_bytes: int) -> tuple[str, int, str]:
    if not filename or len(filename) > 255 or "\x00" in filename:
        raise ValueError("Choose a PDF, DOCX, or TXT file with a valid file name.")
    extension = Path(filename).suffix.lstrip(".").lower()
    if not DocumentProcessor.is_supported(extension):
        raise ValueError("Choose a PDF, DOCX, or TXT file with a valid file name.")
    size = stream.seek(0, os.SEEK_END)
    if size > max_bytes:
        raise OverflowError("File exceeds the upload size limit.")
    if not size:
        raise ValueError("Uploaded file is empty (0 bytes).")

    stream.seek(0)
    if extension == "pdf" and b"%PDF-" not in stream.read(1024):
        raise ValueError("The file does not have a valid PDF signature.")
    if extension == "docx":
        _validate_docx(stream, max_bytes)

    stream.seek(0)
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")() if extension == "txt" else None
    try:
        while chunk := stream.read(1024 * 1024):
            if decoder:
                if b"\x00" in chunk:
                    raise ValueError("TXT files must contain UTF-8 text.")
                decoder.decode(chunk)
            digest.update(chunk)
        if decoder:
            decoder.decode(b"", final=True)
    except UnicodeDecodeError as exc:
        raise ValueError("TXT files must contain UTF-8 text.") from exc
    return extension, size, digest.hexdigest()


def safe_file_path(stored_filename: str | None) -> Path | None:
    if not stored_filename:
        return None
    try:
        storage = Path(settings.STORAGE_DIR).resolve()
        target = storage / stored_filename
        if storage in target.resolve().parents:
            return target
    except (OSError, ValueError, RuntimeError):
        return None
    return None


def stage_document_deletion(db: Session, documents: list[Document]) -> list[str]:
    ids = [document.id for document in documents]
    if ids:
        db.query(DocumentChunk).filter(DocumentChunk.document_id.in_(ids)).delete(synchronize_session=False)
    for document in documents:
        document.status = "DELETING"
        document.extracted_text = None
        document.error_message = None
        document.filename = "Deleted document"
        document.content_sha256 = None
        document.source_metadata = document.index_fingerprint = document.index_model = None
        document.reindex_status = None
        document.processing_lease = document.processing_lease_until = None
    return ids


def cleanup_document_files(db: Session, query: Query[Document]) -> int:
    pending = 0
    for document in query.filter(Document.status == "DELETING").order_by(Document.id).with_for_update().all():
        path = safe_file_path(document.stored_filename)
        if path is None:
            pending += 1
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pending += 1
            continue
        db.delete(document)
    db.commit()
    return pending
