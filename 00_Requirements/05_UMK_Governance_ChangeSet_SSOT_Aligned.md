UMK Governance & ChangeSet Spec（完整功能版，Implementation-Ready）

文档类型：Governance & ChangeSet Specification（可直接开发实现）
范围：治理写入流水线（Extract→Match→Decide→Commit）、版本链、ChangeSet（draft→apply→undo）、冲突与门禁、准原子 apply/undo、幂等与并发控制、审计与可回放。
适用模式：Coding / Novel 共享同一治理与 ChangeSet 机制；差异通过 Policy/Plugin（schema/budget/conflict/eval）实现，但本文件可独立落地。

1. 设计目标与硬性约束
1.1 目标（MUST）

Append-only 证据链：EvidenceChunk / ItemVersion / CardVersion / Decision / ChangeSetOp 等为不可变记录；更新必须通过“新版本 + supersede”实现。

治理写入：任何“记忆沉淀”必须走 Extract→Match→Decide→Commit，输出可解释决策链。

受控写回：所有触及 Canonical Store（文件真相层）的写入必须通过 ChangeSet.apply 执行；默认 dry_run 仅产提案。

可回滚：对 canonical 与指针（current_version_id / current_state）必须支持 undo_last，并保证可诊断、可恢复。

确定性：在同一 PolicyDigest、同一输入与同一索引状态下，Decide 结果排序与 ChangeSet ops 顺序必须稳定。

幂等与并发安全：memorize/apply/undo 必须支持幂等键与 workspace 级互斥；崩溃可恢复。

1.2 不允许的行为（MUST NOT）

不得覆写不可变表记录（chunk/version/decision/op/contextpack 等）。

不得绕过 ChangeSet 直接写 canonical 文件。

不得在 apply 未通过门禁的情况下写任何真相层。

不得隐式降级改变语义（例如 vector-only 请求降级为 lex-only）——降级必须显式或返回 NotEnabled。

2. 核心概念与对象
2.1 核心对象

Candidate：抽取得到的候选（item/card/entity/edge/temporal_event）。

MatchSet：候选对齐结果（top-k 既有对象 + 相似度 + 命中原因）。

Decision：对每个候选的动作决策：add | update | delete | noop + reason + conflicts + evidence_refs + risk + requires_approval。

Run：一次治理操作的审计记录（started/succeeded/failed）。

MemoryItem / MemoryItemVersion：条目身份壳与不可变版本链。

MemoryCard / MemoryCardVersion：聚合卡片身份壳与版本链。

ChangeSet：受控变更集合（draft/reviewed/applied/rejected）。

ChangeSetOp：ChangeSet 内的不可变操作序列（有序 ordinal）。

UndoRecord：撤销记录（created/applied/failed）。

Canonical Store：真相层文件系统（project/workspace 强隔离）。

State Digest：真相层“当前状态”的摘要，用于并发与 apply 门禁（见 6.4）。

3. 外部接口行为（高层）
3.1 memorize（默认 dry_run）

输入：用户对话、导入文档、diff/log、章节文本等（已切分为 chunks 或可由系统内部触发切分）。

输出：

Run（含 policy_digest、input、统计）

Decisions（每条候选的决定与解释）

可选：ChangeSet(draft)（当 requires_approval=true 或触及 canonical 写回时）

默认规则：dry_run=true 时不得更改 canonical，不得更新任何“current 指针”，仅允许写入审计与提案（decisions、draft changeset）。

3.2 apply_changeset

前置：ChangeSet.status 必须为 draft 或 reviewed。

行为：执行门禁校验 → 准原子写 canonical → 更新指针/状态 → 记录 applied_run/undo_record。

失败：不得留下半应用状态；必须可恢复（见 6.3 崩溃恢复）。

3.3 undo_last

行为：选择最近一次 applied 的 ChangeSet（按 workspace）→ 执行逆向 ops 或回滚到快照 → 记录 UndoRecord。

约束：undo 必须同样受 workspace 互斥；undo 不得跳过门禁（Novel/Coding 各自门禁可配置，但默认允许 undo）。

4. Governance Pipeline（Extract → Match → Decide → Commit）
4.1 Extract（抽取）

输入：一组“可审计输入块”：

inputs.sources[]：source_id 列表（可选）

