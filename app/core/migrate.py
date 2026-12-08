"""Apply the additive database migrations before a production deployment."""
from contextlib import contextmanager
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy import inspect
from app.config import settings
from app.core.db import Base, engine, normalize_database_url


@contextmanager
def _migration_connection(db_engine: Engine):
    with db_engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            connection.exec_driver_sql("SET LOCAL statement_timeout = 0")
            # Serialize check-and-create DDL when two releases run migrations together.
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(294331990)")
            # Restrict unqualified DDL and optional-table checks to the active schema.
            connection.exec_driver_sql("SELECT set_config('search_path', quote_ident(current_schema()), true)")
        yield connection


def _migrate_memory(connection: Connection) -> None:
    path = Path(__file__).resolve().parents[2] / "migrations" / "001_conversation_memory.sql"
    # This migration contains plain DDL only, without semicolons inside literals.
    statements = path.read_text(encoding="utf-8").split(";")
    for statement in statements:
        if statement.strip():
            connection.execute(text(statement))


def migrate_memory(db_engine: Engine = engine) -> None:
    with _migration_connection(db_engine) as connection:
        _migrate_memory(connection)


def _migrate_auth(connection: Connection) -> None:
    _migrate_memory(connection)
    if connection.dialect.name == "postgresql":
        path = Path(__file__).resolve().parents[2] / "migrations" / "002_user_auth.sql"
        # Trusted migration text contains a DO block: do not split on semicolons.
        connection.exec_driver_sql(path.read_text(encoding="utf-8"))
    elif connection.dialect.name == "sqlite":
        # Additive support for migration tests; production remains PostgreSQL.
        from app.models.user import User, UserSession, AuthRateLimit
        for table in [User.__table__, UserSession.__table__, AuthRateLimit.__table__]:
            table.create(connection, checkfirst=True)
        for table in ["conversations", "conversation_turns", "documents", "agent_audit_logs"]:
            inspector = inspect(connection)
            if inspector.has_table(table):
                if "user_id" not in {c["name"] for c in inspector.get_columns(table)}:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN user_id VARCHAR(36) "
                                               "REFERENCES users(id)")
                connection.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS ix_{table}_user_id ON {table} (user_id)")
        connection.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS uq_conversations_id_user "
                                   "ON conversations (id, user_id)")
        # SQLite cannot add composite FKs without rebuilding tables; no destructive rebuild.
    else:
        raise RuntimeError("Authentication migrations support PostgreSQL and SQLite test databases only.")


def migrate_auth(db_engine: Engine = engine) -> None:
    with _migration_connection(db_engine) as connection:
        _migrate_auth(connection)


def migrate_history(db_engine: Engine = engine) -> None:
    with _migration_connection(db_engine) as connection:
        _migrate_auth(connection)
        if connection.dialect.name == "postgresql":
            path = Path(__file__).resolve().parents[2] / "migrations" / "003_persistent_history.sql"
            connection.exec_driver_sql(path.read_text(encoding="utf-8"))
        elif connection.dialect.name == "sqlite":
            columns = {c["name"] for c in inspect(connection).get_columns("conversations")}
            for name, definition in [("title", "VARCHAR(120) NOT NULL DEFAULT 'New chat'"),
                                     ("title_is_custom", "BOOLEAN NOT NULL DEFAULT 0"),
                                     ("deleted_at", "TIMESTAMP")]:
                if name not in columns:
                    connection.exec_driver_sql(f"ALTER TABLE conversations ADD COLUMN {name} {definition}")
            connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_conversations_owner_history "
                                       "ON conversations (user_id, deleted_at, updated_at, id)")
            if inspect(connection).has_table("agent_audit_logs"):
                audit_columns = {c["name"] for c in inspect(connection).get_columns("agent_audit_logs")}
                if "chat_id" not in audit_columns:
                    connection.exec_driver_sql("ALTER TABLE agent_audit_logs ADD COLUMN chat_id "
                                               "VARCHAR(64) REFERENCES conversations(id)")
                connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_agent_audit_logs_chat_id "
                                           "ON agent_audit_logs (chat_id)")
            connection.exec_driver_sql("""UPDATE conversations SET title = COALESCE((
                SELECT substr(trim(t.question),1,80) FROM conversation_turns t
                WHERE t.conversation_id=conversations.id AND t.user_id=conversations.user_id
                ORDER BY t.turn_number ASC LIMIT 1), title)
                WHERE user_id IS NOT NULL AND deleted_at IS NULL AND title='New chat' AND title_is_custom=0""")


