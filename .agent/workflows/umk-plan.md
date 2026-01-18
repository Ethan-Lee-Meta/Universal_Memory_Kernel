---
description: 
---

read ALL requirements under 00_Requirements/* and produce an implementation plan.

1) read these as authority inputs:
   - 00_Requirements/01_*.md ... 08_*.md
   - 00_Requirements/UMK Contract Lock Addendum v1.0.md

2) update docs/plan.md with:
   - architecture overview and module boundaries (from 01)
   - data model + migrations plan (from 02)
   - policy/plugin strategy (from 03)
   - retrieval/contextpack plan (from 04)
   - governance/changeset/undo plan (from 05)
   - capsule import/export plan (from 06)
   - acceptance/gates mapping (from 07 + 08)
   - risks + rollback strategy

3) produce a task plan with ordered increments.
   each increment must include:
   - target acceptance items (ac-xxx)
   - code areas to change
   - verification commands (call scripts/gate-all.*)
   - evidence to capture (log file + progress entry)

4) do not implement code in this workflow.
