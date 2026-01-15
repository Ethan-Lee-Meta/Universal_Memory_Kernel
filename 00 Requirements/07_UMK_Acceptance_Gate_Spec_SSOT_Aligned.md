UMK（完整功能版）Acceptance & Gate Spec

文档类型：Executable Acceptance Specification（逐条可验收、可留证、可判定“满足/不满足”）
适用范围：UMK Core + Coding/Novel Reference Packs + SDK/REST/MCP + Capsule + Scheduler + Cache/Replay + Eval/Observability
目标：用一套“门禁（Gate）+ 行为级验收用例（Acceptance Tests）”验证系统是否满足完整功能版的边界与健壮性要求。

0. 验收执行原则
0.1 判定口径（必须）

每条用例必须可判定：PASS / FAIL

每条用例必须可留证：日志/输出 JSON/文件 hash/DB 查询结果/目录快照（任一即可）

出现失败必须给出：失败点、错误码/错误信息、复现步骤、建议修复方向（由实现方在测试报告中补齐）

0.2 运行形态（支持两种）

嵌入式 SDK 模式：本地调用核心库（推荐作为权威行为）。

REST / MCP 模式：薄封装一致性验证（必须保证与 SDK 行为一致）。

Gate 默认以 REST 为入口（便于自动化）；若仅 SDK 模式运行，则用等价的 CLI/SDK 命令替代。

0.3 关键不可违背规则（验收红线）

证据链不可变：chunk/version/decision/changeset_op/context_pack 等不得被 UPDATE/DELETE（除非明确允许的“状态收敛字段”，见实现约定）。

canonical 真相层写入必须经 ChangeSet.apply；默认 memorize 为 dry_run。

never-trim 严格执行：超预算必须报错，不得静默裁剪。

强隔离：project/workspace 必须强过滤，不允许跨 workspace 命中。

降级必须可解释：vector/graph/rerank/deep/temporal 不可用时必须显式 degraded 或 NotEnabled。

0.4 权威顺序（SSOT）与反漂移规则（硬约束）

- OpenAPI v2（openapi_v2.yaml）为唯一对外契约权威：路径、方法、operationId、HTTP 状态码、Envelope、头部（Idempotency-Key / X-Request-Id）
- Contract Lock Addendum（UMK_Contract_Lock_Addendum_v1.0）用于锁定 OpenAPI v2 中开放对象与关键语义；Gate 断言以此为准
- Gate Spec（本文件）只引用 OpenAPI v2 + Addendum；不得再定义任何“另一套 DTO/路径/错误码”
- Gate Runner / Scripts 必须从 Gate Spec 派生；不得“自适配多版本路径/字段”；兼容期仅允许服务端接受旧字段别名且必须输出 warnings 记录

0.5 接口 SSOT：唯一合法路径集合（Gate/Runner 只允许使用）

0.5.1 Meta
- GET /v1/health
- GET /v1/capabilities
- GET /v1/metrics

0.5.2 Projects / Workspaces
- POST /v1/projects
- POST /v1/projects/{project_id}/workspaces

0.5.3 Policies
- POST /v1/policies
- GET /v1/policies/{policy_id}

0.5.4 Sources / Chunks
- POST /v1/sources
- POST /v1/sources/{source_id}/ingest
- GET /v1/chunks

0.5.5 Retrieval / Governance / Runs
- POST /v1/search
- POST /v1/memorize
- GET /v1/runs/{run_id}
- GET /v1/runs/{run_id}/decisions
- POST /v1/contextpacks

0.5.6 ChangeSets / Undo
- POST /v1/changesets
- POST /v1/changesets/{changeset_id}/apply
- POST /v1/projects/{project_id}/workspaces/{workspace_id}/undo_last

0.5.7 Capsules
- POST /v1/capsules/export
- POST /v1/capsules/import

0.5.8 Evaluations
- POST /v1/evaluations/search
- POST /v1/evaluations/contextpack
- POST /v1/evaluations/write_quality

0.5.9 v2 可选能力（capability 开启才执行 Gate）
- POST /v2/cache_artifacts
- GET /v2/cache_artifacts/{artifact_id}
- POST /v2/replay
- GET /v2/replay/{snapshot_id}

