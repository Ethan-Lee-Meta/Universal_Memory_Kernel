---
description: 
---

generate executable acceptance spec and gate commands aligned to umk ssot docs.

1) build docs/acceptance-spec.md by aligning to:
   - 00_Requirements/07_UMK_Acceptance_Gate_Spec_SSOT_Aligned.md
   - 00_Requirements/08_UMK_Gate_Suite_Engineering_SSOT_Aligned.md
   include:
   - scope (in/out)
   - acceptance checklist in given/when/then, numbered ac-001...
   - evidence requirement per item
   - authoritative gate commands (ONLY via scripts/gate-all.*)

2) ensure gate wrappers exist and are correct:
   - scripts/gate-all.sh
   - scripts/gate-all.ps1
   wrappers must:
   - run the strict gate runner (scripts/gate/runners/umk_gate_runner_strict.py)
   - write logs to artifacts/logs/gate_YYYYMMDD_HHMMSS.txt
   - return non-zero on failure

3) if strict gate runner invocation is unknown:
   - run: python scripts/gate/runners/umk_gate_runner_strict.py --help
   - derive the correct command usage from help output
   - implement wrappers accordingly

4) summarize how pass/fail is determined and how to run gates.
