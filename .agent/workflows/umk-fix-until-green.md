---
description: 
---

---
description: loop: run gates -> fix minimal -> rerun until green; update progress with evidence
---

goal:
- achieve gate PASS (no FAIL) using minimal changes
- record PASS evidence in docs/progress.md
- do not loop when the environment is not ready (BLOCKED)

loop:
1) run /umk-run-gates and capture:
   - status (PASS/FAIL/BLOCKED)
   - evidence out-dir (artifacts/gate_runs/<run_ts>/)

2) if PASS:
   - append a new "RUN <run_ts> (PASS)" entry to docs/progress.md with:
     - command used
     - out-dir
     - pointers to gate_report.json/env.json/logs
   - stop.

3) if BLOCKED (exit code 3; server unreachable or /v1/health missing):
   - do not attempt code fixes (environment not ready)
   - append a "BLOCKED <run_ts>" entry to docs/progress.md with:
     - last out-dir
     - reason: server not running or health endpoint not reachable
     - minimal decision needed: start server at UMK_BASE_URL and implement GET /v1/health -> 200
   - stop.

4) if FAIL:
   - diagnose minimal root cause:
     - logs/runner_stderr.txt first
     - gate_report.json for failing gate ids
   - implement the smallest possible fix (plus tests if required)
   - rerun /umk-run-gates
   - repeat until PASS or a hard blocker is detected

stop conditions (only):
- BLOCKED per step 3
- permissions/denylist blocks required actions
- missing critical requirement text prevents deterministic fix
- irreversible risk
