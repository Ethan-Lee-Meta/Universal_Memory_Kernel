UMK Policy & Plugin Spec（完整功能版）
Coding / Novel 两个 Reference Pack：schema / extractor / budget / conflict / eval

文档类型：Policy & Plugin Specification（Implementation-ready）
目标：定义 UMK 的策略系统（Policy）与插件系统（Plugin）如何工作，并给出两套可直接落地的参考模式包（Coding Pack / Novel Pack）的完整规范：

Schema（记忆条目/实体/关系的类型系统与字段约束）

Extractor（抽取：输入→候选 Candidate）

Budget（ContextPack 预算分配与裁剪策略）

Conflict（写回门禁、冲突处理、requires_approval 判定、变更合并规则）

Eval（写入质量/一致性/检索注入质量的可执行评估）

1. 总体原则

Core 不懂领域：UMK Core 只认识通用对象（Source/Chunk/ItemVersion/CardVersion/Run/Decision/ChangeSet/ContextPack）。领域差异必须由 Policy+Plugin 注入。

Deterministic First：所有策略必须尽可能确定性（同输入→同输出），并通过 policy_digest 保证可复现。

Append-only：插件不得破坏证据链不可变与版本链 append-only。

能力开关：所有可选能力（vector/graph/temporal/rerank/deep）必须通过 capabilities 声明与降级语义统一呈现。

两种工作模式共享内核：Coding/Novel 仅在抽取模板、实体类型、预算、门禁与评估上分化。

2. Policy 系统规范
2.1 Policy 分类（type）

UMK 将策略拆分为多个 policy 类型，按 workspace 绑定为一个“策略集合（PolicySet）”：

pack：模式包总配置（coding/novel/generic），包含其余策略的引用与默认参数

schema：类型系统与字段约束（Item kinds / Entity types / Edge predicates / required fields）

extractor：抽取规则（rules + 可选 LLM 模板）

budget：ContextPack 构建策略（sections、权重、裁剪顺序、上限）

conflict：写回门禁与冲突处理（requires_approval、锁定规则、合并规则）

eval：评估策略（checks、阈值、判定逻辑）

可选：rerank、deep_retrieve、ontology（图谱本体可与 schema 合并）

2.2 Policy 激活与解析

每个 workspace 在任意时刻只能有一个激活的 PolicySet（由 pack policy 作为入口）。PolicySet 解析流程：

读取 workspace 激活的 pack policy

pack 中声明 schema_policy_id / extractor_policy_id / budget_policy_id / conflict_policy_id / eval_policy_id

加载对应 policy_json

计算 policy_digest 并在每次 Run 中记录（Run.policy_digest）

2.3 Policy Digest（可复现签名）

policy_digest 计算必须确定性：

对 policy_json 做 canonical JSON 序列化：

key 排序（字典按字典序）

数组保持顺序

去除空白

sha256(canonical_json_bytes)

PolicySet digest 建议为：

sha256(pack_digest + schema_digest + extractor_digest + budget_digest + conflict_digest + eval_digest)

2.4 Policy 版本化

policy 本身可更新，但更新产生新的记录（或更新并改变 digest）。

任何 Run 必须记录其使用的 PolicySet digest，使得之后可重放（replay）。

3. Plugin 系统规范
3.1 插件装配方式

插件由 pack policy 声明并注册到 PluginRegistry：

schema_plugin

extractor_plugin

budget_policy_plugin

conflict_policy_plugin

evaluation_plugin

可选：rerank_plugin、deep_retrieve_plugin、graph_ontology_plugin

要求：同一 workspace 同一时刻只装配一组插件实例（由 PolicySet 固定）。

3.2 核心插件接口（语言无关抽象）
3.2.1 SchemaPlugin

职责：定义类型系统、字段约束、规范化与稳定键（dedupe key）

get_item_kinds() -> KindSpec[]

get_entity_types() -> EntityTypeSpec[]

