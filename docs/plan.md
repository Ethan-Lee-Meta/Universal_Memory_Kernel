全局约束与执行方式（适用于所有步骤）
统一交付与验收产物

每一步完成后必须产出一个“证据包”（Evidence Bundle）：

out/<UTC_TS>/gate_report.json

out/<UTC_TS>/responses/（请求/响应原文）

out/<UTC_TS>/db/（pragma、必要 SQL 输出）

out/<UTC_TS>/fs/（关键文件 hash 快照）

out/<UTC_TS>/tmp/

主验收命令（推荐）

用 strict runner 产生完整证据并输出 gate_report：

python scripts/gate/runners/umk_gate_runner_strict.py \
  --base-url http://127.0.0.1:7000 \
  --umk-root /absolute/path/to/UMK_ROOT \
  --out-dir out/$(date -u +"%Y%m%dT%H%M%SZ") \
  --strict \
  --continue-on-fail


说明：--continue-on-fail 用于“阶段性验收”（允许后续未实现的 Gate FAIL，但你要求本阶段的 Gate 必须 PASS，并在报告中可核验）。最终版本验收时去掉该参数并要求全 PASS。

阶段性验收的“判定方法”（通用）

每一步规定“必须 PASS 的 Gate 列表”。执行 runner 后，用以下方式核验（示例：要求 G0、G1 PASS）：

python - <<'PY'
import json,sys,glob,os
out_dir = sorted(glob.glob("out/*"))[-1]
rep = json.load(open(os.path.join(out_dir,"gate_report.json"),"r",encoding="utf-8"))
need = {"G0-001","G1-001"}
got = {r["gate_id"]:r["status"] for r in rep.get("results",[])}
missing = [g for g in need if got.get(g)!="PASS"]
print("OUT_DIR=",out_dir)
print("MISSING_OR_FAIL=",missing)
sys.exit(1 if missing else 0)
PY

开发计划与分步验收
Step 0 — 工程骨架与运行闭环（能跑起来、能出证据）
目标

服务进程可启动（哪怕只有 /v1/health）

Gate runner 能运行并输出证据目录

UMK_ROOT 目录契约可用

核心开发工作

建立 repo 基础结构：app/（服务）、scripts/gate/runners/（runner）、artifacts/

配置 UMK_ROOT（服务端与 runner 必须一致）

实现最小 /v1/health 返回 envelope（request_id/data/error）

验收方法（必须）

启动服务后跑 strict runner，要求：

G0 中 health 通过（至少能返回 envelope 形状）

证据包必须生成：gate_report.json 与 responses

本步必须 PASS

G0-001（至少 health/envelope 基础通过；capabilities/DB 可先 FAIL，允许）

Step 1 — SSOT 契约落地（OpenAPI v2 + Addendum 进入开发工作流）
目标

开发过程对外契约不漂移：OpenAPI v2 与 Addendum 成为“唯一可变更入口”

服务端错误码、Envelope 形状、关键 DTO（Capsule/ChangeSet.diff）被锁定并可测

核心开发工作

把 openapi_v2.yaml 纳入仓库并作为 CI/本地门禁输入

将 Addendum 的锁定结构落实为服务端 schema / 校验器（Pydantic/JSONSchema 均可）

建立“契约变更流程”：先改 OpenAPI，再改实现，再改 Gate（禁止反向）

验收方法（必须）

OpenAPI 校验（本地/CI 任一即可）：保证 YAML 合法、ref 可解析

用 strict runner 触发并观察：所有返回都有 request_id/data/error 三键；错误时 data 为空、成功时 error 为空

本步必须 PASS

G0-001（health+capabilities 至少返回 envelope 形状；capabilities 可以先返回 features 默认值）

Step 2 — 数据层与目录契约（SQLite/WAL/FK + 不可变证据 + workspace_lock）
目标

SQLite 以 WAL 模式运行、外键打开

evidence_chunk 等不可变表具备 UPDATE/DELETE 拒绝能力

workspace_lock 表存在并具备 lease 字段（为后续 apply/undo 闭合）

核心开发工作

实现迁移系统（Alembic 或自研迁移）

创建核心表：project/workspace/policy/source/evidence_chunk/run/decision/changeset/workspace_lock 等

建立不可变触发器（evidence_chunk 等）

DB pragmas：WAL + FK ON

验收方法（必须）

strict runner G0 会检查 WAL/FK

strict runner G1 会尝试 UPDATE/DELETE evidence_chunk，必须失败

本步必须 PASS

G0-001（含 DB pragmas 检查）

