"""Partial mechanical checks; operator docs also require semantic review."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PLAYGROUND_ROOT = PROJECT_ROOT.parents[1]
DOCS_ROOT = PROJECT_ROOT / "docs"


def markdown_anchors(text: str) -> set[str]:
    counts: Counter[str] = Counter()
    anchors = set()
    for heading in re.findall(r"^#{1,6} (.+)$", text, re.MULTILINE):
        slug = re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")
        index = counts[slug]
        counts[slug] += 1
        anchors.add(f"{slug}-{index}" if index else slug)
    return anchors


class DocumentationContractTest(unittest.TestCase):
    def test_local_markdown_links_resolve(self) -> None:
        docs = [PROJECT_ROOT / "README.md", *DOCS_ROOT.rglob("*.md")]
        for doc in docs:
            for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", doc.read_text()):
                if "://" in target:
                    continue
                path, _, anchor = unquote(target).partition("#")
                destination = (doc.parent / path).resolve() if path else doc
                with self.subTest(doc=doc.name, target=target):
                    self.assertTrue(destination.is_file())
                    if anchor and destination.suffix == ".md":
                        self.assertIn(anchor, markdown_anchors(destination.read_text()))

    def test_active_backlog_items_and_coverage_references(self) -> None:
        backlog = (DOCS_ROOT / "stage3-backlog.md").read_text()
        coverage = (DOCS_ROOT / "capability-coverage.md").read_text()
        groups = dict(re.findall(
            r"^### (\d+)\. [^\n]+\n(.*?)(?=^### |^## |\Z)",
            backlog, re.MULTILINE | re.DOTALL,
        ))
        self.assertTrue(groups)
        for number, body in groups.items():
            with self.subTest(group=number):
                self.assertIn(f"**ID:** JSS-S3-{int(number):02d}", body)
                fields = ["Pareto", "Why", "Proposal", "Constraints", "Trigger", "Acceptance"]
                positions = [body.index(f"**{field}:**") for field in fields]
                self.assertEqual(positions, sorted(positions))
                self.assertRegex(body, r"\*\*Pareto:\*\* Benefit: (High|Medium|Low|Unknown) — Cost: (High|Medium|Low|Unknown)")
        for number in re.findall(r"Stage 3 group:\s*(\d+)", coverage):
            self.assertIn(number, groups)

    def test_backlog_overview_matches_item_ratings(self) -> None:
        backlog = (DOCS_ROOT / "stage3-backlog.md").read_text()
        items = re.findall(
            r"\*\*ID:\*\* (JSS-S3-\d+)\s+"
            r"\*\*Pareto:\*\* Benefit: (\w+) — Cost: (\w+)",
            backlog,
        )
        overview = re.findall(
            r"^\| \[(JSS-S3-\d+) — [^\n]+?\]\(#[^)]+\)"
            r" \| (\w+) \| (\w+) \|$",
            backlog, re.MULTILINE,
        )
        self.assertTrue(items)
        self.assertCountEqual(overview, items)

    def test_documented_system_commands_work_with_isolated_config(self) -> None:
        guide = (DOCS_ROOT / "user-guide.md").read_text()
        blocks = re.findall(r"```bash\n(.*?)\n```", guide, re.DOTALL)
        examples = [block for block in blocks if "run_system_cli " in block]
        self.assertTrue(examples)
        seen = set()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "runtime.local.toml"
            config.write_text(
                "[paths]\n"
                + "\n".join(f"{key} = {json.dumps(str(value))}" for key, value in {
                    "db_path": root / "missing.sqlite",
                    "artifact_root": root / "artifacts",
                    "sqlite_config_path": PLAYGROUND_ROOT / "common/config/sqlite.toml",
                }.items())
            )
            env = {
                "HOME": str(root),
                "PATH": os.defpath,
                "PYTHON_BIN": sys.executable,
                "CONFIG_PATH": str(config),
                "WORKSPACE_PATH": str(root / "workspace.local.toml"),
            }
            for block in examples:
                lines = block.splitlines()
                # Only execute known read-only examples with fixture-owned paths.
                self.assertEqual(lines[0], "source tools/job-search-system/scripts/operator/lib.sh")
                self.assertEqual(len(lines), 2)
                args = shlex.split(lines[1])
                self.assertEqual(args[0], "run_system_cli")
                self.assertIn(args[1], {"strategy-report", "observability"})
                self.assertEqual(args[2:], ["--candidate-id", "<candidate_id>"])
                seen.add(args[1])
                result = subprocess.run(
                    ["/bin/bash", "-c", block.replace("<candidate_id>", "fixture-candidate")],
                    cwd=PLAYGROUND_ROOT, env=env, text=True,
                    capture_output=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["candidate_id"], "fixture-candidate")
            self.assertEqual(seen, {"strategy-report", "observability"})
            self.assertFalse((root / "missing.sqlite").exists())