get_edge_predicates() -> EdgePredicateSpec[]

normalize_candidate(candidate) -> candidate（规范化文本、字段）

stable_key(candidate) -> string（用于去重/对齐）

validate_payload(kind_or_type, payload) -> ValidationResult

3.2.2 ExtractorPlugin

职责：从输入数据（对话、diff、日志、章节等）抽取候选（Candidates）

extract(inputs: ExtractInputs, ctx: ExtractContext) -> Candidate[]

必须支持 rules_fallback=true 的纯规则抽取

可选支持 llm_extractor（需要 capabilities 与配置允许）

3.2.3 BudgetPolicyPlugin

职责：ContextPack 预算分配、候选集合选择、裁剪与报告

allocate(budget_request) -> BudgetPlan

select(retrieval_results, budget_plan) -> ContextPackDraft

trim(context_pack_draft) -> ContextPackFinal + TrimReport

digest(context_pack_final, policy_digest) -> pack_digest

3.2.4 ConflictPolicyPlugin

职责：决定哪些更新需要审批、如何合并、哪些必须走 ChangeSet、如何检测冲突并阻止 apply

risk_classify(decision) -> risk_level

requires_approval(decision) -> bool

merge_strategy(existing, incoming) -> MergePlan

validate_changeset(changeset) -> ValidationResult

apply_gate(changeset, current_state) -> GateDecision（allow/deny + reasons）

3.2.5 EvaluationPlugin

职责：可执行评估（写入质量、检索质量、领域一致性）

eval_write_quality(run, decisions, state_snapshot) -> EvalResult[]

eval_retrieval_quality(query, results, pack, report) -> EvalResult[]

eval_domain_consistency(state_snapshot) -> EvalResult[]

thresholds() -> ThresholdSpec

3.3 通用 DTO（插件间共享）
3.3.1 Candidate（抽取候选）
{
  "candidate_id": "tmp-...",
  "type": "item|card|entity|edge|temporal_event",
  "kind_or_type": "fact|rule|character|symbol|depends_on|...",
  "stable_key": "string",
  "payload": { "any": "json" },
  "payload_text": "normalized text for lex/vector",
  "evidence_refs": [
    { "chunk_id": "ck_...", "weight": 1.0, "note": "optional" }
  ],
  "source_hints": { "source_id": "src_...", "locator": { "..." : "..." } },
  "confidence": 0.0,
  "tags": ["optional"]
}

3.3.2 Decision（决策输出）
{
  "action": "add|update|delete|noop",
  "target_ref": { "item_id": "...", "version_id": "..." },
  "reason": "string",
  "conflicts": [{ "code": "CONFLICT_...", "detail": "..." }],
  "risk_level": "low|normal|high|critical",
  "requires_approval": true,
  "evidence_refs": [{ "chunk_id": "...", "weight": 1.0 }]
}

3.3.3 BudgetPlan / ContextPack

BudgetPlan 必须包含：

sections（结构固定、顺序固定）

每段 token 上限、权重、裁剪顺序

must_include 规则（never-trim）

ContextPack 必须包含：

sections[]（每段内容与引用）

report（allocations、selected、trimmed、reasons、degraded、policy_digest、pack_digest）

4. Reference Pack A：Coding Pack（完整规范）
4.1 Coding Schema（类型系统）
4.1.1 MemoryItem kinds（建议最小集合）

symbol：函数/类/接口/方法/变量（签名、文件定位、注释摘要）

module：模块/包（职责、依赖、公开入口）

api_contract：接口契约（端点、字段、错误语义）

error_signature：错误栈/错误码/异常模式（复现条件、影响范围）

test_case：测试用例（断言意图、覆盖范围、失败模式）

build_step：构建/部署步骤（命令、环境变量、前置条件）

adr：架构决策记录（决策、理由、备选、影响、引用证据）

constraint：工程约束（端口、目录契约、不可变规则、门禁脚本等）

