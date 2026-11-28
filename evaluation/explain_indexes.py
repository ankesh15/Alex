"""Measure PostgreSQL plans for the same ownership-scoped hybrid query with and without its indexes."""
import argparse
import json
import os
from statistics import median
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import settings
from app.core.db import Base, normalize_database_url
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.hybrid_retrieval import hybrid_statement

INDEXES = {"ix_documents_ready_owner_chat", "ix_document_chunks_fts"}


def fixture(connection):
    connection.exec_driver_sql("""
        INSERT INTO users (id,email,password_hash,is_active)
        SELECT 'bench-' || i, 'benchmark-' || i || '@example.test', 'fixture', TRUE FROM generate_series(1,180) i
    """)
    connection.exec_driver_sql("""
        INSERT INTO conversations (id,user_id,title,title_is_custom,revision)
        SELECT 'bench-chat-' || i, 'bench-' || i, 'Fixture', FALSE, 0 FROM generate_series(1,180) i
    """)
    connection.exec_driver_sql("""
        INSERT INTO documents (id,user_id,chat_id,filename,stored_filename,file_type,file_size,status)
        SELECT 'bench-doc-' || i || '-' || j, 'bench-' || i, 'bench-chat-' || i, 'fixture.txt',
               'fixture.txt', 'txt', 1000, 'READY'
        FROM generate_series(1,180) i
        CROSS JOIN LATERAL generate_series(1, CASE WHEN i = 1 THEN 300 ELSE 8 END) j
    """)
    connection.exec_driver_sql("""
        INSERT INTO document_chunks (id,document_id,chunk_index,content,section,embedding)
        SELECT md5(d.id || '-' || n), d.id, n,
               repeat('Equipment schedules and records with field maintenance notes. ', 5) ||
                   CASE WHEN n = 3 AND (right(d.id, 4) = '-211' OR d.id = 'bench-doc-1-4')
                        THEN 'Stagnation flux permit valid for the sensor.' ELSE 'Regular documentation.' END,
               'Field procedures',
               (ARRAY[1.0] || array_fill(0.0, ARRAY[%s]))::vector
        FROM documents d CROSS JOIN generate_series(1,24) n
    """, (settings.EMBEDDING_DIMENSION - 1,))


def index_names(node):
    own = [node["Index Name"]] if "Index Name" in node else []
    return own + [index for child in node.get("Plans", []) for index in index_names(child)]


def measure(engine, include_plan):
    with Session(engine) as session:
        question = "stagnation flux permit"
        vector = [1.0] + [0.0] * (settings.EMBEDDING_DIMENSION - 1)
        statement = hybrid_statement(session, question, question, None, "bench-chat-1", "bench-1", None, 0.48, vector)
        sql = str(statement.statement.compile(dialect=engine.dialect, compile_kwargs={"literal_binds": True}))
        runs = [session.connection().exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql).scalar_one()[0]
                for _ in range(6)][1:]
        summary = {"query_execution_p50_ms": round(median(run["Execution Time"] for run in runs), 3),
                   "shared_blocks_p50": median(run["Plan"].get("Shared Hit Blocks", 0)
                                               + run["Plan"].get("Shared Read Blocks", 0) for run in runs),
                   "indexes_in_plan": sorted(set(index_names(runs[-1]["Plan"])))}
        if include_plan:
            summary["plan"] = runs[-1]
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plans", action="store_true", help="Include raw PostgreSQL plans in the report.")
    args = parser.parse_args()
    url = make_url(os.environ["ALEX_EVAL_DATABASE_URL"])
    if url.get_backend_name() != "postgresql" or not (url.database or "").startswith("alex_memory_test"):
        raise ValueError("Use an explicitly disposable PostgreSQL database named alex_memory_test*.")
    dsn = normalize_database_url(url.render_as_string(hide_password=False))
    admin = create_engine(dsn)
    schema = "rag_plan_" + uuid4().hex
    with admin.begin() as connection:
        connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_engine(dsn, connect_args={"options": f"-csearch_path={schema},public"})
    try:
        with engine.begin() as connection:
            Base.metadata.create_all(connection.execution_options(schema_translate_map={None: schema}))
        with engine.begin() as connection:
            fixture(connection)
        # Model a steady-state index after autovacuum has processed the bulk fixture load.
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.exec_driver_sql("VACUUM (ANALYZE) documents, document_chunks, conversations")
        result = {"chunks": 41568, "cases": {}}
        result["cases"]["with_phase2_indexes"] = measure(engine, args.plans)
        with engine.begin() as connection:
            for index in Document.__table__.indexes | DocumentChunk.__table__.indexes:
                if index.name in INDEXES:
                    index.drop(connection.execution_options(schema_translate_map={None: schema}))
        result["cases"]["without_phase2_indexes"] = measure(engine, args.plans)
        print(json.dumps(result, indent=2))
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


if __name__ == "__main__":
    main()