inputs.chunks[]：chunk_id 列表（可选）

inputs.raw_text / diff / log / chapter_text（可选）

mode：coding / novel（由 workspace.kind 或 pack policy 指定）

输出：Candidate 列表（必须带 evidence_refs）

每个 Candidate 必须包含：

type：item|card|entity|edge|temporal_event

kind_or_type

payload（JSON）

payload_text（可检索文本）

stable_key（由 SchemaPlugin 生成，确定性）

evidence_refs[]（至少 1 条 chunk 引用；若为系统模板，必须显式标记 origin=system 并在 decision 中说明不可追溯原因）

截断与统计

若候选超过 max_candidates：必须截断并记录：

extracted_total

kept_total

dropped_reason=OVER_LIMIT

候选排序必须稳定：stable_key asc → candidate_type asc → candidate_id asc（或 extract 产生序号）。

4.2 Match（候选对齐）

目的：把 Candidate 与已有记忆对齐，避免重复与冲突。

对齐检索来源

lex（FTS）：对 payload_text 与关键字段进行精确召回

vector（可选）：语义召回

过滤器：强制 project/workspace；可选 kind/scope/status

MatchSet 输出结构

matches[]：每条包含：

ref_type：item_version|card_version|chunk|entity

ref_id

scores：lex/vector/hybrid（可缺省）

why：exact_name_hit / stable_key_hit / semantic_sim / alias_hit / time_range_hit 等

snapshot：必要的最小字段（用于 Decide，避免后续再查）

确定性要求

top-k 选择必须稳定：score desc → created_at desc → id asc

match 过程中对 stable_key 完全一致的对象必须显著标注 stable_key_hit=true（决定 add vs update 的关键依据）。

4.3 Decide（动作决策）

对每个 Candidate，根据 MatchSet 与 ConflictPolicy 产出 Decision。

4.3.1 Decision 输出字段（必须）

action：add|update|delete|noop

target：若 update/delete/noop，指向既有 item/card/version/entity

reason：人类可读简述（确定性模板 + 变量填充，避免漂移）

conflicts[]：结构化冲突（见 5.2）

risk_level：low|normal|high|critical

requires_approval：bool

evidence_refs[]：沿用 Candidate 或经合并后的证据引用

merge_plan：若 update，明确合并策略（append/replace/union/deny）

4.3.2 动作判定规则（通用）

按优先级从高到低执行：

Schema 校验失败 → action=noop + conflict=SCHEMA_INVALID（或直接 reject 整个 memorize，取决于 policy）

stable_key 精确命中：

若内容等价（见 4.3.4 等价性）→ noop

否则 → update（生成新版本，supersede 旧版本）

高相似命中（≥ update_threshold）：

若属于可合并字段 → update(merge)

若触及锁定字段/核心字段 → update 但 requires_approval=true（或 deny，由 ConflictPolicy 决定）

低相似或无命中 → add

删除：仅当 Candidate 明确表达“应废弃/无效/删除”且 policy 允许；否则倾向 supersede（delete 实际为新版本 op=delete）

说明：UMK 内部的“删除”推荐为“逻辑删除版本”（op=delete），而不是物理删除。

4.3.3 风险与审批判定

risk_level = ConflictPolicy.risk_classify(decision)

requires_approval = ConflictPolicy.requires_approval(decision)

任一满足则 requires_approval=true：

risk_level ≥ high

触及 canonical 写回（write_file/patch_json）

触及 Novel 的 locked canon / fixed_traits / 关键事件字段（由 policy 定义）

4.3.4 等价性判定（Deterministic Equivalence）

为避免“无意义抖动更新”，必须定义等价性：

先对 payload 做 canonicalization（字段排序、空值清理、标准化格式）

计算 payload_digest = sha256(canonical_payload)

若 incoming_payload_digest == current_payload_digest 且 evidence_refs 未新增 → 视为等价 → noop

若 payload 相同但 evidence_refs 新增 → update（仅追加 evidence_links，payload 不变）

4.4 Commit（落库与生成 ChangeSet）

Commit 分两层：DB 证据链层 与 Canonical 真相层。

4.4.1 DB 证据链层（允许在 dry_run 也写入）

写 Run(started)

写 Decision[]（不可变）

若 action=add/update/delete：

生成 MemoryItemVersion / CardVersion（不可变）

