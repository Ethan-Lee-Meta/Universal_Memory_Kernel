UMK Capsule Spec（完整版，Implementation-Ready）

文档类型：Capsule Export/Import Specification（可直接开发与验收）
目标：定义 UMK 的可携带导出层（Portable Capsule）在**格式、清单、完整性校验、导出/导入流程、冲突处理、幂等与审计、可选安全（签名/加密）、可选回放（replay）**等方面的端到端行为。
适用范围：Local-first 单机为基线；同一规范支持服务化（REST）与嵌入式 SDK。

1. 设计目标与硬约束
1.1 目标（MUST）

可携带：一个 capsule 可以把某个 project_id（及其 workspace）完整迁移到另一台机器的 UMK_ROOT。

可验证：每个文件/对象有强完整性校验（sha256），导入时必须逐项校验。

可审计：导出与导入必须产生 Run(kind=export/import) 审计记录，并输出结构化结果（统计、映射、冲突清单）。

可冲突处理：提供明确的冲突策略 reject | rename | merge，行为可测试。

可降级：索引（lex/vector/graph/temporal）可不随 capsule 携带；导入后可重建。

可复现：支持可选携带 replay 资产（runs/decisions/contextpacks/replay_snapshots），便于回放调试与回归。

安全：防止 ZipSlip（路径穿越）、zip bomb、超大文件与权限滥用；提供可选签名/加密。

1.2 不允许（MUST NOT）

不允许导入时写入 capsule 之外声明的任意路径。

不允许在未通过 manifest 校验（格式/版本/哈希/限制）时继续导入。

不允许“悄悄合并”改变语义：merge 必须生成可追溯映射与冲突报告。

2. Capsule 类型与格式版本
2.1 Capsule 类型

Type A（标准包）：zip + manifest.json（基线必须实现）

Type B（单文件包，可选）：单文件容器格式（例如自定义 .umkc），对上层接口透明；若未实现可不支持。

本规范以 Type A 为基线；Type B 仅规定接口与必要字段映射，允许后置实现。

2.2 格式版本

format: "UMK_CAPSULE"

format_version: "1.0"（基线）

必须支持向前兼容：导入端对未知字段忽略，但对未知 format_version 必须 UNSUPPORTED_VERSION。

3. Capsule 内容分层与默认包含项
3.1 导出范围（Scope）

Capsule 支持两种导出粒度：

Project Capsule：包含 project_id 下选定的 workspace_ids[]（默认全部）。

Workspace Capsule：仅包含一个 workspace（常见于 Novel/Coding 分离迁移）。

3.2 内容组件（Components）

每个 capsule 由若干组件组成，导出时可配置是否包含（基线必须支持最小闭环）：

基线必须包含

canonical/：File-first 真相层（必须）

meta/：元数据导出（必须；推荐逻辑导出 JSONL）

manifest.json：清单（必须）

可选包含

sources/：冻结原始来源（raw + manifest）（默认 true，允许关闭）

indexes/：索引快照（默认 false；导入后可重建）

cache/：运行态缓存（默认 false）

replay/：回放资产（默认 false）

signatures/：签名与证书（可选）

encryption.json：加密元信息（可选；若加密必须包含）

3.3 推荐默认配置

include.sources=true（迁移/协作更完整）

include.indexes=false（避免适配器差异与体积膨胀）

include.cache=false（默认不迁移运行态）

include.replay=false（只有调试/回归场景才启用）

4. 目录结构（Type A：ZIP 内部结构）

ZIP 内必须为以下结构（允许扩展，但不得破坏语义）：

manifest.json
canonical/
  projects/{project_id}/workspaces/{workspace_id}/...
meta/
  meta_dump/
    table_project.jsonl
    table_workspace.jsonl
    table_source.jsonl
    table_evidence_chunk.jsonl
    table_memory_item.jsonl
    table_memory_item_version.jsonl
    table_memory_item_link.jsonl
    table_memory_card.jsonl
    table_memory_card_version.jsonl
    table_memory_card_link.jsonl
    table_run.jsonl
    table_decision.jsonl
    table_changeset.jsonl
    table_changeset_op.jsonl
    table_undo_record.jsonl
    table_context_pack.jsonl
    table_entity.jsonl
    table_edge.jsonl
    table_temporal_event.jsonl
    table_job.jsonl
    table_cache_artifact.jsonl
    table_replay_snapshot.jsonl
    table_eval_result.jsonl
    ... (可选表)
  meta_schema.json           # 导出表清单与字段版本（必须）
