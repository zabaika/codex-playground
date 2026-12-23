"""Load the skill settings and supervise one native CLI review."""

import json
import math
from pathlib import Path
import re
import sys
import tomllib
from uuid import uuid4

CONFIG = Path(sys.argv[1]).resolve(strict=True)
PLAYGROUND = CONFIG.parents[3]
sys.path.insert(0, str(PLAYGROUND))

from common import ttl_runner
from common.process import load_process_config


def main() -> int:
    with CONFIG.open("rb") as stream:
        settings = tomllib.load(stream)
    for key in ("model", "model_reasoning_effort"):
        value = settings.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", value):
            sys.exit(f"Invalid or missing {key} in {CONFIG}")
    timeout = settings.get("run_total_timeout_seconds")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        sys.exit(f"Expected a finite positive run_total_timeout_seconds in {CONFIG}")

    model = settings["model"]
    effort = settings["model_reasoning_effort"]
    command = [
        "codex", "-m", model, "-c", f'review_model="{model}"',
        "exec", "--json", "review", "--uncommitted", "--effort", effort, "--no-read-memories",
    ]
    policy = load_process_config()
    directory = PLAYGROUND / "scratch" / "codex-skills" / "review-with-context"
    run_id = uuid4().hex
    audit = directory / f"{run_id}.json"
    ttl_runner.write_audit_payload(audit, {
        "run_id": run_id, "phase": "codex_review", "status": "running",
        "started_at": ttl_runner.audit_timestamp(), "run_total_timeout_seconds": timeout,
    })
    print(f"review-with-context: run_id={run_id} run_total_timeout_seconds={timeout}",
          file=sys.stderr, flush=True)
    receipt = directory / f"{run_id}.archive.json"
    final_message = directory / f"{run_id}.final.txt"
    worker = Path(__file__).with_name("review_worker.py")
    code = None
    try:
        code = ttl_runner.run_with_ttl(
            [sys.executable, "-I", "-B", str(worker), str(receipt), str(final_message), *command],
            timeout_seconds=timeout,
            grace_seconds=policy.default_termination_grace_seconds,
            poll_interval_seconds=policy.poll_interval_seconds,
            timeout_exit_code=policy.timeout_exit_code,
            term_signal=policy.term_signal, kill_signal=policy.kill_signal,
            audit_file=audit, timeout_reason="review_timeout", use_caffeinate=False,
        )
        return code if code >= 0 else 128 - code
    finally:
        final_message.unlink(missing_ok=True)
        record = ttl_runner.load_audit_payload(audit)
        if record["status"] == "running":
            record["status"] = "succeeded" if code == 0 else "failed"
        record["archive_status"] = "unconfirmed"
        if receipt.exists():
            if code == 0:
                record.update(json.loads(receipt.read_text()))
            receipt.unlink()
        record.update(exit_code=code, finished_at=ttl_runner.audit_timestamp())
        ttl_runner.write_audit_payload(audit, record)
        with (directory / "events.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(record) + "\n")
        audit.replace(directory / "last_attempt.json")


if __name__ == "__main__":
    sys.exit(main())
