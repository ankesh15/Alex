from sqlalchemy import create_engine, text, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker, declarative_base
from app.config import settings


def normalize_database_url(database_url: str) -> str:
    """Use the installed psycopg2 driver regardless of SQLAlchemy's default."""
    for prefix in ("postgres://", "postgresql://"):
        if database_url.startswith(prefix):
            return "postgresql+psycopg2://" + database_url[len(prefix):]
    # Respect explicitly configured drivers and non-PostgreSQL test databases.
    return database_url


DATABASE_URL = normalize_database_url(settings.DATABASE_URL)

_pool = {}
if DATABASE_URL.startswith("postgresql"):
    query = make_url(DATABASE_URL).query
    options = f"{query.get('options', '')} -cstatement_timeout={settings.DB_STATEMENT_TIMEOUT_MS}".strip()
    _pool = dict(pool_size=settings.DB_POOL_SIZE, max_overflow=settings.DB_MAX_OVERFLOW,
                 pool_timeout=settings.DB_POOL_TIMEOUT_SECONDS, pool_recycle=900,
                 connect_args={"connect_timeout": 5, "options": options})
engine = create_engine(DATABASE_URL, pool_pre_ping=True, hide_parameters=True, **_pool)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Re-export AgentAuditLog for backward compatibility
from app.models.audit_log import AgentAuditLog  # noqa: F401, E402


def init_db():
    # Import models to ensure they are registered on Base.metadata
    from app.models.document import Document  # noqa: F401
    from app.models.document_chunk import DocumentChunk  # noqa: F401
    from app.models.conversation import Conversation, ConversationTurn  # noqa: F401
    from app.models.user import User, UserSession, AuthRateLimit  # noqa: F401

    if settings.APP_ENV != "production":
        if engine.dialect.name == "postgresql":
            with engine.begin() as connection:
                connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(bind=engine)

    # Ownership is security-critical: refuse to serve a partially migrated schema.
    inspector = inspect(engine)
    if set(Base.metadata.tables).difference(inspector.get_table_names()):
        raise RuntimeError("Database tables are missing. Run python -m app.core.migrate before deployment.")
    for table in ["documents", "conversations", "conversation_turns", "agent_audit_logs"]:
        if "user_id" not in {c["name"] for c in inspector.get_columns(table)}:
            raise RuntimeError("Authentication schema is missing. Run python -m app.core.migrate before deployment.")
    if engine.dialect.name == "postgresql":
        for table, constraints in {
            "documents": {"fk_document_conversation_owner"},
            "conversation_turns": {"fk_turn_conversation_owner"},
            "workspace_conversations": {"fk_workspace_chat_workspace_owner", "fk_workspace_chat_conversation_owner"},
            "workspace_notes": {"fk_workspace_note_owner"},
        }.items():
            if constraints.difference(fk["name"] for fk in inspector.get_foreign_keys(table)):
                raise RuntimeError("Ownership constraints are missing. Run python -m app.core.migrate before deployment.")
        if settings.APP_ENV == "production":
            for table, name in [("documents", "ix_documents_work_queue"),
                                ("auth_rate_limits", "ix_auth_rate_limits_window_start")]:
                if name not in {index["name"] for index in inspector.get_indexes(table)}:
                    raise RuntimeError("Operational indexes are missing. Run python -m app.core.migrate before deployment.")
    if not {"title", "title_is_custom", "deleted_at"}.issubset(
        {c["name"] for c in inspector.get_columns("conversations")}
    ):
        raise RuntimeError("History schema is missing. Run python -m app.core.migrate before deployment.")
    if "chat_id" not in {c["name"] for c in inspector.get_columns("agent_audit_logs")}:
        raise RuntimeError("History audit schema is missing. Run python -m app.core.migrate before deployment.")
    for table, expected in {
        "conversation_turns": {"stream_request_id", "stream_request_hash", "retrieval_filters", "retrieval_filter_key"},
        "documents": {"content_sha256", "processing_progress", "processing_attempts", "processing_lease",
                      "processing_lease_until", "index_version", "index_fingerprint", "index_model",
                      "source_metadata", "reindex_status"},
        "document_chunks": {"section", "location", "index_version"},
    }.items():
        if not expected.issubset({c["name"] for c in inspector.get_columns(table)}):
            raise RuntimeError("Research schema is missing. Run python -m app.core.migrate before deployment.")