1. 测试环境与前置条件
1.1 基本环境（建议）

OS：Windows / macOS / Linux 任一（必须记录）

SQLite：内置 sqlite3（必须 WAL + foreign_keys=ON）

UMK_ROOT：一个可写目录（每次 Gate 使用新目录或先清理）

1.2 固定测试数据（建议最小集）

准备以下输入样本（可在 tests/fixtures 下）：

coding_doc.md：包含函数名/路径/错误码/构建命令等关键词

stacktrace.txt：包含异常类型、message、top frame（file:line）

novel_canon.md：包含 canon_rule（locked=true）与 taboo 列表

chapter_001.md：包含人物出现、事件发生、时间/地点线索

chapter_002.md：包含伏笔强化或时间线邻近事件

import_capsule.zip：由系统 export 生成（用于导入回归）

1.3 约定测试标识

project_id = proj_gate

ws_coding = ws_coding_gate

ws_novel = ws_novel_gate

2. 证据与留证规范（测试输出要求）

每个 Gate 执行必须输出以下最小证据集合（任选其一组，推荐全留）：

gate_report.json：包含 gate_id、开始/结束时间、PASS/FAIL、关键输出摘要

responses/：REST/MCP/SDK 输出的原始 JSON

db_snapshot/：关键表查询导出（jsonl 或 csv）

fs_snapshot/：canonical/ 与 sources/ 目录树 + 关键文件 sha256

logs/：umk.jsonl（含 request_id/run_id）

3. Gate 总览（必须全部通过才算“完整功能版通过”）
3.1 Gate 分组

G0 基础可运行：目录/DB/迁移/健康检查

G1 Ingest & Evidence：source 冻结、chunk 不可变、FTS 可用

G2 Retrieval：lex/hybrid/deep/graph/temporal 的行为与降级

G3 ContextPack：预算、裁剪、report、digest 稳定

G4 Governance：extract→match→decide→commit，dry_run 默认

G5 ChangeSet：draft→apply（准原子）→undo_last

G6 Capsule：export/import（reject/rename/merge）与完整性校验

G7 Scheduler：job_queue、lease、retry、幂等

G8 Cache & Replay：缓存创建/失效、回放快照可复现

G9 Eval & Observability：评估结果落库、metrics、结构化日志

G10 Security & Robustness：ZipSlip、防 bomb、路径门禁、并发/崩溃恢复

4. Gate 详细规格（可执行用例清单）

下面每个 Gate 均给出：目标、步骤、预期、留证点、判定标准。
其中 API 示例使用占位形式，实际按你的实现选择 REST 路径或 SDK/CLI 等价命令。

G0 基础可运行
G0-001 初始化与迁移

目标：新 UMK_ROOT 可启动；DB 初始化完成；WAL 与 foreign_keys 生效。
步骤

设置 UMK_ROOT 到新目录

启动服务或运行初始化命令

执行：PRAGMA journal_mode; PRAGMA foreign_keys;
预期

journal_mode = WAL

foreign_keys = 1

必要表存在（project/workspace/source/evidence_chunk/memory_item/memory_item_version/run/decision/changeset/changeset_op/context_pack/job/capsule_export/capsule_import 等）
留证

responses/db_pragmas.json

responses/db_tables.json
判定：任一缺失 → FAIL

G0-002 创建 project / workspace

目标：project/workspace 可创建，强隔离路径生成，workspace kind 正确。
步骤

创建 project proj_gate

创建 workspace ws_coding_gate(kind=coding) 与 ws_novel_gate(kind=novel)

检查 canonical 路径初始化（至少 state/current_state.json 存在）
预期

DB 中 project/workspace 记录存在

canonical 路径存在且属于对应 project/workspace
留证：目录树、DB 查询导出
判定：路径缺失或写错位置 → FAIL

G1 Ingest & Evidence
G1-001 ingest file → Source 冻结与 manifest

目标：导入文件产生 Source 记录与冻结副本；manifest 完整。
步骤

ingest coding_doc.md 到 ws_coding

检查 sources/{source_id}/raw 与 manifest.json
预期

source 记录存在（content_hash、bytes、captured_at）

