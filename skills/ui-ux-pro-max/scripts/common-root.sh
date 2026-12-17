#!/usr/bin/env bash
# Resolve the shared owner for a repository source or installed skill copy.
skill_common_root() {
  local skill_root="$1" candidate
  if [[ -f "$skill_root/common/python_runtime.sh" ]]; then
    printf '%s\n' "$skill_root/common"
    return
  fi
  candidate="${CODEX_PLAYGROUND_PROJECT_ROOT:-$skill_root}"
  while [[ "$candidate" != / ]]; do
    if [[ -f "$candidate/RULEBOOK.md" && -f "$candidate/common/python_runtime.sh" ]]; then
      printf '%s\n' "$candidate/common"
      return
    fi
    if [[ -n "${CODEX_PLAYGROUND_PROJECT_ROOT:-}" ]]; then break; fi
    candidate="$(dirname "$candidate")"
  done
  echo 'Shared runtime unavailable; use the Playground source or canonical installer.' >&2
  return 1
}