tool_recipe：常见工具使用模式（命令模板、参数、注意事项）

4.1.2 MemoryItemVersion.payload 字段要求（按 kind）

symbol payload：

name（必填）

language（必填）

signature（必填，字符串）

file_path（必填）

span（必填：line_start/line_end）

doc_summary（可选）

calls / called_by（可选引用，适合 graph）

error_signature payload：

error_type（必填）

message_pattern（必填）

stack_top（必填：file:line + symbol）

repro_steps（可选）

fix_hint（可选）

build_step payload：

env（可选）

commands[]（必填）

platform（可选：win/mac/linux）

expected_output（可选）

4.1.3 Entity / Edge（可选 Graph）

entity types：

Symbol, Module, File, Test, Error, ADR, Command

edge predicates：

defines（File→Symbol）

calls（Symbol→Symbol）

depends_on（Module→Module）

fails_with（Test→Error）

fixed_by（Error→Commit/ADR/Command）

documented_in（Symbol/Module→ADR）

4.1.4 stable_key 规则（去重/对齐）

symbol：language + "::" + module_or_path + "::" + name + "::" + signature_hash

error_signature：error_type + "::" + message_pattern_hash + "::" + stack_top

build_step：platform + "::" + sha256(commands_joined)

adr：sha256(title + decision + context_scope)

4.1.5 normalize 规则

统一路径分隔符（转 /）

signature 去空白、压缩多空格

error message pattern：对数字/地址/随机串做归一（例如 <NUM>、<HEX>）

4.2 Coding Extractor（抽取策略）
4.2.1 输入类型（ExtractorInputs）

chat_transcript（对话片段）

repo_diff（commit/PR diff）

stacktrace（错误栈）

build_log（构建日志）

doc_text（设计文档/README/ADR）

command_history（工具调用记录）

4.2.2 规则抽取（rules_fallback，必须实现）

Symbol 抽取：

从 diff 中匹配 def|class|function|interface|export 等语言关键字（按 language profile）

提取 name、signature、file_path、line span

ErrorSignature 抽取：

从 stacktrace 中提取 error_type、message、top frame（file:line、symbol）

生成 message_pattern（做归一化）

BuildStep 抽取：

从日志中提取典型命令行（以 $ 、> 、PS> 或 JSON 结构化 logs 的 command 字段）

识别环境变量导出/依赖安装/测试运行命令

4.2.3 可选 LLM 抽取（受控）

仅当：

policy 开启 llm_extractor_enabled=true

capabilities 允许
才调用 LLM，用于：

ADR/Constraint 的语义抽取

错误复现步骤归纳

文档中隐含约束提取（端口/目录/门禁）

LLM 输出必须严格符合 Candidate JSON schema，且每个候选必须附 evidence_refs。

4.3 Coding Budget Policy（ContextPack 预算与裁剪）
4.3.1 ContextPack 固定 sections（顺序固定）

never_trim：工程契约/安全规则/关键约束（constraint + active ADR 摘要）

task_core：与 query 最相关的 chunks/items（TopK）

symbols_and_locations：符号/文件定位（file:line、signature）

errors_and_fixes：错误签名、已知修复、复现步骤、命令

support_graph（可选）：1-hop 调用链/依赖链补充

recent_window：最近对话摘要（可压缩）

tooling：工具说明/命令模板（可选）

4.3.2 预算分配（默认比例，可配置）

never_trim：20%

task_core：35%

symbols_and_locations：20%

errors_and_fixes：15%

support_graph：5%

recent_window：3%

tooling：2%

4.3.3 裁剪顺序（trim order）

tooling → recent_window → support_graph → errors_and_fixes → symbols_and_locations → task_core
never_trim 不得裁剪（除非超硬上限，超限则必须返回错误并要求提高预算）

4.3.4 选择规则（deterministic）

Stage1：优先 lex 命中（符号名/文件路径/错误码）

Stage2：补充 vector 相似（若可用）