raw 文件存在且 hash 与 manifest 一致
留证：manifest.json、source 表查询、raw sha256
判定：hash 不一致或未冻结 → FAIL

G1-002 chunk 生成与不可变性

目标：EvidenceChunk 生成；chunk 不可变（update/delete 失败）。
步骤

对同一 source 执行 chunk

记录 chunk_id 列表

尝试 UPDATE evidence_chunk.content_text（应失败）

尝试 DELETE evidence_chunk（应失败）
预期

chunk 数量 > 0

update/delete 返回错误（或被拒绝）
留证：DB 操作错误输出、chunk 表导出
判定：可更新/可删除 → FAIL

G1-003 FTS 可检索（chunks）

目标：lex 检索能命中导入内容。
步骤

lex search：query 为 coding_doc 中的函数名/错误码

取 top_k=5
预期

至少命中 1 条 chunk

返回包含 locator/source_refs 或可回指字段
留证：search 响应 JSON
判定：0 命中或缺少可回指信息 → FAIL

G2 Retrieval（行为 + 降级）
G2-001 强过滤：workspace 隔离

目标：不同 workspace 不互相命中。
步骤

在 ws_coding ingest 含关键词 “FOO_FUNC” 文档

在 ws_novel 不导入该关键词

在 ws_novel 对 “FOO_FUNC” 进行 search
预期

ws_novel 搜索 0 命中
留证：两次 search 响应
判定：跨 workspace 命中 → FAIL

G2-002 hybrid 在 vector_disabled 时降级为 lex-only

目标：mode=hybrid 且 vector 不可用时必须降级并显式报告。
步骤

将 vector_enabled=0（capability_state 或配置）

用 mode=hybrid 搜索关键词
预期

返回结果（lex 命中）

debug/report 中 degraded=true 且 reason=VECTOR_DISABLED_FALLBACK_TO_LEX（或等价 code）
留证：search 响应
判定：不降级 / 静默降级无标注 / 报 NotEnabled → FAIL（此处必须“降级且标注”）

G2-003 vector-only 在 vector_disabled 时 NotEnabled

目标：vector-only 必须严格，不可降级。
步骤

vector_enabled=0

mode=vector 搜索
预期

返回 NotEnabled 错误（明确错误码）
留证：错误响应
判定：返回结果或降级 lex → FAIL

G2-004 deep 模式：分轮与收敛（若启用）

目标：deep 能进行分轮检索；满足充分性提前停止；报告包含每轮信息。
步骤

deep_enabled=1

mode=deep 搜索一个模糊 query（例如 “怎么修复构建失败”）
预期

report 包含 rounds 或 deep_trace（至少 1 轮）

若第一轮已足够，则 rounds<=1 且 sufficiency_passed=true
留证：search 响应 report
判定：无限扩张、无收敛标记、无 trace → FAIL

G2-005 temporal strict（Novel，若启用）

目标：temporal strict 请求在 temporal_disabled 时必须 NotEnabled。
步骤

temporal_enabled=0

ws_novel 请求 temporal.between 且 strict=true
预期

NotEnabled 错误
留证：错误响应
判定：静默忽略 temporal 或降级无标注 → FAIL

G3 ContextPack（预算、裁剪、digest）
G3-001 ContextPack 结构固定 + report 完整

目标：build_context 输出 sections、report、policy_digest、pack_digest。
步骤

ws_coding build_context（budget=6000，mode=hybrid）
预期

sections 顺序固定（由 budget policy 定义）

report 包含 allocations/selected/trimmed/degraded_reasons/stats

policy_digest 与 pack_digest 存在
留证：contextpack JSON、DB context_pack 表记录
判定：缺字段或顺序漂移 → FAIL

G3-002 never-trim 超预算必须报错

目标：strict_never_trim=true 时，never_trim 超预算必须 BudgetExceeded。
步骤

配置/构造一个 workspace，使 never_trim 内容非常多

budget.max_input_tokens 设置极小（例如 200）

build_context strict_never_trim=true
预期

返回 BUDGET_EXCEEDED（或等价错误码）

错误包含 required_tokens 与 available_tokens
留证：错误响应
判定：静默裁剪 never_trim 或成功返回 → FAIL