写 evidence links（version↔chunk）

dry_run=true 时：

不更新 memory_item.current_version_id / memory_card.current_version_id

不修改 canonical

可生成 ChangeSet(draft) 作为提案载体（推荐）

4.4.2 ChangeSet 生成规则

当满足任一条件，必须生成 ChangeSet(draft)：

存在 requires_approval=true 的 decision

需要写 canonical（Novel/Coding 的 state/canon/chapter/adr 等）

需要修改“current 指针”（指向哪个版本成为 current）且 policy 要求审批（Novel 通常要求）

ChangeSet 应包含：

title/summary（可由模板生成）

ops[]（有序）

risk_summary（最高风险级别、涉及对象列表）

validation_hints（apply 时必须检查项）

5. 合并、冲突与门禁（Conflict & Gate）
5.1 Merge Strategy（通用合并模型）

对 update 决策，必须输出 merge_plan，支持以下原语（确定性）：

REPLACE(field)：字段整体替换（高风险字段通常禁止）

APPEND_LIST(field)：列表追加去重（按 stable_key 或 digest 去重）

UNION_SET(field)：集合并集（排序稳定）

MERGE_OBJECT(field, rules)：对象按 key 合并（冲突按 policy）

DENY(reason)：禁止自动合并，必须走审批或拒绝

合并后的 payload 必须重新 canonicalize 并计算 digest，用于等价性与审计。

5.2 Conflict Codes（结构化冲突枚举）

Decision.conflicts 与 apply_gate 必须使用结构化冲突码，至少包括：

SCHEMA_INVALID：字段缺失/类型不符/约束不满足

DUPLICATE_STABLE_KEY：stable_key 已存在但 action=add

LOCKED_FIELD_MUTATION：触及锁定字段（Novel canon、fixed_traits 等）

CORE_FIELD_MUTATION：触及核心字段（timeline time/place/participants；coding api_contract 等）

INCONSISTENT_TIMELINE：时间线因果冲突

TABOO_VIOLATION：内容触发 must_avoid（Novel）

REF_INTEGRITY_BROKEN：引用的 chapter_version/source/chunk 缺失或定位失效

PATH_FORBIDDEN：ChangeSet 试图写入非法路径

CONCURRENT_MODIFICATION：state_digest 不匹配或文件 hash 不匹配

BUDGET_POLICY_VIOLATION：不应由 ChangeSet 引入的越权变更

UNKNOWN：兜底（必须带 detail）

5.3 Apply Gate（changeset.apply 的强制门禁）

5.3.1 ChangeSet.diff（对外契约锁定版，Gate/Runner 直接判定）

/v1/changesets 的请求体中 diff 必须严格符合以下结构：

{
  "file_ops": [
    {
      "op": "write|delete|patch_json",
      "path": "relative/path/under/workspace",
      "content_text": "optional",
      "content_json": { "optional": true },
      "patch": { "format":"UMK_JSON_PATCH_V1", "ops":[...] }
    }
  ],
  "db_ops": [
    { "op": "note", "key": "string", "value": "string" }
  ],
  "base_state_digest": "optional string"
}

硬约束（必须）：
- path 必须为相对路径；禁止以 / 或盘符开头；禁止包含 ..；禁止反斜杠 \
- op=write 时必须提供 content_text 或 content_json 二者之一
- base_state_digest 若提供：apply 时必须校验；不匹配必须返回 409 且 error.code=UMK_ERR_CONFLICT（details.conflict=BASE_STATE_DIGEST_MISMATCH）


apply 之前必须执行 Gate，输出 allow/deny：

通用 Gate

G_PATH_SCOPE：所有 write_file/patch_json 的 target_path 必须在
canonical/projects/{project_id}/workspaces/{workspace_id}/ 下

G_STATE_DIGEST（可选但强烈建议）：若 ChangeSet 携带 base_state_digest，则必须与当前一致，否则 CONCURRENT_MODIFICATION

G_REF_INTEGRITY：所有 ops 引用的 item_id/version_id/source_id/chunk_id 必须存在

G_SCHEMA_REVALIDATE：对将被写入的结构化 JSON（如 current_state.json）必须再次校验 schema（由 SchemaPlugin 提供）

Novel Pack 常用 Gate（由 policy 打开）

