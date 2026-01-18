-- 0010_cache_status_enum.sql
-- Align cache_artifact status enum with OpenAPI v2

ALTER TABLE cache_artifact RENAME TO cache_artifact_old;

CREATE TABLE cache_artifact (
  artifact_id     TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  kind            TEXT NOT NULL,
  cache_key       TEXT NOT NULL,
  digest          TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('active','superseded','invalidated','deleted')),
  payload_json    TEXT NOT NULL DEFAULT '{}',
  payload_relpath TEXT,
  created_at      TEXT NOT NULL,
  expires_at      TEXT,
  UNIQUE(project_id, workspace_id, kind, cache_key, digest),
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

INSERT INTO cache_artifact(
  artifact_id, project_id, workspace_id, kind, cache_key, digest,
  status, payload_json, payload_relpath, created_at, expires_at
)
SELECT
  artifact_id,
  project_id,
  workspace_id,
  kind,
  cache_key,
  digest,
  CASE status
    WHEN 'active' THEN 'active'
    WHEN 'expired' THEN 'invalidated'
    WHEN 'invalid' THEN 'invalidated'
    ELSE status
  END,
  payload_json,
  payload_relpath,
  created_at,
  expires_at
FROM cache_artifact_old;

DROP TABLE cache_artifact_old;

CREATE INDEX IF NOT EXISTS idx_cache_lookup
  ON cache_artifact(project_id, workspace_id, kind, cache_key);

DROP TRIGGER IF EXISTS trg_no_update_cache_artifact;
DROP TRIGGER IF EXISTS trg_cache_artifact_restrict_update;

CREATE TRIGGER IF NOT EXISTS trg_cache_artifact_restrict_update
BEFORE UPDATE ON cache_artifact
WHEN OLD.project_id <> NEW.project_id
  OR OLD.workspace_id <> NEW.workspace_id
  OR OLD.kind <> NEW.kind
  OR OLD.cache_key <> NEW.cache_key
  OR OLD.digest <> NEW.digest
  OR OLD.payload_relpath <> NEW.payload_relpath
  OR OLD.created_at <> NEW.created_at
BEGIN
  SELECT RAISE(ABORT, 'cache_artifact core fields are immutable');
END;

DROP TRIGGER IF EXISTS trg_no_delete_cache_artifact;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_cache_artifact
BEFORE DELETE ON cache_artifact
BEGIN
  SELECT RAISE(ABORT, 'cache_artifact is immutable (use status=invalidated/deleted)');
END;
