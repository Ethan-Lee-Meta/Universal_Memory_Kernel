UMK Data Model & Migrations Spec（DDL-ready，完整功能版）

文档类型：DDL-ready Data Model & Migration Specification
数据库：SQLite 3（WAL 模式）
目标：提供一套可直接落地的 关系元数据模型 + 索引结构 + 迁移策略，支撑 UMK Core 的证据链、治理写入、检索注入、ChangeSet apply/undo、Capsule 导出导入、Scheduler、Cache、Replay、Evaluation 全链路。

1. 全局设计约束（必须遵守）
1.1 ID、时间与编码规范

主键 ID：TEXT（建议 ULID/UUIDv7，排序友好）。

时间字段：TEXT，使用 UTC ISO-8601（示例：2026-01-14T13:45:22.123Z）。

布尔：INTEGER（0/1）。

JSON：TEXT（存 JSON 字符串）。

大文本：TEXT（必要时可改为“文件落地 + DB 存路径”）。

1.2 不可变证据链（Append-only）

以下表中的记录 禁止 UPDATE/DELETE（只允许插入新版本或写 supersede 关系）：

evidence_chunk

memory_item_version

memory_card_version

run

decision

changeset_op

context_pack（建议不可变；如需重建，写新记录）

cache_artifact（建议不可变；失效用 status/expires_at）

capsule_export / capsule_import（建议不可变；状态可通过附表或 event 记录）

eval_result（建议不可变）

实现方式：用 BEFORE UPDATE/DELETE 触发器 RAISE(ABORT, ...)。

1.3 强隔离（Project / Workspace）

所有“可被检索/写入/治理”的记录必须带：

project_id

workspace_id

并在查询与写入时强制过滤；任何跨 workspace 的合并只能通过显式导入/导出或上层协调逻辑完成。

1.4 幂等

所有可能重复调用的写操作必须支持 幂等键：

idempotency_key（header 或参数层传入）

表层唯一约束：UNIQUE(project_id, workspace_id, idempotency_key, op_kind)（按操作粒度设计）

2. SQLite 运行参数与基础策略
2.1 必设 PRAGMA（初始化时执行）
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;

-- 可选：提升读性能（根据负载调整）
PRAGMA temp_store=MEMORY;
PRAGMA cache_size=-20000;   -- 约 20MB

2.2 迁移策略（DDL-ready）

推荐使用“顺序 SQL 迁移 + schema_migrations 表”：

每个迁移文件命名：migrations/0001_init.sql, 0002_add_graph.sql …

每次启动时：

开事务

读取 schema_migrations 最新版本

依序执行未执行迁移

写入 schema_migrations

提交

SQLite 回滚 DDL 不友好：迁移以“前向兼容”为主。确需回滚时，采用：

新迁移“撤销”逻辑（drop 新对象、重建旧对象）

或导出数据、重建库、再导入（适用于开发阶段）

3. 数据域划分与表清单

按 UMK 功能分域：

隔离与配置：project, workspace, policy, capability_state

来源与证据：source, evidence_chunk, source_tag

记忆条目与版本链：memory_item, memory_item_version, memory_item_link

记忆卡片与版本链：memory_card, memory_card_version, memory_card_link

运行审计：run, decision, run_event

受控写回：changeset, changeset_op, undo_record

上下文注入：context_pack

检索索引：FTS5 表（chunks/items/cards），（可选）vector 表

图谱与时间（可选）：entity, entity_alias, edge, temporal_event

调度与任务：job, job_lease, job_attempt

缓存与回放：cache_artifact, replay_snapshot

Capsule 导入导出：capsule_export, capsule_import

评估与指标：eval_result, metric_point（可选）

4. DDL（核心表）

建议：将以下 SQL 拆成多个迁移文件；这里给出 “0001_init.sql + 可选扩展” 的完整形态。

4.1 schema_migrations（迁移记录）
CREATE TABLE IF NOT EXISTS schema_migrations (
  version        INTEGER PRIMARY KEY,
  applied_at     TEXT NOT NULL
);

