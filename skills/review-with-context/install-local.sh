#!/usr/bin/env bash
set -euo pipefail

source_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
target="${CODEX_HOME:-$HOME/.codex}/skills/review-with-context"
if [[ -L "$target" || "$source_dir" -ef "$target" ]]; then
  echo "Use the repository installer and a non-symlink target." >&2
  exit 1
fi
config=config/runtime.local.toml
if [[ ! -f "$source_dir/$config" ]]; then
  cp -n "$source_dir/config/runtime.example.toml" "$source_dir/$config"
fi
mkdir -p "$target/config"
if [[ -e "$target/$config" && ! -L "$target/$config" ]]; then
  echo "Refusing to overwrite an independent config at $target/$config" >&2
  exit 1
fi
rsync -a --exclude="/$config" "$source_dir/" "$target/"
ln -sfn "$source_dir/$config" "$target/$config"
diff -qr "$source_dir" "$target"
