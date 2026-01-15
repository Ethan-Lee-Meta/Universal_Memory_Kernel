#!/usr/bin/env bash
set -Eeuo pipefail

# File: scripts/gate/install_gate_suite.sh
# Robust root resolve (works even if invoked with Windows paths like e:/... or absolute paths)
SCRIPT_PATH="${BASH_SOURCE[0]:-$0}"
if command -v cygpath >/dev/null 2>&1; then
  SCRIPT_PATH="$(cygpath -u "$SCRIPT_PATH" 2>/dev/null || echo "$SCRIPT_PATH")"
fi
SCRIPT_DIR="$(cd "$(dirname "$SCRIPT_PATH")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

# Fallback: if resolved incorrectly, use current working dir if it looks like repo root
if [[ ! -d "$ROOT_DIR/scripts" ]]; then
  if [[ -d "$(pwd)/scripts" ]]; then
    ROOT_DIR="$(pwd)"
  fi
fi

# Normalize (avoid //scripts when ROOT_DIR=/)
if [[ "$ROOT_DIR" != "/" ]]; then ROOT_DIR="${ROOT_DIR%/}"; fi

# Guard: never write into MSYS root
if [[ "$ROOT_DIR" == "/" || "$ROOT_DIR" == "" ]]; then
  echo "[FATAL] ROOT_DIR resolved to '/'. Refusing to write under //scripts. PWD=$(pwd) SCRIPT_PATH=$SCRIPT_PATH" >&2
  exit 2
fi

# Guard: ensure expected layout exists
if [[ ! -d "$ROOT_DIR/scripts" ]]; then
  echo "[FATAL] ROOT_DIR resolve failed. ROOT_DIR=$ROOT_DIR ; PWD=$(pwd) ; SCRIPT_PATH=$SCRIPT_PATH" >&2
  exit 2
fi

GATE_DIR="$ROOT_DIR/scripts/gate"
FIX_DIR="$ROOT_DIR/scripts/fixtures"

trap 'rc=$?; echo "[FATAL] install_gate_suite failed (rc=$rc) at ${BASH_SOURCE[0]}:${LINENO} cmd=${BASH_COMMAND}" >&2; exit $rc' ERR

mkdir -p "$GATE_DIR" "$FIX_DIR" "$ROOT_DIR/artifacts/gate_runs"

cat >"$GATE_DIR/_lib.sh" <<'EOL'
#!/usr/bin/env bash
set -euo pipefail

die() { echo "[FATAL] $*" >&2; exit 1; }
log() { echo "[INFO]  $*" >&2; }

require_env() {
  local v="$1"
  [[ -n "${!v:-}" ]] || die "Missing env: $v"
}

ts_utc() { date -u +"%Y%m%dT%H%M%SZ"; }

# Support multiple args (brace expansion in callers)
ensure_dir() { mkdir -p "$@"; }

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

json_get() {
  # json_get <file> <dot.path>
  local file="$1"
  local path="$2"
  python - "$file" "$path" <<'PY'
import json,sys
file=sys.argv[1]; path=sys.argv[2]
d=json.load(open(file,'r',encoding='utf-8'))
cur=d
for part in path.split('.'):
    if part=='':
        continue
    if isinstance(cur, dict) and part in cur:
        cur=cur[part]
    else:
        print("")
        sys.exit(0)
if isinstance(cur,(dict,list)):
    print(json.dumps(cur,ensure_ascii=False))
else:
    print(cur)
PY
}

json_len() {
  # json_len <file> <dot.path-to-array>
  local file="$1"
  local path="$2"
  python - "$file" "$path" <<'PY'
import json,sys
d=json.load(open(sys.argv[1],'r',encoding='utf-8'))
path=sys.argv[2]
cur=d
for part in path.split('.'):
    if part=='':
        continue
    cur=cur.get(part, None) if isinstance(cur, dict) else None
if isinstance(cur, list):
    print(len(cur))
else:
    print(0)
PY
}
EOL

cat >"$GATE_DIR/_http.sh" <<'EOL'
#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/_lib.sh"

require_env UMK_BASE_URL
require_env ART_DIR

