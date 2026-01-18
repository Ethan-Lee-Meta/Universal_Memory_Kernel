# UMK Gate Harness（可执行测试代码 + 测试文档）

本文件提供一份**可直接运行的 PowerShell Gate Harness**（`gate-all.enhanced.ps1`），用于在 Windows/PowerShell 环境下对 UMK 进行：

- P0：**Strict Gate Runner（python）端到端功能覆盖**（契约/功能/证据链/ChangeSet/Capsule 等）
- P0：**Meta 探针**（health/capabilities/metrics）与环境留证
- P1：**契约探针**（OpenAPI 发现后，对安全的 GET 端点做 envelope/headers 验证）
- P1：**边界/负例探针**（OpenAPI 发现后，对端点做“最小非法请求”以验证 envelope+error 形状）
- P1：**读压测/Soak**（安全 GET 端点并发压测，输出 p50/p95/p99 与错误率）

> 说明：严格意义上的“完整功能需求覆盖（写路径、幂等、治理、不可变触发器、安全导入、回滚）”依赖 **Strict Gate Runner**。  
> 本 Harness 负责把它变成“一个命令可跑、可留证、可诊断、可扩展”的工程化入口，并补齐边界/压力/稳态的通用探针。

---

## 1. 下载与文件清单

- 可执行脚本：`gate-all.enhanced.ps1`
- 输出目录：默认 `out/YYYYMMDD_HHMMSS/`（可用 `-OutDir` 覆盖）
- 产物：
  - `gate_report.json`：总报告（PASS/FAIL、suite 结果）
  - `env.json`：环境与参数快照
  - `responses/*`：health/capabilities/metrics/openapi 与 probe 的原始输出
  - `logs/*`：python runner stdout/stderr
  - `summaries/*`：load/soak 指标（p50/p95/p99、error_rate）

---

## 2. 运行要求

- 推荐：PowerShell 7+（`pwsh`）
- UMK 服务已启动并可访问（默认：`{BaseUrl}/v1/health`）
- Python 可用（若启用 Strict Runner）：`python` 在 PATH，或使用 `-PythonExe`

---

## 3. 最常用命令（复制即可运行）

### 3.1 最小 P0（严格端到端 Gate）
```powershell
pwsh ./gate-all.enhanced.ps1 `
  -BaseUrl http://127.0.0.1:7000 `
  -UmkRoot E:\UMK_ROOT `
  -TimeoutSec 60 `
  -WaitSec 10 `
  -Strict
```

### 3.2 P0 + 边界/契约探针（推荐）
```powershell
pwsh ./gate-all.enhanced.ps1 `
  -BaseUrl http://127.0.0.1:7000 `
  -UmkRoot E:\UMK_ROOT `
  -Strict `
  -IncludeContract `
  -IncludeBoundary
```

### 3.3 加读压测（安全 GET）
```powershell
pwsh ./gate-all.enhanced.ps1 `
  -BaseUrl http://127.0.0.1:7000 `
  -UmkRoot E:\UMK_ROOT `
  -Strict `
  -IncludeLoad `
  -Concurrency 25 `
  -LoadSeconds 60
```

### 3.4 Soak（长稳）
```powershell
pwsh ./gate-all.enhanced.ps1 `
  -BaseUrl http://127.0.0.1:7000 `
  -UmkRoot E:\UMK_ROOT `
  -Strict `
  -IncludeLoad `
  -Concurrency 20 `
  -SoakMinutes 120
```

---

## 4. 参数说明（摘要）

- `-BaseUrl`：UMK API Base URL  
- `-UmkRoot`：Local-first 根目录（将被创建/复用）  
- `-OutDir`：输出目录（默认：repo 下 out/时间戳）  
- `-Strict`：启用严格 runner（默认 true）  
- `-SkipStrictRunner`：跳过 strict runner（仅做探针/压测；通常不用于验收）  
- `-RunnerPath`：显式指定 strict runner 脚本路径  
- `-PythonExe`：python 可执行文件路径或命令名  
- `-IncludeContract`：对安全 GET 端点进行 envelope/headers 验证  
- `-IncludeBoundary`：对端点进行最小非法请求验证 envelope+error 形状  
- `-IncludeLoad`：读压测（安全 GET）  
- `-Concurrency / -LoadSeconds / -SoakMinutes`：压测参数  
- `-ContinueOnFail`：失败后继续执行后续 suite（默认仍产出完整报告）

---

## 5. “完整性覆盖”的落地方式

1) **功能/需求完整性（P0）**：由 Strict Gate Runner 完成端到端序列（Project/Workspace/Policy/Source/Ingest/Search/ContextPack/Memorize/ChangeSet/Undo/Capsule/Eval/Obs/DB）。  
2) **边界/负例（P1）**：Harness 用 OpenAPI 自动枚举端点，并发起最小非法请求（空 body、缺 path param、无效 query）以验证 **Envelope + Error shape**。  
3) **压力/稳态（P1）**：对安全 GET 端点做并发压测与 soak，输出延迟分位与错误率；避免对写路径做破坏性压力。  
4) **可留证**：所有请求响应、runner 日志、汇总 JSON 按 OutDir 固化，便于审计与回归对比。

---

## 6. 源码交付

源码作为独立文件交付：`gate-all.enhanced.ps1`。你可以将其直接替换仓库中的 `gate-all.ps1`（建议先备份原文件）。

