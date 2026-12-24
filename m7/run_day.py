#!/usr/bin/env python3
"""Everything m7/analyse.py needs for one day, from the raw ITCH file or its M6 slice.

    run_day.py --bin build/m7 --file DAYFILE --day 20191230 --symbols SPY,AMD --dir OUT [--features DIR]

Writes DAY.orders, .fills, .react, .names and, with the itch-lob arrays that M6
made (--features), .ridge to OUT.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

M7 = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--bin", "--file", "--dir"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--day", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--features", type=Path)
    a = ap.parse_args()
    a.dir.mkdir(parents=True, exist_ok=True)
    prefix = a.dir / a.day

    def run(*cmd) -> None:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)
        if p.returncode:
            raise SystemExit(f"{a.day}: {cmd[0]} failed\n{p.stdout}{p.stderr}")

    run(a.bin / "itch-watch", "--symbols", a.symbols, "--out", prefix, a.file)
    listed = {line.split("\t")[1] for line in Path(f"{prefix}.names.tsv").read_text().splitlines()[1:]}
    present = ",".join(s for s in a.symbols.split(",") if s in listed)
    if a.features:
        run(sys.executable, M7 / "ridge.py", "--features", a.features, "--day", a.day, "--symbols", present,
            "--out", f"{prefix}.ridge.tsv.gz")  # fmt: skip
    print(f"{a.day}: done, {len(listed)} stocks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