Stage3：若 graph 可用且 query 包含 “why/cause/depend/call chain” 语义，做 1-hop expand

TopK 必须稳定排序：score desc → created_at desc → id lex

4.3.5 Report 必填字段

allocations（每段预算、使用、剩余）

selected（每段选入项 id 列表）

trimmed（被裁剪项 + 原因：over_budget / low_score / redundant）

degraded（lex-only / no-rerank / no-graph 等）

policy_digest、pack_digest

4.4 Coding Conflict Policy（门禁与合并）
4.4.1 风险分级（risk_classify）

critical：

修改 constraint（端口/目录契约/不可变规则/验收门禁）

修改 api_contract（端点/字段/错误语义）

high：

修改 build_step（影响 CI/CD 或部署）

修改 adr（架构决策）

normal：

symbol/doc_summary 更新

error_signature 增补 fix_hint

low：

标签/注释类元信息

4.4.2 requires_approval 规则

risk ≥ high → requires_approval=true（必须走 ChangeSet）

任何涉及 canonical 文件写入（write_file/patch_json）→ requires_approval=true

仅更新 DB 派生索引（例如 item_version 增补）且 risk=low/normal 可自动提交（仍生成 Run 与版本链）

4.4.3 合并策略（merge_strategy）

symbol：同 stable_key → 允许 update version，保留旧版 superseded；定位（file_path/span）变化视为 high 风险

error_signature：同 pattern + stack_top → 合并 fix_hint（append list），保留来源证据

build_step：同命令模板 → 合并 env/notes；命令序列变化 → high 风险

4.4.4 Apply gate（changeset apply）

必须检查：

changeset ops 是否与当前 policy 下的约束冲突

是否包含非法路径写入（必须落在 canonical/workspaces/{workspace_id}/ 下）

是否存在并发写入冲突（基于 state snapshot digest 或 file hash）

4.5 Coding Eval（可执行评估）
4.5.1 写入质量（write_quality）

E_DUPLICATE: 新增 item 的 stable_key 与已存在冲突但 action=add（应为 update/noop）

E_NO_EVIDENCE: 候选无 evidence_refs

E_WEAK_LOCATOR: symbol 缺 file_path/span

E_CONFLICT_UNRESOLVED: decision.conflicts 非空但仍要求 auto-apply

4.5.2 检索/注入质量（retrieval/contextpack）

E_MISSING_CONSTRAINTS: query 属于变更/部署类任务但 never_trim 未包含 constraint/build_step

E_OVER_NOISE: 低分项占比超过阈值（例如 >40%）

E_DEGRADED_UNDECLARED: 实际降级但 report 未标注

4.5.3 任务效果（可选，工程侧接入）

记录 “测试是否通过 / 构建是否通过 / 修复是否有效” 的结果点（metric_point 或 eval_result.details）

5. Reference Pack B：Novel Pack（完整规范）
5.1 Novel Schema（类型系统）
5.1.1 MemoryItem kinds（建议最小集合）

canon_rule：世界观/设定规则（锁定、不可随意改）

taboo：禁忌/必须避免（must_avoid）

character_profile：人物卡（外貌、动机、关系、口癖、弧光）

location_profile：地点卡（地理、氛围、限制）

timeline_event：事件（时间、地点、参与者、因果）

thread：伏笔线程（出现→强化→回收）

chapter_summary：章节摘要（对 current/ai_draft 版本引用）

style_constraint：叙事视角、文风约束、节奏要求（可选）

5.1.2 payload 字段要求（按 kind）

canon_rule：

rule_id（必填，稳定键）

statement（必填）

rationale（可选）

locked（必填，默认 true）

taboo：

must_avoid（必填：字符串或列表）

severity（low/normal/high/critical）

character_profile：

name（必填）

fixed_traits（必填：不可变属性集合）

dynamic_traits（可选：可成长属性）

goals（可选）

relationships[]（可选：对其他人物的关系）

