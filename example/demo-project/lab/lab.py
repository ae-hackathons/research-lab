#!/usr/bin/env python3
"""The demo lab's `lab` command. It runs the kit in this repository (skills/lab/kit), so the demo never goes stale."""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
for p in (here / "kit", here.parents[2] / "skills" / "lab" / "kit"):
    if (p / "labkit").is_dir():
        sys.path.insert(0, str(p))
        break
from labkit.cli import main  # noqa: E402

sys.exit(main(sys.argv[1:], launcher=__file__))
