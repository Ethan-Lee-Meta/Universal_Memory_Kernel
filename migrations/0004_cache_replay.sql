-- 0004_cache_replay.sql
-- Cache artifacts and Replay snapshots for G8 compliance

-- Cache artifact storage (immutable after creation)
CREATE TABLE IF NOT EXISTS cache_artifact (
  artifact_id     TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  kind            TEXT NOT NULL,     -- embedding_cache/context_prefix/warm_context/...
  cache_key       TEXT NOT NULL,
  digest          TEXT NOT NULL,     -- content digest
  status          TEXT NOT NULL CHECK (status IN ('active','expired','invalid')),
  payload_json    TEXT NOT NULL DEFAULT '{}',
  payload_relpath TEXT,              -- optional file path
  created_at      TEXT NOT NULL,
  expires_at      TEXT,
  UNIQUE(project_id, workspace_id, kind, cache_key, digest),
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_cache_lookup
  ON cache_artifact(project_id, workspace_id, kind, cache_key);

CREATE TRIGGER IF NOT EXISTS trg_no_update_cache_artifact
BEFORE UPDATE ON cache_artifact
BEGIN
  SELECT RAISE(ABORT, 'cache_artifact is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_cache_artifact
BEFORE DELETE ON cache_artifact
BEGIN
  SELECT RAISE(ABORT, 'cache_artifact is immutable (use status=expired)');
END;

-- Replay snapshot storage (immutable)
CREATE TABLE IF NOT EXISTS replay_snapshot (
  snapshot_id     TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  basis_type      TEXT NOT NULL CHECK (basis_type IN ('run','timestamp')),
  basis_ref       TEXT NOT NULL,       -- run_id or timestamp
  manifest_json   TEXT NOT NULL,       -- list of included ids/digests/paths
  created_at      TEXT NOT NULL,
  created_run_id  TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_snapshot_basis
  ON replay_snapshot(project_id, workspace_id, basis_type, basis_ref);

CREATE TRIGGER IF NOT EXISTS trg_no_update_replay_snapshot
BEFORE UPDATE ON replay_snapshot
BEGIN
  SELECT RAISE(ABORT, 'replay_snapshot is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_replay_snapshot
BEFORE DELETE ON replay_snapshot
BEGIN
  SELECT RAISE(ABORT, 'replay_snapshot is immutable');
END;
