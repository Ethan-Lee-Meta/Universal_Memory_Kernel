UMK Retrieval & ContextPack Spec（完整功能版，Implementation-Ready）

文档类型：Retrieval & ContextPack Specification
目的：定义 UMK 的检索（Retrieval）与上下文包（ContextPack）构建的端到端行为，包括：

检索模式（lex / vector / hybrid / deep）

过滤与排序稳定性（deterministic）

rerank、graph expand、temporal filter 的启用条件与降级语义

ContextPack 的结构、预算分配、裁剪规则、报告（report）与 digest

缓存与可复现机制（policy_digest + pack_digest）

评估（eval hook）与门禁（DoD/Gate）

本规范为独立开发文档，不依赖外部引用；与前文 Policy & Plugin Spec 一致，但本文件可单独落地实现。

1. 术语与设计目标
1.1 术语

Chunk：EvidenceChunk，不可变证据片段（最小引用单位）。

ItemVersion：MemoryItemVersion，不可变版本链节点（治理条目版本）。

CardVersion：MemoryCardVersion，不可变版本链节点（聚合卡片版本）。

Candidate：检索候选（chunk / item_version / card_version / entity / edge / temporal_event）。

RetrievalResult：检索输出结果项（含 score、来源、引用定位）。

ContextPack：面向 LLM/Agent 的预算化上下文注入包（含 report + digest）。

Budget：token 预算（输入 token 上限 + 分段预算）。

PolicyDigest：当前 workspace 生效 PolicySet 的确定性签名。

PackDigest：ContextPack 的确定性签名（可复现与缓存键）。

Degraded：降级模式（某能力不可用/超时/被禁用导致的行为变化，必须显式报告）。

1.2 设计目标（MUST）

确定性：同样输入（query + filters + policy_digest + 索引状态）→ 输出排序稳定、digest 稳定。

可解释：任何入选/裁剪/降级必须在 report 中给出原因与证据引用。

可控注入：严格预算；never-trim 规则必须强制执行。

可降级：lex 必须可用；vector/graph/rerank/deep 可选，缺失时按明确语义降级。

可复现：ContextPack 必须包含 policy_digest 与 pack_digest，支持 replay。

可测试：每个模式与降级路径必须有 Gate 级行为测试点。

2. 检索输入与过滤（Query Interface）
2.1 RetrievalRequest（输入 DTO）

必须字段

project_id: string

workspace_id: string

query: string（允许空；空 query 表示仅按 filters 取最近/按类型取样）

mode: "lex" | "vector" | "hybrid" | "deep"

target_types: string[]（默认：["chunk","item_version","card_version"]）

top_k: int（默认 30，上限由 policy 或 server 限制）

filters: object（见下）

可选字段

rerank: { enabled: bool, model?: string, top_m?: int, timeout_ms?: int }

graph_expand: { enabled: bool, hops: 1|2, max_nodes: int, max_edges: int }

temporal: { enabled: bool, range?: {before?:..., after?:..., between?:[...]}, anchor_entity_ids?: string[] }

debug: { include_scores: bool, include_degraded_details: bool }

2.2 Filters（强制过滤项）

所有查询必须强制应用：

project_id == request.project_id

workspace_id == request.workspace_id

可选过滤（建议全支持）

kinds: string[]（针对 item/card）

status: string[]（active/superseded/deleted）

source_ids: string[]

time_range: { from?: ISO, to?: ISO }（针对 chunk/source/run）

path_prefix: string（Coding 常用：文件路径前缀）

language: string（Coding 常用）

entity_types: string[]（Graph 常用）

exclude_ids: string[]（用于 deep 分轮去重）

过滤优先级

project/workspace（强制）

类型与状态过滤

时间/路径等约束

其它 tag/元信息

3. 检索模式（Retrieval Modes）
3.1 Lex 模式（mode="lex"）

索引来源：FTS5（chunks/items/cards 的 FTS 表）。
输出：按 BM25/FTS rank 排序并稳定化。

行为要求

仅使用 lex 索引；不触发 embedding。

适用于：符号名、文件路径、错误码、人名、专有名词等。

评分与排序

原始 FTS rank 越小越相关（SQLite FTS5 常见）；内部统一为 lex_score ∈ [0,1]（越大越好）。

归一化建议：

取 top_k 的原始 rank 集合 r_i

lex_score = 1 / (1 + r_i) 再按 batch 内 min-max 归一到 [0,1]

稳定排序键（必须）：

final_score desc

primary_recency_key desc（chunk：source.captured_at / item_version.created_at / card_version.created_at）

id asc（文本 ID 字典序）

