"""Install reviewed local inputs without downloads or dependency installation."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

SKILL_ROOT = Path(__file__).resolve().parents[1]
SHARED_FILES = (
    "__init__.py", "json_io.py", "process.py", "ttl_runner.py",
    "python_runtime.py", "python_runtime.sh",
    "config/process.toml", "config/python.toml",
)


def verify_inputs(source: Path) -> None:
    manifest = json.loads(
        (source / "config/upstream-manifest.json").read_text()
    )
    expected = manifest["files"]
    actual = {str(path.relative_to(source))
              for directory in ("runtime", "references")
              for path in (source / directory).rglob("*") if path.is_file()}
    actual.add("LICENSE")
    if actual != set(expected):
        raise ValueError("Audited input inventory differs from the manifest")
    for relative, digest in expected.items():
        path = source / relative
        if path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError("Audited input escapes the skill source")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Audited input checksum mismatch")


def install(common_root: Path) -> None:
    verify_inputs(SKILL_ROOT)
    codex_root = Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()
    destination = (codex_root / "skills/ui-ux-pro-max").absolute()
    resolved = destination.resolve()
    if (destination.is_symlink() or resolved == SKILL_ROOT
            or SKILL_ROOT.is_relative_to(resolved)
            or resolved.is_relative_to(SKILL_ROOT)):
        raise ValueError("Install destination must be separate from source")
    for relative in SHARED_FILES:
        if not (common_root / relative).is_file():
            raise ValueError("Shared runtime input missing")
    config = SKILL_ROOT / "config/runtime.local.toml"
    if not config.exists():
        shutil.copyfile(SKILL_ROOT / "config/runtime.example.toml", config)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
            prefix=".ui-ux-pro-max-install-", dir=destination.parent) as work:
        stage, backup = Path(work) / "skill", Path(work) / "backup"
        shutil.copytree(SKILL_ROOT, stage, ignore=shutil.ignore_patterns(
            "common", "runtime.local.toml", "__pycache__", "*.pyc",
        ))
        for relative in SHARED_FILES:
            target = stage / "common" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(common_root / relative, target)
        (stage / "config/runtime.local.toml").symlink_to(config)
        verify_inputs(stage)
        had_previous = destination.exists()
        if had_previous:
            destination.rename(backup)
        try:
            stage.rename(destination)
        except OSError:
            if had_previous:
                backup.rename(destination)
            raise


if __name__ == "__main__":
    try:
        install(Path(sys.argv[1]).resolve())
    except (OSError, ValueError, KeyError) as error:
        print(f"Installation refused ({type(error).__name__}); check audited inputs and destination.",
              file=sys.stderr)
        raise SystemExit(1)
    print("Installed ui-ux-pro-max from verified local inputs.")
