# UMK Local-First API Reference (v2.0, Complete)

> 适用范围：UMK 通用内核（Local-First 单机运行形态）对外 REST API。
>
> 目标：让客户端/脚本/SDK 在不阅读任何其他材料的前提下，能明确完成调用、验收与联调。

---

## 0. Base URL / Auth / Content-Type

- Base URL：`http://127.0.0.1:{port}`（默认 `8787`）
- API 前缀：
  - v1：`/v1/*`
  - v2：`/v2/*`（仅 Cache/Replay）
- 认证（可选）：`Authorization: Bearer <token>`（本地模式可关闭）
- Content-Type：请求与响应均为 `application/json; charset=utf-8`

---

## 1. Common Conventions

### 1.1 Headers（推荐/可选）

| Header | 方向 | 必须 | 说明 |
|---|---|---:|---|
| `X-Request-Id` | Req | 否 | 客户端请求 ID，便于链路追踪（若缺失，服务端生成） |
| `Idempotency-Key` | Req | 否（但强烈建议用于写操作） | 幂等键：用于 `POST` 写入/创建型接口；同 key 的重复请求返回相同结果（服务端可在 `meta.idempotency_replayed=true` 标识） |

建议：所有 `POST`（Create/Upsert/Apply/Export/Import/CreateCacheArtifact）都带 `Idempotency-Key`。

### 1.2 Envelope（响应包裹）

所有响应都至少包含：`request_id`。

成功响应：
```json
{
  "request_id": "req_...",
  "meta": { "idempotency_replayed": false },
  "data": { }
}
```

错误响应：
```json
{
  "request_id": "req_...",
  "meta": { "idempotency_replayed": false },
  "error": {
    "code": "UMK_ERR_...",
    "message": "Human readable",
    "details": { }
  }
}
```

### 1.3 Pagination（列表接口）

通用分页对象：
```json
{
  "limit": 50,
  "cursor": null,
  "next_cursor": "opaque_cursor",
  "has_more": true
}
```

- `limit`：返回条数上限（1–200，默认 50）
- `cursor`：上一页返回的 `next_cursor`
- `sort`：默认 `created_at:desc`（若接口支持）

### 1.4 Timestamps / Digests

- 时间戳：毫秒级 Unix epoch（`int`）
- digest/hash：推荐 `sha256:<hex>`（具体格式由服务端实现固定输出）

### 1.5 project/workspace 强隔离

- 所有检索、写入、导入导出等操作必须显式携带 `project_id` + `workspace_id`。

---

## 2. Meta

### 2.1 GET /v1/health

健康检查（无认证）

200 响应示例：
```json
{
  "request_id": "req_123",
  "data": {
    "status": "ok",
    "version": "2.0.0",
    "db": { "status": "ok", "path": "./data/umk/db/umk.sqlite3" },
    "storage": { "status": "ok", "root": "./data/umk" }
  },
  "meta": { "idempotency_replayed": false }
}
```

### 2.2 GET /v1/capabilities

运行时能力宣告（无认证）

200 响应示例：
```json
{
  "request_id": "req_abc",
  "data": {
    "version": "2.0.0",
    "local_mode": true,
    "features": {
      "sources": {
        "ingest_supported_types": ["file", "text", "chat"],
        "register_only_types": ["url", "pdf"]
      },
      "lex_fts5": true,
      "vector_search": false,
      "hybrid_search": true,
      "graph": { "tables": true, "enabled": false },
      "metrics": { "enabled": true },
      "evaluation": { "enabled": true },
      "cache": { "enabled": true },
      "replay": { "enabled": true }
    }
  },
  "meta": { "idempotency_replayed": false }
}
```

### 2.3 GET /v1/metrics

运行时指标（无认证）：JSON 指标输出（计数、延迟、最近错误等）。

---

## 3. Projects

### 3.1 POST /v1/projects

创建项目（写操作，建议 Idempotency-Key）

Request：
```json
{
  "name": "My Project",
  "domain": "general",
  "default_policy_id": "policy_default_v1"
}
```

200 Response（示例）：
```json
{
  "request_id": "req_p1",
  "data": {
    "project_id": "proj_01...",
    "name": "My Project",
    "domain": "general",
    "default_policy_id": "policy_default_v1",
    "created_at": 1737018000000
  }
}
```

### 3.2 GET /v1/projects

列出项目（分页）

Query：`limit` `cursor` `sort`

