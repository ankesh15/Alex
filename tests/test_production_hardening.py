import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.config import Settings, settings
from app.core import db as database
from app.core.migrate import migrate_operational
from app.core.telemetry import JsonFormatter
from app.models.document import Document
from app.models.user import AuthRateLimit
from app.services.document_ingestion import _prune_auth_state, process_next
from app.services.document_sandbox import extract_upload, render_pdf_page
from app.services.embedding_service import EmbeddingService
from test_auth import env, signup  # noqa: F401
from tests.test_memory_postgres import pg_engine  # noqa: F401

pytestmark = pytest.mark.real_auth


@pytest.mark.parametrize(("route", "content_type", "start", "chunks"), [
    ("/api/v1/auth/signup", "application/json", b'{"email":"', 2),
    ("/api/v1/documents/upload", "multipart/form-data; boundary=test",
     b'--test\r\nContent-Disposition: form-data; name="file"; filename="limit.txt"\r\n\r\n', 12),
])
def test_streamed_body_limit_without_content_length(monkeypatch, route, content_type, start, chunks):
    monkeypatch.setattr(settings, "REQUEST_MAX_JSON_BYTES", 131072)
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)

    async def body():
        yield start
        for _ in range(chunks):
            yield b"x" * (100 * 1024)

    async def post():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://tests") as client:
            return await client.post(route, content=body(), headers={"Content-Type": content_type})

    response = asyncio.run(post())
    assert response.status_code == 413
    assert response.headers["X-Request-ID"] and response.headers["Cache-Control"] == "no-store"


def test_slow_request_body_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "REQUEST_BODY_TIMEOUT_SECONDS", 0.01)

    async def run():
        async def body():
            yield b'{"email":'
            await asyncio.sleep(0.05)
            yield b'"fixture@example.test"}'

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://tests") as client:
            return await client.post("/api/v1/auth/signup", content=body(),
                                     headers={"Content-Type": "application/json"})

    assert asyncio.run(run()).status_code == 408


def test_production_requires_exact_https_origins_and_secure_cookies():
    configuration = {"APP_ENV": "production", "ALLOWED_ORIGINS": "https://app.example.test",
                     "SESSION_COOKIE_SECURE": True, "DATABASE_URL": "postgresql://db.example.test/fixture"}
    assert Settings(_env_file=None, **configuration).isolate_documents
    for options in ({"ALLOWED_ORIGINS": "http://app.example.test"},
                    {"ALLOWED_ORIGINS": "https://app.example.test/path"},
                    {"ALLOWED_ORIGINS": "https://*.example.test"},
                    {"SESSION_COOKIE_SECURE": False},
                    {"DATABASE_URL": "sqlite://"}):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **(configuration | options))


def test_preflight_limits_origins_methods_and_headers():
    client = TestClient(app)
    for overrides, expected in (({}, 200), ({"Origin": "https://other.example.test"}, 400),
                                ({"Access-Control-Request-Method": "TRACE"}, 400),
                                ({"Access-Control-Request-Headers": "X-Unknown"}, 400)):
        headers = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
                   "Access-Control-Request-Headers": "X-CSRF-Token, Content-Type"} | overrides
        result = client.options("/api/v1/chat/stream", headers=headers)
        assert result.status_code == expected
        assert result.headers.get("Access-Control-Allow-Origin") != "https://other.example.test"


def test_chat_quota_is_account_scoped_and_recovers_after_window(env, monkeypatch):
    alice, _ = signup()
    bob, _ = signup("quota-bob@example.test")
    monkeypatch.setattr(settings, "CHAT_REQUESTS_PER_MINUTE", 1)
    route = "/api/v1/chat/general"
    ask = {"question": "Useful question"}
    assert alice.post(route, json=ask).status_code == 200
    limited = alice.post(route, json=ask)
    assert limited.status_code == 429 and 0 < int(limited.headers["Retry-After"]) <= 60
    assert bob.post(route, json=ask).status_code == 200
    with env[0]() as session:
        session.query(AuthRateLimit).update({"window_start": datetime.now(timezone.utc) - timedelta(days=2)})
        session.commit()
    _prune_auth_state(env[0])
    with env[0]() as session:
        assert session.query(AuthRateLimit).count() == 0
    assert alice.post(route, json=ask).status_code == 200


def test_readiness_and_metrics_do_not_leak_details(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path))
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    monkeypatch.setattr("app.api.main.engine", engine)
    client = TestClient(app)
    try:
        assert client.get("/ready").json() == {"status": "ready"}
        monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "missing"))
        assert client.get("/ready").status_code == 503
        assert client.get("/health").status_code == 200
        monkeypatch.setattr(settings, "METRICS_TOKEN", "disposable-metrics-access-fixture")
        assert client.get("/metrics").status_code == 404
        response = client.get("/metrics", headers={"Authorization": f"Bearer {settings.METRICS_TOKEN}"})
        assert response.status_code == 200 and "alex_http_requests_total" in response.text
        assert settings.METRICS_TOKEN not in response.text
        client.get("/api/v1/documents/private-document-id")
        response = client.get("/metrics", headers={"Authorization": f"Bearer {settings.METRICS_TOKEN}"})
        assert 'route="/api/v1/documents/{document_id}"' in response.text
        assert "private-document-id" not in response.text
    finally:
        engine.dispose()


