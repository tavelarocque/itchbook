#!/usr/bin/env python3
"""Everything m6/analyse.py needs for one day, from the raw ITCH file.

    run_day.py --bin build/release --file 12302019.NASDAQ_ITCH50.gz --day 20191230 --symbols SPY,AMD --dir OUT

Writes pass_DAY.tsv.gz, names_DAY.tsv and signal_DAY.tsv.gz to OUT, and the
itch-lob arrays to OUT/features. The simulator runs with the design's settings.
A symbol that is not in the day's directory is left out, and reported.
The pilot and the final test both go through this script.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

M6 = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--bin", "--file", "--dir"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--day", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--end", type=int, default=57_300, help="last decision, seconds after midnight (tests only)")
    a = ap.parse_args()
    features = a.dir / "features"
    features.mkdir(parents=True, exist_ok=True)
    end = ["--end", a.end]
    names = a.dir / f"names_{a.day}.tsv"

    def run(*cmd) -> None:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)
        if p.returncode:
            raise SystemExit(f"{a.day}: {cmd[0]} failed\n{p.stdout}{p.stderr}")

    run(a.bin / "itch-passive", "--symbols", a.symbols, *end, "--directory", names,
        "--out", a.dir / f"pass_{a.day}.tsv.gz", a.file)  # fmt: skip
    listed = {line.split("\t")[1] for line in names.read_text().splitlines()[1:]}
    present = ",".join(s for s in a.symbols.split(",") if s in listed)
    run(a.bin / "itch-lob", "--symbols", present, "--out", features / a.day, a.file)
    run(sys.executable, M6 / "forecast.py", "--features", features, "--day", a.day, "--symbols", present, *end,
        "--out", a.dir / f"signal_{a.day}.tsv.gz")  # fmt: skip
    missing = [s for s in a.symbols.split(",") if s not in listed]
    print(f"{a.day}: done" + (f", not listed: {','.join(missing)}" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
