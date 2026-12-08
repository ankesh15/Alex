import os
import asyncio
from hmac import compare_digest
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.core.passwords import PasswordHashBusy
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.api.v1.router import api_router
from app.api.middleware import OperationalMiddleware
from app.core.db import SessionLocal, engine, init_db
from app.core.telemetry import configure_logging, metrics
from app.services.document_ingestion import DocumentWorker


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    init_db()
    worker = DocumentWorker(SessionLocal) if settings.DOCUMENT_WORKER_ENABLED else None
    if worker:
        worker.start()
    try:
        yield
    finally:
        if worker:
            await asyncio.to_thread(worker.stop)


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    docs_url=None if settings.APP_ENV == "production" else "/docs",
    redoc_url=None if settings.APP_ENV == "production" else "/redoc",
    openapi_url=None if settings.APP_ENV == "production" else "/openapi.json",
    lifespan=lifespan
)

# Enable CORS for frontend clients (configurable via ALLOWED_ORIGINS / FRONTEND_URL)
cors_origins = settings.cors_origins
allow_origins = cors_origins

app.add_middleware(OperationalMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["GET", "HEAD", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "traceparent"],
    expose_headers=["X-Request-ID", "Retry-After"],
    max_age=600,
)

# Register API Router
app.include_router(api_router, prefix=settings.API_V1_STR)


@app.exception_handler(RequestValidationError)
async def safe_validation_error(request: Request, exc: RequestValidationError):
    # Do not echo passwords, private questions or submitted identifiers in errors.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()
    ]})


@app.exception_handler(SQLAlchemyError)
async def storage_error(request: Request, exc: SQLAlchemyError):
    return JSONResponse(status_code=503, content={"detail": "Storage is unavailable. Please try again."})


@app.exception_handler(PasswordHashBusy)
async def auth_busy(request: Request, exc: PasswordHashBusy):
    return JSONResponse(status_code=503, content={"detail": "Authentication is busy. Please try again."},
                        headers={"Retry-After": "2"})


@app.get("/", tags=["Health Check"])
def health_check():
    return {
        "status": "online",
        "platform": settings.PROJECT_NAME,
        "version": settings.VERSION
    }


@app.get("/health", tags=["Health Check"])
def health():
    return {"status": "ok"}


@app.get("/ready", include_in_schema=False)
def ready():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1")).scalar_one()
        path = Path(settings.STORAGE_DIR)
        if not path.is_dir() or not os.access(path, os.R_OK | os.W_OK | os.X_OK) or not os.statvfs(path).f_bavail:
            raise OSError
    except (OSError, SQLAlchemyError):
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def scrape_metrics(request: Request):
    expected = settings.METRICS_TOKEN
    if not expected or not compare_digest(request.headers.get("authorization", "").encode(),
                                          f"Bearer {expected}".encode()):
        raise HTTPException(404, "Not found.")
    return Response(metrics.prometheus(), media_type="text/plain; version=0.0.4")
