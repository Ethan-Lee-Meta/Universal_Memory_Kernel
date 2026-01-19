# Testing Playbook

## 1. Pytest（单元/集成/契约）

- **命令（可复制执行）**：
  ```bash
  ./.venv/bin/python -m pytest      # macOS/Linux
  .venv\\Scripts\\python -m pytest  # Windows
  ```
- **如何运行**：先激活 `.venv` 并 `pip install -r requirements.txt`，在仓库根目录执行上述命令，`tests/test_comprehensive.py` 使用 FastAPI 的 `TestClient`，不需要额外启动服务。该套件覆盖功能、安全、可靠性、性能、可观测性、兼容性、回归、Smoke 等分类；可通过 `-m`/`-k` 做标记或关键词过滤（例如：`python -m pytest -m contract`）。
- **备注**：`tests/conftest.py` 会自动创建临时 `UMK_ROOT`、执行迁移并在结束时清理，保持本地环境干净；如新增契约或 fixture，重新跑一遍以确保全面通过。

## 2. Ops 测试链（common、compat、fault、obs、perf、security）

### 准备
- 先在本机启动 UMK 服务（PowerShell）：
  ```powershell
  .\scripts\run-server.ps1
  ```
- 如果需要自动寻找端口并记录日志，可改用：
  ```powershell
  pwsh scripts/start-server-fallback.ps1 -StartPort 8787 -MaxPort 8800
  ```
- 这两个命令都会设置 `UMK_ROOT`（默认 `./umk_data`）和 `UMK_PORT`（默认 7000），且确保 `.venv` 中的依赖可用。Linux/macOS 可安装 PowerShell Core (`pwsh`) 后运行等效命令。

### 运行主控脚本
- **命令（可复制执行）**：
  ```powershell
  pwsh scripts/run-all-suites.ps1 -BaseUrl http://127.0.0.1:7000 -UmkRoot ./umk_data
  ```
- **如何运行**：上述脚本会调用 `scripts/common/TestUtils.ps1` 提供的上下文，然后依次运行 `perf_benchmark`、`security/sec_suite`、`compat_golden`、`obs_suite`、`fault_suite`，保持共享的 `BaseUrl` 与 `UmkRoot`；输出集中到 `OutDir`（默认 `./out/suite_run_<timestamp>` 或 `UMK_ROOT/out/...`）。
- **可选参数**：`-IncludeSoak` 会附加 `perf/perf_soak.ps1`，`-ExitOnFail` 遇第一次失败立即退出，`-OutDir <path>` 自定义产出目录。
- **输出内容**：每个子套件都会生成请求/响应快照、`gate_report` 风格日志、summary JSON 以及 `responses/`、`db/`、`fs/`、`tmp/` 子目录，用于后续分析。

## 3. Gate 测试（自动探活 + 启动服务）

### 推荐命令
- **命令（可复制执行）**：
  ```bash
  bash scripts/gate/gate_oneclick.sh
  ```
- **如何运行**：该脚本会检查 `/v1/health`，如果服务已就绪直接启动 runner；否则在 `UMK_PORT`（默认 7000）启动 `uvicorn app.main:app`，等待健康检查通过并在退出时关闭服务，最后调用 `scripts/gate/runners/umk_gate_runner_strict.py`（`--base-url`/`--umk-root`/`--out-dir` 自动设置为 `artifacts/gate_runs/<timestamp>`）。

### 可选替代
- 如果你已经管理了服务运行，可以用更轻量的包装器直接执行 runner：
  ```bash
  scripts/gate/gate_all.sh
  ```
- 或 PowerShell 版本：
  ```powershell
  pwsh scripts/gate/gate_all.ps1
  ```
- 这些脚本只负责调用 runner，仍然接受 `BASE_URL`、`UMK_ROOT`、`OUT_DIR` 环境变量。

### gate runner 覆盖范围
- 严格门禁程序 `scripts/gate/runners/umk_gate_runner_strict.py` 会产出 `gate_report.json` 以及 `responses`/`db`/`fs`/`tmp`/`logs` 等目录，并提供如下阶段记录：
  - **Common**：`G0_HEALTH`/`G0_METRICS` 确保服务在线并暴露监控。
  - **兼容**：`G1_CAPS` 锁定 `/v1/capabilities` 结构，验证 `data.features` 字段。
  - **容错 & 可靠**：`G2`~`G5` 依次创建项目/工作区/源/索引，对变更集（`G10_CHANGESET`）的 apply/undo 和锁也做证明。
  - **性能**：`G7_SEARCH`、`G8_CONTEXTPACK`、`G9_MEMORIZE` 测量延迟并保存直方图证据。
  - **可观测性**：重复的 metrics 检查、`G9_MEMORIZE` dry-run DB 证明、`G14_EVAL`（搜索/上下文包/写质量）保证指标上报。
  - **安全**：`G13_CAPSULE` 输出/导入胶囊，校验 manifest 和冲突处理。
  - **附加能力**：`G11_CACHE`、`G12_REPLAY` 仅在 `activation_cache` 启用时跑缓存/重放流程。
- **判定规则**：`gate_report.json` 中不含 `FAIL` 即视为 PASS，`SKIP` 仅允许因能力关闭或依赖缺失（如缓存不启用）。

### 小贴士
- 运行前先设置 `UMK_ROOT` 为你的数据目录，`gate_oneclick.sh` 会把该变量传给服务和 runner。
- 输出与 proof 位于 `artifacts/gate_runs/<timestamp>`，`responses/` 里有 HTTP 快照，`db/`/`fs/` 保留数据库或文件系统检查结果。
- 运行完成后先看控制台和 `logs/gate_runner_strict.log`，查看是哪一步失败并定位问题。