voice（可选：口癖/语言习惯）

timeline_event：

event_id（必填）

time（必填：可为绝对/相对/章节内序号）

place（必填）

participants[]（必填）

cause（可选）

effect（可选）

chapter_refs[]（必填：引用章节版本与定位）

thread：

thread_id（必填）

seed（出现点）

reinforcements[]

payoff（回收点，允许为空但需状态）

status（open/closed）

5.1.3 Entity / Edge（可选 Graph）

entity types：

Character, Location, Event, Thread, Chapter

edge predicates：

knows（Character→Character）

opposes（Character→Character）

appears_in（Character→Chapter）

happens_at（Event→Location）

caused_by（Event→Event）

foreshadows（Thread→Event/Chapter）

resolves（Thread→Event/Chapter）

5.1.4 stable_key 规则

canon_rule：rule_id（或 sha256(statement)）

taboo：sha256(must_avoid_normalized)

character_profile：name（同名冲突需要 disambiguation：name#world）

timeline_event：event_id 或 sha256(time+place+participants+seed_action)

thread：thread_id 或 sha256(seed+core_question)

5.1.5 normalize 规则

人名/地名统一大小写与全半角（按语言环境）

时间字段统一规范：绝对时间/相对时间/章节序号必须显式标注类型

taboo 与 canon statement 去空白、去重复条目

5.2 Novel Extractor（抽取策略）
5.2.1 输入类型

chapter_text（章节正文、版本文本）

outline/plan（章纲/场景规划）

canon_docs（设定文件、人物设定）

chat_transcript（创作对话）

editor_notes（编辑批注/修订说明）

5.2.2 规则抽取（必须实现）

Canon / Taboo 抽取：

从 canon_docs 中识别明确规则句式（“必须/禁止/永远/从不/不能/不得”）

taboo：优先识别“禁忌列表/必须避免”

Character 抽取：

识别人物首次出现段落：提取外貌关键词、动机句式、关系句式（“是…的…/与…是…/叫做…”）

Timeline_event 抽取：

识别时间标记（“当晚/第二天/三小时后/第X章”）+ 地点标记（“在…/来到…”）+ 行为触发（动词短语）

构造 event（time/place/participants）

Thread 抽取：

识别反复出现的“物件/线索/谜题句式”（例如“那枚…再次出现”）

以 seed/reinforcement/payoff 结构化记录

5.2.3 可选 LLM 抽取（受控）

用于提升召回：人物关系、事件因果、伏笔归纳。
要求：

输出必须结构化成 Candidate

每条必须附 evidence_refs（章节版本+定位 chunk）

遇到“可能改变 Canon”的内容必须标记 risk_level=critical 并要求审批

5.3 Novel Budget Policy（ContextPack 预算与裁剪）
5.3.1 固定 sections（顺序固定）

never_trim（最关键）：

Canon rules（locked=true）

Taboo/must_avoid

本章硬约束（视角、时间线位置、人物固定属性）

chapter_context：

当前章节计划（outline/scene goals）

最近 1~2 章摘要（chapter_summary）

task_core：

与当前任务最相关的证据 chunks/items（人物/事件/地点/线程）

timeline_and_threads：

时间线邻近事件（before/after/between）

相关 thread 状态（open/closed）

support_graph（可选）：

人物关系 1-hop、事件因果 1-hop

recent_window：

最近对话窗口（可压缩）

style_and_voice（可选）：

文风、节奏、口癖约束（如启用）

5.3.2 预算分配（默认比例，可配置）

never_trim：30%

chapter_context：20%

task_core：25%

timeline_and_threads：15%

support_graph：5%

recent_window：3%

style_and_voice：2%

5.3.3 裁剪顺序（trim order）

style_and_voice → recent_window → support_graph → timeline_and_threads → task_core → chapter_context
never_trim 不得裁剪；如超限必须返回错误（提示提高预算或缩小任务范围）。

5.3.4 选择规则（deterministic）