G_CANON_LOCKED：触及 locked canon 必须明确 requires_approval 且 ChangeSet 标记 approved

G_CHARACTER_FIXED_TRAITS：fixed_traits 变更必须审批，否则 deny

G_TIMELINE_CONSISTENCY：时间线冲突 deny

G_TABOO_REMOVAL：删除/弱化 taboo deny（除非明确审批）

G_THREAD_CLOSE_WITHOUT_PAYOFF：线程关闭无 payoff 证据 deny

Coding Pack 常用 Gate（由 policy 打开）

G_CONTRACT_CHANGE：api_contract/constraint 变更必须审批

G_BUILD_STEP_CHANGE：build_step/部署关键步骤变更必须审批

6. ChangeSet：结构、Ops 语义、准原子 apply 与崩溃恢复
6.1 ChangeSet Lifecycle

draft：由 memorize 生成（默认）

reviewed：人工或自动审阅后标记

applied：apply 成功后标记

rejected：拒绝（保留审计，不删除）

状态转换（必须）：

draft → reviewed（可选）

draft/reviewed → applied

draft/reviewed → rejected
applied 不可回到 draft（undo 是另一个流程）。

6.2 ChangeSetOp（操作类型与字段）

ChangeSetOp 必须有 ordinal（从 0 开始连续），并保持确定性排序。

6.2.1 op_kind 枚举（MUST）

write_file：写入或替换一个文件（文本或二进制）

patch_json：对 JSON 文件执行确定性补丁（限定子集）

set_item_current：更新 memory_item.current_version_id（指针）

set_card_current：更新 memory_card.current_version_id（指针）

graph_upsert：图谱节点/边 upsert（可选能力）

temporal_upsert：时间事件 upsert（可选能力）

6.2.2 通用字段（每个 op 必须）

op_id

changeset_id

ordinal

op_kind

target：路径或对象 id

before_json：用于 undo 或 apply 门禁（可为空但建议提供摘要）

after_json：apply 目标内容或补丁内容

note：简述原因（确定性模板优先）

6.3 准原子 apply（Atomic Apply）规范

目标：避免“DB 已标 applied 但文件未写完”或“文件已写但 DB 未更新”。

6.3.1 apply 的两阶段提交（推荐实现）

Phase A：准备阶段（Prepare）

获取 workspace 写锁（见 7.2）

Gate 校验（见 5.3），失败直接终止

建立 apply_run（Run.kind=apply, status=started）

在 canonical 根下创建 staging 目录：
.../canonical/.../.staging/{apply_run_id}/

对所有 write_file/patch_json 生成目标文件的“新版本内容”，写入 staging（不覆盖原文件）

计算并记录 planned_file_hashes（写入 run.output_json 或专用表）

Phase B：提交阶段（Commit）

对每个文件执行：rename(staging_file, final_path)（必要时先备份 old 到 .backup/{apply_run_id}/）

fsync（按平台能力；至少保证 rename 顺序与可恢复）

在 DB 事务内更新：

changeset.status=applied

changeset.applied_run_id=apply_run_id

执行 set_item_current / set_card_current 指针更新

写 undo_record（created）并保存足够信息（见 7.1）

提交事务

标记 apply_run status=succeeded + finished_at

6.3.2 崩溃恢复（Crash Recovery）

启动时必须执行恢复扫描：

若发现 .staging/{run_id} 存在：

若 DB 未标 changeset=applied：安全删除 staging（或重新尝试 apply，取决于是否幂等）

若 DB 已标 applied 但文件未到位：

若 staging 文件仍在：继续完成 rename

否则尝试从 .backup/{run_id} 或 undo_record 恢复

若 .backup/{run_id} 存在：在确认 apply 成功且 undo_record 已创建后可清理（延迟清理策略）。

6.4 State Digest（并发门禁与一致性）

建议对 workspace 的“关键真相文件集合”计算 digest（确定性）：

至少包含：state/current_state.json

Novel 可扩展：canon、chapters 索引文件等

Coding 可扩展：adr、constraint、api_contract 文件等

digest 计算建议：

对每个关键文件计算 sha256(bytes)

将 {path:hash} 按 path 排序后 canonical JSON，再 sha256 得到 workspace_state_digest
ChangeSet 生成时记录 base_state_digest；apply 时校验，防止并发覆盖。