sources/                      # 可选
  {source_id}/raw/...
  {source_id}/manifest.json
indexes/                      # 可选
  lex/...
  vec/...
  graph/...
  temporal/...
replay/                       # 可选
  runs/{run_id}.json          # 可选镜像
  snapshots/{snapshot_id}.json
cache/                        # 可选
  artifacts/...
signatures/                   # 可选
  manifest.sig
  signer.json
encryption.json               # 可选

5. Manifest 规范（必须实现）
5.1 manifest.json 顶层结构
{
  "format": "UMK_CAPSULE",
  "format_version": "1.0",
  "capsule_id": "ulid/uuid",
  "created_at": "UTC_ISO",
  "exporter": {
    "name": "umk",
    "version": "x.y.z",
    "build": "optional"
  },
  "scope": {
    "project_id": "proj_...",
    "workspace_ids": ["ws_..."],
    "export_kind": "project|workspace",
    "include_sources": true,
    "include_indexes": false,
    "include_cache": false,
    "include_replay": false
  },
  "policy": {
    "policy_digest": "sha256",
    "pack_name": "coding_reference_pack|novel_reference_pack|..."
  },
  "state": {
    "base_state_digest": "sha256",
    "fileset_digest": "sha256"
  },
  "entries": [
    {
      "path": "canonical/projects/.../state/current_state.json",
      "role": "canonical",
      "content_type": "application/json",
      "bytes": 1234,
      "sha256": "..."
    }
  ],
  "meta": {
    "export_mode": "logical_dump|sqlite_snapshot",
    "tables": [
      { "name": "source", "rows": 12, "schema_version": 1 }
    ],
    "row_counts": { "source": 12, "evidence_chunk": 240 }
  },
  "limits": {
    "max_total_bytes": 0,
    "max_entry_bytes": 0,
    "max_entries": 0
  },
  "security": {
    "signed": false,
    "encrypted": false,
    "signature_alg": "",
    "encryption_alg": ""
  }
}

5.2 entries[] 规范（必须）

每个 entry 必须包含：

path：ZIP 内相对路径（必须使用 /，不得以 / 开头）

role：canonical|meta|source|index|cache|replay|signature|encryption

content_type：MIME（最少提供 text/plain、application/json、application/octet-stream）

bytes：文件大小

sha256：对原始 bytes 的 sha256（十六进制小写）

禁止

path 包含 ..、以 ~、以驱动器符开头、或包含反斜杠 \（导入必须拒绝）

bytes 与实际不一致（导入必须拒绝）

5.3 Digest 计算（必须）

fileset_digest：对 entries 按 path 字典序排序后，计算：

sha256( canonical_json([ {path, sha256, bytes} ... ]) )

base_state_digest：对导出范围内的关键真相文件集合（至少 current_state.json）计算 workspace_state_digest（路径→hash 排序后再 sha256）

6. Meta 导出格式（基线推荐：逻辑导出 JSONL）
6.1 meta_schema.json（必须）

导出 meta 时必须提供 meta/meta_schema.json，描述：

export_mode

tables[]：每张表导出字段清单、字段类型、主键字段、不可变字段（供导入端校验）

schema_version：用于向前兼容（不是 SQLite migration 号，而是 dump schema 的版本）

示例（简化）：

{
  "export_mode": "logical_dump",
  "schema_version": 1,
  "tables": [
    {
      "name": "evidence_chunk",
      "primary_key": ["chunk_id"],
      "immutable": true,
      "columns": ["chunk_id","project_id","workspace_id","source_id","ordinal","locator_json","content_text","content_hash","token_estimate","created_at","created_run_id"]
    }
  ]
}

6.2 JSONL 行格式（必须）

每个 table_*.jsonl 每行一个 JSON 对象，对应表的一行记录：

字段必须为列名

不允许额外字段（导入端可选择忽略或报错；建议“忽略未知字段但记录 warning”）

行顺序不做语义要求，但推荐按主键排序以便可 diff


