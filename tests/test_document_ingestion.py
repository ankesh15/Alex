from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.document_ingestion import _claim, process_next
from test_auth import env, signup
from tests.test_memory_postgres import pg_engine  # noqa: F401

pytestmark = pytest.mark.real_auth


def enqueue(client, filename="notes.txt", data=b"Phase one durable upload", chat_id=None):
    return client.post("/api/v1/documents/upload", data={"chat_id": chat_id} if chat_id else None,
                       files={"file": (filename, data, "application/octet-stream")})


def test_upload_queues_without_parser_and_deduplicates_within_owner_and_scope(env):
    alice, _ = signup()
    bob, _ = signup("bob@example.test")
    with patch("app.services.document_processor.DocumentProcessor.extract_text") as extract:
        first = enqueue(alice)
        assert first.status_code == 201
        assert first.json()["status"] == "PENDING" and first.json()["processing_progress"] == 0
        duplicate = enqueue(alice, filename="copy.txt")
        assert duplicate.status_code == 200 and duplicate.json()["duplicate"]
        assert duplicate.json()["id"] == first.json()["id"]
        assert enqueue(alice, chat_id="alice-chat").status_code == 201
        assert enqueue(bob).status_code == 201
        extract.assert_not_called()
    assert len(alice.get("/api/v1/documents").json()["documents"]) == 2
    assert len(bob.get("/api/v1/documents").json()["documents"]) == 1


@pytest.mark.parametrize(("filename", "data"), [("fake.pdf", b"not PDF"), ("fake.docx", b"not ZIP"),
                                                ("fake.txt", b"\xff\x00")])
def test_mislabelled_uploads_are_rejected_before_enqueue(env, filename, data):
    client, _ = signup()
    assert enqueue(client, filename, data).status_code == 400
    assert client.get("/api/v1/documents").json()["documents"] == []


def test_processing_progress_failure_retry_and_isolation(env):
    alice, _ = signup()
    bob, _ = signup("bob@example.test")
    identifier = enqueue(alice).json()["id"]
    route = f"/api/v1/documents/{identifier}"

    def fail_after_claim(*_):
        detail = alice.get(route).json()
        assert detail["status"] == "PROCESSING" and detail["processing_progress"] == 10
        raise ValueError("local path and raw content")

    with patch("app.services.document_processor.DocumentProcessor.extract_text", side_effect=fail_after_claim):
        assert process_next(env[0])
    failed = alice.get(route).json()
    assert failed["status"] == "FAILED" and "local path" not in failed["error_message"]
    assert bob.post(route + "/retry").status_code == 404
    assert alice.post(route + "/retry", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert alice.post(route + "/retry").json()["status"] == "PENDING"
    assert process_next(env[0])
    assert alice.get(route).json()["processing_progress"] == 100
    assert alice.post(route + "/retry").status_code == 409
    with env[0]() as db:
        assert db.query(DocumentChunk).filter_by(document_id=identifier).count() == 1


def test_worker_reclaims_expired_processing_lease(env):
    client, _ = signup()
    identifier = enqueue(client).json()["id"]
    with env[0]() as db:
        job = db.get(Document, identifier)
        job.status = "PROCESSING"
        job.processing_attempts = 1
        job.processing_lease = "retired-worker"
        job.processing_lease_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    assert process_next(env[0])
    with env[0]() as db:
        job = db.get(Document, identifier)
        assert job.status == "READY" and job.processing_attempts == 2
        assert job.processing_lease is None


def test_postgres_concurrent_workers_claim_a_job_once(pg_engine):
    with pg_engine.begin() as connection:
        connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(pg_engine)
    factory = sessionmaker(bind=pg_engine)
    identifier = str(uuid4())
    with factory() as session:
        session.add(Document(id=identifier, user_id="test-user", filename="queue.txt", stored_filename="queue.txt",
                             file_type="txt", file_size=1, status="PENDING"))
        session.commit()
    ready = Barrier(2)

    def claim(_):
        ready.wait(timeout=5)
        return _claim(factory)

    with ThreadPoolExecutor(max_workers=2) as workers:
        claims = [result for result in workers.map(claim, range(2)) if result is not None]
    assert [result[0] for result in claims] == [identifier]
    with factory() as session:
        document = session.get(Document, identifier)
        assert document.processing_attempts == 1
        session.delete(document)
        session.commit()


def test_document_preview_is_opt_in_bounded_and_owned(env):
    alice, _ = signup()
    bob, _ = signup("preview-bob@example.test")
    text = ("Research evidence. " * 400).encode()
    identifier = enqueue(alice, "preview.txt", text).json()["id"]
    assert process_next(env[0])
    route = f"/api/v1/documents/{identifier}"
    assert alice.get(route).json()["preview_text"] is None
    preview = alice.get(route, params={"preview": "true"})
    assert preview.status_code == 200
    assert preview.json()["preview_text"] == text.decode()[:6000]
    assert bob.get(route, params={"preview": "true"}).status_code == 404