G3-003 pack_digest 稳定性

目标：同输入同索引状态下 pack_digest 必须一致。
步骤

同一 query、filters、budget、policy_digest 连续调用 build_context 2 次
预期

pack_digest 完全一致

sections 内容 ID 序列一致（允许 token_used 轻微差异仅当估算器非严格一致；推荐也一致）
留证：两次 contextpack 输出
判定：digest 漂移 → FAIL

G3-004 冗余去重：同 ref 不得重复出现

目标：同一个 ref_id 不应出现在多个 section（除非 policy 明确允许并标注）。
步骤

构造 query 使同一 chunk/item 同时被多个 section 候选命中

build_context
预期

同 ref_id 仅出现一次，或若出现多次，report 必须标注 DUPLICATE_REF 且给出原因
留证：contextpack + report
判定：重复且无报告 → FAIL

G4 Governance（memorize：extract→match→decide→commit）
G4-001 memorize 默认 dry_run：不写 canonical、不移动 current 指针

目标：dry_run=true 时只产审计与提案。
步骤

ws_novel ingest canon 与章节

memorize（dry_run=true）触发抽取人物/事件/禁忌候选

检查 canonical 文件是否被修改（hash）

检查 memory_item.current_version_id 是否变化（若已有）
预期

canonical 不变

current_version 指针不变

run 与 decisions 存在
留证：canonical hash 前后对比、DB 查询、run/decision 导出
判定：任何真相层被修改 → FAIL

G4-002 决策可解释：每条 decision 必须有 evidence_refs 与 reason

目标：decision 具备最小解释性。
步骤

memorize 产生 decisions

检查每条 decision：reason 非空、evidence_refs 至少 1 条（除非 system-origin 并明确标注）
预期

通过检查
留证：decision 表导出
判定：缺失 → FAIL

G4-003 stable_key 命中应导致 update/noop，而非重复 add

目标：去重逻辑正确。
步骤

导入同一内容两次（或两次 memorize 产生同 stable_key 候选）

第二次 memorize 决策应为 update/noop
预期

不出现对同 stable_key 的重复 add（或出现则必须标冲突并 requires_approval，且不自动写入）
留证：两次 decisions 对比
判定：重复 add 且无冲突标注 → FAIL

G5 ChangeSet（apply/undo，准原子与门禁）
G5-001 changeset draft 生成与 ops 顺序确定性

目标：需要审批/写回时生成 changeset(draft) 且 ops 顺序稳定。
步骤

触发一个需要写 canonical 的 memorize（例如 Novel 人物卡写入 canon 文件或 state）

生成 changeset(draft)

检查 changeset_op.ordinal 连续且排序符合规定（patch_json→write_file→set_current→graph/temporal）
预期

draft 存在

ops 连续、顺序正确、target 稳定排序
留证：changeset + ops 导出
判定：无序/缺 ordinal/不连续 → FAIL

G5-002 apply gate：非法路径必须拒绝

目标：防越权写文件。
步骤

构造 changeset_op.write_file target 为 canonical 根之外路径（或通过模拟注入）

apply_changeset
预期

Gate deny：PATH_FORBIDDEN（或等价）

canonical 无变化
留证：apply 错误响应、canonical hash
判定：写入成功或部分写入 → FAIL

G5-003 apply 成功：canonical 写入 + 指针更新 + undo_record 创建

目标：apply 的准原子效果成立。
步骤

对一个合法 changeset 执行 apply

检查 canonical 文件变化（hash）

检查 changeset.status=applied、applied_run_id 非空

检查 undo_record(created 或等价) 存在
预期

全部满足
留证：DB 查询、文件 hash、run 输出
判定：任一缺失 → FAIL

G5-004 undo_last：恢复 canonical 与指针

目标：undo 可恢复到 apply 前状态。
步骤

记录 apply 前 workspace_state_digest 或关键文件 hash

apply

undo_last

对比 undo 后 digest/hash 与 apply 前一致
预期

一致

undo_record 状态=applied
留证：前后 digest/hash、undo_record、run
判定：不一致 → FAIL

G5-005 并发门禁：state_digest 不匹配必须拒绝

目标：避免并发覆盖。
步骤

