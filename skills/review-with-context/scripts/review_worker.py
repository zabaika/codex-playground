"""Run both CLI calls inside the supervisor's process group and time limit."""

import json
from pathlib import Path
import subprocess
import sys
from uuid import UUID


def review(command, final_message):
    thread_id = None
    last_phase = None
    completed = failed = ambiguous = False
    argv = [*command, "--output-last-message", str(final_message)]
    with subprocess.Popen(argv, stdout=subprocess.PIPE) as child:
        for index, line in enumerate(child.stdout):
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                ambiguous = True
                continue
            if not isinstance(event, dict):
                ambiguous = True
                continue
            kind = event.get("type")
            if kind == "thread.started":
                candidate = event.get("thread_id")
                try:
                    if index == 0 and str(UUID(str(candidate))) == candidate:
                        thread_id = candidate
                    else:
                        ambiguous = True
                except ValueError:
                    ambiguous = True
            elif kind == "item.completed":
                item = event.get("item")
                if isinstance(item, dict) and item.get("type") == "agent_message":
                    last_phase = item.get("phase")
            elif kind == "turn.completed":
                completed = True
            elif kind == "turn.failed":
                failed = True
        code = child.wait()
    if code:
        return code if code > 0 else 128 - code, None
    verdict = final_message.read_text(encoding="utf-8") if final_message.is_file() else ""
    if failed or not completed or last_phase == "commentary" or not verdict.strip():
        print("review-with-context: incomplete review", file=sys.stderr)
        return 1, None
    print(verdict, flush=True)
    return 0, None if ambiguous else thread_id


def main():
    receipt = Path(sys.argv[1])
    code, thread_id = review(sys.argv[3:], Path(sys.argv[2]))
    if code:
        return code
    status = "skipped_invalid_id"
    if thread_id:
        status = "failed"
        try:
            result = subprocess.run(["codex", "archive", thread_id],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
            if result.returncode == 0:
                status = "archived"
        except OSError:
            pass
    if status != "archived":
        print(f"review-with-context: archive_status={status}", file=sys.stderr)
    receipt.write_text(json.dumps({"archive_status": status, "thread_id": thread_id}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
