---
trigger: always_on
---

# umk delivery loop

authority inputs (read-only):
- 00_Requirements/*.md
- 00_Requirements/UMK Contract Lock Addendum v1.0.md
- scripts/gate/runners/umk_gate_runner_strict.py (gate authority)

outputs (write-only):
- docs/* (plan, acceptance spec, progress, decisions)
- src/*, tests/*, scripts/* (implementation + gates wrappers)
- artifacts/* (logs, screenshots)

process:
- treat 00_Requirements as immutable / locked. do not edit requirement files.
- work in small increments aligned to acceptance items.
- after EACH increment: run the full gate command set.
- if any gate fails: diagnose -> fix -> re-run gates; repeat until all green.
- for any fix/change: add or update tests.
- do not pause for “review between steps”.
  stop only if blocked by permissions/denylist, missing critical requirement text, or irreversible risk is detected.