def test_library_logs_omit_raw_messages_and_traceback_data():
    record = logging.LogRecord("httpx", logging.ERROR, "", 0, "private payload %s", ("example secret",), None)
    result = JsonFormatter().format(record)
    assert json.loads(result)["event"] == "library_message"
    assert "private payload" not in result and "example secret" not in result


def test_embedding_cache_is_owner_and_model_scoped_and_expires(monkeypatch):
    calls = []
    now = [100.]
    monkeypatch.setattr(settings, "EMBEDDING_CACHE_ENTRIES", 3)
    monkeypatch.setattr(settings, "EMBEDDING_CACHE_TTL_SECONDS", 2)
    monkeypatch.setattr("app.services.embedding_service.monotonic", lambda: now[0])
    monkeypatch.setattr(EmbeddingService, "embed_text",
                        lambda value: calls.append(value) or [1.] * settings.EMBEDDING_DIMENSION)
    EmbeddingService._query_cache.clear()
    try:
        first = EmbeddingService.embed_query("private query", "owner-1")
        first[0] = 0.
        assert EmbeddingService.embed_query("private query", "owner-1")[0] == 1.
        EmbeddingService.embed_query("private query", "owner-2")
        now[0] += 3.
        EmbeddingService.embed_query("private query", "owner-1")
        monkeypatch.setattr(settings, "EMBEDDING_MODEL", "different-model")
        EmbeddingService.embed_query("private query", "owner-1")
        assert calls == ["private query"] * 4
        assert all(isinstance(key, bytes) and len(key) == 32 for key in EmbeddingService._query_cache)
    finally:
        EmbeddingService._query_cache.clear()


def test_parser_process_applies_limits_and_preserves_pdf_output(tmp_path, monkeypatch):
    path = tmp_path / "fixture.pdf"
    with pymupdf.open() as pdf:
        for page in range(2):
            pdf.new_page().insert_text((60, 60), f"Example page {page + 1}")
        pdf.save(path)
    monkeypatch.setattr(settings, "DOCUMENT_ISOLATE_PARSERS", True)
    monkeypatch.setattr(settings, "DOCUMENT_MAX_PDF_PAGES", 1)
    with pytest.raises(ValueError, match="processing limits"):
        extract_upload(path, "pdf")
    monkeypatch.setattr(settings, "DOCUMENT_MAX_PDF_PAGES", 2)
    assert "Example page 2" in extract_upload(path, "pdf")[1]["text"]
    assert render_pdf_page(path, 2).startswith(b"\x89PNG")
    with pytest.raises(IndexError):
        render_pdf_page(path, 3)


def test_transient_job_failure_retries_after_persisted_delay(env, monkeypatch):
    alice, _ = signup()
    uploaded = alice.post("/api/v1/documents/upload", files={"file": ("fixture.txt", b"Fuse", "text/plain")})
    assert uploaded.status_code == 201
    identifier = uploaded.json()["id"]
    original = EmbeddingService.embed_texts

    def unavailable(_):
        raise OSError("private path")

    with monkeypatch.context() as transient:
        transient.setattr(EmbeddingService, "embed_texts", unavailable)
        assert process_next(env[0])
        assert not process_next(env[0])
    with env[0]() as session:
        job = session.get(Document, identifier)
        assert job.status == "PROCESSING" and job.processing_attempts == 1 and job.processing_lease is None
        assert job.error_message is None and job.processing_lease_until is not None
        job.processing_lease_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        session.commit()
    assert EmbeddingService.embed_texts is original
    assert process_next(env[0])
    with env[0]() as session:
        job = session.get(Document, identifier)
        assert job.status == "READY" and job.processing_attempts == 2 and job.index_version == 1


def test_migration_bootstraps_isolated_postgres_and_runtime_checks_without_ddl(pg_engine, monkeypatch):
    schema = f"operations_{uuid4().hex}"
    with pg_engine.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    isolated = create_engine(pg_engine.url, connect_args={"options": f"-csearch_path={schema},public"})
    try:
        migrate_operational(isolated)
        migrate_operational(isolated)
        assert "document_chunks" in inspect(isolated).get_table_names(schema=schema)
        monkeypatch.setattr(database, "engine", isolated)
        monkeypatch.setattr(settings, "APP_ENV", "production")
        database.init_db()
        with isolated.begin() as connection:
            connection.exec_driver_sql("DROP INDEX ix_documents_work_queue")
        with pytest.raises(RuntimeError, match="Operational indexes are missing"):
            database.init_db()
        assert "ix_documents_work_queue" not in {index["name"] for index in inspect(isolated).get_indexes("documents")}
    finally:
        isolated.dispose()
        with pg_engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
