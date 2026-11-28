ALTER TABLE conversation_turns ADD COLUMN IF NOT EXISTS stream_request_id VARCHAR(36);
ALTER TABLE conversation_turns ADD COLUMN IF NOT EXISTS stream_request_hash VARCHAR(64);
CREATE UNIQUE INDEX IF NOT EXISTS uq_conversation_stream_request
    ON conversation_turns (conversation_id, stream_request_id);

ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS content_sha256 VARCHAR(64);
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS processing_progress INTEGER NOT NULL DEFAULT 0;
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS processing_attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS processing_lease VARCHAR(36);
ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS processing_lease_until TIMESTAMP WITH TIME ZONE;
DO $$ BEGIN
    IF to_regclass('documents') IS NOT NULL THEN
        CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_owner_content
            ON documents (user_id, COALESCE(chat_id, ''), content_sha256)
            WHERE content_sha256 IS NOT NULL AND status <> 'DELETING';
    END IF;
END $$;
