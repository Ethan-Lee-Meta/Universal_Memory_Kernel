-- 0009_data_model_align.sql
-- Align core tables with SSOT data model (policy, capability_state, run, decision, links, context_pack, FTS, cache updates)

PRAGMA foreign_keys=OFF;

DROP TABLE IF EXISTS policy_old;

-- Ensure a global scope for policies (used when API does not provide project/workspace)
INSERT OR IGNORE INTO project(project_id, name, domain, default_policy_id, created_at, updated_at)
VALUES (
  'proj_global',
  '__global__',
  'general',
  '',
  strftime('%Y-%m-%dT%H:%M:%fZ','now'),
  strftime('%Y-%m-%dT%H:%M:%fZ','now')
);

INSERT OR IGNORE INTO workspace(workspace_id, project_id, name, kind, default_policy_id, created_at, updated_at)
VALUES (
  'ws_global',
  'proj_global',
  '__global__',
  'generic',
  '',
  strftime('%Y-%m-%dT%H:%M:%fZ','now'),
  strftime('%Y-%m-%dT%H:%M:%fZ','now')
);

-- Rebuild policy table to include project/workspace/type/is_active
ALTER TABLE policy RENAME TO policy_old;

CREATE TABLE policy (
  policy_id      TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  workspace_id   TEXT NOT NULL,
  name           TEXT NOT NULL,
  type           TEXT NOT NULL,
  version        TEXT NOT NULL DEFAULT '',
  policy_json    TEXT NOT NULL,
  policy_digest  TEXT NOT NULL,
  is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

INSERT INTO policy(
  policy_id, project_id, workspace_id, name, type, version,
  policy_json, policy_digest, is_active, created_at, updated_at
)
SELECT
  policy_id,
  'proj_global',
  'ws_global',
  policy_id,
  'pack',
  COALESCE(version, ''),
  content_json,
  policy_digest,
  1,
  created_at,
  updated_at
FROM policy_old;

DROP TABLE policy_old;

CREATE UNIQUE INDEX IF NOT EXISTS uq_policy_active
  ON policy(project_id, workspace_id, type)
  WHERE is_active = 1;

CREATE INDEX IF NOT EXISTS idx_policy_digest
  ON policy(project_id, workspace_id, policy_digest);

-- Rebuild capability_state to project/workspace scoped key/value
ALTER TABLE capability_state RENAME TO capability_state_old;

CREATE TABLE capability_state (
  project_id   TEXT NOT NULL,
  workspace_id TEXT NOT NULL,
  key          TEXT NOT NULL,
  value        INTEGER NOT NULL CHECK (value IN (0,1)),
  updated_at   TEXT NOT NULL,
  PRIMARY KEY (project_id, workspace_id, key),
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

DROP TABLE capability_state_old;

INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'lex_enabled', 1, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'vector_enabled', 1, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'graph_enabled', 0, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'temporal_enabled', 0, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'deep_retrieve_enabled', 0, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'cache_enabled', 1, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'replay_enabled', 1, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'metrics_enabled', 1, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'activation_cache_enabled', 1, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;
INSERT OR IGNORE INTO capability_state(project_id, workspace_id, key, value, updated_at)
SELECT project_id, workspace_id, 'scheduler_enabled', 0, strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM workspace;

-- Expand run table (policy_digest, error_json, latency_ms)
ALTER TABLE run ADD COLUMN policy_digest TEXT NOT NULL DEFAULT '';
ALTER TABLE run ADD COLUMN error_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE run ADD COLUMN latency_ms INTEGER NOT NULL DEFAULT 0;

-- Rebuild decision table to aligned columns
DROP TRIGGER IF EXISTS trg_no_update_decision;
DROP TRIGGER IF EXISTS trg_no_delete_decision;
ALTER TABLE decision RENAME TO decision_old;

CREATE TABLE decision (
  decision_id        TEXT PRIMARY KEY,
  run_id             TEXT NOT NULL,
  project_id         TEXT NOT NULL,
  workspace_id       TEXT NOT NULL,
  candidate_type     TEXT NOT NULL CHECK (candidate_type IN ('item','card','entity','edge','temporal_event')),
  candidate_json     TEXT NOT NULL,
  match_json         TEXT NOT NULL DEFAULT '{}',
  action             TEXT NOT NULL CHECK (action IN ('add','update','delete','noop')),
  reason             TEXT NOT NULL,
  conflicts_json     TEXT NOT NULL DEFAULT '{}',
  evidence_refs_json TEXT NOT NULL DEFAULT '[]',
  requires_approval  INTEGER NOT NULL DEFAULT 0 CHECK (requires_approval IN (0,1)),
  created_at         TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE CASCADE
);

INSERT INTO decision(
  decision_id, run_id, project_id, workspace_id,
  candidate_type, candidate_json, match_json, action,
  reason, conflicts_json, evidence_refs_json, requires_approval, created_at
)
SELECT
  decision_id,
  run_id,
  project_id,
  workspace_id,
  'item',
  candidate_json,
  '{}',
  kind,
  reason,
  '{}',
  evidence_refs_json,
  0,
  created_at
FROM decision_old;

DROP TABLE decision_old;

CREATE INDEX IF NOT EXISTS idx_decision_run
  ON decision(run_id);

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

-- Expand memory_item_version for payload_text/confidence/validity_json
ALTER TABLE memory_item_version ADD COLUMN payload_text TEXT NOT NULL DEFAULT '';
ALTER TABLE memory_item_version ADD COLUMN confidence REAL NOT NULL DEFAULT 1.0;
ALTER TABLE memory_item_version ADD COLUMN validity_json TEXT NOT NULL DEFAULT '{}';

-- Rebuild memory_item_link to version/chunk linkage
ALTER TABLE memory_item_link RENAME TO memory_item_link_old;

CREATE TABLE memory_item_link (
  version_id     TEXT NOT NULL,
  chunk_id       TEXT NOT NULL,
  weight         REAL NOT NULL DEFAULT 1.0,
  note           TEXT,
  PRIMARY KEY (version_id, chunk_id),
  FOREIGN KEY(version_id) REFERENCES memory_item_version(version_id) ON DELETE CASCADE,
  FOREIGN KEY(chunk_id) REFERENCES evidence_chunk(chunk_id) ON DELETE CASCADE
);

INSERT INTO memory_item_link(version_id, chunk_id, weight, note)
SELECT version_id, chunk_id, weight, link_type
FROM memory_item_link_old;

DROP TABLE memory_item_link_old;

CREATE INDEX IF NOT EXISTS idx_itemlink_chunk
  ON memory_item_link(chunk_id);

-- Rebuild memory_card to category/key model
ALTER TABLE memory_card RENAME TO memory_card_old;

CREATE TABLE memory_card (
  card_id            TEXT PRIMARY KEY,
  project_id         TEXT NOT NULL,
  workspace_id       TEXT NOT NULL,
  category           TEXT NOT NULL,
  key                TEXT NOT NULL,
  status             TEXT NOT NULL CHECK (status IN ('active','superseded','deleted')),
  current_version_id TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

INSERT INTO memory_card(
  card_id, project_id, workspace_id, category, key,
  status, current_version_id, created_at, updated_at
)
SELECT
  card_id,
  project_id,
  workspace_id,
  kind,
  stable_key,
  status,
  current_version_id,
  created_at,
  updated_at
FROM memory_card_old;

DROP TABLE memory_card_old;

CREATE UNIQUE INDEX IF NOT EXISTS uq_card_category_key
  ON memory_card(project_id, workspace_id, category, key);

-- Rebuild memory_card_version to markdown/summary model
DROP TRIGGER IF EXISTS trg_no_update_card_version;
DROP TRIGGER IF EXISTS trg_no_delete_card_version;

ALTER TABLE memory_card_version RENAME TO memory_card_version_old;

CREATE TABLE memory_card_version (
  version_id            TEXT PRIMARY KEY,
  project_id            TEXT NOT NULL,
  workspace_id          TEXT NOT NULL,
  card_id               TEXT NOT NULL,
  op                    TEXT NOT NULL CHECK (op IN ('add','update','delete','noop')),
  markdown              TEXT NOT NULL,
  markdown_hash         TEXT NOT NULL,
  summary_text          TEXT NOT NULL DEFAULT '',
  supersedes_version_id TEXT,
  created_at            TEXT NOT NULL,
  created_run_id        TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(card_id) REFERENCES memory_card(card_id) ON DELETE CASCADE,
  FOREIGN KEY(supersedes_version_id) REFERENCES memory_card_version(version_id)
);

INSERT INTO memory_card_version(
  version_id, project_id, workspace_id, card_id,
  op, markdown, markdown_hash, summary_text,
  supersedes_version_id, created_at, created_run_id
)
SELECT
  version_id,
  project_id,
  workspace_id,
  card_id,
  op,
  payload_json,
  '',
  '',
  supersedes_version_id,
  created_at,
  created_run_id
FROM memory_card_version_old;

DROP TABLE memory_card_version_old;

CREATE INDEX IF NOT EXISTS idx_cardver_card_chain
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

-- Rebuild memory_card_link to card_version targeting
ALTER TABLE memory_card_link RENAME TO memory_card_link_old;

CREATE TABLE memory_card_link (
  card_version_id  TEXT NOT NULL,
  target_type      TEXT NOT NULL CHECK (target_type IN ('chunk','item_version','card_version')),
  target_id        TEXT NOT NULL,
  weight           REAL NOT NULL DEFAULT 1.0,
  note             TEXT,
  PRIMARY KEY (card_version_id, target_type, target_id),
  FOREIGN KEY(card_version_id) REFERENCES memory_card_version(version_id) ON DELETE CASCADE
);

DROP TABLE memory_card_link_old;

CREATE INDEX IF NOT EXISTS idx_cardlink_target
  ON memory_card_link(target_type, target_id);

-- Expand context_pack for budget/pack fields
DROP TRIGGER IF EXISTS trg_no_update_context_pack;
DROP TRIGGER IF EXISTS trg_no_delete_context_pack;
ALTER TABLE context_pack ADD COLUMN task_type TEXT NOT NULL DEFAULT '';
ALTER TABLE context_pack ADD COLUMN query_text TEXT NOT NULL DEFAULT '';
ALTER TABLE context_pack ADD COLUMN budget_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE context_pack ADD COLUMN pack_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE context_pack ADD COLUMN pack_digest TEXT NOT NULL DEFAULT '';

UPDATE context_pack
SET pack_json = content_json
WHERE pack_json = '{}' OR pack_json IS NULL;

UPDATE context_pack
SET pack_digest = digest
WHERE pack_digest = '' OR pack_digest IS NULL;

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

-- FTS tables for chunks/items/cards
CREATE VIRTUAL TABLE IF NOT EXISTS fts_chunks USING fts5(
  chunk_id UNINDEXED,
  project_id UNINDEXED,
  workspace_id UNINDEXED,
  source_id UNINDEXED,
  content,
  tokenize = 'unicode61'
);

CREATE TRIGGER IF NOT EXISTS trg_fts_chunks_insert
AFTER INSERT ON evidence_chunk
BEGIN
  INSERT INTO fts_chunks(chunk_id, project_id, workspace_id, source_id, content)
  VALUES (NEW.chunk_id, NEW.project_id, NEW.workspace_id, NEW.source_id, NEW.content_text);
END;

INSERT INTO fts_chunks(chunk_id, project_id, workspace_id, source_id, content)
SELECT chunk_id, project_id, workspace_id, source_id, content_text
FROM evidence_chunk
WHERE chunk_id NOT IN (SELECT chunk_id FROM fts_chunks);

CREATE VIRTUAL TABLE IF NOT EXISTS fts_item_versions USING fts5(
  version_id UNINDEXED,
  project_id UNINDEXED,
  workspace_id UNINDEXED,
  item_id UNINDEXED,
  kind UNINDEXED,
  content,
  tokenize = 'unicode61'
);

CREATE TRIGGER IF NOT EXISTS trg_fts_itemver_insert
AFTER INSERT ON memory_item_version
BEGIN
  INSERT INTO fts_item_versions(version_id, project_id, workspace_id, item_id, kind, content)
  SELECT NEW.version_id, NEW.project_id, NEW.workspace_id, NEW.item_id,
         (SELECT kind FROM memory_item WHERE item_id = NEW.item_id),
         NEW.payload_text;
END;

CREATE VIRTUAL TABLE IF NOT EXISTS fts_card_versions USING fts5(
  version_id UNINDEXED,
  project_id UNINDEXED,
  workspace_id UNINDEXED,
  card_id UNINDEXED,
  category UNINDEXED,
  content,
  tokenize = 'unicode61'
);

CREATE TRIGGER IF NOT EXISTS trg_fts_cardver_insert
AFTER INSERT ON memory_card_version
BEGIN
  INSERT INTO fts_card_versions(version_id, project_id, workspace_id, card_id, category, content)
  SELECT NEW.version_id, NEW.project_id, NEW.workspace_id, NEW.card_id,
         (SELECT category FROM memory_card WHERE card_id = NEW.card_id),
         NEW.summary_text || '\n' || NEW.markdown;
END;

-- Allow cache_artifact status/expires_at updates but keep core fields immutable
DROP TRIGGER IF EXISTS trg_no_update_cache_artifact;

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

PRAGMA foreign_keys=ON;