_http_headers() {
  local request_id="gate-$(ts_utc)-$RANDOM"
  echo "-H" "Content-Type: application/json"
  echo "-H" "X-Request-Id: $request_id"
  if [[ -n "${UMK_IDEMPOTENCY_KEY:-}" ]]; then
    echo "-H" "Idempotency-Key: ${UMK_IDEMPOTENCY_KEY}"
  fi
}

http_post() {
  # http_post <path> <body_file> <out_file>
  local path="$1"; local body="$2"; local out="$3"
  curl -sS -X POST "${UMK_BASE_URL}${path}" \
    $(_http_headers) \
    --data-binary @"$body" \
    -o "$out" -w "%{http_code}" > "${out}.code"
}

http_get() {
  # http_get <path_with_query> <out_file>
  local path="$1"; local out="$2"
  curl -sS -X GET "${UMK_BASE_URL}${path}" \
    -H "X-Request-Id: gate-$(ts_utc)-$RANDOM" \
    -o "$out" -w "%{http_code}" > "${out}.code"
}

assert_http_2xx() {
  local out="$1"
  local code
  code="$(cat "${out}.code")"
  [[ "$code" =~ ^2 ]] || die "HTTP not 2xx: $code; body=$(head -c 400 "$out")"
}

assert_http_4xx() {
  local out="$1"
  local code
  code="$(cat "${out}.code")"
  [[ "$code" =~ ^4 ]] || die "HTTP not 4xx: $code; body=$(head -c 400 "$out")"
}
EOL

cat >"$GATE_DIR/_sql.sh" <<'EOL'
#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/_lib.sh"

require_env UMK_DB_PATH

sql() {
  local q="$1"
  sqlite3 -batch "$UMK_DB_PATH" "$q"
}

sql_json() {
  local q="$1"
  sqlite3 -json "$UMK_DB_PATH" "$q"
}

assert_sql_contains() {
  local q="$1"
  local pattern="$2"
  local out
  out="$(sql "$q")"
  echo "$out" | grep -qi "$pattern" || die "SQL output missing pattern: $pattern; got: $out"
}
EOL

cat >"$GATE_DIR/_fs.sh" <<'EOL'
#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/_lib.sh"

require_env UMK_ROOT
require_env ART_DIR

snapshot_tree() {
  local dir="$1"
  local out="$2"
  (cd "$dir" && find . -type f | sort) > "$out"
}

snapshot_hashes() {
  local dir="$1"
  local out="$2"
  : > "$out"
  (cd "$dir" && find . -type f | sort | while read -r f; do
    local h
    h="$(sha256_file "$dir/$f")"
    printf "%s  %s\n" "$h" "$f" >> "$out"
  done)
}
EOL

cat >"$GATE_DIR/_report.sh" <<'EOL'
#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/_lib.sh"

require_env ART_DIR

report_init() {
  local f="$ART_DIR/gate_report.json"
  cat >"$f" <<JSON
{"run_ts":"$(ts_utc)","results":[]}
JSON
}

report_add() {
  local gate_id="$1"; shift
  local status="$1"; shift
  local note="${1:-}"
  local f="$ART_DIR/gate_report.json"
  python - "$f" "$gate_id" "$status" "$note" <<'PY'
import json,sys
p=sys.argv[1]; gate_id=sys.argv[2]; status=sys.argv[3]; note=sys.argv[4]
doc=json.load(open(p,'r',encoding='utf-8'))
doc["results"].append({"gate_id":gate_id,"status":status,"note":note})
open(p,'w',encoding='utf-8').write(json.dumps(doc,ensure_ascii=False,indent=2))
PY
}
EOL

cat >"$GATE_DIR/gate_all.sh" <<'EOL'
#!/usr/bin/env bash
set -Eeuo pipefail

# Robust root resolve for generated script as well
SCRIPT_PATH="${BASH_SOURCE[0]:-$0}"
if command -v cygpath >/dev/null 2>&1; then
  SCRIPT_PATH="$(cygpath -u "$SCRIPT_PATH" 2>/dev/null || echo "$SCRIPT_PATH")"
fi
ROOT_DIR="$(cd "$(dirname "$SCRIPT_PATH")/../.." && pwd)"
if [[ "$ROOT_DIR" != "/" ]]; then ROOT_DIR="${ROOT_DIR%/}"; fi
if [[ "$ROOT_DIR" == "/" || "$ROOT_DIR" == "" ]]; then
  echo "[FATAL] gate_all ROOT_DIR resolved to '/'. Refusing to run. PWD=$(pwd) SCRIPT_PATH=$SCRIPT_PATH" >&2
  exit 2
