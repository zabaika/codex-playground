#!/usr/bin/env bash
# Exercise the installed launcher without calling a model or using operator data.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export CODEX_HOME="$tmp/home" PATH="$tmp/bin:$PATH"
mkdir -p "$tmp/skills" "$tmp/bin" "$tmp/work"
ln -s "$root/../../common" "$tmp/common"
cp -R "$root" "$tmp/skills/review-with-context"
cd "$tmp/work"
src="$tmp/skills/review-with-context"
config="$src/config/runtime.local.toml"
run="$CODEX_HOME/skills/review-with-context/scripts/review.sh"
audit="$tmp/scratch/codex-skills/review-with-context/last_attempt.json"
configure() {
  printf 'model = "test-model"\nmodel_reasoning_effort = "high"\nrun_total_timeout_seconds = %s\n' "$1" > "$config"
}
cat > "$tmp/bin/codex" <<'STUB'
#!/usr/bin/env bash
set -eu
printf '%s\n' "$@" > argv
if [[ -n "${HANG:-}" ]]; then
  trap '' TERM
  sleep 45 &
  echo "$$ $!" > pids
  wait
fi
exit "${RESULT:-0}"
STUB
chmod +x "$tmp/bin/codex"
configure 2
bash "$src/install-local.sh"
[[ "$CODEX_HOME/skills/review-with-context/config/runtime.local.toml" -ef "$config" ]]
for invalid in 0 -1 true '"600"' nan inf; do
  configure "$invalid"
  if bash "$run" 2>error; then exit 1; fi
  grep -q run_total_timeout_seconds error
  [[ ! -e argv ]]
done
configure 2
bash "$src/install-local.sh"
bash "$run"
test -f "$audit"
test ! -e "$tmp/data/review-with-context"
test ! -e "$PWD/scratch"
status=0
HANG=1 bash "$run" || status=$?
[[ $status == 124 ]]
read -r parent child < pids
for pid in "$parent" "$child"; do
  if kill -0 "$pid" 2>/dev/null; then echo "Surviving PID: $pid" >&2; exit 1; fi
done
grep -q '"status": "timed_out"' "$audit"
grep -q '"run_total_timeout_seconds": 2' "$audit"
grep -q review_timeout "$tmp/scratch/codex-skills/review-with-context/events.jsonl"
status=0
RESULT=7 bash "$run" || status=$?
[[ $status == 7 ]]
grep -q '"status": "failed"' "$audit"
bash "$run"
grep -q '"status": "succeeded"' "$audit"
diff -u - argv <<'ARGS'
-m
test-model
-c
review_model="test-model"
-c
model_reasoning_effort="high"
review
--uncommitted
ARGS
echo "Launcher checks passed"
