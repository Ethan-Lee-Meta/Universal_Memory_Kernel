# UMK Executable Acceptance Specification (SSOT)

## 0. Purpose
This document defines deterministic pass/fail acceptance for UMK delivery.

Rules:
- 00_Requirements/* is locked (read-only) and is the authority input.
- A completion claim is valid ONLY with Gate evidence under artifacts/gate_runs/<run_ts>/.
- “DONE” is defined as: latest evidence run shows no FAIL in gate_report.json for the relevant gate(s).

## 1. Authority order
1) 00_Requirements/*
2) scripts/gate/runners/umk_gate_runner_strict.py (strict gate authority)
3) scripts/gate-all.* (authoritative wrapper entrypoint)
4) docs/progress.md (evidence index)

## 2. How to run gates (authoritative)
Use wrapper only (do not call runner directly in normal workflow).

### Bash / Git Bash
- ./scripts/gate-all.sh --base-url <url> --umk-root <path> [--timeout-sec <sec>]

### PowerShell
- pwsh ./scripts/gate-all.ps1 -BaseUrl <url> -UmkRoot <path> [-TimeoutSec <sec>]

Wrapper behavior:
- Creates artifacts/gate_runs/<run_ts>/
- Writes:
  - gate_report.json, env.json, responses/, db/, fs/, tmp/
  - logs/gate_command.txt, logs/runner_stdout.txt, logs/runner_stderr.txt
  - screenshots/ (optional)

## 3. Evidence requirements (per acceptance item)
Each completed item MUST have:
- evidence: artifacts/gate_runs/<run_ts>/
- and within that out-dir:
  - gate_report.json
  - env.json
  - logs/runner_stdout.txt
  - logs/runner_stderr.txt

Additionally:
- docs/progress.md must contain a logbook entry referencing the same <run_ts>.

## 4. Deterministic pass/fail rule
- PASS: gate_report.json contains ZERO entries with status == "FAIL"
- FAIL: ANY entry status == "FAIL"
- SKIP: allowed only if the gate explicitly reports SKIP for capability-dependent items; SKIP does not block overall PASS if there are no FAILs.

## 5. Acceptance checklist (Given / When / Then)
Conventions:
- Use ids: ac-xxx
- Each item includes:
  - gate-ids: expected strict gate identifiers (best-effort mapping)
  - evidence: artifacts/gate_runs/<run_ts>/ (fill when done)

### ac-000 scaffold-evidence
- [ ] ac-000 scaffold-evidence
  - given: docs/{plan,acceptance-spec,progress,decisions}.md exist
  - when: gates are executed via wrapper
  - then: artifacts/gate_runs/<run_ts>/ contains required evidence files and logs
  - gate-ids: (wrapper/evidence rule)
  - evidence:

### ac-010 gate-g0-bootstrap
- [ ] ac-010 gate-g0-bootstrap
  - given: server is running and reachable at base-url
  - when: strict gates run
  - then: gate report shows g0 bootstrap gate PASS
  - gate-ids: g0_bootstrap
  - evidence:

### ac-020 gate-g1-ingest-evidence
- [ ] ac-020 gate-g1-ingest-evidence
  - given: requirements-defined ingest endpoints exist
  - when: strict gates run
  - then: ingest + evidence chain gates PASS
  - gate-ids: g1_ingest_evidence
  - evidence:

### ac-030 gate-g2-retrieval-strict
- [ ] ac-030 gate-g2-retrieval-strict
  - given: retrieval endpoints + isolation behavior per requirements
  - when: strict gates run
  - then: retrieval strict gates PASS (incl. degrade rules)
  - gate-ids: g2_retrieval_strict
  - evidence:

### ac-040 gate-g3-contextpack-strict
- [ ] ac-040 gate-g3-contextpack-strict
  - given: contextpack builder behavior per requirements
  - when: strict gates run
  - then: contextpack strict gates PASS (required fields + digest/budget semantics)
  - gate-ids: g3_contextpack_strict
  - evidence:

### ac-050 gate-g4-governance-strict
- [ ] ac-050 gate-g4-governance-strict
  - given: governed writes + dry_run behavior per requirements
  - when: strict gates run
  - then: governance strict gates PASS (dry_run must not mutate canonical)
  - gate-ids: g4_governance_strict
  - evidence:

### ac-060 gate-g5-changeset-apply-undo-strict
- [ ] ac-060 gate-g5-changeset-apply-undo-strict
  - given: changeset apply/undo semantics per requirements
  - when: strict gates run
  - then: apply/undo strict gates PASS (idempotency + undo correctness)
  - gate-ids: g5_changeset_apply_undo_strict
  - evidence:

### ac-070 gate-g6-capsule-strict
- [ ] ac-070 gate-g6-capsule-strict
  - given: capsule export/import semantics per requirements
  - when: strict gates run
  - then: capsule strict gates PASS (manifest/hash/validate rules)
  - gate-ids: g6_capsule_strict
  - evidence:

### ac-080 gate-g7-scheduler-async (capability-dependent)
- [ ] ac-080 gate-g7-scheduler-async
  - given: scheduler capability may be enabled/disabled
  - when: strict gates run
  - then: PASS if enabled; or SKIP with valid capability reason
  - gate-ids: g7_scheduler_async_ingest
  - evidence:

### ac-090 gate-g8-cache-replay (capability-dependent)
- [ ] ac-090 gate-g8-cache-replay
  - given: activation cache capability may be enabled/disabled
  - when: strict gates run
  - then: PASS if enabled; or SKIP with valid capability reason
  - gate-ids: g8_cache_replay_optional
  - evidence:

### ac-100 gate-g9-eval-metrics
- [ ] ac-100 gate-g9-eval-metrics
  - given: eval/observability semantics per requirements
  - when: strict gates run
  - then: eval/metrics strict gates PASS (where applicable)
  - gate-ids: g9_eval_observability_strict
  - evidence:

### ac-110 gate-g10-security-minimal
- [ ] ac-110 gate-g10-security-minimal
  - given: minimal robustness/security requirements
  - when: strict gates run
  - then: security minimal gates PASS (no repeated-undo 5xx etc.)
  - gate-ids: g10_security_minimal
  - evidence:

## 6. How to mark DONE (mechanical)
When an acceptance item is complete:
1) change "- [ ]" to "- [x]"
2) fill "evidence:" with "artifacts/gate_runs/<run_ts>/"
3) append a matching run log entry to docs/progress.md with the same <run_ts>
