# UMK 实现与 OpenAPI v2 契约差异分析报告

> 生成时间: 2026-01-16  
> 对比对象: `app/routers/*` vs `docs/openapi_v2.yaml`

---

## 📊 总体结论

**⚠️ 存在阻断级漂移 - 实现与契约不一致**

| 类别 | 符合 | 不符合 | 部分符合 |
|------|------|--------|----------|
| 端点存在性 | 22 | 2 | 0 |
| 请求体 Schema | 5 | 7 | 3 |
| 响应体 Schema | 4 | 9 | 2 |
| 必填字段验证 | 3 | 8 | 4 |

---

## 🔴 阻断级问题清单

### A. 通用 Envelope/Error 结构

| 问题 | OpenAPI v2 要求 | 当前实现 | 状态 |
|------|----------------|----------|------|
| 成功信封 | `EnvelopeBase + data` | ✅ `{request_id, data}` | 符合 |
| 错误信封 | `ErrorEnvelope: {request_id, error: {code, message, details}}` | ✅ 符合 | 符合 |
| `meta.idempotency_replayed` | 必填 | ❌ **未实现** | 不符合 |

---

### B. Projects & Workspaces

#### POST /v1/projects

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `name` | 必填 | ✅ 必填 | - |
| `domain` | **必填** `enum: [general, novel, coding]` | ⚠️ 可选，默认 "general" | **漂移** |
| `default_policy_id` | **必填** | ⚠️ 可选 | **漂移** |

**响应差异:**
```diff
# OpenAPI v2 要求
- { "project_id": "...", "created_at": 1705380000 }

# 当前实现
+ { "project_id": "..." }  # 缺少 created_at (integer timestamp)
```

#### POST /v1/projects/{project_id}/workspaces

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `name` | 必填 | ✅ 必填 | - |
| `mode` | **必填** `enum: [interactive, batch]` | ❌ **未实现** | **漂移** |
| `default_policy_id` | **必填** | ⚠️ 可选 | **漂移** |
| `branch_label` | 可选 | ❌ 未实现 | 次要 |

---

### C. Sources

#### POST /v1/sources

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `uri` | **必填** | ⚠️ 可选 (代码检查不严) | **漂移** |

**响应差异:**
```diff
# OpenAPI v2 要求
- { "source_id": "...", "content_hash": "sha256:...", "norm_status": "pending" }

# 当前实现
+ { "source_id": "...", "duplicate": true/false }  # 缺少 content_hash, norm_status
```

#### POST /v1/sources/{source_id}/ingest

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `options.overlap_chars` | 使用 `overlap_chars` | ❌ 使用 `overlap` | **命名漂移** |
| `async` | **必填** | ⚠️ 可选 | **漂移** |

**响应差异:**
```diff
# OpenAPI v2 要求
- { "run_id": "...", "job_id": null, "status": "succeeded", "chunks_created": 12 }
- status enum: [queued, succeeded, failed]

# 当前实现
+ { "source_id": "...", "chunks_created": 12, "status": "completed" }
+ status 值 "completed" 不在枚举中
```

---

### D. Search (严重漂移)

#### POST /v1/search

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `filters` | **必填** (含 object_types, kinds, scope, time) | ⚠️ 可选，结构不同 | **阻断** |
| `filters.object_types` | **必填** `enum: [chunk, item, card, entity]` | ❌ **未实现** | **阻断** |
| `filters.kinds` | **必填** | ❌ **未实现** | **阻断** |
| `options.mode` | `enum: [lex, vector, hybrid]` | ❌ 支持 `deep` (非法值) | **阻断** |

**响应差异 (严重):**
```diff
# OpenAPI v2 要求
- {
-   "run_id": "...",
-   "results": [{
-     "object_type": "chunk",
-     "id": "...",
-     "score": { "lex": 0.6, "vec": 0.8, "final": 0.72 },
-     "highlights": ["..."],
-     "source_refs": [{ "source_id": "...", "locator": {} }],
-     "trust_level": "user"
-   }],
-   "debug": null
- }

# 当前实现
+ {
+   "results": [{
+     "chunk_id": "...",
+     "source_id": "...",
+     "ordinal": 0,
+     "score": 0.85,   # 扁平 score，非结构化
+     "snippet": "..."
+   }],
+   "total": 10,
+   "debug": { ... }
+ }
```

