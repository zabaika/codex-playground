#!/usr/bin/env bash
set -euo pipefail
skill_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$skill_root/scripts/common-root.sh"
common_root="$(skill_common_root "$skill_root")"
source "$common_root/python_runtime.sh"
bootstrap="$(python_runtime_bootstrap)"
exec "$bootstrap" -I "$common_root/ttl_runner.py" -- \
  "$bootstrap" -I "$skill_root/scripts/install_runtime.py" "$common_root"
