-- 0006_idempotency.sql
-- Idempotency record storage for deduplication

CREATE TABLE IF NOT EXISTS idempotency_record (
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  operation_id     TEXT NOT NULL,
  idempotency_key  TEXT NOT NULL,
  request_hash     TEXT NOT NULL,
  status_code      INTEGER NOT NULL,
  response_json    TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  PRIMARY KEY (project_id, workspace_id, operation_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_idempotency_created_at
  ON idempotency_record(project_id, workspace_id, created_at);
