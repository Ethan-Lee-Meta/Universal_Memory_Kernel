#!/usr/bin/env bash
set -euo pipefail

# UMK Gate Wrapper (bash / git-bash)
# Runs: health precheck -> strict runner -> logs+evidence under artifacts/gate_runs/<run_ts>/

BASE_URL="${UMK_BASE_URL:-}"
UMK_ROOT="${UMK_ROOT:-}"
TIMEOUT_SEC="${UMK_TIMEOUT_SEC:-}"
WAIT_SEC="${UMK_WAIT_SEC:-10}"

STRICT=1
CONTINUE_ON_FAIL=0
OUT_DIR=""

usage() {
  cat <<'EOF'
Usage: ./scripts/gate-all.sh [options]

Required (unless set via env):
  --base-url <url>      (or env UMK_BASE_URL)
  --umk-root <path>     (or env UMK_ROOT)

Optional:
  --timeout-sec <sec>   (or env UMK_TIMEOUT_SEC)
  --wait-sec <sec>      (or env UMK_WAIT_SEC, default 10)
  --no-strict
  --continue-on-fail
  --out-dir <path>      (default: artifacts/gate_runs/<utc_ts>)
  -h, --help
EOF
}

# Parse args
while [[ $# -gt 0 ]]; do
  case "$1" in
    --base-url) BASE_URL="${2:-}"; shift 2;;
    --umk-root) UMK_ROOT="${2:-}"; shift 2;;
    --timeout-sec) TIMEOUT_SEC="${2:-}"; shift 2;;
    --wait-sec) WAIT_SEC="${2:-}"; shift 2;;
    --no-strict) STRICT=0; shift;;
    --continue-on-fail) CONTINUE_ON_FAIL=1; shift;;
    --out-dir) OUT_DIR="${2:-}"; shift 2;;
    -h|--help) usage; exit 0;;
    *) echo "[ERROR] Unknown arg: $1" >&2; usage; exit 2;;
  esac
done

if [[ -z "${BASE_URL}" ]]; then
  echo "[ERROR] Missing --base-url (or env UMK_BASE_URL)" >&2
  usage; exit 2
fi
if [[ -z "${UMK_ROOT}" ]]; then
  echo "[ERROR] Missing --umk-root (or env UMK_ROOT)" >&2
  usage; exit 2
fi

# Convert MSYS path -> Windows path for Python on Windows if cygpath exists
to_win_path() {
  local p="$1"
  if command -v cygpath >/dev/null 2>&1; then
    # Convert only if looks like /e/... style
    if [[ "$p" =~ ^/[a-zA-Z]/ ]]; then
      cygpath -w "$p"
      return
    fi
  fi
  echo "$p"
}

UMK_ROOT_WIN="$(to_win_path "${UMK_ROOT}")"

# Determine run directory
if [[ -z "${OUT_DIR}" ]]; then
  RUN_TS="$(date -u +%Y%m%d_%H%M%S)"
  OUT_DIR="artifacts/gate_runs/${RUN_TS}"
fi

LOG_DIR="${OUT_DIR}/logs"
SCREEN_DIR="${OUT_DIR}/screenshots"
mkdir -p "${LOG_DIR}" "${SCREEN_DIR}"

RUNNER="scripts/gate/runners/umk_gate_runner_strict.py"
HEALTH_CHECK="scripts/check-health.py"

if [[ ! -f "${RUNNER}" ]]; then
  echo "[ERROR] Gate runner not found: ${RUNNER}" >&2
  exit 2
fi
if [[ ! -f "${HEALTH_CHECK}" ]]; then
  echo "[ERROR] Health check script not found: ${HEALTH_CHECK}" >&2
  exit 2
fi

# Build runner command
cmd=( python "${RUNNER}" --base-url "${BASE_URL}" --umk-root "${UMK_ROOT_WIN}" --out-dir "${OUT_DIR}" )
if [[ "${STRICT}" -eq 1 ]]; then cmd+=( --strict ); fi
if [[ "${CONTINUE_ON_FAIL}" -eq 1 ]]; then cmd+=( --continue-on-fail ); fi
if [[ -n "${TIMEOUT_SEC}" ]]; then cmd+=( --timeout-sec "${TIMEOUT_SEC}" ); fi

# Save executed command for evidence
{
  echo "UTC: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "UMK_BASE_URL=${BASE_URL}"
  echo "UMK_ROOT(raw)=${UMK_ROOT}"
  echo "UMK_ROOT(win)=${UMK_ROOT_WIN}"
  echo "WAIT_SEC=${WAIT_SEC}"
  printf "CMD:"
  for a in "${cmd[@]}"; do printf " %q" "${a}"; done
  echo
} > "${LOG_DIR}/gate_command.txt"

echo "[INFO] out-dir: ${OUT_DIR}"
echo "[INFO] logs:    ${LOG_DIR}"

# Preflight: wait for health
echo "[INFO] health precheck: GET ${BASE_URL%/}/v1/health (wait ${WAIT_SEC}s)"
set +e
python "${HEALTH_CHECK}" --base-url "${BASE_URL}" --wait-sec "${WAIT_SEC}" --timeout-sec 3 \
  1> "${LOG_DIR}/health_stdout.txt" 2> "${LOG_DIR}/health_stderr.txt"
hc_rc=$?
set -e

if [[ $hc_rc -ne 0 ]]; then
  echo "[BLOCKED] server not reachable or /v1/health not OK. See: ${LOG_DIR}/health_stderr.txt" >&2
  echo "[HINT] start your UMK server at ${BASE_URL} and ensure GET /v1/health returns 200." >&2
  exit 3
fi

echo "[INFO] running strict gate runner..."

# Run with stdout/stderr captured
set +e
(
  "${cmd[@]}" 1> >(tee "${LOG_DIR}/runner_stdout.txt") 2> >(tee "${LOG_DIR}/runner_stderr.txt" >&2)
)
rc=$?
set -e

if [[ $rc -ne 0 ]]; then
  echo "[FAIL] Gate runner exited with code: $rc" >&2
  echo "[FAIL] See: ${LOG_DIR}/runner_stderr.txt" >&2
else
  echo "[PASS] Gate runner completed with code 0"
fi

if [[ -f "${OUT_DIR}/gate_report.json" ]]; then
  echo "[INFO] gate_report.json: ${OUT_DIR}/gate_report.json"
else
  echo "[WARN] gate_report.json not found under out-dir" >&2
fi
if [[ -f "${OUT_DIR}/env.json" ]]; then
  echo "[INFO] env.json:         ${OUT_DIR}/env.json"
fi

exit $rc
