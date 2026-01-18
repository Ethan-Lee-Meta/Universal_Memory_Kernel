# UMK Contract Lock Addendum v1.0
**Document type**: Contract Lock Addendum (Normative)  
**Applies to**: UMK “Complete Feature” specification set (01–08)  
**Status**: **MANDATORY** (must be implemented and must be gate-tested)  
**Primary goal**: Eliminate drift where OpenAPI v2 intentionally allows open objects (`additionalProperties: true`). This addendum locks DTO shapes, required fields, error codes, and downgrade semantics so implementation, SDK, Gates, and Runner are unambiguous.

---

## 0. Authority Order (SSOT) and Drift Rules

### 0.1 SSOT Order
1) **OpenAPI v2** (`openapi_v2.yaml`): paths, methods, operationIds, HTTP status codes, envelope shape, required headers  
2) **This Addendum**: locks shapes/enums for otherwise-open request/response bodies and defines mandatory semantics  
3) **SDK (typed DTO)**: must be a 1:1 projection of (1)+(2)  
4) **Acceptance & Gate Spec**: references (1)+(2) only; no independent DTOs/paths  
5) **Gate Runner / Gate Suite**: derived implementation artifacts; must not “map multiple versions”

### 0.2 Change Control Rule
Any change to external contract **must** be applied in this order:
1) Update OpenAPI v2  
2) Update this addendum (if the change touches a previously-open or newly-open object)  
3) Update SDK DTOs  
4) Update Acceptance/Gate spec  
5) Update Runner/Scripts

No other order is allowed.

---

## 1. Global Protocol Locks

### 1.1 EnvelopeBase (ALL endpoints)
Every response **MUST** be wrapped in an envelope with the following top-level keys:

```json
{
  "request_id": "string",
  "data": { },
  "error": { }
}
```

Rules:
- `request_id` **MUST** be non-empty, globally unique per request, and returned even on error.
- `data` **MUST** be present; on error it **MUST** be `{}` (empty object).
- `error` **MUST** be present; on success it **MUST** be `{}` (empty object).

### 1.2 Required headers
- Request header: `X-Request-Id` is **OPTIONAL**. If present, server **MUST** echo it back in response header `X-Request-Id`.
- Response header: `X-Request-Id` is **RECOMMENDED** always.
- Write endpoints (mutating operations) **MUST** support request header `Idempotency-Key` (see §2).

### 1.3 Standard Error Object (when `error` is non-empty)
```json
{
  "code": "UMK_ERR_*",
  "message": "string",
  "details": { },
  "retryable": false
}
```
Locks:
- `code` and `message` are **required**.
- `details` is **required** (may be `{}`).
- `retryable` is **required** (boolean).

### 1.4 Error Codes (locked set)
The following error codes are **locked** and must be used consistently:

| code | Typical HTTP | Meaning |
|---|---:|---|
| `UMK_ERR_VALIDATION` | 400 | Request body/params invalid |
| `UMK_ERR_NOT_FOUND` | 404 | Resource not found |
| `UMK_ERR_CONFLICT` | 409 | Conflict (including reject-on-conflict import) |
| `UMK_ERR_NOT_ENABLED` | 501 | Capability/feature not enabled (strict) |
| `UMK_ERR_FORBIDDEN` | 403 | Forbidden (path scope, auth, locked fields without approval) |
| `UMK_ERR_IO_FAILURE` | 500 | IO failure (filesystem, zip, hashing) |
| `UMK_ERR_TIMEOUT` | 504 | Timeout (optional; only if not degraded) |
| `UMK_ERR_INTERNAL` | 500 | Internal error (unexpected) |

Implementations may add additional codes, but **Gate/Runner must only rely on the locked set**.

---

## 2. Idempotency (Locked Semantics)

### 2.1 Required scope
All mutating endpoints **MUST** accept `Idempotency-Key` and guarantee idempotent behavior at least for:
- `POST /v1/policies`
- `POST /v1/projects`
- `POST /v1/projects/{project_id}/workspaces`
- `POST /v1/sources`
- `POST /v1/sources/{source_id}/ingest`
- `POST /v1/memorize`
- `POST /v1/contextpacks`
- `POST /v1/changesets`
- `POST /v1/changesets/{changeset_id}/apply`
- `POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last`
- `POST /v1/capsules/export`
- `POST /v1/capsules/import`
- `POST /v1/evaluations/*`
- (v2) `POST /v2/cache_artifacts`, `POST /v2/replay`