7. Undo（undo_last）规范
7.1 Undo 信息来源

undo 必须在 apply 成功时就可用，推荐两种实现（二选一或兼容）：

方案 A：逆向 ops（推荐）

apply 时为每个 op 记录 before_json/旧文件 hash/旧内容存放路径（backup）

undo 时按逆序执行：

write_file/patch_json → 恢复旧文件（从 backup 或 before_json 重建）

set_item_current/set_card_current → 恢复旧指针

graph/temporal upsert → 执行反向（需要记录受影响对象集合）

方案 B：快照回滚

apply 前生成 workspace 快照（files + 指针状态摘要）

undo 直接恢复快照（更简单但空间更大）

完整功能版建议：A 为主，B 可作为安全兜底（可选开关）。

7.2 undo_last 行为

获取 workspace 写锁

找到最近一次 changeset.status=applied 且未被 undo 的 changeset（通过 undo_record 标记）

运行 undo_run（Run.kind=undo）

逆序执行 undo ops（准原子 staging 同 apply）

写 undo_record(status=applied) 与 undo_run 状态

可选：将原 changeset 标记为 undone=true（通过附表或在 undo_record 中体现）

7.3 Undo 门禁

默认允许 undo，即使原 changeset 属于高风险修改。

若 policy 要求（可选）：对某些 changeset 类型的 undo 也需审批（例如安全场景），但默认不启用。

8. 幂等（Idempotency）与并发控制（Concurrency）
8.1 幂等键规则（MUST）

memorize、apply_changeset、undo_last 必须支持 HTTP 头 Idempotency-Key（写操作）与 X-Request-Id。

幂等语义：

同 workspace、同 op_kind、同 idempotency_key 的请求重复执行必须返回同一结果（同 run_id 或同 changeset_id），不得重复副作用

若系统检测到相同 key 但输入 payload 不一致：必须返回 IDEMPOTENCY_KEY_CONFLICT

8.2 Workspace 写锁（互斥）

apply 与 undo 必须互斥；建议用 DB 锁表实现：

workspace_lock(project_id, workspace_id, lock_name, locked_by, lease_until, created_at, updated_at)

apply/undo 开始前必须成功获取锁（lock_name=apply_undo，带 lease；支持崩溃后过期回收）；获取失败必须返回 409 + UMK_ERR_CONFLICT（details.conflict=WORKSPACE_LOCKED）。

（禁止分叉实现）apply/undo 并发互斥必须使用 workspace_lock（lock_name=apply_undo）的 lease；不得改为复用 scheduler/job_lease 来改变接口语义。

8.3 读写并发策略

Retrieval/search/contextpack 构建可并发读

ingest/index/memorize（dry_run）可并发，但建议对同一 workspace 的“current 指针更新”与 canonical 写入必须串行

9. ChangeSet 生成：Ops 排序与确定性
9.1 Ops 生成原则

ops 必须从 decisions 与 policy 派生，且 同输入生成同 ops 序列。

ops 必须具备最小性：只包含必要写入；避免“无变化写回”。

9.2 Ops 排序规则（必须固定）

建议按以下稳定排序生成 ordinal：

patch_json（先改结构化状态，便于后续引用一致）

write_file（其余文件写入）

set_item_current / set_card_current（最后移动 current 指针）

graph_upsert / temporal_upsert（若这些依赖 current 指针，可放在最后；否则可在指针前）

同类内部排序：

path/target 字典序 asc

若同 target 多 op（不推荐）：必须合并为单 op（确定性合并）

10. patch_json 语义（确定性补丁子集）

为保证可实现、可审计与可逆，patch_json 限定为确定性子集（不要引入不稳定的 JSON Patch 行为）。

10.1 patch_json.after_json 格式

建议采用以下格式（子集 patch）：

{
  "format": "UMK_JSON_PATCH_V1",
  "ops": [
    { "op": "set", "path": "/a/b/c", "value": 123 },
    { "op": "merge_object", "path": "/a/b", "value": { "k": "v" } },
    { "op": "append_unique", "path": "/a/list", "value": ["x","y"], "dedupe": "digest" },
    { "op": "delete", "path": "/a/b/old" }
  ]
}

10.2 约束

ops 必须按 path asc 排序（写入前强制排序）