6. API DTO 与 Capsule 文件格式的层次区分（必须）

- 对外 API 请求体字段以 include/security/format_version/conflict_policy 为准（本文件 7.1/8.1）。
- Capsule 包内 manifest.json 属于文件格式层，可包含 scope/include_sources 等内部字段；这些字段不构成对外 API 契约，不应反向要求 API DTO 使用同名字段。

7. Export 规范（导出流程）
7.1 ExportRequest（输入 DTO，锁定版：对外契约）

{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "format_version": "v1_zip|v2_capsule",
  "include": {
    "sources": true,
    "indexes": false,
    "cache": false,
    "replay": false
  },
  "security": {
    "signed": false,
    "encrypted": false,
    "signing": { "alg": "ed25519", "key_id": "optional" },
    "encryption": { "kdf": "argon2id|scrypt", "cipher": "aes-256-gcm", "key_id": "optional" }
  }
}

说明（必须）：
- 幂等通过 HTTP 头 Idempotency-Key 实现（Gate/Runner 必须使用头部；服务端若兼容旧字段别名必须输出 warnings 记录）
- ExportRequest 不再暴露 output.target_path；导出产物路径由服务端生成并在响应 data.capsule_path 返回


7.2 导出一致性（Snapshot）要求

导出必须生成一致快照，推荐实现：

获取 workspace 读锁或导出锁（避免 apply 同时改动）

计算 base_state_digest

采集文件列表（canonical + 可选 sources + 可选 replay/cache/index）

生成 manifest.entries，并计算 fileset_digest

写入 ZIP：先写所有文件，再写 manifest.json（或最后覆盖写）

若无法持锁（例如仅文件系统导出），必须在 manifest 中标记 state.base_state_digest 为空并记录 warnings；但基线建议必须提供 digest。

7.3 选择哪些文件（Deterministic File Selection）

canonical：导出范围内所有文件（递归）

sources：按导出范围内的 source 表记录导出冻结副本（或根据配置只导出 manifest，不导出 raw）

meta_dump：导出 meta_schema.json 声明的表

indexes/cache/replay：仅当 include=true

文件列表顺序必须稳定（按 path 字典序），确保 fileset_digest 可复现。

7.4 ExportRun（审计）

导出必须创建：

Run(kind="export", status="started")

完成后写 output_json：

capsule_id、target_path、entries_count、total_bytes、base_state_digest、fileset_digest

包含统计（每类组件大小与文件数）

失败写 error_json（含阶段：collect/build_zip/write_manifest）

8. Import 规范（导入流程）
8.1 ImportRequest（输入 DTO，锁定版：对外契约）

{
  "capsule_path": "path/to/capsule.zip",
  "conflict_policy": "reject|rename|merge",
  "security": {
    "verify_signature": false,
    "decrypt": false,
    "trust": { "allowed_key_ids": ["optional"] }
  }
}

说明（必须）：
- 幂等通过 HTTP 头 Idempotency-Key 实现（Gate/Runner 必须使用头部；服务端若兼容旧字段别名必须输出 warnings 记录）
- ImportRequest 不再暴露 target/options；导入目标与重建索引策略由服务端按 conflict_policy 与 capabilities 执行


8.2 导入阶段划分（必须）

导入必须按阶段执行，并在失败时给出可诊断信息：

Phase 0：预检（Preflight）

打开 ZIP，读取 manifest.json

校验：

format/format_version

entries path 合法性（无 ..、无绝对路径）

entries 数量与 size 限制（防 zip bomb）

可选：签名/加密元信息存在性

若 verify_signature=true：先验证签名（失败直接终止）

若 decrypt=true：解密（失败终止）

抽样或全量校验 entry sha256（建议全量；至少 canonical+meta 必须全量）

Phase 1：解包到 staging（Stage Extraction）

解包到 UMK_ROOT 下的临时目录：
capsules/imports/.staging/{import_run_id}/...

解包必须执行路径穿越防护：最终落盘路径必须在 staging 根目录下

记录 total_bytes，超出阈值立即终止

Phase 2：规划（Plan）

解析 meta_dump，构建导入计划：

识别导入范围（project/workspaces）

冲突检测（见第 9 节）