### 2.2 Idempotency key uniqueness rule
Server must de-duplicate by the tuple:
```
(project_id, workspace_id, operation_id, idempotency_key)
```
Where:
- `operation_id` is a stable identifier per endpoint (recommended = OpenAPI operationId).
- If request body differs for the same tuple, server must return **409 UMK_ERR_CONFLICT** with `details.conflict="IDEMPOTENCY_KEY_MISMATCH"`.

### 2.3 Idempotent response lock
For a repeated call with the same tuple and same payload, server **MUST** return an equivalent response payload:
- same `data.*_id` (e.g., project_id, workspace_id, run_id, contextpack_id)
- same `digest`/`manifest_digest` when applicable

---

## 3. Capabilities (Feature Flags) – Locked Precedence

### 3.1 `/v1/capabilities` is authoritative
- Server-reported capabilities are the **source of truth** for runtime behavior.
- Test-time environment variables (runner/scripts) may only control **assertion branching**, never server behavior.

### 3.2 Required capabilities response shape (locked subset)
`GET /v1/capabilities` must include at minimum:

```json
{
  "data": {
    "version": "string",
    "local_mode": true,
    "features": {
      "sources": {
        "ingest_supported_types": ["text"],
        "register_only_types": []
      },
      "lex_fts5": true,
      "vector_search": false,
      "hybrid_search": true,
      "llm_extractor": false,
      "rules_extractor": true,
      "graph": { "tables": false, "enabled": false },
      "temporal": { "fields": false, "enabled": false },
      "scheduler": { "enabled": false },
      "metrics": { "enabled": true },
      "activation_cache": { "enabled": false },
      "capsule": { "format_versions": ["v1_zip"] }
    }
  }
}
```

---

## 4. Locked Endpoint Contracts (DTO Locks)

This section locks DTO shapes for endpoints where OpenAPI v2 allows open objects or where earlier specs had competing vocabularies.

### 4.1 `POST /v1/search` (SearchRequest/Response locks)

#### 4.1.1 Request (`SearchRequest` locked fields)
```json
{
  "project_id": "string",
  "workspace_id": "string",
  "query": "string",
  "filters": {
    "object_types": ["chunk|item_version|card_version|entity|edge|temporal_event"],
    "kinds": ["string"],
    "scope": "string|null",
    "time": {
      "from": "ISO|null",
      "to": "ISO|null"
    }
  },
  "options": {
    "mode": "lex|hybrid|vector|deep",
    "top_k": 30,
    "include_debug": true
  }
}
```

Locks:
- `filters.object_types` must exist (may be empty = default server policy).
- `options.mode` is **strict**:
  - If `mode="vector"` and `features.vector_search=false` → 501 `UMK_ERR_NOT_ENABLED`.
  - If `mode="hybrid"` and `features.vector_search=false` → must **degrade** to lex-only and report it (see Debug locks).
- `top_k` must be 1..200 (server may cap lower but must reflect in debug).

#### 4.1.2 Response result item (locked minimum)
Each item in `data.results[]` must include:
```json
{
  "object": { "type": "chunk|item_version|card_version|...", "id": "string" },
  "score": { "final": 0.0, "lex": 0.0, "vec": 0.0, "rerank": 0.0 },
  "source_refs": [ { "source_id": "string", "chunk_id": "string", "locator": {} } ],
  "snippet": "string",
  "origin": "retrieval|graph_expand|temporal|policy_must_include"
}
```

#### 4.1.3 Debug locks (degradation)
When `options.include_debug=true`, response must include:

```json
{
  "data": {
    "debug": {
      "degraded": true,
      "degraded_reasons": [
        { "code": "VECTOR_DISABLED_FALLBACK_TO_LEX", "message": "string", "effect": "string" }
      ],
      "mode_effective": "lex|hybrid|vector|deep",
      "caps": { "vector_search": false, "graph": false, "temporal": false }
    }
  }
}
```

Locks:
- On hybrid with vector disabled, `debug.degraded=true` **and** includes reason `VECTOR_DISABLED_FALLBACK_TO_LEX`.
- On vector-only with vector disabled, request must fail 501 (no degradation).