### 3.3 POST /v1/projects/{project_id}/workspaces

创建工作区（写操作，建议 Idempotency-Key）

语义要求：必须创建 canonical state 壳文件：
`canonical/projects/{project_id}/workspaces/{workspace_id}/state/current_state.json`（空壳初始化）。

Request：
```json
{
  "name": "main",
  "mode": "interactive",
  "branch_label": "main",
  "default_policy_id": "policy_default_v1",
  "description": "required: used to initialize canonical state shell"
}
```

200 Response（示例）：
```json
{
  "request_id": "req_ws1",
  "data": {
    "workspace_id": "ws_01...",
    "project_id": "proj_01...",
    "name": "main",
    "mode": "interactive",
    "branch_label": "main",
    "default_policy_id": "policy_default_v1",
    "created_at": 1737018000000
  }
}
```

### 3.4 GET /v1/projects/{project_id}/workspaces/{workspace_id}/items_at_time

按时间点/Run 回溯列出 Items。

Query：`run_id`（可选） `at_time`（可选，毫秒时间戳） `limit`（可选）

规则：`run_id` 与 `at_time` 二选一；两者都不传时默认取“当前”。

200 Response（示例）：
```json
{
  "request_id": "req_tt1",
  "data": {
    "items": [
      {
        "item_id": "item_01...",
        "project_id": "proj_01...",
        "workspace_id": "ws_01...",
        "kind": "canon_fact",
        "status": "active",
        "version_id": "v_01...",
        "payload": { "subject": "Alice", "predicate": "hair_color", "object": "black" },
        "evidence_refs": ["chunk_01..."],
        "created_at": 1737018000000
      }
    ],
    "at_time": 1737018000000
  }
}
```

---

## 4. Policies

### 4.1 POST /v1/policies

创建或更新策略（写操作，建议 Idempotency-Key）。服务端计算并返回 digest。

Request：
```json
{
  "policy_id": "policy_default_v1",
  "version": "1.0.0",
  "content": {
    "search": {
      "weights": { "lex": 0.4, "vec": 0.6 },
      "recency_boost": { "enabled": true, "half_life_days": 14 },
      "rerank": { "enabled": false }
    },
    "contextpack": {
      "allocations": {
        "never_trim": 300,
        "task_context": 120,
        "retrieved": 1100,
        "supporting": 180,
        "recent": 230,
        "tooling": 70
      }
    },
    "evaluation": {
      "enabled": true,
      "gates": {
        "search": { "min_recall@k": 0.3, "min_mrr": 0.1, "min_ndcg@k": 0.2 }
      }
    }
  }
}
```

200 Response（示例）：
```json
{
  "request_id": "req_pol1",
  "data": {
    "policy_id": "policy_default_v1",
    "digest": "sha256:...",
    "stored_at": 1737018000000
  }
}
```

### 4.2 GET /v1/policies

列出 policies（分页）。

### 4.3 GET /v1/policies/{policy_id}

获取 policy 详情（包含 `content` 与 `digest`）。

---

## 5. Sources & Ingest & Chunks

### 5.1 POST /v1/sources

注册数据源（冻结原始副本）（写操作，建议 Idempotency-Key）。

支持：
- `type=file/text/chat`：必须支持 ingest
- `type=url/pdf`：允许注册，但 ingest 必须返回 NotEnabled（501）