3.2 Vector 模式（mode="vector"）

索引来源：VectorStoreAdapter（embedding + ANN/线性检索）。
行为要求

若 vector_enabled=false：必须返回 NotEnabled（不得降级）。

评分：cosine similarity 或 dot-product（由 adapter 统一输出为 vector_score ∈ [0,1]）。

稳定排序同上。

3.3 Hybrid 模式（mode="hybrid"）

目标：结合 Lex 的精确命中与 Vector 的语义召回。

降级语义（必须写死）

若 vector_enabled=false：必须降级为 lex-only，并在 debug.degraded 中标注：

degraded=true

reason="VECTOR_DISABLED_FALLBACK_TO_LEX"

若 lex 不可用（理论上不允许）：返回 NotEnabled 或 InternalError（取决于系统约束），不得静默降级。

候选集合生成

lex_top = lex_search(query, top_k_lex)（默认 top_k_lex=top_k*3，cap）

vec_top = vector_search(query, top_k_vec)（默认 top_k_vec=top_k*3，cap）

合并集合 U = union(lex_top, vec_top)，按 ID 去重。

融合评分（Fusion Scoring）

先分别归一化得到 lex_score、vec_score（缺失视为 0）

融合：final = w_lex * lex_score + w_vec * vec_score

默认权重由 policy 提供：

Coding 默认：w_lex=0.65, w_vec=0.35

Novel 默认：w_lex=0.55, w_vec=0.45

若 query 明显为“精确键查询”（符合 Pattern）：文件路径、函数名、错误码、人名精确匹配 → 提升 w_lex（例如 +0.15，上限 0.85），该调整必须写入 report.reason。

稳定化排序
按 final desc → recency desc → id asc。

3.4 Deep 模式（mode="deep"）

目标：当 hybrid/lex 结果不足时启用分层深检索（分轮、多策略、收敛）。

启用条件

deep_retrieve_enabled=true 且 request.mode="deep"

或 build_context 过程中由 BudgetPolicy 明确触发深检索（详见第 6 节）

核心原则

分轮：最多 N 轮（默认 3）

收敛：每轮必须检测“充分性”，满足即停止

可解释：每轮的 rewrite、过滤、候选扩展必须记录到 report

分轮流程（规范）

Round 0：按 hybrid 执行一次

若不足（见充分性判定）→ Round 1：Query Rewrite（消歧 + 约束补全）

rewrite 规则：

添加实体约束（如果识别到人名/符号/地点）

添加时间约束（Novel：before/after/between）

添加路径/语言约束（Coding）

Round 2：分层搜索（优先 card → item_version → chunk 或反之，由 policy 决定）

Coding 建议：lex(symbol/error) → item_versions → chunks

Novel 建议：entity/timeline/thread cards → item_versions → chunks

Round 3（可选）：仅当仍不足且能力允许 → 触发 graph_expand + temporal 拉取补足（严格预算上限）

充分性判定（Sufficiency Test，必须）
至少包含以下任一条件即视为“足够”并停止：

入选集合中存在 never_trim 所需的强制条目 + task_core 得分 topN 已满足

top_k 中 final_score >= min_score_threshold 的数量达到阈值（默认 ≥ max(5, top_k/3)）

BudgetPlan 估算可覆盖（预计 token 够构建 ContextPack）

用户 query 是精确键检索且已命中（lex exact hit）

若深检索仍不足，必须返回 partial=true 并在 report 中说明不足原因（索引缺失/能力禁用/预算不足）。

4. Graph Expand 与 Temporal（按需扩展）
4.1 Graph Expand（可选）

触发条件（任一）

request.graph_expand.enabled=true 且 graph_enabled=true

或 deep 检索 Round 3 明确触发

或 BudgetPolicy 判定 query 需要关系解释（例如含 “why/cause/depends/calls/关系/因果/前因后果”）

扩展规则

仅对初选 topN（默认 N=5~10）中的实体进行扩展

hops：1 或 2（默认 1）

限制：max_nodes、max_edges 必须生效

扩展结果必须标记来源：origin="graph_expand"，并带边 predicate 与证据 refs（如可）

降级

graph_enabled=false → 不扩展，report.degraded 标注 GRAPH_DISABLED

graph 查询超时 → 不扩展，标注 GRAPH_TIMEOUT

4.2 Temporal Filter（Novel 常用，可选）

支持的时间查询

before: T

after: T

between: [T1, T2]

neighbors: {anchor_event_id, window: int}（邻近事件）

时间表示

允许：绝对 ISO 时间；或逻辑时间（如 “ChapterIndex:12.Scene:3”），但必须在 payload 中标注 time_type。

排序

