#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="${UMK_PYTHON:-python}"
BASE_URL="${BASE_URL:-${UMK_BASE_URL:-http://127.0.0.1:7000}}"
: "${UMK_ROOT:?UMK_ROOT is required}"
RUN_TS="$(date -u +"%Y%m%d_%H%M%SZ")"
OUT_DIR="${OUT_DIR:-out/${RUN_TS}}"
${PYTHON_BIN} scripts/gate/runners/umk_gate_runner_strict.py \
  --base-url "$BASE_URL" \
  --umk-root "$UMK_ROOT" \
  --out-dir "$OUT_DIR" \
  --gate G2_PROJECT \
  --gate G3_WORKSPACE \
  --gate G4_SOURCE \
  --gate G5_INGEST \
  --gate G6_CHUNKS \
  --gate G7_SEARCH
