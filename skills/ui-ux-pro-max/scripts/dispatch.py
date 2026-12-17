"""Select the shared runtime inside the outer TTL, then run audited search."""

import os
from pathlib import Path
import sys

skill_root = Path(__file__).resolve().parents[1]
common_root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(common_root.parent))

from common.python_runtime import RuntimeSelectionError, resolve_python


def main() -> int:
    try:
        binding = resolve_python(runtime_config=Path(sys.argv[2]))
    except (RuntimeSelectionError, OSError):
        print("Python selection failed; check the shared policy and local config.",
              file=sys.stderr)
        return 1
    executable = binding["executable"]
    os.execv(executable, [
        executable, "-I", str(skill_root / "runtime/scripts/search.py"),
        *sys.argv[3:],
    ])
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
