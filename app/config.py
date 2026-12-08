import os
from typing import Optional, List, Literal
from urllib.parse import urlsplit
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, model_validator


class Settings(BaseSettings):
    PROJECT_NAME: str = "Alex — AI Knowledge & Research Assistant"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    # Google Gemini API Key & Model
    GOOGLE_API_KEY: str = Field(default_factory=lambda: os.getenv("GOOGLE_API_KEY", ""))
    GEMINI_MODEL: str = Field(default="gemini-2.5-flash")
    LLM_PROVIDER: Literal["gemini", "compatible"] = "gemini"
    COMPATIBLE_LLM_URL: str = "http://localhost:11434/v1"
    COMPATIBLE_LLM_MODEL: str = ""
    COMPATIBLE_LLM_KEY: str = ""
    COMPATIBLE_LLM_STREAMING: bool = True
    COMPATIBLE_LLM_STREAM_USAGE: bool = True
    COMPATIBLE_LLM_TOKEN_LIMIT_FIELD: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"

    WEB_SEARCH_PROVIDER: Literal["disabled", "brave"] = "disabled"
    BRAVE_SEARCH_API_KEY: str = ""
    RESEARCH_TIMEOUT_SECONDS: int = Field(default=100, ge=15, le=600)
    RESEARCH_MAX_ITERATIONS: int = Field(default=2, ge=1, le=4)
    RESEARCH_MAX_TOOL_CALLS: int = Field(default=10, ge=1, le=24)
    RESEARCH_TOKEN_BUDGET: int = Field(default=12000, ge=4000, le=64000)
    RESEARCH_OUTPUT_TOKENS: int = Field(default=1800, ge=512, le=6000)

    # Database Config
    DATABASE_URL: str = Field(default="postgresql://postgres:postgrespassword@postgres:5432/alex_db")
    MIGRATION_DATABASE_URL: str = ""
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=5, ge=0, le=50)
    DB_POOL_TIMEOUT_SECONDS: int = Field(default=5, ge=1, le=30)
    DB_STATEMENT_TIMEOUT_MS: int = Field(default=15000, ge=1000, le=120000)

    # CORS Configuration
    ALLOWED_ORIGINS: str = Field(default="http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173")
    FRONTEND_URL: Optional[str] = Field(default=None)

    # Document Upload & Storage Config
    STORAGE_DIR: str = Field(default="storage/documents")
    MAX_UPLOAD_SIZE_MB: int = Field(default=20, ge=1, le=100)
    DOCUMENT_WORKER_ENABLED: bool = True
    DOCUMENT_LEASE_SECONDS: int = Field(default=900, ge=60, le=7200)
    DOCUMENT_MAX_TEXT_CHARS: int = Field(default=4000000, ge=1000, le=20000000)
    DOCUMENT_MAX_PDF_PAGES: int = Field(default=1000, ge=1, le=5000)
    DOCUMENT_PARSE_TIMEOUT_SECONDS: int = Field(default=30, ge=2, le=120)
    DOCUMENT_PARSE_MEMORY_MB: int = Field(default=768, ge=192, le=4096)
    DOCUMENT_MAX_PARSER_PROCESSES: int = Field(default=2, ge=1, le=8)
    DOCUMENT_ISOLATE_PARSERS: bool | None = None
    DOCUMENT_RETRY_BASE_SECONDS: int = Field(default=15, ge=1, le=600)
    DOCUMENT_RETRY_LIMIT: int = Field(default=3, ge=1, le=10)
    CHAT_STREAM_TIMEOUT_SECONDS: int = Field(default=180, ge=15, le=900)
    CHAT_MAX_OUTPUT_TOKENS: int = Field(default=4096, ge=256, le=32768)
    REQUEST_BODY_TIMEOUT_SECONDS: int = Field(default=30, ge=1, le=300)
    REQUEST_MAX_JSON_BYTES: int = Field(default=131072, ge=32768, le=1048576)
    MAX_ACTIVE_CHATS: int = Field(default=16, ge=1, le=200)
    MAX_ACTIVE_UPLOADS: int = Field(default=4, ge=1, le=64)
    CHAT_REQUESTS_PER_MINUTE: int = Field(default=30, ge=1, le=500)
    DOCUMENT_REQUESTS_PER_MINUTE: int = Field(default=15, ge=1, le=500)
    PDF_REQUESTS_PER_MINUTE: int = Field(default=60, ge=1, le=500)
    METRICS_TOKEN: str = ""

    # RAG Vector & Embedding Config
    EMBEDDING_MODEL: str = Field(default="BAAI/bge-small-en-v1.5")
    EMBEDDING_DIMENSION: int = Field(default=384, ge=1, le=16000)
    EMBEDDING_CACHE_ENTRIES: int = Field(default=256, ge=0, le=4096)
    EMBEDDING_CACHE_TTL_SECONDS: int = Field(default=300, ge=1, le=3600)
    CHUNK_SIZE: int = Field(default=1000, ge=1, le=100000)
    CHUNK_OVERLAP: int = Field(default=150, ge=0)
    RAG_TOP_K: int = Field(default=5, ge=1, le=100)
    RAG_RETRIEVAL_MODE: Literal["hybrid", "vector"] = "hybrid"
    RAG_VECTOR_CANDIDATES: int = Field(default=20, ge=1, le=200)
    RAG_TEXT_CANDIDATES: int = Field(default=20, ge=1, le=200)
    RAG_RRF_K: int = Field(default=60, ge=1, le=1000)
    RAG_CONTEXT_TOKENS: int = Field(default=1800, ge=128, le=32000)
    RAG_RERANK_MODEL: str = ""
    RAG_RERANK_CANDIDATES: int = Field(default=12, ge=1, le=100)
    # Cosine distance threshold (0.0 is identical; <= threshold is considered relevant)
    RAG_SIMILARITY_THRESHOLD: float = Field(default=0.48, ge=0, le=2)

    # Bounds apply to model context; full exchanges remain in PostgreSQL.
    MEMORY_MAX_TURNS: int = Field(default=8, ge=1, le=100)
    MEMORY_MAX_CHARS: int = Field(default=12000, ge=256, le=100000)

    APP_ENV: Literal["development", "test", "production"] = "development"
    SESSION_COOKIE_SECURE: bool = True
    SESSION_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    SESSION_MAX_AGE_SECONDS: int = Field(default=604800, ge=300, le=2592000)
    SESSION_IDLE_SECONDS: int = Field(default=43200, ge=60, le=604800)
    AUTH_RATE_MAX_ATTEMPTS: int = Field(default=20, ge=1, le=1000)
    AUTH_RATE_WINDOW_SECONDS: int = Field(default=300, ge=1, le=3600)

    @model_validator(mode="after")
    def validate_auth_security(self):
        if self.APP_ENV == "production":
            db = urlsplit(self.DATABASE_URL)
            if ("DATABASE_URL" not in self.model_fields_set
                    or db.scheme not in {"postgres", "postgresql", "postgresql+psycopg2"}
                    or not db.hostname or not db.path.strip("/")):
                raise ValueError("Production requires an explicit PostgreSQL DATABASE_URL.")
        if self.LLM_PROVIDER == "compatible":
            endpoint = urlsplit(self.COMPATIBLE_LLM_URL)
            if (endpoint.scheme not in {"https", "http"} or not endpoint.hostname
                    or endpoint.username is not None or endpoint.query or endpoint.fragment
                    or not self.COMPATIBLE_LLM_MODEL.strip()):
                raise ValueError("A compatible model requires a model name and an HTTP(S) API base URL.")
            if self.COMPATIBLE_LLM_KEY and endpoint.scheme != "https":
                raise ValueError("A configured model API key requires HTTPS.")
        if self.RESEARCH_OUTPUT_TOKENS >= self.RESEARCH_TOKEN_BUDGET // 2:
            raise ValueError("Research output limit must be smaller than half the research token budget.")
        if self.CHUNK_OVERLAP >= self.CHUNK_SIZE:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE.")
        for origin in self.cors_origins:
            parts = urlsplit(origin)
            if (parts.scheme not in {"http", "https"} or not parts.hostname
                    or parts.path or parts.query or parts.fragment or parts.username is not None
                    or "*" in origin or any(char.isspace() for char in origin)):
                raise ValueError("Cookie authentication requires explicit CORS origins.")
            if self.APP_ENV == "production" and parts.scheme != "https":
                raise ValueError("Production CORS origins require HTTPS.")
        if (self.APP_ENV == "production" or self.SESSION_COOKIE_SAMESITE == "none") and not self.SESSION_COOKIE_SECURE:
            raise ValueError("Production and SameSite=None sessions require Secure cookies.")
        if self.METRICS_TOKEN and len(self.METRICS_TOKEN) < 24:
            raise ValueError("METRICS_TOKEN must contain at least 24 characters.")
        return self

    @property
    def isolate_documents(self) -> bool:
        return self.APP_ENV == "production" if self.DOCUMENT_ISOLATE_PARSERS is None else self.DOCUMENT_ISOLATE_PARSERS

    @property
    def cors_origins(self) -> List[str]:
        origins = [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]
        if self.FRONTEND_URL and self.FRONTEND_URL.strip():
            clean_url = self.FRONTEND_URL.strip().rstrip("/")
            if clean_url not in origins:
                origins.append(clean_url)
        return origins

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", case_sensitive=True,
                                      extra="ignore", hide_input_in_errors=True)


settings = Settings()