append_unique 的去重必须确定性（按 digest 或 stable_key）

不支持“移动/复制”类 patch（避免复杂不可逆）

apply 前必须校验目标文件为合法 JSON 且满足 schema（如 current_state）

11. 典型模式差异如何落在同一机制中（简述）
11.1 Coding

多数 memorize 仅更新 DB 版本链与索引，可不必写 canonical；但当变更涉及 constraint/api_contract/adr 等“真相文档”，必须生成 ChangeSet.write_file/patch_json。

apply gate 重点在“契约变更审批”与“路径合法性”。

11.2 Novel

Canon/人物固定属性/时间线核心字段默认 locked：任何触及均 requires_approval=true，并必须通过 ChangeSet 才能写 canonical。

apply gate 重点在“锁定规则、一致性检查、禁忌列表”。

12. 错误模型（Errors）与响应要求
12.1 memorize 常见错误

VALIDATION_ERROR：candidate schema 不合法（若 policy 选择 fail-fast）

INDEX_UNAVAILABLE：match 阶段无法检索

EXTRACTOR_DISABLED：请求启用 llm extractor 但能力禁用

12.2 apply 常见错误

NOT_FOUND：changeset 不存在

CONFLICT：Gate 失败（附 conflicts[] 与建议）

CONCURRENT_MODIFICATION：state_digest 不匹配

PATH_FORBIDDEN：非法路径写入

IO_FAILURE：文件写入/rename 失败（必须提供恢复建议：重试/清理 staging/查看 backup）

12.3 undo 常见错误

NOT_FOUND：无可撤销 changeset

UNDO_NOT_POSSIBLE：缺少 before 信息或 backup 丢失（必须提供恢复建议）

所有错误必须包含：

request_id

run_id（若已创建）

details（结构化）

13. DoD（Definition of Done）与 Gate 测试
13.1 DoD（必须满足）

memorize 全链路可跑通：extract→match→decide→commit，产生 run + decisions

默认 dry_run 不修改 canonical、不移动 current 指针

ChangeSet(draft) 能生成并包含确定性 ops 顺序

apply_changeset：Gate 校验、准原子 staging、DB 状态更新、undo_record 创建

undo_last：逆序恢复，且不会破坏证据链

幂等：memorize/apply/undo 重复调用不产生重复副作用

并发：同 workspace 的 apply/undo 互斥；崩溃可恢复

13.2 Gate 用例（建议最少 15 条）

G-M1：相同输入重复 memorize（同 idempotency_key）→ 返回同 changeset_id / 同结果

G-M2：stable_key 已存在但 action=add → 必须改为 update 或产生冲突码

G-M3：candidate 无 evidence_refs → write_quality eval fail 或 decision 标注冲突

G-A1：apply 写入非法路径 → deny（PATH_FORBIDDEN）

G-A2：base_state_digest 不匹配 → deny（CONCURRENT_MODIFICATION）

G-A3：Novel 触及 locked canon 未审批 → deny（LOCKED_FIELD_MUTATION）

G-A4：Novel 线程 close 无 payoff 证据 → deny

G-A5：apply 途中崩溃模拟（保留 staging）→ 重启恢复可完成或可安全回滚

G-A6：apply 成功后 undo_last → 恢复前状态 digest 一致

G-U1：无 applied changeset 调用 undo_last → NOT_FOUND

G-I1：patch_json ops path 未排序 → 系统强制排序，pack/op digest 稳定

G-C1：同 changeset 重复 apply（同 idempotency_key）→ 幂等返回已 applied

G-C2：apply 与 undo 并发 → 互斥锁生效，后一方等待/失败（按实现策略）

G-R1：Decision/ChangeSetOp 不可变（update/delete 应失败）

G-S1：apply 后必须存在 undo_record(created)；undo 后 undo_record(applied)

14. 建议的最小实现优先级（确保可交付）

如果你要按最小风险交付完整功能版，建议实现顺序：

memorize（rules_fallback extractor + lex match + decide）

ChangeSet(draft) 生成（write_file + set_item_current）

apply（staging + path gate + state_digest gate + undo_record）

undo_last（逆向 write_file + 指针恢复）

patch_json 子集

graph/temporal ops（可选）

崩溃恢复扫描与清理策略（上线前必须）
