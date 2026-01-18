---
trigger: always_on
---

# evidence policy

- every completed acceptance item must have evidence recorded in docs/progress.md:
  - gate command executed
  - gate log file path under artifacts/logs/
  - key output excerpt (if needed)
  - commit hash (if git is used)
- gate logs must be saved deterministically:
  - artifacts/logs/gate_YYYYMMDD_HHMMSS.txt
- if ui exists, screenshots/recordings go to artifacts/screenshots/ and referenced in docs/progress.md
