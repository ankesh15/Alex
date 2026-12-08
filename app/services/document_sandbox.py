"""Run document parsing and rendering with per-process CPU, memory and output limits."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile
from threading import BoundedSemaphore

_MAX_OUTPUT_BYTES = 48 * 1024 * 1024
_slots = None
_slots_lock = BoundedSemaphore(1)


def _invoke(operation, *args, payload=None):
    global _slots
    from app.config import settings
    from app.services.document_processor import PdfPreviewBusy

    if _slots is None:
        with _slots_lock:
            if _slots is None:
                _slots = BoundedSemaphore(settings.DOCUMENT_MAX_PARSER_PROCESSES)
    if not _slots.acquire(blocking=False):
        raise PdfPreviewBusy
    try:
        command = [sys.executable, "-m", "app.services.document_sandbox",
                   str(settings.DOCUMENT_PARSE_TIMEOUT_SECONDS), str(settings.DOCUMENT_PARSE_MEMORY_MB),
                   str(settings.DOCUMENT_MAX_PDF_PAGES), str(settings.DOCUMENT_MAX_TEXT_CHARS),
                   operation, *map(str, args)]
        with TemporaryFile() as output:
            try:
                process = subprocess.run(command, input=payload or b"", stdout=output, stderr=subprocess.DEVNULL,
                                         cwd=Path(__file__).resolve().parents[2],
                                         env={"PATH": os.defpath, "LC_ALL": "C.UTF-8", "PYTHONNOUSERSITE": "1",
                                              "PYTHONDONTWRITEBYTECODE": "1"},
                                         timeout=settings.DOCUMENT_PARSE_TIMEOUT_SECONDS, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Document processing time limit exceeded.") from exc
            if process.returncode == 4:
                raise IndexError("PDF page not found.")
            if process.returncode:
                raise ValueError("Document exceeded processing limits or could not be decoded.")
            output.seek(0)
            data = output.read(_MAX_OUTPUT_BYTES + 1)
            if len(data) > _MAX_OUTPUT_BYTES:
                raise ValueError("Document processing output exceeded the limit.")
            return data
    finally:
        _slots.release()


def extract_upload(file_path, file_type):
    from app.config import settings
    from app.services.document_processor import DocumentProcessor

    if settings.isolate_documents and file_type in {"pdf", "docx"}:
        return json.loads(_invoke("extract", file_path, file_type))
    return DocumentProcessor.extract_text(file_path, file_type)


def render_pdf_page(file_path, page_number):
    from app.config import settings
    from app.services.document_processor import DocumentProcessor

    if settings.isolate_documents:
        return _invoke("page", file_path, page_number)
    return DocumentProcessor.render_pdf_page(file_path, page_number)


def render_report(markdown):
    from app.config import settings
    from app.services.document_processor import DocumentProcessor

    if settings.isolate_documents:
        return _invoke("report", payload=markdown.encode())
    return DocumentProcessor.render_report(markdown)


def _child():
    import resource

    cpu, memory, max_pages, max_chars = map(int, sys.argv[1:5])
    operation, *args = sys.argv[5:]
    for kind, value in ((resource.RLIMIT_CPU, cpu), (resource.RLIMIT_AS, memory * 1024**2),
                        (resource.RLIMIT_FSIZE, _MAX_OUTPUT_BYTES), (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(kind, (value, value))

    from app.services.document_processor import DocumentProcessor

    try:
        if operation == "extract":
            path, kind = args
            pages = (DocumentProcessor._extract_pdf(path, max_pages, max_chars) if kind == "pdf"
                     else DocumentProcessor.extract_text(path, kind))
            if sum(len(page["text"]) for page in pages) > max_chars:
                raise ValueError
            sys.stdout.buffer.write(json.dumps(pages, ensure_ascii=False).encode())
        elif operation == "page":
            sys.stdout.buffer.write(DocumentProcessor.render_pdf_page(args[0], int(args[1])))
        elif operation == "report":
            sys.stdout.buffer.write(DocumentProcessor.render_report(sys.stdin.buffer.read().decode()))
        else:
            return 2
    except (FileNotFoundError, IndexError):
        return 4
    except (OSError, ValueError, RuntimeError, MemoryError):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(_child())
