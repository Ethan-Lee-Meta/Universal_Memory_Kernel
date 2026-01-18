-- 0005_complete_model.sql
-- Adds missing tables required by UMK v1.0 architecture spec

-- Capability state for dynamic feature flags
CREATE TABLE IF NOT EXISTS capability_state (
  capability_id   TEXT PRIMARY KEY,
  name            TEXT NOT NULL UNIQUE,
  enabled         INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  config_json     TEXT NOT NULL DEFAULT '{}',
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);

-- Memory cards (aggregated views of memory items)
CREATE TABLE IF NOT EXISTS memory_card (
  card_id             TEXT PRIMARY KEY,
  project_id          TEXT NOT NULL,
  workspace_id        TEXT NOT NULL,
  kind                TEXT NOT NULL,
  scope               TEXT NOT NULL DEFAULT 'global',
  stable_key          TEXT NOT NULL DEFAULT '',
  status              TEXT NOT NULL DEFAULT 'active',
  current_version_id  TEXT,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_card_scope_kind
  ON memory_card(project_id, workspace_id, scope, kind);

CREATE TABLE IF NOT EXISTS memory_card_version (
  version_id            TEXT PRIMARY KEY,
  card_id               TEXT NOT NULL,
  project_id            TEXT NOT NULL,
  workspace_id          TEXT NOT NULL,
  op                    TEXT NOT NULL CHECK (op IN ('add','update','delete','noop')),
  payload_json          TEXT NOT NULL,
  item_refs_json        TEXT NOT NULL DEFAULT '[]',
  supersedes_version_id TEXT,
  created_at            TEXT NOT NULL,
  created_run_id        TEXT,
  FOREIGN KEY(card_id) REFERENCES memory_card(card_id) ON DELETE CASCADE,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_card_version_chain
  ON memory_card_version(card_id, created_at);

CREATE TRIGGER IF NOT EXISTS trg_no_update_card_version
BEFORE UPDATE ON memory_card_version
BEGIN
  SELECT RAISE(ABORT, 'memory_card_version is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_card_version
BEFORE DELETE ON memory_card_version
BEGIN
  SELECT RAISE(ABORT, 'memory_card_version is immutable');
END;

-- Memory card links (card-to-card relationships)
CREATE TABLE IF NOT EXISTS memory_card_link (
  link_id       TEXT PRIMARY KEY,
  project_id    TEXT NOT NULL,
  workspace_id  TEXT NOT NULL,
  src_card_id   TEXT NOT NULL,
  dst_card_id   TEXT NOT NULL,
  predicate     TEXT NOT NULL,
  weight        REAL NOT NULL DEFAULT 1.0,
  props_json    TEXT NOT NULL DEFAULT '{}',
  created_at    TEXT NOT NULL,
  created_run_id TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(src_card_id) REFERENCES memory_card(card_id) ON DELETE CASCADE,
  FOREIGN KEY(dst_card_id) REFERENCES memory_card(card_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_card_link_src ON memory_card_link(src_card_id);
CREATE INDEX IF NOT EXISTS idx_card_link_dst ON memory_card_link(dst_card_id);

-- Memory item links (item-to-evidence relationships)
CREATE TABLE IF NOT EXISTS memory_item_link (
  link_id       TEXT PRIMARY KEY,
  project_id    TEXT NOT NULL,
  workspace_id  TEXT NOT NULL,
  item_id       TEXT NOT NULL,
  version_id    TEXT NOT NULL,
  chunk_id      TEXT NOT NULL,
  link_type     TEXT NOT NULL DEFAULT 'evidence',
  weight        REAL NOT NULL DEFAULT 1.0,
  created_at    TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(item_id) REFERENCES memory_item(item_id) ON DELETE CASCADE,
  FOREIGN KEY(version_id) REFERENCES memory_item_version(version_id) ON DELETE RESTRICT,
  FOREIGN KEY(chunk_id) REFERENCES evidence_chunk(chunk_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_item_link_item ON memory_item_link(item_id);
CREATE INDEX IF NOT EXISTS idx_item_link_chunk ON memory_item_link(chunk_id);

-- Evaluation results
CREATE TABLE IF NOT EXISTS eval_result (
  eval_id         TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  run_id          TEXT NOT NULL,
  eval_type       TEXT NOT NULL,
  target_type     TEXT NOT NULL,
  target_id       TEXT NOT NULL,
  score           REAL NOT NULL,
  verdict         TEXT NOT NULL,
  details_json    TEXT NOT NULL DEFAULT '{}',
  created_at      TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_eval_target ON eval_result(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_eval_run ON eval_result(run_id);

CREATE TRIGGER IF NOT EXISTS trg_no_update_eval_result
BEFORE UPDATE ON eval_result
BEGIN
  SELECT RAISE(ABORT, 'eval_result is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_eval_result
BEFORE DELETE ON eval_result
BEGIN
  SELECT RAISE(ABORT, 'eval_result is immutable');
END;

-- Job lease for distributed locking
CREATE TABLE IF NOT EXISTS job_lease (
  lease_id      TEXT PRIMARY KEY,
  job_id        TEXT NOT NULL,
  worker_id     TEXT NOT NULL,
  lease_until   TEXT NOT NULL,
  acquired_at   TEXT NOT NULL,
  released_at   TEXT,
  status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','released','expired')),
  FOREIGN KEY(job_id) REFERENCES job(job_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_lease_job ON job_lease(job_id, status);
CREATE INDEX IF NOT EXISTS idx_lease_worker ON job_lease(worker_id, status);

-- Job attempts for retry tracking
CREATE TABLE IF NOT EXISTS job_attempt (
  attempt_id    TEXT PRIMARY KEY,
  job_id        TEXT NOT NULL,
  attempt_num   INTEGER NOT NULL,
  worker_id     TEXT NOT NULL,
  status        TEXT NOT NULL CHECK (status IN ('running','succeeded','failed','cancelled')),
  started_at    TEXT NOT NULL,
  finished_at   TEXT,
  error_json    TEXT NOT NULL DEFAULT '{}',
  output_json   TEXT NOT NULL DEFAULT '{}',
  FOREIGN KEY(job_id) REFERENCES job(job_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_attempt_job ON job_attempt(job_id, attempt_num);

CREATE TRIGGER IF NOT EXISTS trg_no_update_job_attempt
BEFORE UPDATE OF started_at, attempt_num ON job_attempt
BEGIN
  SELECT RAISE(ABORT, 'job_attempt core fields are immutable');
END;

-- Graph entities (persistent storage for GraphStore)
CREATE TABLE IF NOT EXISTS entity (
  entity_id       TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  entity_type     TEXT NOT NULL,
  canonical_name  TEXT NOT NULL,
  props_json      TEXT NOT NULL DEFAULT '{}',
  created_at      TEXT NOT NULL,
  created_run_id  TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_entity_type ON entity(project_id, workspace_id, entity_type);
CREATE INDEX IF NOT EXISTS idx_entity_name ON entity(project_id, workspace_id, canonical_name);

-- Entity aliases
CREATE TABLE IF NOT EXISTS entity_alias (
  alias_id    TEXT PRIMARY KEY,
  entity_id   TEXT NOT NULL,
  alias       TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  FOREIGN KEY(entity_id) REFERENCES entity(entity_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_alias ON entity_alias(entity_id, alias);

-- Graph edges
CREATE TABLE IF NOT EXISTS edge (
  edge_id         TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  src_entity_id   TEXT NOT NULL,
  dst_entity_id   TEXT NOT NULL,
  predicate       TEXT NOT NULL,
  weight          REAL NOT NULL DEFAULT 1.0,
  props_json      TEXT NOT NULL DEFAULT '{}',
  created_at      TEXT NOT NULL,
  created_run_id  TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(src_entity_id) REFERENCES entity(entity_id) ON DELETE CASCADE,
  FOREIGN KEY(dst_entity_id) REFERENCES entity(entity_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_edge_src ON edge(src_entity_id, predicate);
CREATE INDEX IF NOT EXISTS idx_edge_dst ON edge(dst_entity_id, predicate);

-- Temporal events (persistent storage for TemporalStore)
CREATE TABLE IF NOT EXISTS temporal_event (
  event_id        TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  name            TEXT NOT NULL,
  start_time      TEXT,
  end_time        TEXT,
  props_json      TEXT NOT NULL DEFAULT '{}',
  evidence_json   TEXT NOT NULL DEFAULT '[]',
  created_at      TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_temporal_time ON temporal_event(project_id, workspace_id, start_time, end_time);

-- Insert default capability states
INSERT OR IGNORE INTO capability_state (capability_id, name, enabled, config_json, created_at, updated_at)
VALUES 
  ('cap_vector', 'vector_search', 1, '{}', datetime('now'), datetime('now')),
  ('cap_graph', 'graph', 1, '{}', datetime('now'), datetime('now')),
  ('cap_temporal', 'temporal', 1, '{}', datetime('now'), datetime('now')),
  ('cap_scheduler', 'scheduler', 1, '{}', datetime('now'), datetime('now')),
  ('cap_rerank', 'rerank', 1, '{}', datetime('now'), datetime('now')),
  ('cap_deep', 'deep_retrieve', 1, '{}', datetime('now'), datetime('now')),
  ('cap_cache', 'activation_cache', 1, '{}', datetime('now'), datetime('now')),
  ('cap_plugins', 'plugins', 1, '{}', datetime('now'), datetime('now'));