先实体精确命中（人名/地名/事件名/线程名）

再时间过滤（before/after/between）

再语义补充（vector 可用时）

若 graph 可用且需要关系补全（“他和她什么关系/谁导致了什么”），做 1-hop expand

排序稳定：score desc → time proximity asc（对 timeline）→ created_at desc → id lex

5.3.5 Report 必填字段（Novel 特有）

canon_version_refs（引用的 Canon 文件/段落定位）

chapter_version_refs（引用的章节版本与定位）

taboo_hits（若任务输入触发 taboo，必须显式列出）

5.4 Novel Conflict Policy（门禁与合并）
5.4.1 核心门禁：Canon 锁定

canon_rule.locked=true 默认不可自动修改

任何试图改变：

世界观硬规则

人物固定属性（fixed_traits）

已发生事件的关键事实（timeline_event 的核心字段）
都必须：

产出 ChangeSet(draft)

requires_approval=true

apply 时执行一致性检查（见下）

5.4.2 风险分级（risk_classify）

critical：

修改 canon_rule（locked）

修改 character_profile.fixed_traits

回滚/重写 timeline_event.time/place/participants（已被引用的事件）

删除 taboo 或降低 taboo severity

high：

大幅修改 thread 状态（open→closed）且无 payoff 证据

修改章节版本树的 “current 指针” 或回滚（这类也必须走 ChangeSet）

normal：

增补人物 dynamic_traits

补充 timeline_event 的 cause/effect（不改核心字段）

low：

chapter_summary 更新、标签类信息

5.4.3 合并策略（merge_strategy）

character_profile：

fixed_traits：不可 merge 覆写；冲突时必须提出 changeset，并在决策中输出冲突点

dynamic_traits：允许追加或合并（仍需证据）

timeline_event：

time/place/participants 冲突：必须审批

cause/effect 可合并（append list + 去重）

thread：

reinforcement 可追加

close（open→closed）必须同时存在 payoff 证据引用，否则拒绝 apply

5.4.4 Apply gate（一致性检查，必须）

对 changeset.apply 必须执行：

G_CANON_LOCKED：若触及 locked canon，没有明确审批标记 → deny

G_CHARACTER_CONFLICT：人物 fixed_traits 冲突 → deny

G_TIMELINE_CONFLICT：事件时间顺序冲突（例如同一事件被放到早于其原因）→ deny

G_TABOO_REMOVED：删除/弱化 taboo → deny（除非显式审批并记录理由）

G_CHAPTER_REF_BROKEN：引用的 chapter_version 不存在或定位失效 → deny

5.5 Novel Eval（可执行评估）
5.5.1 写入质量（write_quality）

E_NO_EVIDENCE：无引用证据

E_CANON_MUTATION_UNGATED：尝试改 locked canon 但未 requires_approval

E_FIXED_TRAIT_MUTATION_UNGATED：改 fixed_traits 未审批

E_EVENT_CORE_MUTATION_UNGATED：改事件核心字段未审批

E_THREAD_CLOSE_WITHOUT_PAYOFF：线程关闭但无 payoff 证据

5.5.2 一致性检查（domain_consistency）

E_CHARACTER_DRIFT：人物固定属性在不同章节出现不一致

E_TIMELINE_ORDER：事件因果顺序不可能（cause 在 effect 之后）

E_TABOO_VIOLATION：正文/计划触发 taboo（must_avoid）且未标注处理

E_THREAD_LEAK：线程长期 open 且超过阈值（例如 N 章未再出现）

E_REF_INTEGRITY：chapter_version 引用缺失或定位无法解析

5.5.3 检索/注入质量（contextpack_quality）

E_MISSING_CANON：never_trim 未包含 canon/taboo

E_MISSING_CHAPTER_PLAN：写作任务未包含本章约束/计划

E_OVER_NOISE：低相关片段占比超阈值

E_DEGRADED_UNDECLARED：降级未在 report 中说明

