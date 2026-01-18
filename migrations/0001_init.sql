-- UMK 0001_init.sql (Step-1 scaffold)
-- Minimal but "G0-001 ready": creates core tables required by Acceptance/Gate Spec.
-- SQLite pragmas are enforced per-connection in app/db/conn.py.

CREATE TABLE IF NOT EXISTS project (
  project_id     TEXT PRIMARY KEY,
  name           TEXT NOT NULL,
  domain         TEXT NOT NULL DEFAULT 'general',
  default_policy_id TEXT,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace (
  workspace_id   TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  name           TEXT NOT NULL,
  kind           TEXT NOT NULL CHECK (kind IN ('coding','novel','generic')),
  default_policy_id TEXT,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_workspace_project ON workspace(project_id);

-- Policies are global per /v1/policies (no project_id in SSOT path list).
CREATE TABLE IF NOT EXISTS policy (
  policy_id      TEXT PRIMARY KEY,
  version        TEXT NOT NULL,
  content_json   TEXT NOT NULL,
  policy_digest  TEXT NOT NULL,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

-- Sources (frozen inputs)
CREATE TABLE IF NOT EXISTS source (
  source_id        TEXT PRIMARY KEY,
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  type             TEXT NOT NULL,
  uri              TEXT,
  captured_at      TEXT NOT NULL,
  captured_by      TEXT,
  content_hash     TEXT NOT NULL,
  size_bytes       INTEGER NOT NULL DEFAULT 0,
  raw_relpath      TEXT NOT NULL,
  manifest_relpath TEXT NOT NULL,
  title            TEXT,
  meta_json        TEXT NOT NULL DEFAULT '{}',
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_source_project_time
  ON source(project_id, workspace_id, captured_at);

CREATE UNIQUE INDEX IF NOT EXISTS uq_source_hash
  ON source(project_id, workspace_id, content_hash);

CREATE TABLE IF NOT EXISTS evidence_chunk (
  chunk_id        TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  source_id       TEXT NOT NULL,
  ordinal         INTEGER NOT NULL,
  locator_json    TEXT NOT NULL,
  content_text    TEXT NOT NULL,
  content_hash    TEXT NOT NULL,
  token_estimate  INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT NOT NULL,
  created_run_id  TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(source_id) REFERENCES source(source_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunk_source_ordinal
  ON evidence_chunk(source_id, ordinal);

CREATE TRIGGER IF NOT EXISTS trg_no_update_evidence_chunk
BEFORE UPDATE ON evidence_chunk
BEGIN
  SELECT RAISE(ABORT, 'evidence_chunk is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_evidence_chunk
BEFORE DELETE ON evidence_chunk
BEGIN
  SELECT RAISE(ABORT, 'evidence_chunk is immutable');
END;

-- Memory items / versions (governed)
CREATE TABLE IF NOT EXISTS memory_item (
  item_id            TEXT PRIMARY KEY,
  project_id         TEXT NOT NULL,
  workspace_id       TEXT NOT NULL,
  kind               TEXT NOT NULL,
  scope              TEXT NOT NULL DEFAULT 'global',
  stable_key         TEXT NOT NULL DEFAULT '',
  status             TEXT NOT NULL DEFAULT 'active',
  current_version_id TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_item_scope_kind
  ON memory_item(project_id, workspace_id, scope, kind);

CREATE TABLE IF NOT EXISTS memory_item_version (
  version_id           TEXT PRIMARY KEY,
  item_id              TEXT NOT NULL,
  project_id           TEXT NOT NULL,
  workspace_id         TEXT NOT NULL,
  op                   TEXT NOT NULL CHECK (op IN ('add','update','delete','noop')),
  payload_json         TEXT NOT NULL,
  evidence_refs_json   TEXT NOT NULL DEFAULT '[]',
  supersedes_version_id TEXT,
  risk_level           TEXT NOT NULL DEFAULT 'normal',
  requires_approval    INTEGER NOT NULL DEFAULT 0 CHECK (requires_approval IN (0,1)),
  created_at           TEXT NOT NULL,
  created_run_id       TEXT,
  FOREIGN KEY(item_id) REFERENCES memory_item(item_id) ON DELETE CASCADE,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_item_version_chain
  ON memory_item_version(item_id, created_at);

CREATE TRIGGER IF NOT EXISTS trg_no_update_item_version
BEFORE UPDATE ON memory_item_version
BEGIN
  SELECT RAISE(ABORT, 'memory_item_version is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_item_version
BEFORE DELETE ON memory_item_version
BEGIN
  SELECT RAISE(ABORT, 'memory_item_version is immutable');
END;

-- Runs / decisions (audit)
CREATE TABLE IF NOT EXISTS run (
  run_id          TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  kind            TEXT NOT NULL,
  status          TEXT NOT NULL,
  request_id      TEXT NOT NULL,
  idempotency_key TEXT,
  input_json      TEXT NOT NULL DEFAULT '{}',
  output_json     TEXT NOT NULL DEFAULT '{}',
  started_at      TEXT NOT NULL,
  finished_at     TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_run_project_time
  ON run(project_id, workspace_id, started_at);

CREATE TRIGGER IF NOT EXISTS trg_no_update_run
BEFORE UPDATE ON run
BEGIN
  SELECT RAISE(ABORT, 'run is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_run
BEFORE DELETE ON run
BEGIN
  SELECT RAISE(ABORT, 'run is immutable');
END;

CREATE TABLE IF NOT EXISTS decision (
  decision_id     TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  kind            TEXT NOT NULL,
  candidate_json  TEXT NOT NULL DEFAULT '{}',
  reason          TEXT NOT NULL,
  evidence_refs_json TEXT NOT NULL DEFAULT '[]',
  created_at      TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE CASCADE,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE TRIGGER IF NOT EXISTS trg_no_update_decision
BEFORE UPDATE ON decision
BEGIN
  SELECT RAISE(ABORT, 'decision is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_decision
BEFORE DELETE ON decision
BEGIN
  SELECT RAISE(ABORT, 'decision is immutable');
END;

CREATE TABLE IF NOT EXISTS run_event (
  event_id   TEXT PRIMARY KEY,
  run_id     TEXT NOT NULL,
  event      TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE CASCADE
);

-- ChangeSets (governed writes)
CREATE TABLE IF NOT EXISTS changeset (
  changeset_id     TEXT PRIMARY KEY,
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  summary          TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('draft','applied','rejected')),
  diff_json         TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  applied_at       TEXT,
  applied_run_id   TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_changeset_status
  ON changeset(project_id, workspace_id, status);

CREATE TABLE IF NOT EXISTS changeset_op (
  op_id        TEXT PRIMARY KEY,
  changeset_id TEXT NOT NULL,
  project_id   TEXT NOT NULL,
  workspace_id TEXT NOT NULL,
  op_kind      TEXT NOT NULL,
  target       TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at   TEXT NOT NULL,
  FOREIGN KEY(changeset_id) REFERENCES changeset(changeset_id) ON DELETE CASCADE,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE TRIGGER IF NOT EXISTS trg_no_update_changeset_op
BEFORE UPDATE ON changeset_op
BEGIN
  SELECT RAISE(ABORT, 'changeset_op is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_changeset_op
BEFORE DELETE ON changeset_op
BEGIN
  SELECT RAISE(ABORT, 'changeset_op is immutable');
END;

CREATE TABLE IF NOT EXISTS undo_record (
  undo_id      TEXT PRIMARY KEY,
  project_id   TEXT NOT NULL,
  workspace_id TEXT NOT NULL,
  changeset_id TEXT,
  run_id       TEXT NOT NULL,
  status       TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

-- Workspace lock (for apply/undo)
CREATE TABLE IF NOT EXISTS workspace_lock (
  project_id   TEXT NOT NULL,
  workspace_id TEXT NOT NULL,
  lock_name    TEXT NOT NULL,
  locked_by    TEXT NOT NULL,
  lease_until  TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  PRIMARY KEY (project_id, workspace_id, lock_name),
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

-- Context packs
CREATE TABLE IF NOT EXISTS context_pack (
  contextpack_id TEXT PRIMARY KEY,
  run_id         TEXT NOT NULL,
  project_id     TEXT NOT NULL,
  workspace_id   TEXT NOT NULL,
  digest         TEXT NOT NULL,
  report_json    TEXT NOT NULL,
  content_json   TEXT NOT NULL,
  created_at     TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE CASCADE,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_ctx_project_time
  ON context_pack(project_id, workspace_id, created_at);

CREATE TRIGGER IF NOT EXISTS trg_no_update_context_pack
BEFORE UPDATE ON context_pack
BEGIN
  SELECT RAISE(ABORT, 'context_pack is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_context_pack
BEFORE DELETE ON context_pack
BEGIN
  SELECT RAISE(ABORT, 'context_pack is immutable');
END;

-- Jobs (scheduler)
CREATE TABLE IF NOT EXISTS job (
  job_id       TEXT PRIMARY KEY,
  project_id   TEXT,
  workspace_id TEXT,
  kind         TEXT NOT NULL,
  status       TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}',
  priority     INTEGER NOT NULL DEFAULT 0,
  available_at TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
);

-- Capsules
CREATE TABLE IF NOT EXISTS capsule_export (
  export_id       TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  capsule_path    TEXT NOT NULL,
  manifest_json   TEXT NOT NULL,
  manifest_digest TEXT NOT NULL,
  created_at      TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE TRIGGER IF NOT EXISTS trg_no_update_capsule_export
BEFORE UPDATE ON capsule_export
BEGIN
  SELECT RAISE(ABORT, 'capsule_export is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_capsule_export
BEFORE DELETE ON capsule_export
BEGIN
  SELECT RAISE(ABORT, 'capsule_export is immutable');
END;

CREATE TABLE IF NOT EXISTS capsule_import (
  import_id       TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  capsule_path    TEXT NOT NULL,
  conflict_policy TEXT NOT NULL,
  plan_json       TEXT NOT NULL DEFAULT '{}',
  result_json     TEXT NOT NULL DEFAULT '{}',
  created_at      TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE TRIGGER IF NOT EXISTS trg_no_update_capsule_import
BEFORE UPDATE ON capsule_import
BEGIN
  SELECT RAISE(ABORT, 'capsule_import is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_capsule_import
BEFORE DELETE ON capsule_import
BEGIN
  SELECT RAISE(ABORT, 'capsule_import is immutable');
END;
