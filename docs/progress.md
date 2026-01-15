# UMK Progress & Evidence Index (SSOT)

## 0. Purpose
This document is the single index of acceptance status and evidence locations.
It is append-only (do not rewrite history; add new entries).

## 1. Environment (fill once; update only when changed)
- base-url:
- umk-root:
- strict mode: true
- default timeout-sec:
- wrapper entrypoints:
  - bash: ./scripts/gate-all.sh
  - pwsh: pwsh ./scripts/gate-all.ps1

## 2. Acceptance status table (current view)
Rules:
- Status values: TODO / DOING / DONE / BLOCKED
- Evidence must be a gate run directory: artifacts/gate_runs/<run_ts>/
- “DONE” requires a PASS run (no FAIL in gate_report.json).

| AC ID   | Status  | Latest PASS run_ts | Evidence path                        | Notes |
|---------|---------|---------------------|--------------------------------------|------|
| ac-000  | TODO    |                     |                                      |      |
| ac-010  | TODO    |                     |                                      |      |
| ac-020  | TODO    |                     |                                      |      |
| ac-030  | TODO    |                     |                                      |      |
| ac-040  | TODO    |                     |                                      |      |
| ac-050  | TODO    |                     |                                      |      |
| ac-060  | TODO    |                     |                                      |      |
| ac-070  | TODO    |                     |                                      |      |
| ac-080  | TODO    |                     |                                      |      |
| ac-090  | TODO    |                     |                                      |      |
| ac-100  | TODO    |                     |                                      |      |
| ac-110  | TODO    |                     |                                      |      |

## 3. Evidence logbook (append-only)

### RUN <run_ts> (PASS/FAIL/BLOCKED)
- result:
- selected acceptance items:
  - ac-...
- command:
  - (bash) ./scripts/gate-all.sh --base-url <...> --umk-root <...> --timeout-sec <...>
  - OR (pwsh) pwsh ./scripts/gate-all.ps1 -BaseUrl <...> -UmkRoot <...> -TimeoutSec <...>
- out-dir (evidence):
  - artifacts/gate_runs/<run_ts>/
- key evidence files:
  - gate_report.json: artifacts/gate_runs/<run_ts>/gate_report.json
  - env.json:         artifacts/gate_runs/<run_ts>/env.json
  - stdout:           artifacts/gate_runs/<run_ts>/logs/runner_stdout.txt
  - stderr:           artifacts/gate_runs/<run_ts>/logs/runner_stderr.txt
  - command file:     artifacts/gate_runs/<run_ts>/logs/gate_command.txt
  - screenshots:      artifacts/gate_runs/<run_ts>/screenshots/ (optional)
- failing gates (only if FAIL):
  - gate-id:
  - gate-id:
- short failure excerpt (only if FAIL):
  - |
    <paste 10-30 lines max from stderr or gate_report.json>
- fixes applied since last run (if any):
  - file:
    change summary:
- notes:

---

## 4. BLOCKED template (append-only)
Use this only when the delivery loop must stop.

### BLOCKED <run_ts>
- last evidence out-dir:
  - artifacts/gate_runs/<run_ts>/
- blocked reason:
  - (permissions/denylist) ...
  - (missing requirement text) ...
  - (irreversible risk) ...
- minimal decision needed to proceed:
  - ...
- suggested next action:
  - ...