Request（text 示例）：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "type": "text",
  "uri": "text://note_001",
  "title": "note",
  "content_text": "some text...",
  "chat_messages": null
}
```

200 Response（示例）：
```json
{
  "request_id": "req_src1",
  "data": {
    "source_id": "src_01...",
    "content_hash": "sha256:...",
    "norm_status": "pending",
    "captured_at": 1737018000000
  }
}
```

### 5.2 GET /v1/sources

列出 sources（分页）。

Query：`project_id`（必填）`workspace_id`（必填）`limit` `cursor` `sort`

### 5.3 POST /v1/sources/{source_id}/ingest

切块与索引（lex），同步或异步。

Request：
```json
{
  "options": {
    "max_chars": 2400,
    "overlap_chars": 200,
    "language_hint": "auto"
  },
  "async": false
}
```

200 Response（同步完成示例）：
```json
{
  "request_id": "req_ing1",
  "data": {
    "run_id": "run_ing_01...",
    "job_id": null,
    "status": "succeeded",
    "chunks_created": 128
  }
}
```

200 Response（异步入队示例）：
```json
{
  "request_id": "req_ing2",
  "data": {
    "run_id": null,
    "job_id": "job_01...",
    "status": "queued",
    "chunks_created": null
  }
}
```

501 Error（url/pdf not enabled 示例）：
```json
{
  "request_id": "req_999",
  "error": {
    "code": "UMK_ERR_NOT_ENABLED",
    "message": "ingest is not enabled for source type 'pdf' in v1.0",
    "details": { "source_type": "pdf" }
  }
}
```

### 5.4 GET /v1/chunks

列出 evidence chunks（分页）。

Query：`project_id`（必填）`workspace_id`（必填）`source_id`（可选）`limit` `cursor` `sort`

200 Response（示例）：
```json
{
  "request_id": "req_chunks1",
  "data": {
    "items": [
      {
        "chunk_id": "chunk_01...",
        "source_id": "src_01...",
        "ordinal": 0,
        "token_estimate": 210,
        "locator": { "type": "text", "offset": 0, "length": 512 },
        "trust_level": "user"
      }
    ],
    "page": { "limit": 50, "cursor": null, "next_cursor": null, "has_more": false }
  }
}
```

---

## 6. Retrieval (Search)

### 6.1 POST /v1/search

混合检索（BM25/FTS + vector + 退化策略）。

Request：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "query": "search term",
  "filters": {
    "object_types": ["chunk", "item", "card"],
    "kinds": [],
    "scope": null,
    "time": null
  },
  "options": {
    "mode": "hybrid",
    "top_k": 20,
    "include_debug": true
  }
}
```

Degrade / NotEnabled 规则：
- `mode=vector` 且 `vector_search=false`：必须返回 `501 UMK_ERR_NOT_ENABLED`（不得降级）。
- `mode=hybrid` 且 `vector_search=false`：必须降级为 `lex-only`，并在 `data.debug.degraded` 标注原因。

Response（示例）：
```json
{
  "request_id": "req_s1",
  "data": {
    "run_id": "run_search_01...",
    "results": [
      {
        "object_type": "chunk",
        "id": "chunk_01...",
        "score": { "lex": 1.23, "vec": 0.0, "final": 0.52 },
        "highlights": ["..."],
        "source_refs": [{ "source_id": "src_01...", "locator": { "offset": 0 } }],
        "trust_level": "user"
      }
    ],
    "debug": { "degraded": ["vector_unavailable"] }
  }
}
```

---

## 7. Governance (Memorize / Runs / Decisions)

### 7.1 POST /v1/memorize

治理写入流水线：extract → match → decide（add/update/delete/noop）。

Request：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "inputs": {
    "source_ids": ["src_01..."],
    "chunk_ids": ["chunk_01..."],
    "messages": []
  },
  "policy_id": "policy_default_v1",
  "dry_run": true,
  "async": false
}
```

200 Response（示例）：
```json
{
  "request_id": "req_mem1",
  "data": {
    "run_id": "run_mem_01...",
    "status": "succeeded",
    "decisions": [
      {
        "decision": "add",
        "risk_level": "low",
        "requires_approval": false,
        "target_ids": ["item_01..."],
        "result_refs": ["chunk_01..."],
        "reason": "new canonical fact extracted from evidence"
      }
    ],
    "changeset_id": null
  }
}
```

### 7.2 GET /v1/runs/{run_id}

获取 run 审计记录（inputs/outputs/metrics/error）。

### 7.3 GET /v1/runs/{run_id}/decisions

列出 run 的 decisions（分页）。Query：`limit` `cursor` `sort`

---

## 8. Context (ContextPacks)

### 8.1 POST /v1/contextpacks

预算驱动构建 ContextPack（含 report 与 digest）。

Request：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "task": {
    "mode": "novel",
    "instruction": "Write chapter 3 based on canon and recent events.",
    "constraints": ["Canon locked", "No new characters without approval"],
    "tooling_needed": false
  },
  "query": "chapter 3 canon constraints",
  "policy_id": "policy_default_v1",
  "budget": { "max_tokens": 12000 },
  "options": {
    "deep_retrieve": { "enabled": false, "max_rounds": 2 },
    "graph_expand": { "enabled": false, "hops": 1 }
  }
}
```

