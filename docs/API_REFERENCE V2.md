# UMK API Reference (OpenAPI v2 Aligned)

> Universal Memory Kernel v2.0 REST API Documentation  
> **本文档严格对齐 `docs/openapi_v2.yaml` (SSOT) 及实际代码实现**

**Base URL:** `http://127.0.0.1:8787` (Default) / `http://127.0.0.1:7000` (Test)

---

## 📋 目录

- [通用约定](#通用约定)
- [系统 (Meta)](#系统-meta)
- [项目与工作区 (Projects)](#项目与工作区-projects)
- [策略 (Policies)](#策略-policies)
- [数据源 (Sources)](#数据源-sources)
- [搜索 (Retrieval)](#搜索-retrieval)
- [上下文包 (Context)](#上下文包-context)
- [治理 (Governance)](#治理-governance)
- [变更集 (ChangeSets)](#变更集-changesets)
- [胶囊 (Capsules)](#胶囊-capsules)
- [评估 (Evaluations)](#评估-evaluations)
- [缓存 (Cache) - v2](#缓存-cache---v2)

---

## 通用约定

### 请求头

| Header | 说明 | 必需 |
|--------|------|------|
| `Content-Type` | `application/json` | 是 (POST/PUT) |
| `X-Request-Id` | 自定义请求 ID (1-128 字符) | 否 |

### 响应信封 (EnvelopeBase)

**成功响应:**
```json
{
  "request_id": "srv-abc123",
  "meta": {
    "idempotency_replayed": false
  },
  "data": { ... }
}
```

**错误响应 (ErrorEnvelope):**
```json
{
  "request_id": "srv-abc123",
  "error": {
    "code": "UMK_ERR_NOT_FOUND",
    "message": "Workspace not found",
    "details": {}
  }
}
```

### 分页 (Page)

```json
{
  "limit": 50,
  "cursor": null,
  "next_cursor": "abc123",
  "has_more": true
}
```

---

## 系统 (Meta)

### GET /v1/health
健康检查

**响应 (HealthEnvelope):**
```json
{
  "request_id": "srv-123",
  "data": {
    "status": "ok",
    "version": "2.0.0",
    "db": { "connected": true, "path": "..." },
    "storage": { "root": "..." }
  }
}
```

### GET /v1/capabilities
获取系统能力

**响应 (CapabilitiesEnvelope):**
`data` 包含 `features` 字典，描述支持的功能（如 `vector_search`, `lex_fts5` 等）。

### GET /v1/metrics
获取系统指标

---

## 项目与工作区 (Projects)

### POST /v1/projects
创建项目

**请求体 (CreateProjectRequest):**
```json
{
  "name": "My Project",
  "domain": "general",
  "default_policy_id": "pol_default"
}
```
*Constraints*: `name` (1-200 chars), `default_policy_id` (min 1 char).

### GET /v1/projects
列出所有项目

### POST /v1/projects/{project_id}/workspaces
创建工作区

**请求体 (CreateWorkspaceRequest):**
```json
{
  "name": "Workspace 1",
  "mode": "interactive",
  "default_policy_id": "pol_default"
}
```
*Note*: `branch_label` is optional.

---

## 策略 (Policies)

### POST /v1/policies
创建/更新策略

**请求体 (UpsertPolicyRequest):**
```json
{
  "policy_id": "pol_v1",
  "version": "1.0",
  "content": { ... }
}
```

### GET /v1/policies
列出所有策略

### GET /v1/policies/{policy_id}
获取策略详情

---

## 数据源 (Sources)

### POST /v1/sources
添加数据源 (冻结原始副本)

**请求体 (AddSourceRequest):**
```json
{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "type": "text",
  "uri": "file://doc.txt",
  "content_text": "Content..."
}
```

### POST /v1/sources/{source_id}/ingest
切块与索引

**请求体 (IngestSourceRequest):**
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
*Important*: Parameter is `overlap_chars`, NOT `overlap`.

### GET /v1/sources
列出数据源

---

## 搜索 (Retrieval)

### POST /v1/search
搜索对象

**请求体 (SearchRequest):**
```json
{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "query": "search term",
  "filters": {
    "object_types": ["chunk"],
    "kinds": []
  },
  "options": {
    "mode": "hybrid",
    "top_k": 20
  }
}
```
*Constraints*: `project_id`, `workspace_id`, `query` MUST NOT be empty.

---

## 上下文包 (Context)

### POST /v1/contextpacks
构建上下文包

**请求体 (BuildContextPackRequest):**
```json
{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "task": { ... },
  "query": "context query",
  "budget": { "max_tokens": 4000 }
}
```

---

## 治理 (Governance)

### POST /v1/memorize
记忆化管道

**请求体 (MemorizeRequest):**
```json
{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "inputs": { "source_ids": ["src_..."], "chunk_ids": [], "messages": [] },
  "policy_id": "pol_...",
  "dry_run": true
}
```

---

## 变更集 (ChangeSets)

### GET /v1/changesets
列出变更集

### POST /v1/changesets
创建草稿变更集

### POST /v1/changesets/{changeset_id}/apply
应用变更集

### POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last
撤销最后变更

---

## 胶囊 (Capsules)

### POST /v1/capsules/export
导出胶囊 (ZIP w/ manifest.json)

### POST /v1/capsules/import
导入胶囊

---

## 评估 (Evaluations)

### POST /v1/evaluations/search
评估搜索质量 (Recall/MRR/NDCG)

### POST /v1/evaluations/contextpack
评估上下文包 (Coverage/Noise)

### POST /v1/evaluations/write_quality
评估写入质量 (Duplicates/Conflicts)

*Note*: Currently distinct endpoints returning Mock data conforming to schema.

---

## 缓存 (Cache) - v2

> **Base Path:** `/v2`

### POST /v2/cache_artifacts
创建缓存制品

**请求体 (CreateCacheArtifactRequest):**
```json
{
  "project_id": "proj_...",
  "ws_id": "ws_...",
  "cache_type": "kv_cache",
  "basis": { "kind": "contextpack", "value": "digest" },
  "ttl_seconds": 3600
}
```

### GET /v2/cache_artifacts
列出缓存制品

### DELETE /v2/cache_artifacts/{artifact_id}
删除(失效)缓存制品
