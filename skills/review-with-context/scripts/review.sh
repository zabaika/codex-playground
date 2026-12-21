#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
config="$(realpath "$root/config/runtime.local.toml")"
source "$(dirname "$config")/../../../common/python_runtime.sh"
bootstrap="$(python_runtime_bootstrap)"
exec "$bootstrap" -I -B "$root/scripts/review.py" "$config"