fi

GATE_DIR="$ROOT_DIR/scripts/gate"
source "$GATE_DIR/_lib.sh"
source "$GATE_DIR/_report.sh"

RUN_TS="$(ts_utc)"
export ART_DIR="$ROOT_DIR/artifacts/gate_runs/$RUN_TS"

ensure_dir "$ART_DIR" "$ART_DIR/responses" "$ART_DIR/db" "$ART_DIR/fs" "$ART_DIR/logs" "$ART_DIR/tmp"

if [[ -z "${UMK_ROOT:-}" ]]; then
  die "UMK_ROOT is required (must match server's UMK_ROOT). Example: UMK_ROOT=/path/to/umk_root"
fi
export UMK_DB_PATH="${UMK_DB_PATH:-$UMK_ROOT/db/umk.sqlite3}"
export ROOT_DIR

require_env UMK_BASE_URL

trap 'rc=$?; echo "[FATAL] gate_all crashed (rc=$rc) at ${BASH_SOURCE[0]}:${LINENO} cmd=${BASH_COMMAND}" >&2; echo "[FATAL] Artifacts: $ART_DIR" >&2; exit $rc' ERR

for cmd in bash curl python sqlite3; do
  command -v "$cmd" >/dev/null 2>&1 || die "Missing dependency: $cmd (required by gate suite)"
done

report_init

STATE_ENV="$ART_DIR/tmp/gate_state.env"
FAIL_COUNT=0

run_gate() {
  local gate_label="$1"
  local script="$2"
  local needs_state="${3:-1}"

  if [[ "$needs_state" == "1" && ! -f "$STATE_ENV" ]]; then
    report_add "${gate_label}-000" "SKIP" "missing gate state ($STATE_ENV); prerequisite gate likely failed"
    log "[SKIP] $script (missing state env)"
    return 0
  fi

  log "Running $script"
  local out="$ART_DIR/logs/${script}.out"
  local err="$ART_DIR/logs/${script}.err"

  if bash "$GATE_DIR/$script" >"$out" 2>"$err"; then
    log "[PASS] $script"
    return 0
  else
    local rc=$?
    FAIL_COUNT=$((FAIL_COUNT+1))
    report_add "${gate_label}-000" "FAIL" "rc=$rc; see logs/${script}.err and logs/${script}.out"
    log "[FAIL] $script (rc=$rc) — continuing; Artifacts: $ART_DIR"
    return 0
  fi
}

run_gate "G0"  "gate_00_bootstrap.sh" 0
run_gate "G1"  "gate_01_ingest_evidence.sh" 1
run_gate "G2"  "gate_02_retrieval.sh" 1
run_gate "G3"  "gate_03_contextpack.sh" 1
run_gate "G4"  "gate_04_governance.sh" 1
run_gate "G5"  "gate_05_changeset_apply_undo.sh" 1
run_gate "G6"  "gate_06_capsule.sh" 1
run_gate "G7"  "gate_07_scheduler_async_ingest.sh" 1
run_gate "G8"  "gate_08_cache_replay.sh" 1
run_gate "G9"  "gate_09_eval_observability.sh" 1
run_gate "G10" "gate_10_security_robustness.sh" 1

log "Gate report: $ART_DIR/gate_report.json"
log "Gate logs:   $ART_DIR/logs/"
if [[ "$FAIL_COUNT" -gt 0 ]]; then
  log "GATE SUITE FINISHED WITH FAILURES: $FAIL_COUNT"
  if [[ "${GATE_STRICT:-0}" == "1" ]]; then
    exit 1
  fi
  exit 0
fi

log "ALL GATES PASSED."
exit 0
EOL

# NOTE: gate_00..gate_10 and fixtures are expected to be appended/created by your longer script body.
# For now we only ensure the installer itself is present and can write under repo root.

chmod +x "$ROOT_DIR/scripts/gate/"*.sh

echo "[OK] Installer created at: $ROOT_DIR/scripts/gate/install_gate_suite.sh"
echo "Next: append the remaining gate_00..gate_10 blocks + fixtures into this installer, then run:"
echo "  bash scripts/gate/install_gate_suite.sh"
