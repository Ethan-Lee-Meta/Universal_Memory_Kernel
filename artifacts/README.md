# Artifacts (Evidence) — SSOT

## 0. Purpose
This directory contains auditable evidence for each UMK Gate run.

Rules:
- Evidence is append-only by run directory; do not mutate prior runs.
- A “DONE” claim requires a PASS run directory with required evidence files present.
- All references to evidence must use a stable path under:
  artifacts/gate_runs/<run_ts>/

## 1. Evidence root layout

Each run MUST be stored under:

artifacts/gate_runs/<run_ts>/

where:
- <run_ts> is a unique UTC timestamp (recommended format: YYYYMMDD_HHMMSS)

## 2. Required structure per run (MUST)

For a run directory to be valid evidence, it MUST contain:

artifacts/gate_runs/<run_ts>/
  gate_report.json
  env.json
  responses/
  db/
  fs/
  tmp/
  logs/
    gate_command.txt
    runner_stdout.txt
    runner_stderr.txt
  screenshots/   (may be empty; directory must exist)

Notes:
- gate_report.json and env.json are produced by the strict gate runner.
- logs/* is produced by the wrapper (scripts/gate-all.*).
- screenshots/ is reserved for UI evidence (optional), but the folder must exist for consistency.

## 3. Optional structure per run (MAY)

The following are optional but recommended when applicable:

artifacts/gate_runs/<run_ts>/
  screenshots/
    *.png
    *.jpg
    *.webp
  recordings/
    *.mp4
  extra/
    notes.txt
    repro_steps.md

If these are used, docs/progress.md should link them under the matching run entry.

## 4. Deterministic pass/fail rule (evidence-based)

A run is considered PASS if:
- gate_report.json contains ZERO entries with status == "FAIL"

A run is considered FAIL if:
- ANY entry in gate_report.json has status == "FAIL"

SKIP behavior:
- Capability-dependent gates may show SKIP.
- SKIP is acceptable as long as there are no FAIL entries.

Important:
- A PASS claim is invalid without gate_report.json.
- A PASS claim is invalid if logs/runner_stdout.txt or logs/runner_stderr.txt is missing.

## 5. Wrapper requirements (authoritative entrypoints)

All gate executions MUST be launched via wrapper:

- bash/git-bash:
  ./scripts/gate-all.sh --base-url <url> --umk-root <path> [--timeout-sec <sec>]

- powershell:
  pwsh ./scripts/gate-all.ps1 -BaseUrl <url> -UmkRoot <path> [-TimeoutSec <sec>]

Wrapper obligations:
- create out-dir: artifacts/gate_runs/<run_ts>/
- create logs/ and screenshots/
- write executed command to logs/gate_command.txt
- capture stdout/stderr to logs/runner_stdout.txt and logs/runner_stderr.txt
- return non-zero exit code when gate runner fails

## 6. Progress linkage requirement (mandatory)

For any run to be used as acceptance evidence:
- docs/progress.md MUST include a logbook entry:
  - Run: <run_ts>
  - selected acceptance items
  - command used
  - out-dir path
  - result PASS/FAIL
  - pointers to gate_report.json/env.json/logs

For any acceptance item to be marked DONE in docs/acceptance-spec.md:
- its "evidence:" field MUST be set to artifacts/gate_runs/<run_ts>/
- and docs/progress.md MUST contain a matching Run entry with PASS.

## 7. Retention & size guidance
- Keep logs and gate_report/env always.
- Store only minimal screenshots/recordings needed for audit.
- Prefer textual evidence (logs + json reports) over large media when possible.

## 8. Do not edit policy
- Do NOT edit gate_report.json or env.json manually.
- Do NOT delete prior run directories referenced by docs/progress.md.
- If a run is invalid, mark it invalid by adding a note in docs/progress.md (do not rewrite or delete).