生成 ID 映射（id remap）

生成文件写入计划（canonical copy/rename/merge）

输出 ImportPlan（写入 import result_json 的 plan 部分）

Phase 3：执行（Execute）

获取目标 workspace 写锁（尤其是 merge）

按冲突策略执行：

canonical 导入

meta 导入（append-only + remap）

sources 导入（可选）

replay/cache 导入（可选）

写入 Run(kind="import") 的 output_json：

映射表（source_id/item_id/version_id/card_id/entity_id…）

冲突清单与解决方式

导入统计

Phase 4：后处理（Post）

若 rebuild_indexes=true：创建 job 触发重建（lex/vector/graph/temporal 按 capability）

清理 staging（成功后可延迟清理，失败必须保留以便诊断，或提供 cleanup 命令）

9. 冲突检测与冲突策略（Conflict Policy）
9.1 冲突检测对象

导入时必须至少检测：

project_id 冲突：目标 UMK_ROOT 是否已存在同 project_id

workspace_id 冲突：同 workspace_id 是否存在

canonical 文件冲突：同路径文件是否存在且 hash 不同

Source 冲突：同 (project_id, workspace_id, content_hash) 是否已存在

ID 冲突：source_id/chunk_id/item_id/version_id 等主键是否已存在（逻辑导入时常见）

稳定键冲突（可选但推荐）：同 stable_key 的 item 在目标已存在且 payload 不同（merge 需要）

9.2 冲突策略定义
A) reject（拒绝）

若检测到任何冲突（项目/工作区/文件/主键/稳定键）→ 立即失败

输出 conflicts[] 清单（每条含 type、path/id、reason、suggested_fix）

适用：严格迁移、避免意外覆盖。

B) rename（改名导入）

规则：

如果 project_id 已存在：生成新 project_id（例如追加 -import-{short}）（v1 对外契约不暴露 target；由服务端按 conflict_policy 与内部策略决定）

workspace_id 冲突：按映射表生成新 workspace_id（或用户提供 map）

canonical 路径随 project/workspace 跟随重定向，因此文件冲突通常被规避

meta 记录中所有引用 project_id/workspace_id 必须按映射重写（导入端完成）

IDs（source_id、item_id 等）仍可能冲突：对冲突 ID 必须 remap 成新 ID，并记录 mapping

适用：把 capsule 作为“并行副本”导入，不与现有项目融合。

C) merge（融合）

merge 是最复杂但最强能力，必须满足可审计、可回滚（通过 ChangeSet 或等价机制），并且严格 append-only：

merge 的最低要求（MUST）

canonical：不得直接覆盖目标 canonical；必须通过以下之一：

生成 ChangeSet(draft) 作为导入提案，再由 apply_changeset 执行（推荐）；或

在导入过程中内部模拟 apply（同样执行 gate 与 staging），但必须产出等价 ChangeSet/UndoRecord 审计。

meta：append-only 导入 version 链；对“重复但等价”的记录可以去重；对不等价冲突必须保留两套版本并建立 supersede/notes（由 conflict policy 决定）。

sources：以 content_hash 去重；重复 source 不重复拷贝 raw，但必须记录引用关系映射。

merge 的合并规则（建议默认）

Source：同 content_hash → 复用现有 source_id（不 remap），仅补充 tags/meta（若允许，建议走新版本或 append 记录；不要覆写）

EvidenceChunk：若来自相同 source 且 (ordinal, content_hash) 相同 → 复用；否则 remap 新 chunk_id

ItemVersion/CardVersion：若 payload_digest 相同且 evidence_links 相同 → 复用；否则导入为新版本并标注 origin=import

Item 的 stable_key 冲突：

Coding：允许并存（两个 item），但建议创建一条决策/notes 指向冲突；或按 policy 选择 merge_plan 生成新版本（需审批）

Novel：涉及 locked canon/fixed_traits/timeline 核心字段冲突必须变为 ChangeSet(draft)，等待审批

10. ID 映射（Remap）规范
10.1 为什么需要 remap

当导入目标已有相同主键 ID（例如 item_id 已存在但内容不同），必须 remap 新 ID 以避免覆盖。

10.2 Remap 输出（必须）

导入结果必须输出 mapping（写入 import result_json），至少包含：

