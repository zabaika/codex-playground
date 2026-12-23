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
if [[ "$1" == archive ]]; then
  echo "$*" >> archived
  exit "${ARCHIVE_RESULT:-0}"
fi
[[ "${@: -2:1}" == --output-last-message ]]
final="${@: -1}"
printf '%s\n' "${@:1:$#-2}" > argv
event='{"type":"thread.started","thread_id":"0199a213-81c0-7800-8aa1-bbab2a035a53"}'
if [[ -z "${MISSING:-}" ]]; then echo "$event"; fi
if [[ -n "${DUPLICATE:-}" ]]; then echo "$event"; fi
echo '{"type":"item.completed","item":{"type":"agent_message","phase":"commentary","text":"Проверяю diff, итоговый вердикт ещё не готов"}}'
if [[ -n "${COMMENTARY_ONLY:-}" ]]; then
  printf 'Still reviewing' > "$final"
else
  echo '{"type":"item.completed","item":{"type":"agent_message","text":"Review verdict"}}'
  if [[ -z "${NO_FINAL:-}" ]]; then printf 'Review verdict' > "$final"; fi
fi
if [[ -z "${INCOMPLETE:-}" ]]; then echo '{"type":"turn.completed"}'; fi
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
bash "$run" > output
[[ "$(cat output)" == "Review verdict" ]]
[[ "$(cat archived)" == "archive 0199a213-81c0-7800-8aa1-bbab2a035a53" ]]
grep -q '"archive_status": "archived"' "$audit"
if COMMENTARY_ONLY=1 bash "$run" > output; then
  echo "Accepted commentary without a verdict" >&2
  exit 1
fi
test ! -s output
grep -q '"status": "failed"' "$audit"
[[ $(wc -l < archived) == 1 ]]
if NO_FINAL=1 bash "$run" > output; then exit 1; fi
test ! -s output
MISSING=1 bash "$run"
DUPLICATE=1 bash "$run"
grep -q skipped_invalid_id "$audit"
if INCOMPLETE=1 bash "$run"; then exit 1; fi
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
[[ $(wc -l < archived) == 1 ]]
ARCHIVE_RESULT=8 bash "$run"
grep -q '"archive_status": "failed"' "$audit"
bash "$run"
grep -q '"status": "succeeded"' "$audit"
diff -u - argv <<'ARGS'
-m
test-model
-c
review_model="test-model"
exec
--json
review
--uncommitted
--effort
high
--no-read-memories
ARGS
if compgen -G "$(dirname "$audit")/*.final.txt" > /dev/null; then exit 1; fi
echo "Launcher checks passed"
