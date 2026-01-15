UMK 通用内核（完整功能版）总体架构与模块边界（TL/ARCH）

文档类型：Technical Leadership / Architecture Specification（可直接用于开发落地）
目标读者：TL/架构师/后端负责人/核心开发者/测试与验收负责人
范围：UMK Core（通用内核）+ 两种工作模式的 Domain Pack（Coding / Novel）+ 统一接口层（SDK/REST/MCP）+ 可携带导出（Capsule）+ 调度与评估（Scheduler/Eval）
关键约束：本方案为“完整功能版（一步到位）”，不按版本拆分；所有能力以 capability 开关与降级规则实现可选启用。

0. 权威顺序（SSOT）与反漂移规则（全局硬约束）

0.1 SSOT 顺序（唯一权威链）

1) OpenAPI v2（openapi_v2.yaml）：路径、方法、operationId、HTTP 状态码、Envelope、必需头部（Idempotency-Key / X-Request-Id）为最高权威
2) Contract Lock Addendum（UMK_Contract_Lock_Addendum_v1.0）：对 OpenAPI v2 中开放对象（additionalProperties）与关键语义进行锁定（禁止 DTO 漂移）
3) SDK（typed DTO）：必须 1:1 映射 (1)+(2)，REST/MCP 仅薄封装
4) Acceptance & Gate Spec：只引用 (1)+(2)，不得再定义任何独立 DTO/路径
5) Gate Runner / Gate Suite：从 (4) 派生；不得“自适配多版本路径/字段”

0.2 改动规则（必须遵守）

任何对外契约变动（路径/DTO/错误码/幂等/Envelope/降级语义）必须按顺序执行：
1) 先改 OpenAPI v2
2) 再改 Contract Lock Addendum（如涉及开放对象/语义锁定）
3) 再改 SDK DTO
4) 再改 Acceptance & Gate Spec
5) 最后改 Gate Runner / Scripts

Gate/Runner 不允许“自适配多版本路径”；仅允许服务端在一个地方做“字段别名兼容期”，并必须在响应 warnings[] 中记录。

1. 目标与非目标
1.1 目标（MUST）

UMK 必须实现一个“证据链记忆内核”，满足以下能力：

可检索：支持 Lex（精确术语）+ Vector（语义召回）+（可选）Graph/Temporal（结构推理/时间查询）的多索引检索。

可追溯：任何记忆输出（检索结果、ContextPack、更新变更）必须可回指 Source 与 EvidenceChunk，并具备定位信息（span/locator）。

可控注入：所有注入到模型/Agent 的上下文必须由 ContextPack Builder 生成，并输出预算分配、裁剪原因、source_refs、digest。

可治理写入：写入必须走 Extract → Match → Decide → Commit 流水线；更新必须版本化（append-only evidence chain），不得覆写历史。

可回滚：涉及真相层（Canonical Store）与高风险条目写回必须通过 ChangeSet（draft→apply），并支持 undo_last。

本地优先：所有核心能力可在本地离线运行；服务化（REST/MCP）是薄封装，不得成为单点依赖。

可携带导出：支持 Capsule 导出导入（manifest + 哈希校验 + 冲突策略），用于迁移、备份、回放调试。

1.2 非目标（NON-GOALS）

不锁定特定向量库、图数据库、embedding 模型或 rerank 模型；仅锁定 接口抽象、能力开关与降级语义。

不把“小说/编程”的具体 UI、业务对象硬编码进核心；领域差异以 Domain Pack 插件实现。

不要求分布式一致性；默认单机/本地一致性模型（可扩展到多进程共享同一根目录/DB 的安全并发）。

2. 核心理念：一套内核，两种工作模式
2.1 一套内核（UMK Core）

UMK Core 只负责通用“记忆基础设施”，统一处理：

Source 冻结与审计

EvidenceChunk 不可变切分与索引

MemoryItem / MemoryCard 的版本化治理

多索引检索与 ContextPack 构建

ChangeSet 的受控写回与可撤销

Capsule 导入导出

Scheduler 调度与 Eval 评估闭环

统一日志、指标、错误与幂等

2.2 两种工作模式（Domain Pack）

两种模式共享同一存储/索引/API，仅在以下方面分化：