def migrate_phase1(db_engine: Engine = engine) -> None:
    migrate_history(db_engine)
    with _migration_connection(db_engine) as connection:
        if connection.dialect.name == "postgresql":
            path = Path(__file__).resolve().parents[2] / "migrations" / "004_streaming_and_ingestion.sql"
            connection.exec_driver_sql(path.read_text(encoding="utf-8"))
            return

        for table, definitions in {
            "conversation_turns": {"stream_request_id": "VARCHAR(36)", "stream_request_hash": "VARCHAR(64)"},
            "documents": {"content_sha256": "VARCHAR(64)", "processing_progress": "INTEGER NOT NULL DEFAULT 0",
                          "processing_attempts": "INTEGER NOT NULL DEFAULT 0", "processing_lease": "VARCHAR(36)",
                          "processing_lease_until": "TIMESTAMP"},
        }.items():
            inspector = inspect(connection)
            if not inspector.has_table(table):
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in definitions.items():
                if name not in existing:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        connection.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS uq_conversation_stream_request "
                                   "ON conversation_turns (conversation_id, stream_request_id)")
        if inspect(connection).has_table("documents"):
            connection.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_owner_content "
                                       "ON documents (user_id, COALESCE(chat_id, ''), content_sha256) "
                                       "WHERE content_sha256 IS NOT NULL AND status <> 'DELETING'")


def migrate_phase2(db_engine: Engine = engine) -> None:
    migrate_phase1(db_engine)
    with _migration_connection(db_engine) as connection:
        if connection.dialect.name == "postgresql":
            path = Path(__file__).resolve().parents[2] / "migrations" / "005_research_retrieval.sql"
            connection.exec_driver_sql(path.read_text(encoding="utf-8"))
            return
        for table, definitions in {
            "documents": {"index_version": "INTEGER NOT NULL DEFAULT 0", "index_fingerprint": "VARCHAR(64)",
                          "index_model": "VARCHAR(255)", "source_metadata": "JSON", "reindex_status": "VARCHAR(20)"},
            "document_chunks": {"section": "VARCHAR(1024)", "location": "JSON",
                                "index_version": "INTEGER NOT NULL DEFAULT 0"},
            "conversation_turns": {"retrieval_filters": "JSON", "retrieval_filter_key": "VARCHAR(64)"},
        }.items():
            inspector = inspect(connection)
            if not inspector.has_table(table):
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in definitions.items():
                if name not in existing:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def migrate_phase3(db_engine: Engine = engine) -> None:
    from app.models.workspace import ResearchWorkspace, WorkspaceConversation, WorkspaceNote

    migrate_phase2(db_engine)
    with _migration_connection(db_engine) as connection:
        for model in (ResearchWorkspace, WorkspaceConversation, WorkspaceNote):
            model.__table__.create(connection, checkfirst=True)


def migrate_operational(db_engine: Engine = engine) -> None:
    migrate_phase3(db_engine)
    with _migration_connection(db_engine) as connection:
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            schema = connection.exec_driver_sql("SELECT current_schema()").scalar_one()
            connection.exec_driver_sql("""
                SELECT set_config('search_path',
                    quote_ident(current_schema()) || ',' || quote_ident(n.nspname), true)
                FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
                WHERE e.extname = 'vector'
            """)
            Base.metadata.create_all(connection.execution_options(schema_translate_map={None: schema}))
            path = Path(__file__).resolve().parents[2] / "migrations" / "006_operations.sql"
            connection.exec_driver_sql(path.read_text(encoding="utf-8"))
        else:
            Base.metadata.create_all(connection)
            connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_auth_rate_limits_window_start "
                                       "ON auth_rate_limits (window_start)")


if __name__ == "__main__":
    migrator = (create_engine(normalize_database_url(settings.MIGRATION_DATABASE_URL), hide_parameters=True,
                              connect_args={"connect_timeout": 5}) if settings.MIGRATION_DATABASE_URL else engine)
    try:
        migrate_operational(migrator)
    finally:
        migrator.dispose()
    print("ALEX database migrations applied successfully.")
