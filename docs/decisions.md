# UMK Decisions (ADR Log) — SSOT

## 0. Purpose
This is an append-only Architecture Decision Record log.
It prevents drift across multi-model delivery.
Every ADR must reference the authority inputs under 00_Requirements/*.

Rules:
- Append-only: do not rewrite old ADRs; supersede with a new ADR.
- Each ADR has a stable id: adr-xxxx.
- Every ADR must include "requirement refs" pointing to the exact requirement file(s).

## 1. ADR index
- adr-0001 runtime-parameters-and-evidence-root
- adr-0002 acceptance-truth-source
- adr-0003 gate-entrypoint-policy
- adr-0004 naming-and-path-conventions

---

## adr-0001 runtime-parameters-and-evidence-root
- status: accepted
- date:
- context:
  - strict gate runner requires: --base-url --umk-root --out-dir
  - evidence must be portable and auditable
- decision:
  - evidence root is artifacts/gate_runs/<run_ts>/
  - wrapper must create logs/ and screenshots/ under out-dir
- requirement refs:
  - 00_Requirements/07_UMK_Acceptance_Gate_Spec_SSOT_Aligned.md
  - 00_Requirements/08_UMK_Gate_Suite_Engineering_SSOT_Aligned.md
- consequences:
  - all workflows must reference wrapper commands only
  - docs/progress.md must index <run_ts> and evidence paths

---

## adr-0002 acceptance-truth-source
- status: accepted
- date:
- context:
  - multi-agent delivery requires deterministic, audit-grade completion criteria
- decision:
  - “DONE” is defined as: gate_report.json contains zero FAIL for a PASS claim
  - manual claims without evidence are invalid
- requirement refs:
  - 00_Requirements/07_UMK_Acceptance_Gate_Spec_SSOT_Aligned.md
- consequences:
  - docs/acceptance-spec.md requires evidence: artifacts/gate_runs/<run_ts>/
  - docs/progress.md must include run logbook entries

---

## adr-0003 gate-entrypoint-policy
- status: accepted
- date:
- context:
  - strict runner is the authoritative suite executor; wrappers standardize evidence capture
- decision:
  - authoritative entrypoints are:
    - bash: ./scripts/gate-all.sh
    - pwsh: pwsh ./scripts/gate-all.ps1
  - do not call umk_gate_runner_strict.py directly in normal workflows
- requirement refs:
  - 00_Requirements/08_UMK_Gate_Suite_Engineering_SSOT_Aligned.md
- consequences:
  - workflows /umk-run-gates and /umk-fix-until-green must call wrapper only

---

## adr-0004 naming-and-path-conventions
- status: accepted
- date:
- context:
  - customizations require kebab-case for names; cross-platform scripts need stable paths
- decision:
  - use kebab-case for:
    - workflow names
    - rules names
    - docs filenames (acceptance-spec.md)
    - script filenames (gate-all.sh)
- requirement refs:
  - 00_Requirements/UMK Contract Lock Addendum v1.0.md
- consequences:
  - no spaces in new filenames
  - references in workflows/scripts must match exactly
