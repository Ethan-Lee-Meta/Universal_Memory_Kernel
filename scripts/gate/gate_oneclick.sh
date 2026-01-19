#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

RUN_TS="$(date -u +"%Y%m%d_%H%M%SZ")"
PORT="${UMK_PORT:-7000}"
BASE_URL="${BASE_URL:-http://127.0.0.1:${PORT}}"
UMK_ROOT_POSIX="${UMK_ROOT:-$ROOT_DIR/umk_data}"

LOG_DIR="$ROOT_DIR/artifacts/logs"
OUT_DIR_POSIX="$ROOT_DIR/artifacts/gate_runs/$RUN_TS"
UV_LOG="$LOG_DIR/uvicorn_${RUN_TS}.log"
GATE_LOG="$LOG_DIR/gate_${RUN_TS}.txt"

mkdir -p "$LOG_DIR" "$OUT_DIR_POSIX" "$UMK_ROOT_POSIX"

PYTHON_CMD=()
if [ -n "${UMK_PYTHON:-}" ]; then
  PYTHON_CMD=("$UMK_PYTHON")
elif [ -x "$ROOT_DIR/.venv/Scripts/python.exe" ]; then
  PYTHON_CMD=("$ROOT_DIR/.venv/Scripts/python.exe")
elif command -v python >/dev/null 2>&1; then
  PYTHON_CMD=(python)
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_CMD=(python3)
elif command -v py >/dev/null 2>&1; then
  PYTHON_CMD=(py -3)
else
  echo "Python not found in PATH." >&2
  exit 1
fi

UNAME="$(uname -s)"
IS_WSL=0
IS_MSYS=0
if [ -n "${WSL_DISTRO_NAME:-}" ]; then
  IS_WSL=1
elif [ -r /proc/version ] && grep -qi microsoft /proc/version 2>/dev/null; then
  IS_WSL=1
fi
case "$UNAME" in
  MINGW*|MSYS*|CYGWIN*) IS_MSYS=1 ;;
esac

PYTHON_IS_WINDOWS=0
if [ "$IS_MSYS" -eq 1 ]; then
  PYTHON_IS_WINDOWS=1
elif [ "$IS_WSL" -eq 1 ]; then
  if [[ "${PYTHON_CMD[0]}" == *.exe ]] || [[ "${PYTHON_CMD[0]}" == "py" ]]; then
    PYTHON_IS_WINDOWS=1
  fi
fi

UMK_ROOT_RUN="$UMK_ROOT_POSIX"
OUT_DIR_RUN="$OUT_DIR_POSIX"
RUNNER_PATH="$ROOT_DIR/scripts/gate/runners/umk_gate_runner_strict.py"

if [ "$PYTHON_IS_WINDOWS" -eq 1 ]; then
  if [ "$IS_WSL" -eq 1 ] && command -v wslpath >/dev/null 2>&1; then
    UMK_ROOT_RUN="$(wslpath -w "$UMK_ROOT_POSIX")"
    OUT_DIR_RUN="$(wslpath -w "$OUT_DIR_POSIX")"
    RUNNER_PATH="$(wslpath -w "$RUNNER_PATH")"
  elif command -v cygpath >/dev/null 2>&1; then
    UMK_ROOT_RUN="$(cygpath -w "$UMK_ROOT_POSIX")"
    OUT_DIR_RUN="$(cygpath -w "$OUT_DIR_POSIX")"
    RUNNER_PATH="$(cygpath -w "$RUNNER_PATH")"
  fi
fi

if [ "$IS_WSL" -eq 1 ] && [ "$PYTHON_IS_WINDOWS" -eq 1 ]; then
  export WSLENV="UMK_ROOT/p:${WSLENV:-}"
fi

echo "Using python: ${PYTHON_CMD[*]}"
echo "UMK_ROOT (posix): $UMK_ROOT_POSIX"
echo "UMK_ROOT (run):   $UMK_ROOT_RUN"
echo "BASE_URL: $BASE_URL"
echo "Gate output: $OUT_DIR_POSIX"
echo "Uvicorn log: $UV_LOG"
echo "Gate log: $GATE_LOG"

STARTED_SERVER=0
HEALTH_URL="${BASE_URL}/v1/health"
START_TIMEOUT="${UMK_START_TIMEOUT:-30}"

check_health() {
  UMK_ROOT="$UMK_ROOT_RUN" "${PYTHON_CMD[@]}" - <<PY
import urllib.request
import sys
url = "${HEALTH_URL}"
try:
    with urllib.request.urlopen(url, timeout=1) as resp:
        sys.exit(0 if resp.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}

wait_for_health() {
  UMK_ROOT="$UMK_ROOT_RUN" "${PYTHON_CMD[@]}" - <<PY
import time
import urllib.request
import sys
url = "${HEALTH_URL}"
deadline = time.time() + int("${START_TIMEOUT}")
while time.time() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=1) as resp:
            if resp.status == 200:
                sys.exit(0)
    except Exception:
        time.sleep(0.5)
print("server not ready", file=sys.stderr)
sys.exit(1)
PY
}

if check_health; then
  echo "Server already running."
else
  echo "Server not running; starting uvicorn..."
  UMK_ROOT="$UMK_ROOT_RUN" "${PYTHON_CMD[@]}" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" >"$UV_LOG" 2>&1 &
  SERVER_PID=$!
  STARTED_SERVER=1

  cleanup() {
    if [ "$STARTED_SERVER" -eq 1 ]; then
      kill "$SERVER_PID" 2>/dev/null || true
      wait "$SERVER_PID" 2>/dev/null || true
    fi
  }
  trap cleanup EXIT

  echo "Waiting for server to be ready..."
  if ! wait_for_health; then
    if [ -s "$UV_LOG" ]; then
      echo "Uvicorn log (last 200 lines):" >&2
      tail -n 200 "$UV_LOG" >&2 || true
    else
      echo "Uvicorn log is empty; server may not have started." >&2
    fi
    exit 1
  fi
fi

UMK_ROOT="$UMK_ROOT_RUN" "${PYTHON_CMD[@]}" "$RUNNER_PATH" \
  --base-url "$BASE_URL" \
  --umk-root "$UMK_ROOT_RUN" \
  --out-dir "$OUT_DIR_RUN" | tee "$GATE_LOG"
