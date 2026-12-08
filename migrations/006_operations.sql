CREATE INDEX IF NOT EXISTS ix_auth_rate_limits_window_start ON auth_rate_limits (window_start);
CREATE INDEX IF NOT EXISTS ix_documents_work_queue ON documents (updated_at, id)
    WHERE status IN ('PENDING','PROCESSING') OR
          (status = 'READY' AND reindex_status IN ('PENDING','PROCESSING'));