G1-001（immutability 检查通过的前提是 ingest/chunk 已具备最小实现；若未做 ingest，则先只要求 G0 PASS，G1 延后）

Step 3 — 项目/工作区/策略（Projects/Workspaces/Policies + canonical 初始化）
目标

支持创建 policy、project、workspace

创建 workspace 时必须生成 canonical 状态文件：

UMK_ROOT/canonical/projects/{project_id}/workspaces/{workspace_id}/state/current_state.json

核心开发工作

实现：

POST /v1/policies

POST /v1/projects

POST /v1/projects/{project_id}/workspaces

canonical 初始化与目录落盘

验收方法（必须）

strict runner G0 会创建 policy/project/workspace，并检查 canonical state 文件存在

本步必须 PASS

G0-001

Step 4 — Source 与 Ingest（冻结 source + 证据切块 + chunks 列表）
目标

POST /v1/sources 写入 source，并在 UMK_ROOT/sources/{source_id}/manifest.json 冻结

POST /v1/sources/{source_id}/ingest（sync）生成 chunks

GET /v1/chunks 可按 project/workspace/source 过滤返回

核心开发工作

chunk 切分（max_chars/overlap/language_hint）

evidence_chunk 的 token_estimate（允许先用近似估算，但必须确定性）

chunks 查询分页与过滤

验收方法（必须）

strict runner G1：

创建 source

sync ingest

验证冻结目录与 manifest

拉 chunks，要求非空

验证 evidence_chunk 不可变

本步必须 PASS

G0-001

G1-001

Step 5 — Retrieval（lex / hybrid / vector + 降级语义 + workspace 隔离）
目标

POST /v1/search 支持 mode=lex/hybrid/vector

vector 未启用时：

vector-only 必须 501 + UMK_ERR_NOT_ENABLED

hybrid 必须 degrade（debug.degraded=true + reason=VECTOR_DISABLED_FALLBACK_TO_LEX）

workspace 隔离：novel workspace 不得命中 coding 的 chunks

核心开发工作

lex 检索：倒排/FTS5 均可

vector 检索：可先 feature flag 关闭；但降级语义必须正确

hybrid：lex +（vector 可选）融合或降级报告

debug 字段结构与 include_debug=true 行为

验收方法（必须）

strict runner G2 覆盖隔离与降级/NotEnabled

本步必须 PASS

G2-001（runner 中对应 G2-001 的 PASS）

Step 6 — ContextPack Builder（预算、裁剪理由、digest 确定性）
目标

POST /v1/contextpacks 构建 ContextPack

响应包含：run_id/contextpack_id/digest/report

digest 必须确定性：相同输入 → digest 不变

预算不足时必须失败（validation 或 conflict，但需稳定错误码策略）

核心开发工作

ContextPack 结构与 report（policy_digest、budget、selected、trimmed、degraded、token_estimator_version）

token 估算器版本号与确定性估算

裁剪顺序与原因记录（trimmed 条目必须可追溯）

验收方法（必须）

strict runner G3：

两次构建 digest 一致

report 必备字段齐全

超预算请求必须失败且错误码符合约束

本步必须 PASS

G3-001

Step 7 — Governance / Memorize（dry_run 决策链 + evidence_refs）
目标

POST /v1/memorize 在 dry_run=true 时：

不修改 canonical

返回 run_id + decisions（每条 decision 必须有 reason，且非 system-origin 时必须有 evidence_refs）

GET /v1/runs/{run_id} 与 GET /v1/runs/{run_id}/decisions 可回溯

核心开发工作

run、decision、run_event（可选）写入 DB

决策器：extract→match→decide（可简化，但证据链必须成立）

dry_run 严格不落 canonical

验收方法（必须）

strict runner G4：

dry_run 前后 canonical 文件 hash 不变

decisions 非空且结构合规

本步必须 PASS

G4-001

Step 8 — ChangeSet + Apply/Undo（diff 锁定结构 + workspace_lock + 审计）
目标

POST /v1/changesets 接受 锁定版 diff（file_ops/db_ops/base_state_digest）

POST /v1/changesets/{id}/apply：

修改 canonical

严格路径校验（禁 .. / 绝对 / 反斜杠）

获取并释放 workspace_lock（apply_undo）

POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last 恢复 canonical

核心开发工作

diff 执行器（write/delete/patch_json）

workspace_lock lease acquire/release

run_event 记录 LOCK_ACQUIRE/LOCK_RELEASE（建议实现；strict runner 会查）

undo 栈与 last changeset 记录

验收方法（必须）

strict runner G5：

apply 改变 canonical，undo 恢复

strict 检查 workspace_lock 表存在且有行

