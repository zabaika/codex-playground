# Review with Context

Invoke `$review-with-context` in a Git worktree with an authenticated Codex CLI
0.180.0 or later.
The review includes staged, unstaged and untracked changes. The skill reports
findings in Russian and skips clean worktrees. It does not replace `/review`.

Run `bash skills/review-with-context/install-local.sh` from the Playground root.
The installer seeds the ignored `config/runtime.local.toml` from
[the example](config/runtime.example.toml) only when missing. Edit the
Playground copy to change `model` or `model_reasoning_effort`. The installed
symlink picks up edits on the next run. Keep the Playground checkout available.

[Workflow](SKILL.md) and [invocation policy](agents/openai.yaml) govern explicit
use. The [launcher](scripts/review.sh) reads TOML using the shared Playground
Python bootstrap and passes the settings to Codex for this process only.
The local model sets both `-m` and `-c review_model` so a different global
`review_model` cannot redirect this review. The launcher passes the local
`model_reasoning_effort` via `--effort`. JSON mode omits the human CLI banner. Verify requested settings in the local TOML.

The calling agent uses the available conversation and project evidence to
reconcile requirement changes and check coverage after the CLI finishes.
The CLI uses `review --uncommitted` with `--no-read-memories` to skip saved
memory reads for that review. This leaves memory generation unchanged.
If managed policy requires memory reads, the review stops. The CLI receives no
transcript or custom prompt from the skill. In a new or compacted chat,
missing requirements or earlier findings may limit verification.

## Session archive

The [worker](scripts/review_worker.py) runs `codex exec --json review` and
prints the nonempty final answer from `--output-last-message` after a successful
turn and CLI exit. An agent message alone cannot establish a verdict. A final
event marked as commentary also fails the review. The supervisor removes the
per-run answer file on exit, including after a worker timeout.
It calls `codex archive` only for the UUID from the first event of that run.
A missing or ambiguous ID skips archiving. Review failures and incomplete
turns never trigger archiving. Archive errors warn without discarding the verdict.
The audit records `archive_status` and the session ID when available.
An interrupted worker leaves the result unconfirmed. If interruption happens
during archiving, check the session before retrying. Restore an archived
session with `codex unarchive <thread_id>`.

## Runtime limit

Set `run_total_timeout_seconds` in the same local TOML. It must be a finite
positive number. Existing installations must add this key from the example
before running. [The supervisor](scripts/review.py) uses Playground's shared
`common/ttl_runner.py` for one wall-clock deadline covering the Codex CLI
review and archive together. The calling agent's requirements and coverage checks are outside it.
On expiry the runner signals the review process group and escalates after
the shared grace period. Shutdown and cleanup can extend elapsed time.
Group termination does not target a shared Codex daemon or detached processes.

See Playground `common/config/process.toml` for signal, grace and exit policy.
The default timeout exit is 124. Sleep interruption exits 125. Neither is
a completed review. Match the launcher's run ID to the entry in Playground
`scratch/codex-skills/review-with-context/events.jsonl`. The most recently finished run also
appears in `last_attempt.json` there. These files contain process diagnostics
without review text. They are disposable after the run. Keep the shared
`scratch/codex-skills/` directory writable from the calling workspace.
Only clean completed diagnostics when no review is running. CLI success alone does not establish a clean verdict.

From the Playground checkout run `bash skills/review-with-context/tests/launcher.sh`
for isolated checks with a stub CLI and a short timeout.