6. 两个 Reference Pack 的 Policy JSON（可直接落库示例）

说明：以下示例为 “pack policy + 其余子 policy 的内联版本”。实际落库可拆分为多条 policy 记录并由 pack 引用。

6.1 Coding Pack（示例）
{
  "pack": {
    "name": "coding_reference_pack",
    "mode": "coding",
    "capabilities_required": {
      "lex_enabled": true,
      "vector_enabled": false,
      "graph_enabled": false,
      "temporal_enabled": false,
      "rerank_enabled": false,
      "deep_retrieve_enabled": false
    },
    "plugins": {
      "schema_plugin": "builtin.coding.schema.v1",
      "extractor_plugin": "builtin.coding.extractor.v1",
      "budget_policy_plugin": "builtin.coding.budget.v1",
      "conflict_policy_plugin": "builtin.coding.conflict.v1",
      "evaluation_plugin": "builtin.coding.eval.v1"
    }
  },
  "schema": {
    "item_kinds": ["symbol","module","api_contract","error_signature","test_case","build_step","adr","constraint","tool_recipe"],
    "stable_key_rules": { "symbol": "lang::path::name::sig_hash", "error_signature": "type::msgpat_hash::stack_top" },
    "normalization": { "path_slash": true, "signature_collapse_spaces": true, "error_message_patternize": true }
  },
  "extractor": {
    "rules_fallback": true,
    "llm_extractor_enabled": false,
    "inputs_enabled": ["chat_transcript","repo_diff","stacktrace","build_log","doc_text","command_history"],
    "limits": { "max_candidates": 200 }
  },
  "budget": {
    "sections": [
      {"name":"never_trim","ratio":0.20},
      {"name":"task_core","ratio":0.35},
      {"name":"symbols_and_locations","ratio":0.20},
      {"name":"errors_and_fixes","ratio":0.15},
      {"name":"support_graph","ratio":0.05},
      {"name":"recent_window","ratio":0.03},
      {"name":"tooling","ratio":0.02}
    ],
    "trim_order": ["tooling","recent_window","support_graph","errors_and_fixes","symbols_and_locations","task_core"],
    "never_trim_strict": true
  },
  "conflict": {
    "risk_rules": {
      "critical_kinds": ["constraint","api_contract"],
      "high_kinds": ["build_step","adr"]
    },
    "requires_approval_min_risk": "high",
    "canonical_write_requires_changeset": true
  },
  "eval": {
    "thresholds": { "noise_ratio_max": 0.40 },
    "checks_enabled": ["write_quality","contextpack_quality"]
  }
}

6.2 Novel Pack（示例）
{
  "pack": {
    "name": "novel_reference_pack",
    "mode": "novel",
    "capabilities_required": {
      "lex_enabled": true,
      "vector_enabled": false,
      "graph_enabled": false,
      "temporal_enabled": true,
      "rerank_enabled": false,
      "deep_retrieve_enabled": false
    },
    "plugins": {
      "schema_plugin": "builtin.novel.schema.v1",
      "extractor_plugin": "builtin.novel.extractor.v1",
      "budget_policy_plugin": "builtin.novel.budget.v1",
      "conflict_policy_plugin": "builtin.novel.conflict.v1",
      "evaluation_plugin": "builtin.novel.eval.v1"
    }
  },
  "schema": {
    "item_kinds": ["canon_rule","taboo","character_profile","location_profile","timeline_event","thread","chapter_summary","style_constraint"],
    "defaults": { "canon_rule.locked": true },
    "normalization": { "name_canonicalize": true, "time_typing_required": true, "taboo_dedupe": true }
  },
  "extractor": {
    "rules_fallback": true,
    "llm_extractor_enabled": false,
    "inputs_enabled": ["chapter_text","outline","canon_docs","chat_transcript","editor_notes"],
    "limits": { "max_candidates": 300 }
  },
  "budget": {
    "sections": [
      {"name":"never_trim","ratio":0.30},
      {"name":"chapter_context","ratio":0.20},
      {"name":"task_core","ratio":0.25},
      {"name":"timeline_and_threads","ratio":0.15},
      {"name":"support_graph","ratio":0.05},
      {"name":"recent_window","ratio":0.03},
      {"name":"style_and_voice","ratio":0.02}
    ],
    "trim_order": ["style_and_voice","recent_window","support_graph","timeline_and_threads","task_core","chapter_context"],
    "never_trim_strict": true
  },
  "conflict": {
    "canon_locked": true,
    "requires_approval_for": ["canon_rule","taboo","character_profile.fixed_traits","timeline_event.core_fields","thread.close_without_payoff"],
    "apply_gates": ["G_CANON_LOCKED","G_CHARACTER_CONFLICT","G_TIMELINE_CONFLICT","G_TABOO_REMOVED","G_CHAPTER_REF_BROKEN"]
  },
  "eval": {
    "thresholds": { "noise_ratio_max": 0.35, "thread_leak_chapters": 6 },
    "checks_enabled": ["write_quality","domain_consistency","contextpack_quality"]
  }
}