200 Response（示例）：
```json
{
  "request_id": "req_cp1",
  "data": {
    "run_id": "run_cp_01...",
    "contextpack_id": "cp_01...",
    "digest": "sha256:...",
    "pack": {
      "never_trim": [],
      "task_context": [],
      "retrieved": [],
      "supporting": [],
      "recent": [],
      "tooling": []
    },
    "report": {
      "budget": {
        "max_tokens": 12000,
        "allocations": { "never_trim": 2000, "task_context": 800, "retrieved": 7000, "supporting": 1000, "recent": 800, "tooling": 400 }
      },
      "selected": [],
      "trimmed": [],
      "policy_digest": "sha256:..."
    }
  }
}
```

---

## 9. ChangeSets

### 9.1 GET /v1/changesets

列出变更集（分页）。

Query：`project_id`（必填）`workspace_id`（必填）`status`（可选）`limit` `cursor` `sort`

### 9.2 POST /v1/changesets

创建 draft changeset（写操作，建议 Idempotency-Key）。

Request（推荐 diff 结构：file_ops + db_ops）：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "summary": "Update canon: Alice hair color",
  "diff": {
    "file_ops": [
      { "op": "write", "path": "canon/characters/alice.json", "content_json": { "name": "Alice", "hair_color": "black" } }
    ],
    "db_ops": [
      { "op": "note", "key": "reason", "value": "user confirmed change" }
    ]
  }
}
```

200 Response：
```json
{ "request_id": "req_cs1", "data": { "changeset_id": "cs_01...", "status": "draft" } }
```

### 9.3 POST /v1/changesets/{changeset_id}/apply

应用 changeset（互斥；冲突返回 409）。

200 Response（最小示例）：
```json
{
  "request_id": "req_apply1",
  "data": { "changeset_id": "cs_01...", "status": "applied", "applied_at": 1737018000000 }
}
```

### 9.4 POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last

撤销最后一次 applied changeset（互斥；冲突返回 409）。

200 Response（最小示例）：
```json
{
  "request_id": "req_undo1",
  "data": { "undone_changeset_id": "cs_01...", "status": "undone", "undone_at": 1737018000000 }
}
```

### 9.5 （可选）POST /v1/changesets/{changeset_id}/approve

当启用审核门禁时存在（draft → approved）。

200 Response（最小示例）：
```json
{
  "request_id": "req_appr1",
  "data": { "changeset_id": "cs_01...", "status": "approved", "approved_at": 1737018000000 }
}
```

---

## 10. Capsules

### 10.1 POST /v1/capsules/export

导出胶囊（写操作，建议 Idempotency-Key）。

Request：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "include": {
    "canonical": true,
    "db_snapshot": true,
    "indexes": { "lex": true, "vec": false, "graph": false },
    "runs": true
  },
  "security": { "encrypt": false, "sign": true },
  "format_version": "v1_zip"
}
```

200 Response：
```json
{
  "request_id": "req_exp1",
  "data": {
    "run_id": "run_exp_01...",
    "capsule_path": "./data/umk/capsules/export/proj_01__ws_01__1737018000000.zip",
    "manifest_digest": "sha256:..."
  }
}
```

### 10.2 POST /v1/capsules/import

导入胶囊（写操作，建议 Idempotency-Key）。

Request：
```json
{
  "capsule_path": "./data/umk/capsules/export/proj_01__ws_01__1737018000000.zip",
  "conflict_policy": "rename",
  "security": { "verify_signature": true }
}
```

200 Response（最小示例）：
```json
{
  "request_id": "req_imp1",
  "data": { "run_id": "run_imp_01...", "status": "succeeded" }
}
```

---

## 11. Evaluations

### 11.1 POST /v1/evaluations/search

Request：`{ "project_id": "...", "workspace_id": "...", "k": 10 }`

Response：
```json
{ "request_id": "req_eval_s", "data": { "recall_at_10": 0.35, "mrr_at_10": 0.18, "ndcg_at_10": 0.22 } }
```

### 11.2 POST /v1/evaluations/contextpack

Request：`{ "project_id": "...", "workspace_id": "..." }`

Response：
```json
{ "request_id": "req_eval_cp", "data": { "constraint_coverage": 0.86, "noise_ratio": 0.12, "never_trim_untrusted_ratio": 0.0 } }
```

### 11.3 POST /v1/evaluations/write_quality

Request：`{ "project_id": "...", "workspace_id": "..." }`

Response：
```json
{ "request_id": "req_eval_w", "data": { "duplicate_rate": 0.03, "conflict_unapproved": 0, "no_evidence_rate": 0.01 } }
```

