#!/usr/bin/env python3
"""Run itch-cancels on one day of raw ITCH data.

run_day.py --bin build/m9 --file DAYFILE --day 20191230 --symbols SPY,AMD --dir OUT
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--bin", "--file", "--dir"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--day", required=True)
    ap.add_argument("--symbols", required=True)
    a = ap.parse_args()
    a.dir.mkdir(parents=True, exist_ok=True)
    cmd = [a.bin / "itch-cancels", "--symbols", a.symbols, "--out", a.dir / a.day, a.file]
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)
    if p.returncode:
        raise SystemExit(f"{a.day}: failed\n{p.stdout}{p.stderr}")
    print(a.day, *p.stdout.split("\n")[1:-1], sep="  ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