7. 插件实现的“最小必需行为”（DoD 级别）
7.1 SchemaPlugin DoD

能返回 kinds/types/predicates 列表

能对 candidate payload 做校验（必填字段缺失→ValidationError）

stable_key 必须稳定且可用于 match 去重

normalize 必须确定性

7.2 ExtractorPlugin DoD

rules_fallback 必须可用（不依赖模型）

输出 Candidate 必须带 evidence_refs（至少 1 条）

超出 max_candidates 必须截断并给出统计（写入 run.output_json）

7.3 BudgetPolicyPlugin DoD

固定 sections 顺序与预算比例可配置

trim_order 生效且可解释（report.trimmed 含原因）

never_trim 严格策略：超限返回错误（而不是静默裁剪）

7.4 ConflictPolicyPlugin DoD

risk_classify 与 requires_approval 可测试

apply_gate 必须对 changeset ops 做路径与一致性校验

对 Novel：canon_locked 与 fixed_traits 门禁必须强制执行

7.5 EvaluationPlugin DoD

至少实现 write_quality 与 contextpack_quality 两类评估

Novel 额外实现 domain_consistency（人物/时间线/禁忌/线程）

输出 EvalResult 可写入 DB（score/verdict/details）

8. 与 Core 的集成点（调用时序摘要）

memorize(dry_run=true)

Extractor.extract → Candidate[]

Schema.normalize + stable_key

Matcher.hybrid_search（lex/vector）→ matches

Decider（core 通用）+ ConflictPolicy.risk/requires_approval

写 Run + Decisions +（可选）ChangeSet(draft)

build_context

SearchService.hybrid_search → retrieval_results

Budget.allocate/select/trim → ContextPack + Report

写 Run + ContextPack

apply_changeset

ConflictPolicy.validate_changeset + apply_gate

canonical_store 原子写

更新指针（item.current_version/card.current_version）

写 Run + changeset.status=applied + undo_record

eval

EvaluationPlugin 执行 checks → EvalResult[]

写 Run + eval_result

附录：Policy / Plugin 可判定断言（必须满足）

1) 每一次 run 必须记录并可追溯：
- policy_id
- policy_digest（同 policy 内容必须确定性稳定）
- plugin_set_digest（若存在插件集合）

2) 插件执行必须输出 evidence_refs / source_refs（除非明确标注 system-origin 且说明不可追溯原因）。

3) 任何写入类动作必须可被 ChangeSet 表达，并满足 ChangeSet.diff（对外锁定结构）与路径门禁要求。

4) Policy/Plugin 的预算、冲突裁决、降级规则必须可解释：
- 触发降级时必须输出 degraded=true 与 degraded_reasons[]
- 触发拒绝时必须输出可判定 error.code 与 details（可定位到规则）