4.2 project / workspace（隔离层）
CREATE TABLE IF NOT EXISTS project (
  project_id     TEXT PRIMARY KEY,
  name           TEXT NOT NULL,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace (
  workspace_id   TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  name           TEXT NOT NULL,
  kind           TEXT NOT NULL CHECK (kind IN ('coding','novel','generic')),
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_workspace_project ON workspace(project_id);

4.3 policy / capability_state（策略与能力开关）
CREATE TABLE IF NOT EXISTS policy (
  policy_id      TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  workspace_id   TEXT NOT NULL,
  name           TEXT NOT NULL,
  type           TEXT NOT NULL,                  -- e.g. budget, extractor, conflict, eval, ontology, pack
  policy_json    TEXT NOT NULL,                  -- JSON
  policy_digest  TEXT NOT NULL,                  -- sha256 over canonical JSON
  is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_policy_active
  ON policy(project_id, workspace_id, type)
  WHERE is_active = 1;

CREATE INDEX IF NOT EXISTS idx_policy_digest
  ON policy(project_id, workspace_id, policy_digest);

CREATE TABLE IF NOT EXISTS capability_state (
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  key              TEXT NOT NULL,               -- lex_enabled/vector_enabled/graph_enabled/...
  value            INTEGER NOT NULL CHECK (value IN (0,1)),
  updated_at       TEXT NOT NULL,
  PRIMARY KEY (project_id, workspace_id, key),
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

5. 来源与证据（Source → EvidenceChunk）
5.1 source（来源冻结与审计）
CREATE TABLE IF NOT EXISTS source (
  source_id        TEXT PRIMARY KEY,
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  type             TEXT NOT NULL,          -- file/url/chat/commit/diff/log/pdf/...
  uri              TEXT,                   -- original pointer
  captured_at      TEXT NOT NULL,
  captured_by      TEXT,                   -- user/agent/system
  content_hash     TEXT NOT NULL,          -- sha256 of raw bytes or canonical text
  size_bytes       INTEGER NOT NULL DEFAULT 0,
  raw_relpath      TEXT NOT NULL,          -- where frozen raw content is stored under UMK_ROOT
  manifest_relpath TEXT NOT NULL,          -- manifest.json path under UMK_ROOT
  title            TEXT,
  meta_json        TEXT NOT NULL DEFAULT '{}',
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_source_hash
  ON source(project_id, workspace_id, content_hash);

CREATE INDEX IF NOT EXISTS idx_source_project_time
  ON source(project_id, workspace_id, captured_at);

5.2 source_tag（可选：标签）
CREATE TABLE IF NOT EXISTS source_tag (
  source_id     TEXT NOT NULL,
  tag           TEXT NOT NULL,
  PRIMARY KEY (source_id, tag),
  FOREIGN KEY(source_id) REFERENCES source(source_id) ON DELETE CASCADE
);

5.3 evidence_chunk（最小不可变证据片段）
CREATE TABLE IF NOT EXISTS evidence_chunk (
  chunk_id        TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  source_id       TEXT NOT NULL,
  ordinal         INTEGER NOT NULL,                 -- order within source
  locator_json    TEXT NOT NULL,                    -- e.g. {"type":"line","start":10,"end":18} or {"type":"byte","start":...}
  content_text    TEXT NOT NULL,
  content_hash    TEXT NOT NULL,                    -- sha256 over content_text (or canonical bytes)
  token_estimate  INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT NOT NULL,
  created_run_id  TEXT,                             -- link to run that created it
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(source_id) REFERENCES source(source_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_chunk_source_ordinal
  ON evidence_chunk(source_id, ordinal);

CREATE INDEX IF NOT EXISTS idx_chunk_project_source
  ON evidence_chunk(project_id, workspace_id, source_id);

CREATE INDEX IF NOT EXISTS idx_chunk_hash
  ON evidence_chunk(project_id, workspace_id, content_hash);

5.4 不可变触发器（chunks）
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

6. 记忆条目（MemoryItem / Version Chain）
6.1 memory_item（身份壳）
CREATE TABLE IF NOT EXISTS memory_item (
  item_id            TEXT PRIMARY KEY,
  project_id         TEXT NOT NULL,
  workspace_id       TEXT NOT NULL,
  kind               TEXT NOT NULL,          -- fact/rule/preference/event/decision/skill/constraint/...
  scope              TEXT NOT NULL,          -- global/project/workspace/domain/...
  status             TEXT NOT NULL CHECK (status IN ('active','superseded','deleted')),
  current_version_id TEXT,                   -- points to latest memory_item_version
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_item_scope_kind
  ON memory_item(project_id, workspace_id, scope, kind);

CREATE INDEX IF NOT EXISTS idx_item_status
  ON memory_item(project_id, workspace_id, status);

6.2 memory_item_version（版本链节点，append-only）
CREATE TABLE IF NOT EXISTS memory_item_version (
  version_id          TEXT PRIMARY KEY,
  project_id          TEXT NOT NULL,
  workspace_id        TEXT NOT NULL,
  item_id             TEXT NOT NULL,
  op                  TEXT NOT NULL CHECK (op IN ('add','update','delete','noop')),
  payload_json        TEXT NOT NULL,                 -- canonical JSON (subject/predicate/object or richer)
  payload_text        TEXT NOT NULL DEFAULT '',      -- normalized text for lex/vector
  confidence          REAL NOT NULL DEFAULT 1.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
  validity_json       TEXT NOT NULL DEFAULT '{}',    -- optional validity window, e.g. {"from":..., "to":...}
  risk_level          TEXT NOT NULL DEFAULT 'normal' CHECK (risk_level IN ('low','normal','high','critical')),
  requires_approval   INTEGER NOT NULL DEFAULT 0 CHECK (requires_approval IN (0,1)),
  supersedes_version_id TEXT,                        -- previous version
  created_at          TEXT NOT NULL,
  created_run_id      TEXT,                          -- run that produced this version
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(item_id) REFERENCES memory_item(item_id) ON DELETE CASCADE,
  FOREIGN KEY(supersedes_version_id) REFERENCES memory_item_version(version_id)
);

CREATE INDEX IF NOT EXISTS idx_itemver_item_chain
  ON memory_item_version(item_id, created_at);

CREATE INDEX IF NOT EXISTS idx_itemver_project_run
  ON memory_item_version(project_id, workspace_id, created_run_id);

6.3 memory_item_link（版本与证据引用）
CREATE TABLE IF NOT EXISTS memory_item_link (
  version_id     TEXT NOT NULL,
  chunk_id       TEXT NOT NULL,
  weight         REAL NOT NULL DEFAULT 1.0,
  note           TEXT,
  PRIMARY KEY (version_id, chunk_id),
  FOREIGN KEY(version_id) REFERENCES memory_item_version(version_id) ON DELETE CASCADE,
  FOREIGN KEY(chunk_id) REFERENCES evidence_chunk(chunk_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_itemlink_chunk
  ON memory_item_link(chunk_id);

6.4 不可变触发器（item_version）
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


注：memory_item.current_version_id 允许更新（这是“指针移动”，不破坏版本不可变）。

7. 记忆卡片（MemoryCard / CardVersion）
7.1 memory_card（身份壳）
CREATE TABLE IF NOT EXISTS memory_card (
  card_id            TEXT PRIMARY KEY,
  project_id         TEXT NOT NULL,
  workspace_id       TEXT NOT NULL,
  category           TEXT NOT NULL,       -- e.g. topic/character/adr/tooling/timeline/...
  key                TEXT NOT NULL,       -- stable key within category
  status             TEXT NOT NULL CHECK (status IN ('active','superseded','deleted')),
  current_version_id TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_card_category_key
  ON memory_card(project_id, workspace_id, category, key);

7.2 memory_card_version（append-only）
CREATE TABLE IF NOT EXISTS memory_card_version (
  version_id          TEXT PRIMARY KEY,
  project_id          TEXT NOT NULL,
  workspace_id        TEXT NOT NULL,
  card_id             TEXT NOT NULL,
  op                  TEXT NOT NULL CHECK (op IN ('add','update','delete','noop')),
  markdown            TEXT NOT NULL,
  markdown_hash       TEXT NOT NULL,
  summary_text        TEXT NOT NULL DEFAULT '',
  supersedes_version_id TEXT,
  created_at          TEXT NOT NULL,
  created_run_id      TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(card_id) REFERENCES memory_card(card_id) ON DELETE CASCADE,
  FOREIGN KEY(supersedes_version_id) REFERENCES memory_card_version(version_id)
);

CREATE INDEX IF NOT EXISTS idx_cardver_card_chain
  ON memory_card_version(card_id, created_at);

7.3 memory_card_link（卡片与 items/chunks 的关联）
CREATE TABLE IF NOT EXISTS memory_card_link (
  card_version_id  TEXT NOT NULL,
  target_type      TEXT NOT NULL CHECK (target_type IN ('chunk','item_version','card_version')),
  target_id        TEXT NOT NULL,
  weight           REAL NOT NULL DEFAULT 1.0,
  note             TEXT,
  PRIMARY KEY (card_version_id, target_type, target_id),
  FOREIGN KEY(card_version_id) REFERENCES memory_card_version(version_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_cardlink_target
  ON memory_card_link(target_type, target_id);

7.4 不可变触发器（card_version）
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

8. 运行审计（Run / Decision / RunEvent）
8.1 run（一次操作的不可变记录）
CREATE TABLE IF NOT EXISTS run (
  run_id          TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  kind            TEXT NOT NULL,         -- ingest/search/memorize/context/apply/undo/export/import/eval/cache/replay
  status          TEXT NOT NULL CHECK (status IN ('started','succeeded','failed')),
  request_id      TEXT,                  -- for tracing across interface layers
  idempotency_key TEXT,                  -- optional
  policy_digest   TEXT NOT NULL DEFAULT '',
  input_json      TEXT NOT NULL DEFAULT '{}',
  output_json     TEXT NOT NULL DEFAULT '{}',
  error_json      TEXT NOT NULL DEFAULT '{}',
  started_at      TEXT NOT NULL,
  finished_at     TEXT,
  latency_ms      INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_run_project_time
  ON run(project_id, workspace_id, started_at);

CREATE INDEX IF NOT EXISTS idx_run_request
  ON run(request_id);

CREATE INDEX IF NOT EXISTS idx_run_kind_status
  ON run(project_id, workspace_id, kind, status);

8.2 decision（memorize 决策明细，append-only）
CREATE TABLE IF NOT EXISTS decision (
  decision_id      TEXT PRIMARY KEY,
  run_id           TEXT NOT NULL,
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  candidate_type   TEXT NOT NULL CHECK (candidate_type IN ('item','card','entity','edge')),
  candidate_json   TEXT NOT NULL,                -- extracted candidate payload
  match_json       TEXT NOT NULL DEFAULT '{}',   -- top-k matches
  action           TEXT NOT NULL CHECK (action IN ('add','update','delete','noop')),
  reason           TEXT NOT NULL,
  conflicts_json   TEXT NOT NULL DEFAULT '{}',
  evidence_refs_json TEXT NOT NULL DEFAULT '[]', -- list of chunk_ids (or richer)
  requires_approval INTEGER NOT NULL DEFAULT 0 CHECK (requires_approval IN (0,1)),
  created_at       TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_decision_run
  ON decision(run_id);

8.3 run_event（可选：细粒度事件流）
CREATE TABLE IF NOT EXISTS run_event (
  event_id       TEXT PRIMARY KEY,
  run_id         TEXT NOT NULL,
  ts             TEXT NOT NULL,
  level          TEXT NOT NULL CHECK (level IN ('debug','info','warn','error')),
  event          TEXT NOT NULL,
  data_json      TEXT NOT NULL DEFAULT '{}',
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_run_event_run_ts
  ON run_event(run_id, ts);

8.4 不可变触发器（run/decision）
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


实务建议：若你需要更新 run.status（started→succeeded/failed），可改为：run 允许更新 status/finished_at（但保持审计一致）。
“最严格不可变”与“允许状态收敛”二选一。若要允许状态更新，请移除 run 的不可变触发器，并改为只禁止 UPDATE 关键字段（见附录 A 提案）。

9. ChangeSet（受控写回与可撤销）
9.1 changeset（草案→应用）
CREATE TABLE IF NOT EXISTS changeset (
  changeset_id    TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('draft','reviewed','applied','rejected')),
  title           TEXT NOT NULL DEFAULT '',
  summary         TEXT NOT NULL DEFAULT '',
  created_run_id  TEXT,                  -- run that proposed it
  applied_run_id  TEXT,                  -- run that applied it
  idempotency_key TEXT,                  -- allow idempotent apply
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_changeset_status
  ON changeset(project_id, workspace_id, status);

CREATE INDEX IF NOT EXISTS idx_changeset_created_run
  ON changeset(created_run_id);

9.2 changeset_op（append-only ops 列表）
CREATE TABLE IF NOT EXISTS changeset_op (
  op_id           TEXT PRIMARY KEY,
  changeset_id    TEXT NOT NULL,
  ordinal         INTEGER NOT NULL,
  op_kind         TEXT NOT NULL CHECK (op_kind IN ('write_file','patch_json','set_item_current','set_card_current','graph_upsert','temporal_upsert')),
  target          TEXT NOT NULL,          -- e.g. canonical path or item_id/card_id/entity_id
  before_json     TEXT NOT NULL DEFAULT '{}',
  after_json      TEXT NOT NULL DEFAULT '{}',
  note           TEXT NOT NULL DEFAULT '',
  created_at      TEXT NOT NULL,
  FOREIGN KEY(changeset_id) REFERENCES changeset(changeset_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_changeset_op_order
  ON changeset_op(changeset_id, ordinal);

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

9.3 undo_record（撤销记录）
CREATE TABLE IF NOT EXISTS undo_record (
  undo_id         TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  changeset_id    TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('created','applied','failed')),
  undo_run_id     TEXT,
  created_at      TEXT NOT NULL,
  FOREIGN KEY(changeset_id) REFERENCES changeset(changeset_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_undo_project_time
  ON undo_record(project_id, workspace_id, created_at);

10. ContextPack（可控注入产物）
10.1 context_pack（建议不可变）
CREATE TABLE IF NOT EXISTS context_pack (
  context_pack_id   TEXT PRIMARY KEY,
  project_id        TEXT NOT NULL,
  workspace_id      TEXT NOT NULL,
  run_id            TEXT,                 -- build_context run
  task_type         TEXT NOT NULL DEFAULT '',
  query_text        TEXT NOT NULL DEFAULT '',
  budget_json       TEXT NOT NULL,        -- allocations and limits
  pack_json         TEXT NOT NULL,        -- actual sections/snippets/items (or pointer paths)
  report_json       TEXT NOT NULL,        -- trimmed reasons, selected refs, degraded flags
  pack_digest       TEXT NOT NULL,        -- sha256 over canonical pack_json + policy_digest
  created_at        TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE,
  FOREIGN KEY(run_id) REFERENCES run(run_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_contextpack_project_time
  ON context_pack(project_id, workspace_id, created_at);

CREATE INDEX IF NOT EXISTS idx_contextpack_digest
  ON context_pack(project_id, workspace_id, pack_digest);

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

11. 检索索引（FTS5 + 可选 Vector）
11.1 FTS5：chunks
CREATE VIRTUAL TABLE IF NOT EXISTS fts_chunks USING fts5(
  chunk_id UNINDEXED,
  project_id UNINDEXED,
  workspace_id UNINDEXED,
  source_id UNINDEXED,
  content,
  tokenize = 'unicode61'
);

-- 初始回填（迁移或首次构建时执行）
-- INSERT INTO fts_chunks(chunk_id, project_id, workspace_id, source_id, content)
--   SELECT chunk_id, project_id, workspace_id, source_id, content_text FROM evidence_chunk;

-- 触发器：新增 chunk 时同步（若你把 chunk 写入与索引写入分离，可改成 job 异步）
CREATE TRIGGER IF NOT EXISTS trg_fts_chunks_insert
AFTER INSERT ON evidence_chunk
BEGIN
  INSERT INTO fts_chunks(chunk_id, project_id, workspace_id, source_id, content)
  VALUES (NEW.chunk_id, NEW.project_id, NEW.workspace_id, NEW.source_id, NEW.content_text);
END;


如果你采用“异步索引构建”（推荐），则不要用触发器；改为 job(type='index_fts_chunk') 并由 worker upsert。

11.2 FTS5：item_versions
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

11.3 FTS5：card_versions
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

11.4 可选：向量表（Vector Embeddings）

由于 SQLite 原生不提供向量索引，本表用于统一落地 embedding 数据；是否建立 ANN 索引由 adapter 决定。

CREATE TABLE IF NOT EXISTS vector_embedding (
  embedding_id    TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  target_type     TEXT NOT NULL CHECK (target_type IN ('chunk','item_version','card_version','entity')),
  target_id       TEXT NOT NULL,
  model           TEXT NOT NULL,              -- embedding model id
  dim             INTEGER NOT NULL,
  vector_blob     BLOB NOT NULL,              -- float32 array bytes or adapter-specific
  created_at      TEXT NOT NULL,
  UNIQUE(project_id, workspace_id, target_type, target_id, model),
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_vec_target
  ON vector_embedding(project_id, workspace_id, target_type, target_id);

12. 图谱与时间（可选模块，DDL 预建）
12.1 entity / alias
CREATE TABLE IF NOT EXISTS entity (
  entity_id      TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  workspace_id   TEXT NOT NULL,
  type           TEXT NOT NULL,          -- character/module/symbol/event/place/...
  canonical_name TEXT NOT NULL,
  props_json     TEXT NOT NULL DEFAULT '{}',
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_entity_type_name
  ON entity(project_id, workspace_id, type, canonical_name);

CREATE TABLE IF NOT EXISTS entity_alias (
  entity_id    TEXT NOT NULL,
  alias        TEXT NOT NULL,
  PRIMARY KEY(entity_id, alias),
  FOREIGN KEY(entity_id) REFERENCES entity(entity_id) ON DELETE CASCADE
);

12.2 edge（关系边）
CREATE TABLE IF NOT EXISTS edge (
  edge_id        TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  workspace_id   TEXT NOT NULL,
  src_entity_id  TEXT NOT NULL,
  dst_entity_id  TEXT NOT NULL,
  predicate      TEXT NOT NULL,          -- depends_on/calls/knows/caused_by/appears_in/...
  props_json     TEXT NOT NULL DEFAULT '{}',
  weight         REAL NOT NULL DEFAULT 1.0,
  created_at     TEXT NOT NULL,
  created_run_id TEXT,
  FOREIGN KEY(src_entity_id) REFERENCES entity(entity_id) ON DELETE CASCADE,
  FOREIGN KEY(dst_entity_id) REFERENCES entity(entity_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_edge_src
  ON edge(project_id, workspace_id, src_entity_id, predicate);

CREATE INDEX IF NOT EXISTS idx_edge_dst
  ON edge(project_id, workspace_id, dst_entity_id, predicate);

12.3 temporal_event（时间维度）
CREATE TABLE IF NOT EXISTS temporal_event (
  event_id       TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  workspace_id   TEXT NOT NULL,
  name           TEXT NOT NULL,
  start_time     TEXT,                   -- ISO timestamp or logical timeline token
  end_time       TEXT,
  props_json     TEXT NOT NULL DEFAULT '{}',
  evidence_json  TEXT NOT NULL DEFAULT '[]',  -- chunk_ids / chapter refs
  created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_temporal_range
  ON temporal_event(project_id, workspace_id, start_time, end_time);

13. Scheduler（Jobs / Leases / Attempts）
13.1 job（队列主表）
CREATE TABLE IF NOT EXISTS job (
  job_id           TEXT PRIMARY KEY,
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  type             TEXT NOT NULL,      -- ingest/embed/index/memorize/context/export/import/eval/cache/replay
  status           TEXT NOT NULL CHECK (status IN ('queued','leased','succeeded','failed','dead')),
  priority         INTEGER NOT NULL DEFAULT 100,
  payload_json     TEXT NOT NULL,
  idempotency_key  TEXT,               -- optional de-dup
  created_at       TEXT NOT NULL,
  available_at     TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_job_idem
  ON job(project_id, workspace_id, type, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_job_poll
  ON job(status, priority, available_at);

13.2 job_lease（租约，避免重复执行）
CREATE TABLE IF NOT EXISTS job_lease (
  job_id        TEXT PRIMARY KEY,
  leased_by     TEXT NOT NULL,           -- worker id
  lease_until   TEXT NOT NULL,
  leased_at     TEXT NOT NULL,
  FOREIGN KEY(job_id) REFERENCES job(job_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_lease_until
  ON job_lease(lease_until);

13.3 job_attempt（尝试历史）
CREATE TABLE IF NOT EXISTS job_attempt (
  attempt_id     TEXT PRIMARY KEY,
  job_id         TEXT NOT NULL,
  ordinal        INTEGER NOT NULL,
  started_at     TEXT NOT NULL,
  finished_at    TEXT,
  status         TEXT NOT NULL CHECK (status IN ('started','succeeded','failed')),
  error_json     TEXT NOT NULL DEFAULT '{}',
  run_id         TEXT,                   -- link to run
  FOREIGN KEY(job_id) REFERENCES job(job_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_attempt_order
  ON job_attempt(job_id, ordinal);

14. Cache & Replay
14.1 cache_artifact（运行态缓存与晋升）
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
  UNIQUE(project_id, workspace_id, kind, cache_key, digest)
);

CREATE INDEX IF NOT EXISTS idx_cache_lookup
  ON cache_artifact(project_id, workspace_id, kind, cache_key);

CREATE TRIGGER IF NOT EXISTS trg_no_update_cache_artifact
BEFORE UPDATE ON cache_artifact
BEGIN
  SELECT RAISE(ABORT, 'cache_artifact is immutable');
END;

14.2 replay_snapshot（回放快照）
CREATE TABLE IF NOT EXISTS replay_snapshot (
  snapshot_id     TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  basis_type      TEXT NOT NULL CHECK (basis_type IN ('run','timestamp')),
  basis_ref       TEXT NOT NULL,       -- run_id or timestamp
  manifest_json   TEXT NOT NULL,       -- list of included ids/digests/paths
  created_at      TEXT NOT NULL,
  created_run_id  TEXT
);

CREATE INDEX IF NOT EXISTS idx_snapshot_basis
  ON replay_snapshot(project_id, workspace_id, basis_type, basis_ref);

CREATE TRIGGER IF NOT EXISTS trg_no_update_replay_snapshot
BEFORE UPDATE ON replay_snapshot
BEGIN
  SELECT RAISE(ABORT, 'replay_snapshot is immutable');
END;

15. Capsule 导入导出
15.1 capsule_export
CREATE TABLE IF NOT EXISTS capsule_export (
  export_id       TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('started','succeeded','failed')),
  manifest_json   TEXT NOT NULL,
  capsule_relpath TEXT NOT NULL,        -- path to zip/single-file capsule
  created_at      TEXT NOT NULL,
  finished_at     TEXT,
  run_id          TEXT
);

CREATE INDEX IF NOT EXISTS idx_export_project_time
  ON capsule_export(project_id, workspace_id, created_at);

CREATE TRIGGER IF NOT EXISTS trg_no_update_capsule_export
BEFORE UPDATE ON capsule_export
BEGIN
  SELECT RAISE(ABORT, 'capsule_export is immutable');
END;

15.2 capsule_import
CREATE TABLE IF NOT EXISTS capsule_import (
  import_id       TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL,
  workspace_id    TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('started','succeeded','failed')),
  manifest_json   TEXT NOT NULL,
  capsule_relpath TEXT NOT NULL,
  conflict_policy TEXT NOT NULL CHECK (conflict_policy IN ('reject','rename','merge')),
  result_json     TEXT NOT NULL DEFAULT '{}',   -- mapping + conflicts resolved
  created_at      TEXT NOT NULL,
  finished_at     TEXT,
  run_id          TEXT
);

CREATE INDEX IF NOT EXISTS idx_import_project_time
  ON capsule_import(project_id, workspace_id, created_at);

CREATE TRIGGER IF NOT EXISTS trg_no_update_capsule_import
BEFORE UPDATE ON capsule_import
BEGIN
  SELECT RAISE(ABORT, 'capsule_import is immutable');
END;

16. Evaluation & Metrics
16.1 eval_result（评估记录，append-only）
CREATE TABLE IF NOT EXISTS eval_result (
  eval_id        TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL,
  workspace_id   TEXT NOT NULL,
  run_id         TEXT,
  type           TEXT NOT NULL,           -- write_quality/retrieval_quality/contextpack_quality/domain_consistency/...
  score          REAL NOT NULL DEFAULT 0.0,
  verdict        TEXT NOT NULL DEFAULT '', -- pass/fail/needs_review
  details_json   TEXT NOT NULL DEFAULT '{}',
  created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_eval_project_time
  ON eval_result(project_id, workspace_id, created_at);

CREATE TRIGGER IF NOT EXISTS trg_no_update_eval_result
BEFORE UPDATE ON eval_result
BEGIN
  SELECT RAISE(ABORT, 'eval_result is immutable');
END;

16.2 metric_point（可选：时序指标点）
CREATE TABLE IF NOT EXISTS metric_point (
  metric_id      TEXT PRIMARY KEY,
  project_id     TEXT,
  workspace_id   TEXT,
  name           TEXT NOT NULL,
  value          REAL NOT NULL,
  tags_json      TEXT NOT NULL DEFAULT '{}',
  ts             TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_metric_ts
  ON metric_point(name, ts);

17. 关键索引与性能建议
17.1 必要索引（已在 DDL 中体现）

source(project_id, workspace_id, captured_at)

evidence_chunk(source_id, ordinal)

memory_item(project_id, workspace_id, scope, kind)

memory_item_version(item_id, created_at)

run(project_id, workspace_id, started_at)

changeset(project_id, workspace_id, status)

context_pack(project_id, workspace_id, created_at)

job(status, priority, available_at)

17.2 FTS 与大规模数据

若 evidence_chunk.content_text 很大，可改为：DB 存 content_relpath，FTS 存 content 的规范化片段或摘要。

若采用异步索引构建：禁用触发器，改为 job 方式 upsert FTS。

18. 数据一致性规则（必须实现为服务层约束）

这些规则不是纯 DDL 能完全保证，但必须写入服务层并通过 Gate 测试。

memory_item.current_version_id 必须引用同 item_id 的 memory_item_version.version_id。

memory_card.current_version_id 必须引用同 card_id 的 memory_card_version.version_id。

supersedes_version_id 必须形成链，不允许环；链头 op=add。

changeset.status=applied 时必须存在 applied_run_id，且 apply 产生的 canonical 文件写入必须成功。

undo_last 成功后，必须产生 undo_record(status=applied) 并可追溯到 changeset。

所有写操作必须生成 run（且 request_id 可贯穿）；对外接口错误必须返回 request_id。

19. 迁移文件建议拆分（可直接照此建 migrations）

0001_init.sql：project/workspace/policy/capabilities/source/chunk/items/cards/run/decision/changeset/context_pack + 基础索引 + schema_migrations

0002_fts.sql：fts_chunks / fts_item_versions / fts_card_versions +（可选）触发器或标记为 job-only

0003_scheduler.sql：job/job_lease/job_attempt

0004_cache_replay.sql：cache_artifact/replay_snapshot

0005_capsule_eval.sql：capsule_export/capsule_import/eval_result/metric_point

0006_graph_temporal.sql：entity/entity_alias/edge/temporal_event

0007_vector.sql：vector_embedding（若使用）

20. 最小可执行自检（建议写入 gate 脚本）

以下 SQL 应在 CI / 本地 gate 中执行以确保库已正确初始化：

PRAGMA foreign_keys=ON;

-- 关键表存在性
SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name IN
('project','workspace','source','evidence_chunk','memory_item','memory_item_version',
 'memory_card','memory_card_version','run','decision','changeset','changeset_op','context_pack','job');

-- FTS 可用性（若启用）
SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'fts_%';

-- 外键完整性
PRAGMA foreign_key_check;

附录 A：run 状态“允许收敛”的可选实现（推荐）

很多系统需要 run.status 从 started 更新为 succeeded/failed；若采用该模型：

删除 trg_no_update_run / trg_no_delete_run

改为仅禁止更新关键字段（project_id/workspace_id/kind/input_json 等），允许更新 status/finished_at/latency_ms/output_json/error_json：

CREATE TRIGGER IF NOT EXISTS trg_run_restrict_update
BEFORE UPDATE ON run
WHEN OLD.project_id <> NEW.project_id
  OR OLD.workspace_id <> NEW.workspace_id
  OR OLD.kind <> NEW.kind
  OR OLD.started_at <> NEW.started_at
BEGIN
  SELECT RAISE(ABORT, 'run core fields are immutable');
END;

附录 B：选择“触发器同步索引”还是“异步 job 索引”

触发器同步索引：实现简单，但写入路径更重、事务更大。适合小规模或开发期。

异步 job 索引：更稳健，支持重试与降级，适合长期运行与大数据量。建议生产采用。
附录 C：workspace_lock（apply/undo 并发互斥，DDL 必须落地）

为闭合 apply/undo 的并发互斥，本版本必须提供 workspace_lock 表（与 Gate/Runner 的 strict 断言一致）。

DDL（SQLite）：

CREATE TABLE IF NOT EXISTS workspace_lock (
  project_id    TEXT NOT NULL,
  workspace_id  TEXT NOT NULL,
  lock_name     TEXT NOT NULL,          -- 仅允许：'apply_undo'
  locked_by     TEXT,
  lease_until   TEXT,                   -- ISO-8601 UTC string
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL,
  PRIMARY KEY(project_id, workspace_id, lock_name)
);

CREATE INDEX IF NOT EXISTS idx_workspace_lock_lease_until
  ON workspace_lock(lease_until);

语义（必须）：
- apply/undo 开始前必须 acquire(lock_name='apply_undo')；未获取到锁必须失败（409）
- lease_until 过期允许抢占；抢占必须记录审计事件（run_event 或等价审计表）
- 结束时必须 release；若异常导致未 release，可依赖 lease 过期，但必须记录 warnings
