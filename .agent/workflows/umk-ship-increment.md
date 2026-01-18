---
description: 
---

---
description: implement the next acceptance item(s) end-to-end, then record PASS evidence and mark done
---

goal:
- pick the next unchecked acceptance item(s) in docs/acceptance-spec.md
- implement minimal changes to satisfy them
- run gates and fix until green via /umk-fix-until-green
- once PASS is achieved, record evidence in docs/progress.md and mark acceptance item(s) done

preconditions:
- authority requirements are in 00_Requirements/* (read-only)
- acceptance SSOT exists: docs/acceptance-spec.md
- progress/evidence SSOT exists: docs/progress.md
- gate wrappers exist and are authoritative:
  - scripts/gate-all.sh
  - scripts/gate-all.ps1

steps:
1) select scope (one increment):
   - open docs/acceptance-spec.md
   - choose the next unchecked item(s) (prefer 1 item; at most a small cohesive set)
   - restate the selected AC id(s) and the “then” condition(s) that must be satisfied

2) implement minimal changes:
   - implement only what is needed to satisfy the selected AC item(s)
   - add/update tests as required by failures or spec expectations
   - do not expand scope beyond the selected AC item(s)

3) verify and repair loop:
   - run /umk-fix-until-green
   - capture the PASS evidence out-dir reported by the gate wrapper:
     artifacts/gate_runs/<run_ts>/

4) record evidence (mandatory):
   - append to docs/progress.md a new logbook entry "Run: <run_ts>" including:
     - selected AC id(s)
     - command used (./scripts/gate-all.sh or pwsh ./scripts/gate-all.ps1)
     - out-dir: artifacts/gate_runs/<run_ts>/
     - result: PASS
     - pointers:
       - artifacts/gate_runs/<run_ts>/gate_report.json
       - artifacts/gate_runs/<run_ts>/env.json
       - artifacts/gate_runs/<run_ts>/logs/runner_stdout.txt
       - artifacts/gate_runs/<run_ts>/logs/runner_stderr.txt

5) mark acceptance item(s) done:
   - in docs/acceptance-spec.md, mark the selected item(s) as checked [x]
   - add an inline evidence pointer for each completed item in a short form, e.g.:
     - evidence: artifacts/gate_runs/<run_ts>/

6) stop condition for this workflow:
   - stop after one increment is fully done (PASS + recorded evidence + items checked)
   - do not automatically start the next increment unless explicitly invoked again

blocked handling:
- if /umk-fix-until-green reports BLOCKED (permissions/denylist, missing critical requirement text, irreversible risk):
  - do not mark any item as done
  - append a BLOCKED entry in docs/progress.md with:
    - last evidence out-dir
    - what is blocked
    - minimal decision needed to proceed
