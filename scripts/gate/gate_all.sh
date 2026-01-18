#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-${UMK_BASE_URL:-http://127.0.0.1:7000}}"
RUN_TS="$(date -u +"%Y%m%d_%H%M%SZ")"
OUT_DIR="${OUT_DIR:-out/${RUN_TS}}"
python scripts/gate/runners/umk_gate_runner_strict.py --base-url "$BASE_URL" --out-dir "$OUT_DIR"
