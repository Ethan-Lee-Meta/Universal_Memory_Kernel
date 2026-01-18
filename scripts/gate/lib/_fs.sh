#!/usr/bin/env bash
set -euo pipefail

# Minimal filesystem helper placeholder.
fs_tree() {
  local root="$1"
  find "$root" -type f | sort
}
