"""Bounded local checks; all generated state stays in an isolated scratch tree."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

SOURCE = Path(__file__).resolve().parents[1]
PROJECT = next(parent for parent in SOURCE.parents
               if (parent / "RULEBOOK.md").is_file())


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        scratch = PROJECT / "scratch/ui-ux-pro-max-verification"
        scratch.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        shutil.copytree(SOURCE, self.source, ignore=shutil.ignore_patterns(
            "common", "runtime.local.toml", "__pycache__", "*.pyc",
        ))
        self.env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": str(self.root / "home"),
            "CODEX_HOME": str(self.root / "isolated-codex"),
            "CODEX_PLAYGROUND_PROJECT_ROOT": str(PROJECT),
            "LANG": "en_US.UTF-8",
        }

    def invoke(self, script, *args, cwd=None):
        return subprocess.run(
            ["bash", str(script), *args], env=self.env,
            cwd=cwd or self.root, capture_output=True, text=True, timeout=90,
        )

    def search(self, *args):
        return self.invoke(self.source / "scripts/search.sh", *args)

    def set_timeout(self, seconds):
        (self.source / "config/runtime.local.toml").write_text(
            '[python]\nexecutable = ""\n[runtime]\n'
            f'run_total_timeout_seconds = {seconds}\n'
        )

    def test_domain_stack_and_no_match(self):
        for args, field, expected in (
            (("keyboard focus modal", "--domain", "ux", "--json"),
             "domain", "ux"),
            (("chip badge overflow", "--stack", "html-tailwind", "--json"),
             "stack", "html-tailwind"),
        ):
            with self.subTest(args=args):
                result = self.search(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload[field], expected)
                self.assertGreater(payload["count"], 0)
        result = self.search("qxzvplmrt", "--domain", "color", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["count"], 0)
        self.assertFalse((self.root / "design-system").exists())

    def test_persistence_tokens_preview_and_no_overwrite(self):
        output = self.root / "output"
        args = ("internal analytics dashboard", "--design-system", "--density",
                "8", "--persist", "--tokens", "css", "--preview", "-p",
                "../../Review Project", "--page", "../../dashboard",
                "--output-dir", str(output), "--json")
        result = self.search(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        paths = [Path(path)
                 for path in payload["persistence"]["created_files"]]
        paths += [Path(payload["preview"]["preview_file"])]
        self.assertEqual(len(paths), 5)
        self.assertTrue(all(path.resolve().is_relative_to(output)
                            for path in paths))
        for path in paths:
            self.assertTrue(path.is_file())
        master = Path(payload["persistence"]["master_file"])
        master.write_text("Approved existing decisions\n")
        before = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in paths}
        repeat = self.search(*args)
        self.assertEqual(repeat.returncode, 0, repeat.stderr)
        self.assertEqual(before, {
            path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
        })
        self.assertEqual(master.read_text(), "Approved existing decisions\n")

    def test_parser_and_total_timeout(self):
        invalid = self.search("focus", "--domain", "ux", "--stack", "react")
        self.assertNotEqual(invalid.returncode, 0)
        self.set_timeout(0.1)
        dispatch = self.source / "scripts/dispatch.py"
        original = dispatch.read_bytes()
        dispatch.write_text("import time\ntime.sleep(30)\n")
        expired = self.search("focus", "--domain", "ux", "--json")
        self.assertEqual(expired.returncode, 124, expired.stderr)
        dispatch.write_bytes(original)
        (self.source / "config/runtime.local.toml").unlink()
        recovered = self.search("keyboard focus modal", "--domain", "ux", "--json")
        self.assertEqual(recovered.returncode, 0, recovered.stderr)

    def test_isolated_install_refresh_and_tamper_refusal(self):
        installer = self.source / "install-local.sh"
        first = self.invoke(installer)
        self.assertEqual(first.returncode, 0, first.stderr)
        installed = Path(self.env["CODEX_HOME"]) / "skills/ui-ux-pro-max"
        linked = installed / "config/runtime.local.toml"
        self.assertTrue(linked.is_symlink())
        config = self.source / "config/runtime.local.toml"
        original = tomllib.loads(config.read_text())
        self.set_timeout(original["runtime"]["run_total_timeout_seconds"] / 2)
        refreshed = self.invoke(installer)
        self.assertEqual(refreshed.returncode, 0, refreshed.stderr)
        self.assertEqual(linked.read_text(), config.read_text())
        # Prove the installed copy no longer needs repository lookup at launch.
        del self.env["CODEX_PLAYGROUND_PROJECT_ROOT"]
        result = self.invoke(installed / "scripts/search.sh",
                             "keyboard focus modal", "--domain", "ux", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertGreater(json.loads(result.stdout)["count"], 0)
        for relative in ("runtime/scripts/core.py", "common/ttl_runner.py"):
            expected = (self.source / relative if relative.startswith("runtime")
                        else PROJECT / relative)
            self.assertEqual((installed / relative).read_bytes(), expected.read_bytes())
        previous = (installed / "runtime/scripts/core.py").read_bytes()
        changed = self.source / "runtime/scripts/core.py"
        changed.write_bytes(changed.read_bytes() + b"\n# unreviewed change\n")
        refused = self.invoke(installer)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual((installed / "runtime/scripts/core.py").read_bytes(), previous)


if __name__ == "__main__":
    unittest.main()