timeline 结果可按“时间接近度”排序作为次级键：
time_proximity asc（越接近越优先），再接 final_score desc。

降级

temporal_enabled=false → 忽略 temporal 条件并标注 TEMPORAL_DISABLED（若 request 明确要求 temporal 且 strict=true，则返回 NotEnabled）。

5. Rerank（可选第二阶段排序）
5.1 启用条件

request.rerank.enabled=true 且 rerank_enabled=true

且候选集合规模 ≥ min_rerank_size（默认 10）

5.2 输入与输出

输入：Stage-1 topM（默认 M=min(50, |U|)）文本表示（payload_text + chunk content 摘要）

输出：rerank_score ∈ [0,1]，并提供 top_k 重排结果

5.3 降级语义

rerank_enabled=false → 不 rerank，标注 RERANK_DISABLED

超时/错误 → 不 rerank，标注 RERANK_TIMEOUT 或 RERANK_ERROR

rerank 不得改变入选集合的“必须包含”（never-trim）规则；BudgetPolicy 的 must_include 优先级更高。

6. ContextPack Builder（预算、选择、裁剪、输出）
6.1 ContextBuildRequest（输入 DTO）

project_id, workspace_id

task: { type: string, goal: string, constraints?: object }

query: string（可空；空时依赖 task/filters 取上下文）

budget: { max_input_tokens: int, reserve_output_tokens?: int }

policy_overrides?: object（可选，必须参与 policy_digest 计算或产生 override_digest）

retrieval_options: 同第 2 节（mode/target_types/top_k/filters/rerank/graph/temporal/deep）

strict_never_trim: bool（默认 true）

6.2 ContextPack 固定结构（通用 schema）

ContextPack 是一个 JSON 文档（建议 versioned）：

{
  "context_pack_version": "1.0",
  "project_id": "...",
  "workspace_id": "...",
  "task": { "type": "...", "goal": "..." },
  "policy_digest": "...",
  "build": {
    "retrieval_mode": "hybrid",
    "degraded": false,
    "created_at": "..."
  },
  "sections": [
    {
      "name": "never_trim",
      "token_budget": 1200,
      "token_used": 1180,
      "items": [
        {
          "ref_type": "item_version|chunk|card_version|entity",
          "ref_id": "...",
          "title": "...",
          "content": "...",
          "source_refs": [
            { "source_id": "...", "chunk_id": "...", "locator": { } }
          ],
          "scores": { "final": 0.93, "lex": 0.88, "vec": 0.0, "rerank": 0.0 },
          "origin": "policy_must_include|retrieval|graph_expand|temporal"
        }
      ]
    }
  ],
  "report": {
    "budget": { "max_input_tokens": 6000, "reserve_output_tokens": 1000 },
    "allocations": [ ... ],
    "selected": [ ... ],
    "trimmed": [ ... ],
    "degraded_reasons": [ ... ],
    "stats": { "candidates_total": 120, "selected_total": 28, "token_estimate_total": 5980 },
    "warnings": [ ... ]
  },
  "pack_digest": "..."
}


必须字段

context_pack_version

policy_digest

sections[]（顺序必须固定，来自 BudgetPolicy）

report（见第 7 节）

pack_digest

源引用（source_refs）必须存在

每个 section item 必须带至少 1 条 source_ref（除非该内容为“系统模板”或“用户输入摘要”，此类必须标 origin="system" 并在 report 标注不可追溯原因）。

7. Budget：分配与裁剪（BudgetPolicy）
7.1 BudgetPlan（策略输出）

BudgetPolicyPlugin 必须输出：

sections_ordered[]：固定顺序

section_rules：每段预算比例/上限/最小保底

trim_order[]：裁剪顺序（从先裁剪到后裁剪）

must_include：必选项规则（never-trim 的内容集）

selection_rules：每段候选优先级（lex-first / entity-first / time-first 等）

7.2 Token 估算（Deterministic Token Estimate）

必须提供一个确定性的 token_estimate(text)，要求：

同一版本实现输出一致（跨平台一致）

不依赖外部模型 tokenizers（避免漂移）

建议实现：

以 UTF-8 字节长度与词边界估算，或

基于简化 BPE 的静态词表（更精确但实现成本更高）

推荐（工程可落地）：统一采用可解释的近似算法，并在 report 标注 token_estimator_version。例如：

tokens = ceil( bytes_utf8(text) / 4 )（英文偏准，中文偏粗）

或 tokens = ceil( chars(text) / 1.8 )（中文更接近）
两者可做分语言 profile（Coding vs Novel）：

Coding：优先 bytes/4