{
  "id_map": {
    "project_id": { "old":"new" },
    "workspace_id": { "old":"new" },
    "source_id": { "old":"new_or_reused" },
    "chunk_id": { "old":"new_or_reused" },
    "item_id": { "old":"new" },
    "item_version_id": { "old":"new" },
    "card_id": { "old":"new" },
    "card_version_id": { "old":"new" },
    "entity_id": { "old":"new" },
    "edge_id": { "old":"new" }
  }
}

10.3 Remap 规则（确定性）

基于冲突对象生成新 ID：new_id = ULID()

remap 必须在导入计划阶段一次性生成并冻结（同一导入重试保持一致，依赖 idempotency_key）

remap 之后必须重写所有引用字段：

外键字段（source_id、chunk_id、item_id、supersedes_version_id 等）

JSON 内部引用（如 evidence_refs_json、manifest_json、pack_json 等）——必须提供统一的“JSON 引用重写器”。

11. 安全：签名与加密（可选但规范化）
11.1 签名（Signing）

若 security.signed=true：

ZIP 内必须包含：

signatures/manifest.sig（对 manifest.json 原始 bytes 的签名）

signatures/signer.json（包含签名算法、证书指纹、公钥或证书链）

导入若 verify_signature=true：

必须先验证签名再校验 entries 哈希（避免篡改 manifest）

推荐算法

Ed25519（实现简单，签名短）

11.2 加密（Encryption）

若 security.encrypted=true：

ZIP 内必须包含 encryption.json，描述：

kdf: scrypt|argon2id

cipher: aes-256-gcm

salt、nonce、wrapped_key（如采用密钥封装）

encrypted_entries: 哪些 entry 被加密（可全包或部分）

加密粒度建议：

简化实现：整包加密（ZIP 外层容器加密）

或每个 entry 加密（复杂但可部分公开）

导入若 decrypt=true：

必须在校验哈希前完成解密（哈希对明文计算）

11.3 安全限制（必须）

导入必须强制限制：

max_entries（例如 200k 上限，默认更小，可配置）

max_total_bytes（例如 10GB 上限，可配置）

max_entry_bytes（例如 1GB 上限，可配置）

解压比（zip bomb 防护）：实际解压总大小不得超过压缩包大小 * R（例如 200）

12. Index、Cache、Replay 的导入策略
12.1 Index（默认不导入）

即使 capsule 含 indexes，导入端也可以选择忽略并重建。

若选择导入 indexes：

必须校验索引适配器兼容性（index metadata 需声明 index_backend 与 version）

不兼容则降级为“忽略并重建”，并记录 warning

12.2 Cache（默认不导入）

cache 属于运行态记忆，默认不迁移；若导入必须标记为 expired 或设置短 TTL（避免跨环境错误复用）

12.3 Replay（可选导入）

replay 资产用于调试与回归，导入时必须保持不可变与引用完整性

若导入了 run/decision/contextpack：

必须重写其中的 ID 引用（按 id_map）

并在输出中标注 imported_replay=true

13. 错误码与结果（Errors & Results）
13.1 Export 错误码（建议）

EXPORT_TARGET_EXISTS（overwrite=false）

IO_FAILURE（读写失败）

LOCK_TIMEOUT（无法获得导出锁）

HASH_FAILURE（计算失败）

INTERNAL_ERROR

13.2 Import 错误码（建议）

UNSUPPORTED_VERSION

INVALID_MANIFEST（字段缺失/类型错误/entries 不一致）

PATH_TRAVERSAL_DETECTED

HASH_MISMATCH

SIGNATURE_INVALID（若启用验证）

DECRYPT_FAILED

LIMIT_EXCEEDED（bytes/entries/ratio）

CONFLICT_DETECTED（reject 策略）

MERGE_DENIED_BY_GATE（merge 触发门禁）

IO_FAILURE

IDEMPOTENCY_KEY_CONFLICT

13.3 ImportResult（输出 DTO，必须）
{
  "import_id": "ulid",
  "status": "succeeded|failed|partial",
  "conflict_policy": "reject|rename|merge",
  "id_map": { "...": "..." },
  "conflicts": [
    { "type":"canonical_file", "key":"path", "detail":"...", "resolution":"renamed|merged|rejected" }
  ],
  "stats": {
    "files_imported": 0,
    "sources_imported": 0,
    "rows_imported": { "source": 0, "evidence_chunk": 0 },
    "indexes_rebuilt": false
  },
  "warnings": [ "..." ]
}


