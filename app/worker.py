"""Run PostgreSQL document ingestion as a foreground process."""
import os
import signal

from app.config import settings
from app.core.db import SessionLocal, init_db
from app.core.telemetry import configure_logging, event
from app.services.document_ingestion import DocumentWorker


def main():
    configure_logging()
    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    init_db()
    worker = DocumentWorker(SessionLocal)
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: worker.request_stop())
    event("document_worker_started")
    worker.run_foreground()


if __name__ == "__main__":
    main()