Novel（含中文）：优先 chars/1.8
必须：估算器版本固定并可回放。

7.3 裁剪原因枚举（TrimReason）

report.trimmed 中必须使用枚举原因：

OVER_BUDGET_SECTION：该段预算不足

OVER_BUDGET_TOTAL：全包预算不足

LOW_SCORE：低相关得分

REDUNDANT：与已选内容高度重复

DUPLICATE_REF：同一 ref 重复出现

POLICY_DISALLOWED：被 policy 禁止（如 taboo 不允许注入某类内容）

CAPABILITY_DISABLED：能力禁用导致无法生成该项

TIMEOUT_DEGRADED：超时降级

FORMAT_INVALID：内容结构无效（缺 source_refs/定位）

7.4 Never-trim 规则（强制）

never_trim 段内 items 必须全部入选（除非 strict_never_trim=false）

若 strict=true 且 never_trim 本身超出预算：必须返回 BudgetExceeded 错误，包含：

required_tokens

available_tokens

suggested_actions（提高预算 / 缩小 must_include 集合 / 压缩模板）

8. ContextPack 选择算法（Selection Algorithm）
8.1 总体流程（规范）

加载 PolicySet → 得到 BudgetPlan + selection rules

构建 must_include 集合（never_trim 的规则生成）

执行 Retrieval（lex/vector/hybrid/deep），得到候选 results

按 section 规则分配候选（routing）：

依据 ref_type、kind/category、origin、标签等决定落入哪个 section 的候选池

按 section 预算选择：

先填充 must_include

再按 section ranking 规则从候选池选入，直到 section_budget 用尽

去重与冗余压缩：

同 ref_id 仅保留一次（优先放在更高优先级 section）

高相似段落合并为摘要（若允许；必须保留 source_refs）

裁剪（trim_order）：

若全包超预算，按 trim_order 依次裁剪可裁剪段

生成 report + pack_digest

写入 ContextPack 记录（不可变）

8.2 冗余判定（Redundancy）

必须确定性。建议：

对 content 做 canonical 化（去空白、统一换行、降噪）

计算 content_hash（sha256）或 shingles 相似度（轻量）

若相似度 ≥ 阈值（如 0.92）则视为冗余 → 保留得分更高者，或合并为摘要（policy 控制是否允许摘要合并）。

9. Report（审计报告）规范
9.1 report.allocations（预算分配）

每段必须记录：

section_name

token_budget

token_used

ratio

min_tokens（如有）

never_trim: bool

selection_strategy（entity-first/lex-first/time-first/hybrid）

9.2 report.selected（入选明细）

必须至少包含：

section_name

ref_type

ref_id

origin

scores（至少 final + lex/vec 是否存在）

token_estimate

source_refs_count

9.3 report.trimmed（裁剪明细）

必须包含：

section_name

ref_type

ref_id

trim_reason（枚举）

detail（例如：score、预算不足数量、重复指向等）

9.4 report.degraded_reasons（降级明细）

必须包含：

code：

VECTOR_DISABLED_FALLBACK_TO_LEX

GRAPH_DISABLED / GRAPH_TIMEOUT

TEMPORAL_DISABLED

RERANK_DISABLED / RERANK_TIMEOUT / RERANK_ERROR

DEEP_DISABLED / DEEP_MAX_ROUNDS_REACHED

message

effect（例如：结果可能缺少语义召回）

9.5 report.stats（统计）

至少包含：

candidates_total

candidates_by_type

selected_total

trimmed_total

token_estimate_total

token_estimator_version

sufficiency_passed: bool（deep 模式）

10. Digest 与可复现（Determinism & Hashing）
10.1 canonical JSON 规则（必须）

对以下字段序列化必须使用 canonical JSON（稳定键排序、稳定浮点格式）：

sections[].items[].source_refs（source_refs 内字段顺序固定）

report 全部字段

task 与 build 字段

10.2 pack_digest 计算（必须）

pack_digest = sha256( canonical_json( pack_without_pack_digest ) + "|" + policy_digest )

pack_without_pack_digest：ContextPack JSON 去掉 pack_digest 字段自身

若存在 policy_overrides：必须将 override_digest 合并进入 pack_digest（避免“相同 pack 不同 policy”冲突）

10.3 稳定浮点格式

所有 score 输出必须固定小数位（例如保留 6 位）再进入 canonical JSON，避免平台差异导致 digest 漂移。

11. 缓存（Cache）与复用
11.1 Cache Key（建议）

ContextPack cache key 至少包含：

project_id, workspace_id

policy_digest

task.type + goal hash

query hash

filters hash

budget.max_input_tokens

retrieval_options hash