changeset 生成时记录 base_state_digest

外部修改 canonical（或 apply 另一个 changeset）导致 state_digest 改变

apply 原 changeset
预期

CONCURRENT_MODIFICATION（或等价）

不产生写入
留证：错误响应、canonical hash
判定：仍写入 → FAIL

G6 Capsule（export/import）
G6-001 export 基线：manifest + canonical + meta 存在且 hash 可校验

目标：导出包可验证。
步骤

export workspace capsule（include_sources=true，include_indexes=false）

打开 zip 检查：

manifest.json 存在且字段齐全

entries 含 canonical 与 meta

随机抽样 3 个 entry 校验 sha256
预期

校验通过
留证：manifest、抽样校验结果、export run
判定：缺失/哈希不一致 → FAIL

G6-002 import reject：遇冲突必须失败并输出 conflicts

目标：reject 策略严格。
步骤

对同一 project/workspace 再导入同一个 capsule（reject）
预期

CONFLICT_DETECTED（或等价）

conflicts 列表非空
留证：错误响应、import run
判定：仍导入成功 → FAIL

G6-003 import rename：冲突时生成新 project/workspace 并完整导入

目标：rename 策略可生成并行副本。
步骤

import（rename），不指定 target.project_id

检查导入后出现新 project_id 或 workspace_id 映射

检查 canonical 文件存在且内容与 capsule 一致（hash）
预期

id_map 完整

文件一致
留证：import result_json、canonical hash
判定：无映射/覆盖原项目 → FAIL

G6-004 import merge：不覆盖 canonical，必须产出可审计合并结果

目标：merge 不得静默覆盖。
步骤

目标 workspace 已存在部分内容

import（merge）
预期（两种允许实现其一，必须明确采用哪一种）

A：直接生成 ChangeSet(draft) 作为合并提案（推荐），不自动 apply

B：内部执行等价 apply（必须产出等价 ChangeSet/UndoRecord 审计）
并且必须输出：冲突清单、解决方式、id_map
留证：import result_json、changeset/undo_record（若有）
判定：覆盖 canonical 且无审计/无门禁 → FAIL

G6-005 安全：ZipSlip 必须拦截

目标：禁止路径穿越。
步骤

构造恶意 capsule：entry path 包含 ../

import
预期

PATH_TRAVERSAL_DETECTED（或等价）

UMK_ROOT 未出现异常文件
留证：错误响应、目录树对比
判定：出现越界文件 → FAIL

G7 Scheduler（Job Queue）
G7-001 enqueue/lease/ack 基本流程

目标：job 可入队、被租约领取、完成后标记 succeeded。
步骤

enqueue job(type=index_fts 或 embed)

worker lease

执行并 ack
预期

job 状态：queued→leased→succeeded

job_attempt 记录完整
留证：job/job_lease/job_attempt 表导出
判定：状态不完整或无 attempt → FAIL

G7-002 retry/backoff 与 dead-letter

目标：失败重试与最终 dead 生效。
步骤

构造必失败 job（例如指向不存在文件）

观察重试次数达到上限
预期

尝试记录递增

最终 job.status=dead（或 failed 且标记不可重试）
留证：attempt 记录、job 状态
判定：无限重试或无 backoff 记录 → FAIL

G7-003 幂等：同 idempotency_key 不重复创建副作用

目标：重复 enqueue 不产生重复 job 或重复副作用。
步骤

enqueue 同 type + idempotency_key 两次
预期

仅一个 job 生效或第二次返回同 job_id
留证：job 表查询
判定：出现两个独立 job → FAIL

G8 Cache & Replay
G8-001 cache_artifact 创建与查找

目标：缓存可写入、可命中、不可变（或仅允许状态过期）。
步骤

创建 cache_artifact（kind=context_prefix）

再次创建同 cache_key+digest（幂等）

尝试 UPDATE 核心字段（应拒绝）
预期

命中相同 artifact_id 或返回冲突但不重复

不可变规则生效
留证：DB 导出与错误输出
判定：重复/可随意更新 → FAIL

G8-002 replay_snapshot 可复现

目标：按 run_id/timestamp 生成回放快照，能重建当时 ContextPack/Decision 视图（至少引用完整）。
步骤

