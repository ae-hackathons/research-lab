#!/usr/bin/env python3
"""research-lab v2: the `lab` command. `python3 lab.py init <project>` creates a lab; inside a lab, use its own lab/lab.py."""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
for p in (here / "kit", here, here.parent):
    if (p / "labkit").is_dir():
        sys.path.insert(0, str(p))
        break
from labkit.cli import main  # noqa: E402

sys.exit(main(sys.argv[1:], launcher=__file__))
