"""Use this checkout's BAC implementation for native project hooks."""

import sys
from pathlib import Path


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "src"))
    from bac.adapters.cli import main

    raise SystemExit(main(["--root", str(root), "input", "hook", "--native-output", *sys.argv[1:]]))