---

## 12. Cache (v2)

Base Path：`/v2`

### 12.1 POST /v2/cache_artifacts

创建 cache artifact（写操作，建议 Idempotency-Key）。

Request：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "model_id": "gpt-4o-mini",
  "cache_type": "kv_cache",
  "basis": { "kind": "contextpack_digest", "value": "sha256:..." },
  "ttl_seconds": 3600,
  "invalidation_policy": { "on_policy_change": true, "on_canonical_change": true }
}
```

### 12.2 GET /v2/cache_artifacts

列出 cache artifacts（分页）。Query：`project_id`（必填）`workspace_id`（必填）`limit` `cursor` `sort`

### 12.3 GET /v2/cache_artifacts/{artifact_id}

获取单个 cache artifact。

### 12.4 DELETE /v2/cache_artifacts/{artifact_id}

删除/失效 cache artifact。

Response（示例）：
```json
{ "request_id": "req_cache_del", "data": { "artifact_id": "ca_01...", "status": "deleted" } }
```

---

## 13. Replay (v2)

Base Path：`/v2`

### 13.1 POST /v2/replay

创建回放快照：按 `run_id` 或 `timestamp_ms`。

Request（按 run_id）：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "basis": { "type": "run_id", "value": "run_cp_01..." },
  "include": { "items": true, "cards": true, "contextpacks": true, "cache_refs": true }
}
```

Request（按 timestamp_ms）：
```json
{
  "project_id": "proj_01...",
  "workspace_id": "ws_01...",
  "basis": { "type": "timestamp_ms", "value": "1737018000000" },
  "include": { "items": true, "cards": true, "contextpacks": true, "cache_refs": true }
}
```

### 13.2 GET /v2/replay/{snapshot_id}

获取回放快照详情。

---

## 14. Typical Call Flow（端到端）

1. `GET /v1/health`
2. `GET /v1/capabilities`
3. `POST /v1/policies`
4. `POST /v1/projects`
5. `POST /v1/projects/{project_id}/workspaces`
6. `POST /v1/sources`
7. `POST /v1/sources/{source_id}/ingest`
8. `POST /v1/search`
9. `POST /v1/contextpacks`
10. `POST /v1/memorize`
11. `POST /v1/changesets` → `POST /v1/changesets/{id}/apply`（可选：先 approve）
12. `POST /v1/capsules/export`
13. `POST /v2/cache_artifacts`（可选）
14. `POST /v2/replay`（可选）

---

## 15. Error Codes（常见）

| HTTP | code | 含义 |
|---:|---|---|
| 400 | `UMK_ERR_BAD_REQUEST` | 入参非法/缺字段/类型错误 |
| 404 | `UMK_ERR_NOT_FOUND` | 项目/工作区/source/chunk/run 等不存在 |
| 409 | `UMK_ERR_CONFLICT` | 并发冲突、幂等冲突、工作区锁冲突等 |
| 501 | `UMK_ERR_NOT_ENABLED` | 功能未启用（例如 vector_search=false 时 mode=vector） |
| 500 | `UMK_ERR_INTERNAL` | 未预期错误/IO 故障等 |

---

## 16. MCP Tool Mapping（可选）

- `memory.search` → `POST /v1/search`
- `memory.build_context` → `POST /v1/contextpacks`
- `memory.memorize` → `POST /v1/memorize`
- `memory.apply_changes` → `POST /v1/changesets/{id}/apply`
- `memory.undo_last` → `POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last`
- `memory.get_run` → `GET /v1/runs/{run_id}`
- `memory.get_decisions` → `GET /v1/runs/{run_id}/decisions`

---

## 17. Minimal Curl Examples（可选）

创建项目：
```bash
curl -sS -X POST "http://127.0.0.1:8787/v1/projects"   -H "Content-Type: application/json"   -H "Idempotency-Key: create_project_001"   -d '{"name":"Demo","domain":"general","default_policy_id":"policy_default_v1"}'
```

检索：
```bash
curl -sS -X POST "http://127.0.0.1:8787/v1/search"   -H "Content-Type: application/json"   -d '{
    "project_id":"proj_01...",
    "workspace_id":"ws_01...",
    "query":"function foo",
    "filters":{"object_types":["chunk"],"kinds":[],"scope":null,"time":null},
    "options":{"mode":"hybrid","top_k":20,"include_debug":true}
  }'
```