---

### 4.2 `POST /v1/contextpacks` (ContextPack locks)

#### 4.2.1 Request (locked subset)
```json
{
  "project_id": "string",
  "workspace_id": "string",
  "task": { "mode": "coding|novel|general", "instruction": "string", "constraints": ["string"], "tooling_needed": true },
  "query": "string",
  "policy_id": "string",
  "budget": { "max_tokens": 6000 },
  "options": {
    "deep_retrieve": { "enabled": false, "max_rounds": 3 },
    "graph_expand": { "enabled": false, "hops": 1 }
  }
}
```

#### 4.2.2 Response (locked minimum)
```json
{
  "data": {
    "run_id": "string",
    "contextpack_id": "string",
    "digest": "string",
    "pack": { "sections": [ ... ] },
    "report": {
      "policy_digest": "string",
      "budget": { "max_tokens": 6000 },
      "selected": [ ... ],
      "trimmed": [ ... ],
      "degraded": false,
      "degraded_reasons": [ ... ],
      "token_estimator_version": "string"
    }
  }
}
```

Locks:
- `digest` must be deterministic for the same inputs and policy_digest.
- `report.policy_digest`, `report.selected`, `report.trimmed`, `report.budget` are mandatory.
- If `strict_never_trim` is implied by policy, and never-trim exceeds budget → 400 `UMK_ERR_CONFLICT` or 400 `UMK_ERR_VALIDATION` with details containing required/available tokens; silent trimming is forbidden.

---

### 4.3 `POST /v1/memorize` (Governance output locks)

#### 4.3.1 Request (locked subset)
```json
{
  "project_id": "string",
  "workspace_id": "string",
  "inputs": { "source_ids": ["string"], "chunk_ids": ["string"], "messages": [ {"role":"user|assistant","content":"string"} ] },
  "policy_id": "string",
  "dry_run": true,
  "async": false
}
```

#### 4.3.2 Response (locked minimum)
```json
{
  "data": {
    "run_id": "string",
    "decisions": [
      {
        "candidate": { "type":"item|card|entity|edge|temporal_event", "stable_key":"string" },
        "decision": "add|update|delete|noop",
        "reason": "string",
        "risk_level": "low|normal|high|critical",
        "requires_approval": true,
        "evidence_refs": [ { "chunk_id": "string", "weight": 1.0 } ],
        "conflicts": [ { "code":"...", "detail":"..." } ]
      }
    ]
  }
}
```

Locks:
- Every decision must include non-empty `reason`.
- Every decision must include `evidence_refs` unless `candidate.origin="system"` and `reason` explicitly states non-traceability.
- `dry_run=true` must not modify canonical state files or move “current pointers”.

---

### 4.4 `POST /v1/changesets` and `POST /v1/changesets/{id}/apply` (diff lock)

OpenAPI v2 defines `diff` as open object; this addendum **locks** it.

#### 4.4.1 Create Draft ChangeSet Request (locked)
```json
{
  "project_id": "string",
  "workspace_id": "string",
  "summary": "string",
  "diff": {
    "file_ops": [
      {
        "op": "write|delete|patch_json",
        "path": "relative/path",
        "content_text": "string (optional)",
        "content_json": { "optional": true },
        "patch": { "format":"UMK_JSON_PATCH_V1", "ops":[ ... ] }
      }
    ],
    "db_ops": [
      { "op":"note", "key":"string", "value":"string" }
    ],
    "base_state_digest": "string (optional)"
  }
}
```

Locks:
- `path` must be relative under `canonical/projects/{project_id}/workspaces/{workspace_id}/`.
- `..`, absolute path, backslash are forbidden.
- For `op=write`, one of `content_text` or `content_json` must be provided.
- `base_state_digest` if present must be enforced at apply time (concurrency gate).

#### 4.4.2 Apply Response (locked minimum)
```json
{
  "data": {
    "run_id": "string",
    "changeset_id": "string",
    "status": "applied",
    "state_digest_before": "string",
    "state_digest_after": "string"
  }
}
```

#### 4.4.3 Undo Response (locked minimum)
```json
{
  "data": {
    "run_id": "string",
    "undone_changeset_id": "string",
    "status": "applied",
    "state_digest_after": "string"
  }
}
```

---

