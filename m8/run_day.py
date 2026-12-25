#!/usr/bin/env python3
"""Everything m8/analyse.py needs for one day, and the checks that need a real day.

    run_day.py --bin build/m8 --file DAYFILE --day 20191230 --symbols SPY,AMD --dir OUT --m7 DIR

--m7 is the folder with M7's tables of the same day. The run fails if the orders
at the back of the queue differ from them in one byte, or if an order nearer the
front ever has fewer shares than one behind it.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

M8 = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--bin", "--file", "--dir", "--m7"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--day", required=True)
    ap.add_argument("--symbols", required=True)
    a = ap.parse_args()
    a.dir.mkdir(parents=True, exist_ok=True)
    for cmd in (
        [a.bin / "itch-place", "--symbols", a.symbols, "--out", a.dir, "--day", a.day, a.file],
        [sys.executable, "-B", M8 / "ref" / "placeref.py", "--out", a.dir, "--day", a.day, "--watch", a.m7 / a.day],
    ):
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)
        if p.returncode:
            raise SystemExit(f"{a.day}: {cmd[0]} failed\n{p.stdout}{p.stderr}")
    print(p.stdout, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