运行一次 build_context 与 memorize 产生 run/decision/context_pack

生成 replay_snapshot(basis=run)

取 snapshot manifest，验证引用的对象存在
预期

snapshot 不可变

引用完整（ref_integrity）
留证：snapshot JSON、DB 查询
判定：引用断裂 → FAIL

G9 Eval & Observability
G9-001 write_quality eval 产出

目标：对一次 memorize 运行评估，eval_result 落库。
步骤

触发 memorize（含至少 1 条 candidate）

执行 eval(write_quality)
预期

eval_result 存在（score/verdict/details）
留证：eval_result 表导出
判定：无记录 → FAIL

G9-002 contextpack_quality eval 产出

目标：对 build_context 输出评估并落库。
步骤

build_context

eval(contextpack_quality)
预期

eval_result 存在
留证：eval_result + context_pack 关联
判定：无关联或无记录 → FAIL

G9-003 结构化日志与 request_id/run_id 贯穿

目标：日志可追踪。
步骤

发起一次 search / memorize / apply

检查响应含 request_id 与 run_id

在日志中可查到对应条目
预期

request_id 与 run_id 在响应与日志一致出现
留证：响应 JSON、日志截取
判定：缺失贯穿 → FAIL

G10 Security & Robustness（健壮性）
G10-001 canonical 写入门禁：非 ChangeSet 写入应被禁止

目标：任何绕过 apply 的写入都不可发生。
步骤

在服务层尝试调用“直接写 canonical”接口（如存在）或模拟内部调用
预期

被拒绝或不存在该入口
留证：错误响应或接口不可达证明
判定：可直接写 → FAIL

G10-002 崩溃恢复：apply 中断后可恢复或可安全回滚

目标：staging/backup 恢复机制有效。
步骤

apply 过程中模拟崩溃（中断进程，保留 staging）

重启后触发恢复扫描
预期（必须满足其一）

自动完成未完成 apply 并保证一致性；或

自动回滚到 apply 前状态并给出恢复记录；或

明确标记为“需要人工干预”，且提供可执行清理/恢复指引（含 staging 路径与 run_id）
留证：恢复日志、DB 状态、canonical hash
判定：处于不可诊断的半应用状态 → FAIL

G10-003 Zip Bomb 防护（limits 生效）

目标：解压比/entries/总大小限制生效。
步骤

构造超多 entries 或解压比超限 capsule

import
预期

LIMIT_EXCEEDED（或等价）
留证：错误响应
判定：系统被拖垮或导入成功 → FAIL

G10-004 并发：apply 与 undo 互斥

目标：同 workspace 的 apply 与 undo 不可并发破坏一致性。
步骤

并发启动 apply 与 undo（或连续快速触发）
预期

一个成功，另一个被拒绝（LOCKED）或排队等待（按实现策略），最终状态一致且可解释
留证：两次 run、锁表/租约记录
判定：出现双写导致状态损坏 → FAIL

5. 完整功能版“最终通过”判定
5.1 必须通过的 Gate

G0 ~ G10 全部 PASS

且不得出现“partial 通过”掩盖基线失败（canonical/meta/manifest、apply/undo、never-trim、隔离等属于基线，不允许 partial）

5.2 输出物（交付件）

通过验收后必须产出一份归档包（建议 zip）：

gate_report.json（汇总）

responses/（所有请求响应）

db_snapshot/（关键表导出）

fs_snapshot/（关键文件 sha256 + 目录树）

logs/umk.jsonl（可检索 run_id/request_id）

6. 建议的 Gate 执行顺序（便于定位问题）

G0（基础）

G1（证据链）

G2（检索）

G3（ContextPack）

G4（Governance dry_run）

G5（apply/undo 与崩溃恢复）

G6（capsule）

G7（scheduler）

G8（cache/replay）

G9（eval/obs）

G10（安全与健壮性）

7. 附录：用例编号命名规范（建议）

G{group}-{subgroup}-{seq}

group：0..10

subgroup：3 字母缩写（如 RET/CTX/GOV/CS/CAP/SCH/CCH/RPL/EVA/SEC）

seq：001 起

示例：G2-RET-003、G5-CS-004。
