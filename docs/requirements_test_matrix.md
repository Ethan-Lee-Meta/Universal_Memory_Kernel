# UMK Requirements Test Matrix (SSOT-aligned)

Scope (primary sources):
- 00_Requirements/openapi_v2.yaml
- 00_Requirements/UMK_Contract_Lock_Addendum_v1.0.md
- 00_Requirements/01_UMK_TL_ARCH_SSOT_Aligned.md
- 00_Requirements/02_UMK_Data_Model_Migrations_SSOT_Aligned.md
- 00_Requirements/03_UMK_Policy_Plugin_SSOT_Aligned.md
- 00_Requirements/04_UMK_Retrieval_ContextPack_SSOT_Aligned.md
- 00_Requirements/05_UMK_Governance_ChangeSet_SSOT_Aligned.md
- 00_Requirements/06_UMK_Capsule_Spec_SSOT_Aligned.md
- 00_Requirements/07_UMK_Acceptance_Gate_Spec_SSOT_Aligned.md
- 00_Requirements/08_UMK_Gate_Suite_Engineering_SSOT_Aligned.md

Legend:
- TC-xxx = functional test
- NEG-xxx = negative/error test
- B-xxx = boundary test

API Contract, Envelope, Idempotency:
TC-001 Envelope success shape. Req: openapi_v2 EnvelopeBase. Steps: call GET /v1/health. Expected: response has request_id, data, error (empty), meta optional.
TC-002 Error envelope shape. Req: openapi_v2 ErrorEnvelope. Steps: GET /v1/policies/unknown. Expected: request_id present, error.code/message/details present, data empty.
TC-003 Idempotency replay flag. Req: Addendum meta.idempotency_replayed. Steps: POST /v1/policies twice with same Idempotency-Key. Expected: second response has meta.idempotency_replayed=true and same payload.
NEG-001 Invalid JSON body. Req: OpenAPI 400. Steps: POST /v1/projects with malformed JSON. Expected: 400 with error.code UMK_ERR_VALIDATION or equivalent.

Auth (if enabled):
TC-010 Auth required when enabled. Req: TL arch auth flag. Steps: set UMK_AUTH_ENABLED=1, call GET /v1/health without token. Expected: 401.
TC-011 Auth success. Req: TL arch auth token. Steps: call GET /v1/health with valid token. Expected: 200.

Projects, Workspaces, Policies:
TC-020 Create project. Req: openapi_v2 CreateProjectRequest/Envelope. Steps: POST /v1/projects with name, domain, default_policy_id. Expected: project_id, created_at integer, canonical root created.
NEG-020 Project missing fields. Req: OpenAPI required fields. Steps: POST /v1/projects without default_policy_id. Expected: 400.
B-020 Project name length. Req: name maxLength. Steps: POST /v1/projects with 200-char name (ok) and 201-char (fail). Expected: 200 then 400.
TC-021 Create workspace. Req: openapi_v2 CreateWorkspaceRequest/Envelope. Steps: POST /v1/projects/{id}/workspaces with name, mode, default_policy_id. Expected: workspace_id and canonical state file.
NEG-021 Workspace invalid mode. Req: OpenAPI enum. Steps: use mode="invalid". Expected: 400.
TC-022 Policy upsert. Req: openapi_v2 UpsertPolicyRequest/Envelope. Steps: POST /v1/policies with policy_id/version/content. Expected: policy_digest deterministic, file persisted under UMK_ROOT/policies.
TC-023 Policy list/get. Req: /v1/policies list/get. Steps: GET list, GET by id. Expected: policy_digest and content match.
B-022 Policy digest determinism. Req: Policy spec canonical JSON. Steps: upsert with same content key order changed. Expected: same digest.