partial 仅允许在“可选组件导入失败但基线导入成功”的情况下出现；基线组件（canonical+meta+manifest）失败必须 failed。

14. 幂等与可恢复（Idempotency & Recovery）
14.1 幂等（必须）

export/import 接受 idempotency_key

同一个 idempotency_key 的重复请求：

必须返回同一 capsule_id / import_id（或等价结果）

若输入参数不同必须报 IDEMPOTENCY_KEY_CONFLICT

14.2 staging 与崩溃恢复（必须）

export：

建议写到临时文件 target.zip.tmp，完成后原子 rename 为目标文件

import：

staging 目录必须包含 import_plan.json 与 progress.json（便于恢复与诊断）

启动时扫描 .staging/：

若存在未完成导入且未持锁 → 标记为可恢复或可清理（由实现策略决定）

merge 导入若内部生成 ChangeSet：必须可 undo（同 apply/undo 机制）

15. Gate / DoD（验收用例）
15.1 DoD（必须满足）

能导出并导入一个 workspace capsule，导入后 canonical 文件结构完整可读

导入前 manifest 校验、entries 哈希校验都必须生效

reject/rename/merge 三种冲突策略均可执行并有可审计输出

sources 可选导入：开启时 raw 与 manifest 完整，关闭时不应导入 raw

索引重建 job 可触发（即使不导入 indexes）

ZipSlip 与 zip bomb 防护生效（至少路径穿越必须拦截）

导出/导入都有 Run 审计记录与统计

15.2 Gate 测试（建议最少 15 条）

C1：manifest 缺少必填字段 → INVALID_MANIFEST

C2：entries 含 ../ → PATH_TRAVERSAL_DETECTED

C3：某 entry sha256 不匹配 → HASH_MISMATCH

C4：reject 策略遇到 project_id 冲突 → CONFLICT_DETECTED

C5：rename 策略导入到已存在 project → project/workspace 被重映射，文件不覆盖

C6：merge 策略遇到 locked canon 冲突（Novel）→ 生成 ChangeSet(draft) 或 MERGE_DENIED_BY_GATE（按实现选择）

C7：重复导入同 capsule（同 idempotency_key）→ 返回同 import_id

C8：导出 overwrite=false 且目标存在 → EXPORT_TARGET_EXISTS

C9：include.sources=false 导入后 sources 目录为空且 meta 仍可用

C10：include.indexes=true 但不兼容 → 忽略并重建，warnings 记录

C11：zip bomb（entries 很多/解压比超限）→ LIMIT_EXCEEDED

C12：导入过程中崩溃模拟（保留 staging）→ 重启可恢复或可安全失败并提示清理

C13：签名验证失败 → SIGNATURE_INVALID（若启用）

C14：解密失败 → DECRYPT_FAILED（若启用）

C15：merge 后 id_map 引用一致性校验通过（外键与 JSON 引用均被重写）

16. 实施建议（不改变规范，仅降低实现风险）

基线优先：先实现 meta_export_mode=logical_dump，导入按 append-only 写入 DB；索引全部重建。

merge 的最小落地：merge 时对 canonical 不直接覆盖，统一生成 ChangeSet(draft)（由用户 apply）；这样天然复用 Gate/Undo。

JSON 引用重写器：把所有需要 remap 的 JSON 字段（evidence_refs_json、match_json、pack_json、manifest_json 等）统一通过一套递归替换规则处理，避免遗漏。

清理策略：staging/backup 延迟清理（例如 24h TTL），便于故障排查。

8.X merge 的禁止覆盖规则（硬约束）

- 当 conflict_policy="merge"：服务端不得直接修改 Canonical Store 的真值文件。
- merge 必须走“合并提案”：
  - 成功时返回 merge_proposal（至少包含 changeset_id，状态为 draft），由用户显式 apply 才能写回；
  - 或返回 409 + UMK_ERR_CONFLICT，并在 error.details 中列明不可自动合并的冲突点。