抽取模板（ExtractorPlugin）

实体/关系类型（SchemaPlugin / GraphOntologyPlugin）

上下文预算分配（BudgetPolicyPlugin）

写回门禁与冲突策略（ConflictPolicyPlugin）

一致性/质量评估（EvaluationPlugin）

Coding Mode Pack（面向可复现与定位）
主键：symbol / file / commit / test / stacktrace
重点：定位信息、复现步骤、可回滚、工具链记忆

Novel Mode Pack（面向 Canon 规则与可撤销）
主键：canon / character / timeline / chapter_version
重点：Canon 锁定、引用来源、变更可撤销、禁忌约束强注入

3. 系统上下文与主要用例
3.1 系统上下文（Context）

UMK 接收外部输入（文件/网页/对话/仓库/日志），沉淀为证据链记忆，并为 Agent/LLM 输出 ContextPack，最终形成：

可复用的长期记忆（Items/Cards/Graph）

可审计的运行记录（Run/Decision/ContextPack/ChangeSet）

可携带的项目记忆包（Capsule）

3.2 主要用例（Use Cases）

导入项目文档与对话 → 建立检索索引

搜索某个概念/符号/人物设定 → 返回证据+条目+定位

根据任务构建 ContextPack → 输出预算报告与可追溯引用

记忆写入（memorize）→ 产出 ChangeSet 提案（默认 dry_run）

Apply ChangeSet → 写入真相层（Canonical Store），可 undo_last

导出 Capsule → 迁移到另一台机器/协作给他人

回放某次运行（replay）→ 复现当时的上下文、决策与结果

评估写入质量/检索质量 → 形成可回归调参依据

4. 总体架构：四层存储 + 两条流水线 + 三类接口
4.1 四层存储（Storage Layers）

Layer A：Canonical Store（真相层，File-first）

所有“可编辑的人类知识”以文件落地：Markdown/JSON/YAML

强隔离：按 project_id / workspace_id 分区

真实可编辑对象（Canon/State/Chapters/ADR/Tooling 等）都必须可在文件系统中被人类审阅与修改

Layer B：Metadata DB（元数据层）

SQLite（WAL）为默认实现

记录索引状态、不可变审计链、版本链、ChangeSet、ContextPack、Jobs、Cache、Replay、Capsule manifest 等

Layer C：Index Stores（检索层，多索引）

Lex：全文/FTS（适合函数名、角色名、错误码、专有名词）

Vector：embedding 召回（语义）

Graph：实体-关系，多跳扩展（可选）

Temporal：时间维度过滤与邻近事件（可选）

Layer D：Portable Capsule（可携带导出层）

标准：zip + manifest（sha256、bytes、path、type、created_at、policy_digest）

可选增强：单文件 capsule（支持回放与加密），但对上层接口透明

4.2 两条核心流水线（Pipelines）

Pipeline 1：治理写入（Governed Write / Memorize）
Extract → Match → Decide → Commit

输出：Run + Decisions +（可选）ChangeSet(draft)

默认 dry_run：只产提案不落真相层

Pipeline 2：检索注入（Retrieval → ContextPack）
Hybrid Recall → (Optional Rerank) → (Optional Graph/Temporal Expand) → Budget Pack

输出：ContextPack + Report（预算、裁剪原因、引用、digest）

4.3 三类接口（Interfaces）

SDK（首要）：核心库 API，强类型 DTO、统一错误、幂等与重试策略

REST Server（可选）：多客户端共享 UMK_ROOT 的薄封装

MCP Server（可选）：以工具形式提供 search/build_context/memorize/apply/undo 等

规则：REST/MCP 不得包含业务逻辑，必须调用同一 SDK/Core Service。

5. 逻辑数据模型（Domain-Agnostic）

下列是 UMK 内核的逻辑实体，用于数据库与审计链设计。具体字段可在后续“Data Model & Migrations Spec”中细化。

5.1 基础隔离

Project：顶层隔离单元

Workspace：同一 Project 下的不同工作区（例如：coding/main、novel/seriesA）

5.2 来源与证据

Source：原始来源（file/url/chat/commit/log/pdf…），包含冻结副本信息、hash、采集时间、tags

