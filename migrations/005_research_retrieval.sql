ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS index_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS index_fingerprint VARCHAR(64);
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS index_model VARCHAR(255);
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS source_metadata JSON;
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS reindex_status VARCHAR(20);
ALTER TABLE IF EXISTS document_chunks ADD COLUMN IF NOT EXISTS section VARCHAR(1024);
ALTER TABLE IF EXISTS document_chunks ADD COLUMN IF NOT EXISTS location JSON;
ALTER TABLE IF EXISTS document_chunks ADD COLUMN IF NOT EXISTS index_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE conversation_turns ADD COLUMN IF NOT EXISTS retrieval_filters JSON;
ALTER TABLE conversation_turns ADD COLUMN IF NOT EXISTS retrieval_filter_key VARCHAR(64);
DO $$ BEGIN
    IF to_regclass('documents') IS NOT NULL THEN
        CREATE INDEX IF NOT EXISTS ix_documents_ready_owner_chat ON documents (user_id, chat_id, id)
            WHERE status = 'READY';
    END IF;
    IF to_regclass('document_chunks') IS NOT NULL THEN
        CREATE INDEX IF NOT EXISTS ix_document_chunks_fts ON document_chunks USING gin ((
            setweight(to_tsvector('english'::regconfig, coalesce(section, '')), 'A') ||
            setweight(to_tsvector('english'::regconfig, coalesce(content, '')), 'B')
        ));
    END IF;
END $$;