Sources and Ingest:
TC-030 Add source (text). Req: OpenAPI + Addendum. Steps: POST /v1/sources with project_id, workspace_id, type=text, uri, content_text. Expected: source_id, content_hash, manifest written.
NEG-030 Missing uri. Req: OpenAPI required. Steps: POST /v1/sources without uri. Expected: 400.
TC-031 Ingest sync. Req: /v1/sources/{id}/ingest. Steps: POST ingest async=false. Expected: run_id, status succeeded, chunks created, evidence_chunk rows.
NEG-031 Ingest register-only type. Req: Addendum. Steps: source type=url then ingest. Expected: 400 or explicit failure.
TC-032 Chunk immutability. Req: Data model immutable. Steps: UPDATE/DELETE evidence_chunk. Expected: failure.
B-030 Ingest overlap/max_chars. Req: OpenAPI options. Steps: max_chars=1, overlap_chars=0. Expected: chunks generated deterministically.

Chunks list:
TC-040 List chunks. Req: openapi_v2 ListChunks. Steps: GET /v1/chunks with project/workspace. Expected: pagination fields and data items.
TC-041 List chunks cursor/sort. Req: Page. Steps: limit=1, cursor=0, sort=created_at:desc. Expected: has_more/next_cursor valid.

Search:
TC-050 Lex search. Req: openapi_v2 SearchRequest/Response. Steps: POST /v1/search mode=lex. Expected: run_id, results with object/score/source_refs/snippet/origin.
TC-051 Hybrid search. Req: retrieval spec. Steps: mode=hybrid with vector enabled. Expected: lex+vec scores populated.
TC-052 Vector disabled degrade. Req: Addendum degrade semantics. Steps: disable vector, request mode=hybrid. Expected: degraded=true and mode_effective=lex.
TC-053 Deep retrieve degrade. Req: Addendum. Steps: deep enabled=false, request mode=deep. Expected: degrade reason and lex fallback.
B-050 Filters object_types empty. Req: Addendum. Steps: object_types=[]. Expected: default server policy or chunk results.
B-051 Time range filter. Req: openapi_v2 time range. Steps: from/to set; only results in range.
NEG-050 Invalid query. Req: OpenAPI query minLength. Steps: query="". Expected: 400.

ContextPack:
TC-060 Build contextpack. Req: openapi_v2 + Addendum. Steps: POST /v1/contextpacks with task, budget, options. Expected: pack, report, digest, policy_digest, selected/trimmed lists.
TC-061 Budget enforcement. Req: Addendum never-trim rule. Steps: instruction tokens exceed max_tokens. Expected: 400 UMK_ERR_VALIDATION with required/available.
TC-062 Digest determinism. Req: Addendum digest deterministic. Steps: same inputs twice. Expected: same digest.
TC-063 Degraded report. Req: Addendum degrade reasons. Steps: graph_expand enabled when graph disabled. Expected: degraded=true with reason.
B-060 Max tokens boundary. Req: budget min. Steps: max_tokens=256 and max_tokens=255. Expected: 200 then 400.

Memorize:
TC-070 Memorize dry_run. Req: openapi_v2 Memorize. Steps: POST /v1/memorize dry_run=true. Expected: decisions populated, no changeset_id.
TC-071 Memorize apply. Req: governance spec. Steps: dry_run=false. Expected: changeset created, memory_item_version inserted, links recorded.
TC-072 Decision fields. Req: OpenAPI Decision schema. Steps: memorize. Expected: candidate/type/stable_key, decision, risk_level, requires_approval, evidence_refs, conflicts, reason.
NEG-070 Missing policy_id. Req: OpenAPI required. Steps: omit policy_id. Expected: 400.
B-070 No chunk inputs. Req: governance safe behavior. Steps: inputs empty. Expected: noop decision with reason.

Runs and Decisions:
TC-080 Get run. Req: openapi_v2 GetRun. Steps: GET /v1/runs/{run_id}. Expected: run record includes input_json/output_json/error_json, policy_digest if applicable.
TC-081 List decisions. Req: openapi_v2 ListDecisions. Steps: GET /v1/runs/{run_id}/decisions. Expected: items + page pagination.

