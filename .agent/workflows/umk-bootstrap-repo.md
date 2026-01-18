---
description: 
---

bootstrap the repo for umk delivery (idempotent).

1) ensure folders exist:
   - docs/
   - artifacts/logs/
   - artifacts/screenshots/
   - src/
   - tests/

2) ensure runtime ssot files exist (create if missing):
   - docs/plan.md
   - docs/acceptance-spec.md
   - docs/progress.md
   - docs/decisions.md

3) install/verify gate suite:
   - run: bash scripts/gate/install_gate_suite.sh (best-effort)
   - verify: python scripts/gate/runners/umk_gate_runner_strict.py --help

4) create gate wrappers (bash + powershell) if missing:
   - scripts/gate-all.sh
   - scripts/gate-all.ps1
   wrappers must call the strict gate runner and write logs to artifacts/logs/.

5) run gates once (best-effort) via the wrappers and report:
   - pass/fail
   - log file path