### 4.5 Capsule DTO Unification (locked)
This resolves the “double vocabulary” issue. The canonical DTOs are:

#### 4.5.1 ExportCapsuleRequest (locked)
```json
{
  "project_id": "string",
  "workspace_id": "string",
  "format_version": "v1_zip|v2_capsule",
  "include": { "sources": true, "indexes": false, "cache": false, "replay": false },
  "security": { "signed": false, "encrypted": false }
}
```

#### 4.5.2 ExportCapsuleResponse (locked minimum)
```json
{
  "data": { "run_id": "string", "capsule_path": "string", "manifest_digest": "string" }
}
```

#### 4.5.3 ImportCapsuleRequest (locked)
```json
{
  "capsule_path": "string",
  "conflict_policy": "reject|rename|merge",
  "security": { "verify_signature": false, "decrypt": false }
}
```

#### 4.5.4 ImportCapsuleResponse (locked minimum)
```json
{
  "data": {
    "run_id": "string",
    "status": "succeeded|failed|partial",
    "conflict_policy": "reject|rename|merge",
    "id_map": { "project_id": { "old":"new" }, "workspace_id": { "old":"new" } },
    "conflicts": [ { "type":"...", "key":"...", "resolution":"..." } ],
    "stats": { "files": 0, "rows": {} },
    "warnings": []
  }
}
```

#### 4.5.5 Merge rule (locked)
- `conflict_policy="merge"` **MUST NOT** silently overwrite canonical truth files.
- The server must either:
  - Return 200 with `data.merge_proposal.changeset_id` (draft), and canonical remains unchanged; or
  - Return 409 `UMK_ERR_CONFLICT` with details telling why merge cannot proceed automatically.

This addendum mandates the **draft changeset** approach as the preferred behavior.

---

## 5. Concurrency Lock (workspace_lock) – Locked Implementation Interface

### 5.1 DDL (mandatory table)
If not already present, the following table must exist:

```sql
CREATE TABLE IF NOT EXISTS workspace_lock (
  project_id    TEXT NOT NULL,
  workspace_id  TEXT NOT NULL,
  lock_name     TEXT NOT NULL,              -- e.g. 'apply_undo'
  locked_by     TEXT,                       -- worker id or request id
  lease_until   TEXT,                       -- ISO UTC
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL,
  PRIMARY KEY(project_id, workspace_id, lock_name)
);

CREATE INDEX IF NOT EXISTS idx_workspace_lock_lease_until
  ON workspace_lock(lease_until);
```

### 5.2 Required semantics (apply/undo)
- Before executing apply/undo, server must acquire lock `(project_id, workspace_id, lock_name='apply_undo')` with a lease.
- After completion, server must release by setting `locked_by=NULL` and `lease_until=NULL`.
- If lock is held and not expired, new apply/undo attempts must fail with 409 `UMK_ERR_CONFLICT` and `details.conflict="WORKSPACE_LOCKED"`.

### 5.3 Observability (mandatory run_event)
If `run_event` table exists, apply/undo must record:
- `LOCK_ACQUIRE` and `LOCK_RELEASE` events with lock_name and lease_until.
If `run_event` does not exist, server must at minimum expose the lock row state in `ApplyChangeSetEnvelope.data.lock` and `UndoEnvelope.data.lock`:

```json
"lock": { "lock_name":"apply_undo", "locked_by": "string|null", "lease_until":"ISO|null" }
```

---

## 6. Deprecation and Compatibility (Optional but controlled)
Server MAY accept legacy field aliases for a limited compatibility window, but:
- Must normalize to the canonical DTO in processing
- Must emit `warnings[]` in response with `code="LEGACY_FIELD_ALIAS_USED"`
- Gate/Runner must only send canonical fields (never send legacy)

Locked legacy alias mapping:
- Capsule: `include_sources` → `include.sources`, `include_indexes` → `include.indexes`, `confidential` → `security`
- ChangeSet: legacy `ops` → `diff.file_ops`/`diff.db_ops` (if applicable)

---

## 7. Gate/Runners MUST enforce this addendum
A strict Gate Runner must hard-fail when:
- required envelope fields missing
- NotEnabled semantics violated
- hybrid degradation not explicitly reported
- capsule merge overwrites canonical without draft changeset audit
- workspace_lock missing or not enforced (in strict mode)

---
