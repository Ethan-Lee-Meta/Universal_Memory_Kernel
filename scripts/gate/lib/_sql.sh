#!/usr/bin/env bash
set -euo pipefail

# Minimal SQL helper placeholder.
sql_exec() {
  local db="$1"
  local query="$2"
  sqlite3 "$db" "$query"
}