EvidenceChunk：最小不可变证据片段，包含 locator/span、content_hash、token_estimate、ordinal、source_id

5.3 记忆条目（可治理）

MemoryItem：治理对象的“身份壳”，记录 kind、scope、status、current_version_id

MemoryItemVersion：版本链节点（append-only），记录 op(add/update/delete/noop)、payload、evidence_refs、supersedes_version_id、risk_level、requires_approval

5.4 记忆卡片（聚合、可再生）

MemoryCard / CardVersion：主题页/总结页，指向 chunks/items，允许重建（derived view）

5.5 审计与变更

Run：一次操作的不可变运行记录（ingest/search/memorize/context/export/import/eval/cache/replay）

Decision：extract/match/decide 的逐条决策明细（理由、冲突点、引用证据）

ChangeSet：受控写回集合（draft→applied），包含 ops 列表、影响路径、可撤销信息

UndoRecord：undo_last 的逆向记录（或以 ChangeSet 逆操作表示）

5.6 上下文注入与缓存

ContextPack：最终注入包（sections + items + snippets），附 report、budget、trim reasons、digest

CacheArtifact：可复用缓存（embedding cache / context prefix / “warm context”），具备幂等与失效策略

5.7 图谱与时间（可选）

Entity：实体节点（人物/模块/符号/地点/事件…）

Edge：关系边（calls/depends_on/knows/caused_by/appears_in…）

TemporalIndex：事件时间、章节时间定位、before/after/between 支持

5.8 Capsule

CapsuleManifest：导出包清单（entries: path/type/sha256/bytes）、policy_digest、created_at、exporter_version

ImportLog：导入执行记录、冲突解决结果、映射表（source_id remap 等）

6. 模块分解（Module Decomposition）与职责边界

这里给出“强边界模块”（Hard Boundary Modules）。建议按此拆包/目录组织，保证依赖方向稳定。

6.1 umk-core（核心库，业务逻辑所在）
A) storage（真相层与数据库）

canonical_store

读写 canonical 文件（准原子：temp + fsync + rename）

提供 “读当前状态/写入 ChangeSet 应用结果/生成快照”

meta_db

SQLite 连接管理、PRAGMA、事务封装、迁移框架

