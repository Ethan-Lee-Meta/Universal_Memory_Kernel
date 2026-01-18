---
trigger: always_on
---

# safety boundaries

- do not print or exfiltrate secrets (.env, tokens, credentials).
- avoid destructive commands (rm/rmdir/del). if required, stop and ask with a clear plan.
- do not download/execute remote scripts (curl|wget|powershell iex) unless explicitly required by acceptance spec.
- do not edit files under 00_Requirements/ (locked).
- all behavioral truth is determined by:
  1) 00_Requirements/* (ssot requirements)
  2) gate results from scripts/gate/runners/umk_gate_runner_strict.py
