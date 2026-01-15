UMK SSOT-Aligned Spec Bundle (v1.0)

内容：
- 01–08：已按 SSOT + Contract Lock Addendum 对齐的规格文件
- UMK_Contract_Lock_Addendum_v1.0.md：对开放 DTO/语义的锁定补遗
- scripts/gate/runners/umk_gate_runner_strict.py：严格门禁 Runner
- scripts/gate/install_gate_suite.sh：Gate Suite 安装脚本（如需生成本地 scripts/gate）

建议使用：
1) 以 OpenAPI v2 + Addendum 为唯一契约权威
2) 以 07 为唯一验收 SSOT（断言与 Gate 编号）
3) 以 Runner 严格模式执行门禁并生成 out/<run_ts> 证据