repos/*

SourceRepo / ChunkRepo / ItemRepo / CardRepo / RunRepo / DecisionRepo / ChangeSetRepo / ContextPackRepo / JobRepo / CacheRepo / ReplayRepo / CapsuleRepo

仅数据访问，不得含业务决策

B) index（多索引适配层）

lex_index：FTS/全文索引 upsert/query

vector_index：VectorStoreAdapter（upsert/query/delete）、EmbedderAdapter

graph_index：GraphAdapter（upsert entities/edges、expand hops）

temporal_index：TemporalAdapter（range query、neighbors）

要求：每个 index 都必须实现 capabilities() 与统一的降级语义。

C) ingest（采集与证据化）

source_manager

冻结原始输入（copy to sources/{id}/raw）

生成 manifest（hash、bytes、uri、captured_at）

幂等去重（同 hash + same uri 可复用）

normalizers

格式规范化（text/markdown/json/yaml/diff/log…）

chunker

生成 EvidenceChunks（locator/span、ordinal、token_estimate）

D) governance（治理写入流水线）

extractor

rules_fallback（必须）

optional LLMExtractorPlugin（可启用）

matcher

hybrid 召回旧条目/chunk（lex+vector）

decider

产生 ADD/UPDATE/DELETE/NOOP + 理由 + 冲突点 + 风险

memorize_service

组织 Run/Decisions

生成 MemoryItemVersion（append-only）

必要时产 ChangeSet(draft)

E) retrieval（检索与上下文构建）

search_service

lex/vector/hybrid 查询

过滤器（project/workspace/scope/kind/time）

降级规则写死

rerank_service（可选）

rule-based / model-based rerank

超时/不可用降级为不 rerank

graph_expand_service（可选）

1~2 hop 扩展，预算约束

deep_retrieve_service（可选）

query rewrite → 分层检索 → 充分性判定 → 收敛停止

contextpack_builder

BudgetPolicy 驱动

输出 pack + report（allocations/selected/trimmed/reasons/digest）

F) changes（受控写回与撤销）

changeset_service

draft/review/apply

apply：对 canonical_store 的准原子写入

undo_service

undo_last(project/workspace)

通过逆向 ops 或基于前快照回滚

G) capsule（导出导入）

export_service

选择 project/workspace 范围

打包 canonical + meta db subset（或全量）+ indexes（可选）

生成 manifest（sha256/bytes/path）

import_service

校验 manifest

冲突策略：reject | rename | merge（merge 必须可审计）

输出 ImportLog 与映射表

H) scheduler（作业调度与并发安全）

job_queue

enqueue/lease/ack/nack/retry/backoff/dead-letter

幂等键（idempotency_key）去重

workers

ingest/embed/index/memorize/context/export/import/eval/cache/replay handlers

强制记录 Run 与结果

I) cache & replay（运行态记忆）

cache_service

创建/读取/失效 CacheArtifact（幂等）

缓存晋升策略（warm context / prefix）

replay_service

根据 run_id/timestamp 构建 ReplaySnapshot

返回当时的证据、条目版本、contextpack、policy_digest、决策链

J) policy（策略与插件系统）

policy_manager

加载 Policy（Budget/Extractor/Conflict/Eval/GraphOntology 等）

计算 policy_digest（用于复现与回归）

plugin_registry

注册与解析 Domain Pack 插件

K) eval & observability（评估与观测）

evaluation_service

write_quality_eval

retrieval/contextpack_quality_eval

domain_consistency_eval（Novel/Coding pack 提供规则）

telemetry

request_id/run_id 贯穿

JSONL 日志、metrics 采集、trace hooks

6.2 umk-interface（薄封装，不得含业务逻辑）
A) umk-rest

HTTP 路由、鉴权（可选）、中间件（request_id、错误封装）、分页与幂等 header 处理

仅调用 core services

B) umk-mcp

MCP tool 定义与参数校验

tool → 调用 core services

输出与 REST DTO 语义一致

C) umk-sdk

对外 SDK（Python 优先），提供：

typed client（本地嵌入/HTTP 两种 transport）

统一错误模型与重试策略

DTO 校验与序列化

6.3 domain-packs（领域包，仅通过插件接入）
A) coding-pack（参考实现）

Schema：Symbol/Module/Test/Error/ADR/Tooling

Extractor：commit diff / stacktrace / build logs

BudgetPolicy：定位信息与工具链优先（file:line、commit hash、commands）

ConflictPolicy：以可复现为核心（版本/分支过滤、冲突提示）

Evaluation：构建/测试通过率、定位成功率、噪声率

B) novel-pack（参考实现）

Schema：Canon/Character/Timeline/Event/Thread/ChapterVersion

BudgetPolicy：Canon/禁忌/本章约束 never-trim 权重最高

ConflictPolicy：Canon locked 默认只产提案；必须 ChangeSet apply；支持 undo

Evaluation：人物属性一致性、时间线冲突、禁忌触发、伏笔闭环

7. 依赖方向与禁止规则（Hard Dependency Rules）
7.1 允许依赖（Allowed）

interface（rest/mcp） → core services

core services → storage/repos、index adapters、policy/plugins

domain packs → plugin interfaces（不得直接依赖 storage 实现细节，除非通过明确 adapter）

7.2 禁止依赖（Forbidden）

umk-rest / umk-mcp 内出现任何业务决策（抽取/匹配/预算/冲突规则）

repos/* 调用 search_service/memorize_service/contextpack_builder 等业务层

domain packs 直接修改 core 的审计链结构（Run/Decision/ChangeSet/ContextPack 的语义不允许被覆盖）

index adapters 回调上层业务（只能被调用，不能反向依赖）

8. 能力开关（Capabilities）与降级规则（Degradation Semantics）

UMK 必须暴露统一能力模型：

8.1 Capabilities（示例）

lex_enabled（默认 true）

vector_enabled（可选）

graph_enabled（可选）

temporal_enabled（可选）

rerank_enabled（可选）

deep_retrieve_enabled（可选）

cache_enabled（可选）

capsule_enabled（默认 true）

8.2 降级语义（必须写死、可测试）

若请求明确指定 mode=vector_only 且 vector 不可用：返回 NotEnabled（不得偷偷降级）

若请求 mode=hybrid 且 vector 不可用：降级 lex-only，并在响应 debug 中标注 degraded=true 与原因

rerank/deep/graph/temporal：不可用或超时 → 返回基础结果并标注 degraded（不得阻塞主流程）

apply/undo：必须强一致（不得降级）；失败必须返回可诊断错误与恢复建议

9. 一致性模型、事务边界与并发安全
9.1 一致性模型（Local-first）

DB 写入：单机强一致（同一事务内写 Run/Decision/ItemVersion/ChangeSet 状态）

Canonical Store 写入：准原子（temp 文件 + fsync + rename），并与 DB 状态同步

9.2 事务边界（必须明确）

ingest：Source 冻结与 Source 记录写入为一个事务；chunk 生成与 index 写入可异步 job

memorize：Run + Decisions + ItemVersion 写入必须同事务；ChangeSet(draft) 同事务

apply_changes：

写 canonical（准原子）

更新 ChangeSet 状态为 applied

写 UndoRecord/前快照引用

三者必须作为一个“准原子单元”（允许实现为两阶段，但必须可恢复）

9.3 并发安全（多进程共享）

SQLite：采用 WAL；写侧需明确定义互斥策略（BEGIN IMMEDIATE / lease）

Job Queue：lease 机制避免重复执行；幂等键防止重复提交

Canonical Store：同一 project/workspace 对 apply 加锁（文件锁或 DB 锁表）

10. 目录契约（Directory Contract，建议标准）

UMK_ROOT 的标准结构建议如下（实现可扩展，但不应破坏语义）：

UMK_ROOT/
  db/umk.sqlite3
  canonical/
    projects/{project_id}/
      workspaces/{workspace_id}/
        canon/...
        state/current_state.json
        chapters/...
        adr/...
  sources/
    {source_id}/
      raw/...
      manifest.json
  index/
    lex/
    vec/
    graph/
    temporal/
  runs/                  # 可选：Run 镜像/导出
  policies/              # 存储已使用策略的可复现定义
  capsules/
    exports/
    imports/
  logs/
    umk.jsonl
  cache/
    artifacts/
  replay/
    snapshots/

11. 统一错误模型、幂等与可观测性（Cross-cutting Concerns）
11.1 错误模型（MUST）

所有接口返回统一错误结构：code、message、details、retryable、request_id

必须区分：NotFound / Conflict / NotEnabled / ValidationError / IOFailure / DBFailure / Timeout

11.2 幂等（MUST）

所有写接口支持 idempotency_key（或 header）

ingest/memorize/apply/import/export 等必须可幂等重放（重复调用不产生重复副作用）

11.3 可观测性（MUST）

request_id/run_id 全链路贯穿（日志、DB、响应）

JSONL 结构化日志（ts、level、request_id、run_id、project_id、workspace_id、event、latency_ms）

metrics：请求量、延迟、失败率、队列积压、索引耗时、chunk 数、contextpack token、降级次数、apply/undo 成功率

12. 安全与隔离（Security & Isolation）

project/workspace 逻辑隔离：所有查询与写入必须带过滤器并在服务端强制校验

Capsule：支持签名/加密（可选）；至少必须支持 sha256 完整性校验

敏感信息：Source 冻结副本支持“脱敏策略插件”（可选），尤其适用于日志/私密文档

13. “完整功能版”交付的最小闭环（架构层验收口径）

本架构被认为“可投入开发并可验收”，至少需要满足：

存储闭环：Source 冻结、Chunk 不可变、Item/Card 版本链、Run/Decision、ChangeSet apply/undo、ContextPack report

检索闭环：Lex 必须可用；Vector 可选但有清晰能力声明与降级；ContextPack 可复现（digest）

治理闭环：memorize 默认 dry_run，apply 才写 canonical；undo_last 可工作

Capsule 闭环：export/import + manifest 校验 + 冲突策略 + 运行日志

调度闭环：job_queue + worker 能处理至少 embed/index/memorize/context/eval 任意两类异步任务

评估闭环：至少具备写入质量与 ContextPack 质量的可执行评估（规则/模型均可），并写入可观测数据
