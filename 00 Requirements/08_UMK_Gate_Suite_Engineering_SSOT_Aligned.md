UMK 可运行门禁脚本清单（工程化方案，SSOT 对齐版）

文档类型：Engineering Gate Suite Blueprint（可直接落地）
范围：Gate Suite 目录契约、证据产物契约、Runner 执行方式、Gate 用例分解与脚本映射、反漂移硬约束。

0. 硬约束（必须）

0.1 权威顺序（SSOT）

1) OpenAPI v2（openapi_v2.yaml）：路径、方法、operationId、HTTP 状态码、Envelope、头部（Idempotency-Key / X-Request-Id）
2) Contract Lock Addendum（UMK_Contract_Lock_Addendum_v1.0）：锁定开放 DTO 与关键语义（Capsule/ChangeSet.diff/Envelope/Error/降级规则/锁表等）
3) Acceptance & Gate Spec（07）：只引用 (1)+(2)，不定义第二套 DTO/路径
4) Gate Suite（本文件 + scripts + runner）：从 (3) 派生，不允许“自适配多版本路径/字段”

0.2 反漂移规则（必须）

- Gate/Runner 不允许“映射多版本路径/字段”；不得出现 /v1/workspaces、/v1/context/build、/v1/memory/* 等非 SSOT 路径
- 兼容期只允许服务端接受旧字段别名，且必须在响应 warnings[] 中记录 LEGACY_FIELD_ALIAS_USED；Gate/Runner 永远只发送规范字段
- Runner/脚本中的 env 仅用于“断言分支”（影响测试预期），不得试图通过 env 改变服务端真实能力；服务端真实能力以 /v1/capabilities 为准

0.3 接口 SSOT：唯一合法路径集合（Gate/Runner 只允许使用）

Meta
- GET /v1/health
- GET /v1/capabilities
- GET /v1/metrics

Projects / Workspaces
- POST /v1/projects
- POST /v1/projects/{project_id}/workspaces

Policies
- POST /v1/policies
- GET /v1/policies/{policy_id}

Sources / Chunks
- POST /v1/sources
- POST /v1/sources/{source_id}/ingest
- GET /v1/chunks

Retrieval / Governance / Runs
- POST /v1/search
- POST /v1/memorize
- GET /v1/runs/{run_id}
- GET /v1/runs/{run_id}/decisions
- POST /v1/contextpacks

ChangeSets / Undo
- POST /v1/changesets
- POST /v1/changesets/{changeset_id}/apply
- POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last

Capsules
- POST /v1/capsules/export
- POST /v1/capsules/import

Evaluations
- POST /v1/evaluations/search
- POST /v1/evaluations/contextpack
- POST /v1/evaluations/write_quality

v2 可选能力（capability 开启才执行 Gate）
- POST /v2/cache_artifacts
- GET /v2/cache_artifacts/{artifact_id}
- POST /v2/replay
- GET /v2/replay/{snapshot_id}

1. 脚本目录契约（必须）

scripts/gate/
  install_gate_suite.sh
  gate_all.sh
  gate_smoke.sh
  gate_api_contract.sh
  gate_capsule.sh
  gate_changeset.sh
  gate_retrieval.sh
  gate_contextpack.sh
  gate_governance.sh
  gate_eval.sh
  gate_security.sh
  runners/
    umk_gate_runner_strict.py
  lib/
    _http.sh
    _report.sh
    _sql.sh
    _fs.sh

说明：
- 推荐以 Runner 为主执行器（Python），shell 仅负责编排与证据归档
- shell 内若直接发 HTTP，也必须严格遵守 0.3 的路径集合与 Addendum 锁定 DTO

2. 证据产物目录契约（必须）

out/<run_ts>/
  gate_report.json
  env.json
  responses/
    <gate_id>_<step>.json
    <gate_id>_<step>.http
  fs/
    canon_tree.txt
    canon_hashes.txt
  db/
    pragmas.json
    foreign_key_check.txt
  tmp/
  logs/

规则（必须）：
- Gate 失败必须保留证据（请求/响应原文、关键文件 hash、关键 SQL 输出）；不得“重试后覆盖证据”
- 每个 Gate 输出必须可复核、可定位（含 gate_id、step、request_id、run_id/changeset_id 等关键键）

3. Runner 执行方式（推荐主路径）

3.1 Runner 位置
- scripts/gate/runners/umk_gate_runner_strict.py

3.2 Runner 运行参数（建议）
- --base-url：UMK 服务地址（例如 http://127.0.0.1:7000）
- --umk-root：本地 UMK_ROOT（用于对 canonical/capsule/db 进行证据校验）
- --out：证据输出目录 out/<run_ts>
- --strict：0/1（严格模式必须为 1，用于执行 Addendum 断言）

3.3 典型执行命令（示例）
python scripts/gate/runners/umk_gate_runner_strict.py \
  --base-url http://127.0.0.1:7000 \
  --umk-root ./UMK_ROOT \
  --out ./out/$(date +%Y%m%d_%H%M%S) \
  --strict 1

4. Gate Suite 组成（按 07 的 Gate 编号派生）

4.1 gate_smoke.sh（最小可用性）
- /v1/health 2xx
- /v1/capabilities 返回 envelope 且 data 至少包含 capabilities 键

4.2 gate_ingest.sh（Source 冻结 + Chunk 生成 + 不可变）
- POST /v1/sources 创建 source_id
- POST /v1/sources/{source_id}/ingest 产生 evidence_chunk
- DB/FS 证据：sources/<id>/raw 存在；evidence_chunk 行数 > 0；不可变触发器有效

4.3 gate_retrieval.sh（检索 + 降级可解释）
- POST /v1/search：lex 命中可复核
- hybrid 在 vector disabled 时必须 degraded=true 且 degraded_reasons[] 可判定
- vector-only 在 vector disabled 时必须 501 + UMK_ERR_NOT_ENABLED

4.4 gate_contextpack.sh（ContextPack 构建 + 预算裁剪 + digest 稳定）
- POST /v1/contextpacks 返回 run_id/contextpack_id/digest
- report 必须包含 budget/selected/trimmed/policy_digest/degraded/degraded_reasons/token_estimator_version

4.5 gate_governance.sh（memorize dry-run + decisions 可回溯）
- POST /v1/memorize（dry_run=true）产生 run + decisions
- GET /v1/runs/{run_id} 与 GET /v1/runs/{run_id}/decisions 可回溯到 source_refs

4.6 gate_changeset.sh（changeset create + apply + undo_last）
- POST /v1/changesets（diff 结构必须符合 Addendum 锁定）
- POST /v1/changesets/{changeset_id}/apply（workspace_lock 必须 acquire/release；state_digest_before/after 必须存在）
- POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last（可逆且证据完整）

4.7 gate_capsule.sh（export/import + zip-slip + merge 禁止覆盖 canonical）
- POST /v1/capsules/export：返回 capsule_path/manifest_digest
- POST /v1/capsules/import：reject/rename/merge 行为可判定；merge 必须返回合并提案（draft changeset）而非直接覆盖 canonical
- zip-slip：恶意 entry 路径必须被拒绝并记录 warnings

4.8 gate_eval.sh（评估可重复）
- /v1/evaluations/search /contextpack /write_quality：输出可判定 score 与 evidence_refs（或说明不可追溯原因）

5. shell Gate 的最小实现方法（推荐）

- gate_all.sh 依次调用 gate_smoke.sh、然后调用 Runner（或逐 gate 调 Runner 的子命令）
- 若 Runner 已覆盖全部 Gate，用 gate_all.sh 只负责：
  - 生成 out/<run_ts>
  - 记录 env.json
  - 调用 Runner
  - 汇总 gate_report.json

6. 需要的最小 fixtures（建议）

scripts/fixtures/
  coding_doc.md        # 含稳定命中词（例如 FOO_FUNC）
  novel_doc.md         # 含稳定实体/时间词/地点词
  policy_coding.json   # 最小 policy（含预算与冲突规则）
  policy_novel.json

7. 禁止项（必须）

- 禁止使用任何未列入 0.3 的 endpoint（包括 /v1/admin/init、/v1/chunks/build、/v1/jobs/enqueue 等内部/旧接口）
- 禁止 Gate/Runner 通过“映射表”兼容多版本路径来通过测试
- 禁止 Gate 脚本在失败时清理证据或覆盖证据
