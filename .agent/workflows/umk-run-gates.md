---
description: 
---

---
description: run strict umk gates via wrapper and record evidence location
---

goal:
- run the authoritative gate entrypoint via wrapper
- ensure evidence is written under artifacts/gate_runs/<run_ts>/
- report pass/fail/blocked with the exact evidence path and key excerpt

preconditions:
- UMK_BASE_URL and UMK_ROOT are configured (env or args)
- wrapper exists:
  - scripts/gate-all.sh
  - scripts/gate-all.ps1

steps:
1) run gates via wrapper (preferred):
   - bash/git-bash:
     - ./scripts/gate-all.sh
   - powershell:
     - pwsh ./scripts/gate-all.ps1

2) interpret results:
   - exit code 0: PASS (gate runner succeeded)
   - exit code 3: BLOCKED (server not reachable or /v1/health not OK)
   - other non-zero: FAIL (gate runner executed and found failures or crashed)

3) required outputs (for any run that created out-dir):
   - wrapper prints out-dir path (artifacts/gate_runs/<run_ts>/)
   - out-dir should contain:
     - gate_report.json, env.json, responses/, db/, fs/, tmp/
     - logs/* (gate_command.txt, health_*.txt, runner_stdout/stderr)
     - screenshots/ (optional)

4) summarize:
   - status: PASS / FAIL / BLOCKED
   - evidence out-dir: artifacts/gate_runs/<run_ts>/
   - key logs:
     - logs/health_stderr.txt (if BLOCKED)
     - logs/runner_stderr.txt (if FAIL)
   - include a short excerpt relevant to the status

notes:
- do not call the strict runner directly; always use the wrapper.
- do not mark acceptance items as DONE in this workflow.