若 run_event 表存在，必须有 LOCK_ACQUIRE/LOCK_RELEASE

非法 path apply 必须失败（并有正确 error.code）

本步必须 PASS

G5-001

Step 9 — Capsule Export/Import（manifest/hash + 冲突策略 + merge 非覆盖）
目标

POST /v1/capsules/export 生成 zip capsule：

含 manifest.json

entries hash 校验一致

POST /v1/capsules/import：

reject：必须 409 + UMK_ERR_CONFLICT

rename：必须成功并返回 id_map

merge：不得直接改 canonical；必须返回 merge_proposal.changeset_id 或 409 conflict

核心开发工作

capsule 打包：canonical/sources/indexes（按 include）

manifest 与 sha256 entries

import 冲突检测（project/workspace 名称/ID 冲突）

merge 只产“合并提案”（draft changeset），不直接落 canonical

验收方法（必须）

strict runner G6：

校验 manifest 与 entries hash

reject/rename/merge 行为符合要求

merge 不允许直接修改 canonical

本步必须 PASS

G6-001

Step 10 — Scheduler（异步 ingest，能力开关驱动）
目标

当 capabilities.scheduler=true 时：

ingest async 返回 status=queued 且返回 job_id

当 scheduler=false 时：

允许直接同步完成或 queued 但不要求 job_id（但不得违背 envelope/错误码规则）

核心开发工作

job_queue + lease（BEGIN IMMEDIATE 原子抢占）

retry/backoff/dead-letter（可先最小实现，但 lease 与 queued/job_id 必须）

验收方法（必须）

strict runner G7：

scheduler 开启时 queued 必须有 job_id

本步必须 PASS

G7-001（当 scheduler 能力开启时必须 PASS；若能力关闭，runner 仍会 PASS 但不会强求 job_id）

Step 11 — Cache/Replay（可选能力，按 capabilities 激活）
目标

当 capabilities.activation_cache=true 时：

/v2/cache_artifacts 创建 artifact

/v2/replay 基于 run_id 创建 snapshot 并可 GET

当能力关闭时：Gate 必须 SKIP（不是 FAIL）

核心开发工作

cache_artifacts 表与 TTL/失效策略

replay snapshot 的引用完整性校验

验收方法（必须）

strict runner G8：

capability off → SKIP

capability on → PASS

本步必须 PASS

G8-001（或 SKIP 合规）

Step 12 — Evaluations + Observability（评估与指标）
目标

POST /v1/evaluations/contextpack 返回至少 constraint_coverage/noise_ratio（strict 要求）

POST /v1/evaluations/write_quality 返回可用评估结构

GET /v1/metrics（capabilities.metrics=true 时必须可用）

核心开发工作

evaluation 计算（可以先启发式，但字段必须稳定）

metrics 输出（Prometheus text 或 JSON，但要与 OpenAPI 定义一致）

验收方法（必须）

strict runner G9 覆盖评估字段与 metrics 可用性

本步必须 PASS

G9-001

Step 13 — Security & Robustness（最低安全与健壮性线）
目标

重复 undo 不得 5xx（允许 4xx/2xx，必须 envelope 合规）

ZipSlip/path traversal 等防护到位（尤其是 import/apply）

核心开发工作

路径规范化与拒绝策略统一（apply 与 import 共用）

失败恢复：异常时 lease 释放或到期机制可追溯（warnings 或 run_event）

幂等归并（Idempotency-Key）持久化去重（建议覆盖 changeset/apply/memorize）

验收方法（必须）

strict runner G10：undo 两次不 5xx

另外建议加一条专项：导入包含 ../ 的 zip 必须失败（你若已实现可把它加入 runner 或 gate suite）

本步必须 PASS

G10-001

最终出厂验收（Release Gate）

当你认为“完整功能版”已实现时，执行一次最终验收（不允许 continue-on-fail）：

python scripts/gate/runners/umk_gate_runner_strict.py \
  --base-url http://127.0.0.1:7000 \
  --umk-root /absolute/path/to/UMK_ROOT \
  --out-dir out/$(date -u +"%Y%m%dT%H%M%SZ") \
  --strict


判定标准：gate_report.json 中所有 GateResult 都为 PASS（允许能力关闭导致的 SKIP 仅限可选 Gate，如 G8）。

建议的执行节奏（不含时间承诺，仅含依赖顺序）

先实现能让 G0 → G3 连续 PASS（基础设施 + ingest + retrieval + contextpack）

再实现治理闭环 G4 → G6（memorize dry_run + changeset apply/undo + capsule）

最后实现可选能力与“外部可观测性” G7 → G10