ChangeSet:
TC-090 Create draft. Req: changeset spec. Steps: POST /v1/changesets with diff file_ops/db_ops. Expected: status=draft, changeset_op rows.
TC-091 Apply changeset. Req: changeset spec + workspace_lock. Steps: apply; verify canonical file updated and applied_run_id set.
TC-092 Undo last. Req: changeset spec. Steps: undo_last. Expected: undo_record applied, canonical reverted.
NEG-090 Invalid diff. Req: validate_diff. Steps: missing file_ops/db_ops schema. Expected: 400.

Cache:
TC-100 Create cache artifact. Req: openapi_v2 CacheArtifact. Steps: POST /v2/cache_artifacts with basis. Expected: artifact stored, status active.
TC-101 Cache idempotency. Req: cache spec. Steps: same cache_key+digest. Expected: same artifact_id, no duplicates.
TC-102 Cache delete. Req: openapi_v2 DeleteCacheArtifact. Steps: DELETE. Expected: status deleted and immutable core fields enforced.
B-100 TTL boundary. Req: cache spec. Steps: ttl_seconds=1 and ttl_seconds missing. Expected: expires_at set or null.

Replay:
TC-110 Create replay snapshot (run). Req: openapi_v2 Replay. Steps: POST /v2/replay with basis type run_id. Expected: snapshot created and retrievable.
TC-111 Create replay snapshot (timestamp). Req: openapi_v2 Replay. Steps: type timestamp_ms. Expected: snapshot created.
TC-112 Replay ref integrity. Req: Gate G8-002. Steps: build contextpack + memorize, then create replay. Expected: snapshot manifest references existing records.
NEG-110 Invalid basis type. Req: OpenAPI enum. Steps: type=invalid. Expected: 400.

Capsule:
TC-120 Export capsule. Req: Capsule spec. Steps: POST /v1/capsules/export. Expected: zip produced, manifest includes required sections and hashes.
TC-121 Import capsule (reject). Req: Capsule spec. Steps: import with conflict_policy=reject where collision exists. Expected: 409 or error.
TC-122 Import capsule (rename). Req: Capsule spec. Steps: conflict_policy=rename. Expected: new ids mapped, no overwrite.
NEG-120 ZipSlip protection. Req: Gate G10. Steps: import capsule with path traversal. Expected: reject.
B-120 Capsule size limit. Req: Capsule spec limits. Steps: import over-size. Expected: reject.

Scheduler:
TC-130 Enqueue job and lease. Req: Scheduler spec. Steps: insert job, lease, attempt. Expected: status transitions and job_attempt recorded.
TC-131 Retry and dead-letter. Req: Scheduler spec. Steps: forced failure until max retries. Expected: dead or failed state.
B-130 Idempotent enqueue. Req: Scheduler spec. Steps: same type + idempotency_key. Expected: single job.

Eval and Observability:
TC-140 Eval write_quality. Req: Eval spec. Steps: POST /v1/evaluations/write_quality. Expected: eval_result stored.
TC-141 Eval contextpack. Req: Eval spec. Steps: POST /v1/evaluations/contextpack. Expected: eval_result stored and linked.
TC-142 Metrics endpoint. Req: openapi_v2 /v1/metrics. Steps: GET. Expected: counters/gauges/histograms present.
TC-143 Structured logging. Req: TL arch logging. Steps: run search/memorize. Expected: logs contain request_id and run_id.

Data Model and Migrations:
TC-150 DB pragmas. Req: Data model spec. Steps: PRAGMA journal_mode/foreign_keys. Expected: WAL + FK=1.
TC-151 Required tables exist. Req: data model list. Steps: query sqlite_master for key tables. Expected: present.
TC-152 FTS tables. Req: data model FTS. Steps: query sqlite_master for fts_* and run lex search. Expected: FTS available and returns results.
TC-153 Foreign key integrity. Req: data model spec. Steps: PRAGMA foreign_key_check. Expected: no violations.

Gate Suite Evidence:
TC-160 Gate evidence bundle. Req: Gate suite engineering. Steps: run strict runner with out-dir out/<ts>. Expected: gate_report.json, responses/, db/, fs/, tmp/ present.