| 缺失字段 | 说明 |
|---------|------|
| `run_id` | 响应缺少 run_id |
| `object_type` | 结果项缺少 object_type |
| `score.{lex,vec,final}` | score 应为对象结构 |
| `highlights` | 缺少高亮数组 |
| `source_refs` | 缺少 source_refs 数组 |
| `trust_level` | 缺少信任级别 |

---

### E. ContextPack (严重漂移)

#### POST /v1/contextpacks

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `task` | **必填** (含 mode, instruction, constraints, tooling_needed) | ⚠️ 可选，字段不完整 | **阻断** |
| `task.mode` | **必填** `enum: [general, novel, coding]` | ⚠️ 读取 `task.type` | **命名漂移** |
| `task.instruction` | **必填** | ❌ 未验证 | **阻断** |
| `task.constraints` | **必填** | ❌ 未验证 | **阻断** |
| `task.tooling_needed` | **必填** | ❌ 未验证 | **阻断** |
| `options.deep_retrieve` | **必填** | ⚠️ 可选 | **漂移** |
| `options.graph_expand` | **必填** | ⚠️ 可选 | **漂移** |

**响应差异:**
```diff
# OpenAPI v2 要求
- {
-   "run_id": "...",
-   "contextpack_id": "...",
-   "digest": "sha256:...",
-   "pack": { ... },           # 必填
-   "report": {
-     "budget": {...},
-     "selected": [...],       # 列表，不是计数
-     "trimmed": [...],        # 列表，不是计数
-     "policy_digest": "..."
-   }
- }

# 当前实现
+ {
+   "run_id": "...",
+   "contextpack_id": "...",
+   "digest": "...",
+   "report": {
+     "policy_digest": "...",
+     "budget": { "max_tokens": 4096, "used_tokens": 2048 },
+     "selected": 8,            # 计数，不是列表
+     "trimmed": 2,             # 计数，不是列表
+     ...
+   }
+ }
+ # 缺少 pack 字段
```

---

### F. Memorize (严重漂移)

#### POST /v1/memorize

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `policy_id` | **必填** | ⚠️ 可选 | **漂移** |
| `inputs.source_ids` | **必填** | ⚠️ 可选 | **漂移** |
| `inputs.chunk_ids` | **必填** | ⚠️ 可选 | **漂移** |
| `inputs.messages` | **必填** | ⚠️ 可选 | **漂移** |

**响应决策结构差异 (严重):**
```diff
# OpenAPI v2 要求
- {
-   "run_id": "...",
-   "status": "succeeded",     # enum: [succeeded, failed]
-   "decisions": [{
-     "decision": "add",       # enum: [add, update, delete, noop]
-     "risk_level": "low",     # enum: [low, medium, high]
-     "requires_approval": false,
-     "target_ids": ["mi_01..."],
-     "result_refs": ["chk_01..."],
-     "reason": "..."
-   }],
-   "changeset_id": null
- }

# 当前实现
+ {
+   "run_id": "...",
+   "decisions": [{
+     "decision_id": "dec_...",
+     "candidate": { ... },
+     "reason": "...",
+     "evidence_refs": [{ "type": "chunk", "id": "..." }],
+     "conflicts": {}
+   }],
+   "changeset_id": null
+ }
+ # 缺少 status 字段
+ # decision 结构完全不同
```

---

### G. Evaluations

#### POST /v1/evaluations/contextpack

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| 请求只需 `project_id, workspace_id` | ❌ 当前接受 `contextpack_id` | **请求结构漂移** |

