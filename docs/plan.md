# UMK Plan (Implementation Plan + Task Plan) — SSOT

## 0. Purpose
This document defines the implementation plan and an ordered task plan aligned to acceptance items.
It is updated by Planner workflows. It must never contradict 00_Requirements/*.

## 1. Authority & Lock
### Authority inputs (read-only)
- 00_Requirements/* (all requirement specs; locked)
- scripts/gate/runners/umk_gate_runner_strict.py (gate authority)
- scripts/gate-all.* (wrapper entrypoints; authoritative way to run gates)

### Output SSOT (write-only)
- docs/acceptance-spec.md
- docs/progress.md
- docs/decisions.md

### Lock rules
- Do not edit 00_Requirements/*.
- “Done” is determined only by PASS evidence in artifacts/gate_runs/<run_ts>/.
- Each increment must map to one (or a small cohesive set) of acceptance items.

## 2. Runtime parameters (fill once)
- base-url:
- umk-root:
- strict mode: true
- default timeout-sec:
- wrapper commands:
  - bash: ./scripts/gate-all.sh --base-url <...> --umk-root <...> --timeout-sec <...>
  - pwsh: pwsh ./scripts/gate-all.ps1 -BaseUrl <...> -UmkRoot <...> -TimeoutSec <...>

## 3. Architecture overview (high-level)
### 3.1 Components (target)
- API service (FastAPI or equivalent per requirements)
- Local-first filesystem under UMK_ROOT
- SQLite database under UMK_ROOT/db (per requirements)
- Gate suite (strict runner + wrappers) producing evidence under artifacts/gate_runs/

### 3.2 Core invariants (non-negotiable)
- project/workspace isolation (strong)
- governed writes via dry_run + changeset apply/undo
- append-only evidence chain where specified
- deterministic contextpack builder with budget + trimming reasons + source refs
- contract-locked REST/MCP shapes (per requirements)

### 3.3 Failure and degrade rules
- hybrid retrieval degrade semantics (lex-only when vector unavailable)
- strict envelope errors with stable error codes
- idempotency / quasi-atomic apply/undo semantics

## 4. Delivery strategy
- Unit of delivery: one acceptance item (ac-xxx) per increment.
- For each increment:
  1) implement minimal code changes
  2) run gates via wrapper
  3) fix until green
  4) record PASS evidence in docs/progress.md
  5) mark ac item(s) done in docs/acceptance-spec.md

Stop only if:
- blocked by permissions/denylist
- missing requirement text prevents deterministic implementation
- irreversible risk (data loss, contract break)

## 5. Task plan (ordered increments)
> Keep increments small. Each increment must list: scope, implementation notes, verification, evidence.

### increment-000 scaffold-and-gate-harness
- target acceptance: ac-000
- scope:
  - ensure docs/* templates exist and stable
  - ensure artifacts/README.md exists
  - ensure gate wrappers exist and produce evidence dirs
- implementation notes:
  - wrappers must call strict runner with required args and capture logs
- verification:
  - run gates via wrapper and confirm evidence layout
- evidence:
  - artifacts/gate_runs/<run_ts>/gate_report.json
  - artifacts/gate_runs/<run_ts>/logs/*

### increment-010 g0-bootstrap
- target acceptance: ac-010
- scope:
  - implement minimal server + health + required capabilities/bootstraps for g0
- verification:
  - run wrapper; PASS must include g0_bootstrap
- evidence:
  - PASS run_ts recorded in docs/progress.md and referenced in docs/acceptance-spec.md

### increment-020 g1-ingest-evidence
- target acceptance: ac-020
- scope:
  - implement ingest endpoints + evidence chunk behavior required by g1
- verification:
  - wrapper PASS with g1_ingest_evidence
- evidence:
  - PASS run_ts

### increment-030 g2-retrieval-strict
- target acceptance: ac-030
- scope:
  - retrieval strict semantics + degrade rules
- verification/evidence:
  - wrapper PASS with g2_retrieval_strict

### increment-040 g3-contextpack-strict
- target acceptance: ac-040
- scope:
  - contextpack builder required fields + budget + trimming reasons + source refs
- verification/evidence:
  - wrapper PASS with g3_contextpack_strict

### increment-050 g4-governance-strict
- target acceptance: ac-050
- scope:
  - governance + dry_run semantics; must not mutate canonical on dry_run
- verification/evidence:
  - wrapper PASS with g4_governance_strict

### increment-060 g5-changeset-apply-undo-strict
- target acceptance: ac-060
- scope:
  - changeset apply/undo + idempotency + undo correctness
- verification/evidence:
  - wrapper PASS with g5_changeset_apply_undo_strict

### increment-070 g6-capsule-strict
- target acceptance: ac-070
- scope:
  - capsule export/import + manifest/hash validation
- verification/evidence:
  - wrapper PASS with g6_capsule_strict

### increment-080 g7-scheduler-async
- target acceptance: ac-080
- scope:
  - capability-dependent; implement or ensure correct SKIP reason
- verification/evidence:
  - wrapper PASS or SKIP with valid reason (no FAIL)

### increment-090 g8-cache-replay
- target acceptance: ac-090
- scope:
  - capability-dependent; implement or ensure correct SKIP reason
- verification/evidence:
  - wrapper PASS or SKIP (no FAIL)

### increment-100 g9-eval-metrics
- target acceptance: ac-100
- scope:
  - eval endpoints and metrics (capability-dependent)
- verification/evidence:
  - wrapper PASS with g9_eval_observability_strict

### increment-110 g10-security-minimal
- target acceptance: ac-110
- scope:
  - minimal robustness/security invariants (e.g., repeated undo should not 5xx)
- verification/evidence:
  - wrapper PASS with g10_security_minimal

## 6. Open questions (must become ADRs)
- Q-001:
- Q-002:
