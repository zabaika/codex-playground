#!/usr/bin/env bash
set -euo pipefail
skill_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$skill_root/scripts/common-root.sh"
common_root="$(skill_common_root "$skill_root")"
source "$common_root/python_runtime.sh"
bootstrap="$(python_runtime_bootstrap)"
config="$skill_root/config/runtime.local.toml"
if [[ ! -f "$config" ]]; then config="$skill_root/config/runtime.example.toml"; fi
timeout_seconds="$("$bootstrap" -I - "$config" <<'PY'
import math
from pathlib import Path
import sys
import tomllib

config = tomllib.loads(Path(sys.argv[1]).read_text())
timeout = config["runtime"]["run_total_timeout_seconds"]
if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
    raise SystemExit("run_total_timeout_seconds must be a positive number")
if not math.isfinite(timeout) or timeout <= 0:
    raise SystemExit("run_total_timeout_seconds must be finite and positive")
print(timeout)
PY
)"
printf 'ui-ux-pro-max: run_total_timeout_seconds=%s\n' "$timeout_seconds" >&2
exec "$bootstrap" -I "$common_root/ttl_runner.py" \
  --timeout-seconds "$timeout_seconds" -- \
  "$bootstrap" -I "$skill_root/scripts/dispatch.py" \
  "$common_root" "$config" "$@"