**响应差异:**
```diff
# OpenAPI v2 要求
- {
-   "constraint_coverage": 0.85,
-   "noise_ratio": 0.12,
-   "never_trim_untrusted_ratio": 0.05   # 必填
- }

# 当前实现
+ { 
+   "eval_id": "...",
+   "scores": { ... }
+ }
+ # 响应结构完全不同
```

---

### H. Capsules

#### POST /v1/capsules/export

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `include` | **必填** | ✅ | - |
| `security` | **必填** | ❌ **未实现** | **漂移** |

**响应差异:**
```diff
# OpenAPI v2 要求
- { "run_id": "...", "capsule_path": "...", "manifest_digest": "..." }

# 当前实现
+ { "capsule_id": "...", "capsule_path": "...", "manifest_hash": "..." }
+ # 字段命名不一致: manifest_digest vs manifest_hash
+ # 缺少 run_id
```

#### POST /v1/capsules/import

| 字段 | OpenAPI v2 | 当前实现 | 差异 |
|------|-----------|----------|------|
| `conflict_policy` | **必填** `enum: [rename, reject, merge]` | ❌ 使用 `conflict_strategy` | **命名漂移** |
| `security` | **必填** | ❌ **未实现** | **漂移** |

---

### I. Cache/Replay (v2)

| 端点 | OpenAPI v2 | 当前实现 | 状态 |
|------|-----------|----------|------|
| POST /v2/cache_artifacts | 完整定义 | ⚠️ 基础实现 | 需审查 |
| GET /v2/cache_artifacts | 完整定义 | ⚠️ 基础实现 | 需审查 |
| DELETE /v2/cache_artifacts/{id} | 完整定义 | ❓ 未确认 | 需审查 |
| POST /v2/replay | 完整定义 | ⚠️ 基础实现 | 需审查 |
| GET /v2/replay/{snapshot_id} | 完整定义 | ⚠️ 基础实现 | 需审查 |

---

## 🟡 次要问题

1. **Metrics 响应结构**: OpenAPI v2 要求 `counters/gauges/histograms` 结构，当前实现为 `database/requests` 结构
2. **Capabilities 响应结构**: OpenAPI v2 要求嵌套的 `features` 对象，当前实现为扁平结构
3. **分页**: OpenAPI v2 使用 `cursor/next_cursor/has_more`，当前实现使用 `offset/limit`

---

## 📋 修复优先级

### P0 - 阻断级 (必须修复)

1. ⬜ **Search 响应结构** - 完全重写响应格式
2. ⬜ **ContextPack 请求验证** - 添加 task 必填字段验证
3. ⬜ **Memorize 响应结构** - 重写决策结构
4. ⬜ **Search mode 枚举** - 移除 `deep`，仅允许 `lex/vector/hybrid`

### P1 - 高优先级

5. ⬜ **Project 请求验证** - `domain`, `default_policy_id` 必填
6. ⬜ **Workspace 请求验证** - `mode`, `default_policy_id` 必填
7. ⬜ **Source 响应** - 添加 `content_hash`, `norm_status`
8. ⬜ **Ingest 响应** - 修正 status 枚举

### P2 - 中优先级

9. ⬜ **Capsule 字段命名** - `conflict_policy`, `manifest_digest`
10. ⬜ **Eval 请求/响应** - 对齐契约
11. ⬜ **Metrics/Capabilities 响应** - 对齐结构

### P3 - 低优先级

12. ⬜ **分页游标** - 从 offset 切换到 cursor
13. ⬜ **idempotency_replayed** - meta 字段实现

---

## 🔧 建议修复方案

### 方案 A: 渐进式修复 (推荐)

1. 先修复 P0 阻断级问题
2. 添加契约验证中间件
3. 逐步对齐其他模块

### 方案 B: 重写对齐

1. 基于 OpenAPI v2 重新生成 Pydantic 模型
2. 重写所有路由使用严格类型
3. 添加自动化契约测试

---

> ⚠️ **注意**: 当前实现与 OpenAPI v2 契约存在严重漂移，如果外部系统按照 OpenAPI v2 调用 API，将会失败。