index_state_digest（可选：索引版本/最后更新时间；若缺省则只保证“逻辑缓存”，不保证强一致）

11.2 缓存策略

默认允许缓存 ContextPack（cache_enabled=true）

若索引/内容发生变化（新 chunks/items）：

可通过 index_state_digest 使旧缓存失效

或设置 TTL（例如 30 分钟）

never-trim 的内容变化必须使缓存失效（否则违反门禁与一致性）。

12. 错误与边界行为（Errors & Edge Cases）
12.1 错误码（建议）

VALIDATION_ERROR：参数非法（top_k 过大、mode 不支持等）

NOT_ENABLED：请求的模式/能力不可用（vector-only、strict temporal 等）

BUDGET_EXCEEDED：never-trim 超预算且 strict=true

INDEX_UNAVAILABLE：lex 索引不可用（系统异常）

TIMEOUT：rerank/graph/deep 超时（若允许降级则不抛错，转 degraded）

PARTIAL_RESULT：deep 未满足充分性但返回部分结果（不是错误；在响应中标 partial=true）

12.2 空 query 行为

若 query 为空：

Retrieval：按 filters 返回最近内容（recency）或 policy 指定的“默认上下文集合”

ContextPack：仍必须包含 never-trim + chapter_context/tooling 等（由 BudgetPolicy 决定）

12.3 多语言与混合内容

Token 估算可按 workspace.kind 选择 profile（Coding vs Novel），必须写入 report

Lex 搜索必须支持 Unicode（FTS tokenizer 选择 unicode61 或等价）

13. DoD（Definition of Done）与 Gate 用例
13.1 DoD（必须满足）

支持 lex 与 hybrid 模式（vector 可禁用但必须降级语义正确）

支持强过滤（project/workspace）与 kinds/status/time/path 过滤

输出排序稳定（同数据集多次调用返回 ID 序列一致）

ContextPack 结构固定、report 完整、pack_digest 稳定

never-trim 严格执行（超预算报错）

degraded 必须显式报告（vector/graph/rerank/deep/temporal）

具备最少 10 条 Gate 测试覆盖：降级、裁剪、去重、digest 稳定、过滤隔离

13.2 Gate 测试（建议清单）

G1：vector_enabled=false 时，mode=vector → NOT_ENABLED

G2：vector_enabled=false 时，mode=hybrid → lex-only + degraded 标注

G3：rerank_enabled=false 时，rerank.enabled=true → 不 rerank + degraded 标注

G4：graph_enabled=false 时，graph_expand.enabled=true → 不扩展 + degraded 标注

G5：strict temporal 请求但 temporal_disabled → NOT_ENABLED

G6：never_trim 超预算 → BUDGET_EXCEEDED（含 required/available）

G7：同输入重复 build_context → pack_digest 相同、sections 顺序相同

G8：过滤隔离：不同 workspace 相同 query 不得互相命中

G9：冗余去重：同 ref 不得出现在多个 section（或只出现在优先级最高 section）

G10：deep 模式：最多 N 轮；满足充分性则提前停止；report 记录每轮

14. 参考实现建议（非强制，但可直接落地）
14.1 Hybrid 实现

Stage-1 取 top_k*3 的 lex 与 vec 合并

归一化后做加权融合

再裁剪到 top_k

若启用 rerank：对 topM rerank 后重排

14.2 ContextPack 构建

先构建 must_include（never-trim）

再按 section 规则填充

再去重与裁剪

最后生成 canonical JSON 与 digest

附录：检索模式与降级（硬约束，供 Gate/Runner 直接判定）

- options.mode="vector" 且 capabilities.vector_search=false：
  - 必须失败，HTTP 501
  - error.code=UMK_ERR_NOT_ENABLED
  - error.details.code 至少包含 "VECTOR_DISABLED"

- options.mode="hybrid" 且 capabilities.vector_search=false：
  - 必须降级为 lex-only
  - 必须在响应 data.debug 中显式报告：
    - debug.degraded=true
    - debug.mode_effective="lex"
    - debug.degraded_reasons[] 至少包含 code="VECTOR_DISABLED_FALLBACK_TO_LEX"

- include_debug=true 时，data.debug 必须存在（不得省略）。

附录：ContextPack 响应最小必备字段（硬约束）

data 必须至少包含：
- run_id
- contextpack_id
- digest
- pack.sections（可以为空数组，但键必须存在）
- report.policy_digest
- report.budget
- report.selected
- report.trimmed
- report.degraded
- report.degraded_reasons
- report.token_estimator_version

digest 必须在相同输入 + 相同 policy_digest + 相同索引状态下保持确定性稳定。
