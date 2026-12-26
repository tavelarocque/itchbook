#!/usr/bin/env python3
"""Make m11/results/old_days.tsv again from NASDAQ's raw files, or old_days_round.tsv with the round clocks.

    old_days.py --data DIR --work DIR [--round] [--days 20191230,20200130] [--write]

DIR holds the eight files of 2019 and 2020 (scripts and data/manifest.tsv say
where they come from). The recorders read them whole. With all eight days the
result must equal the committed table to the last digit.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "20190130": "01302019.NASDAQ_ITCH50.gz",
    "20190327": "03272019.NASDAQ_ITCH50.gz",
    "20190730": "07302019.NASDAQ_ITCH50.gz",
    "20190830": "08302019.NASDAQ_ITCH50.gz",
    "20191018": "S101819-v50.txt.gz",
    "20191030": "10302019.NASDAQ_ITCH50.gz",
    "20191230": "12302019.NASDAQ_ITCH50.gz",
    "20200130": "01302020.NASDAQ_ITCH50.gz",
}
SYMBOLS = "SPY,AMD,AAPL,MSFT,NVDA,FB,QQQ,BABA,MU,TSLA,AMZN,T,QCOM,INTC,IWM,TQQQ,CRON,EBAY,VZ,SBUX"
CLOCKS = {"places": 2137, "cancels": 137}  # ms, as in registered_run.py


def call(*cmd) -> str:
    p = subprocess.run([str(c) for c in cmd], cwd=ROOT, capture_output=True, text=True, check=False)
    if p.returncode:
        raise SystemExit(f"{cmd[0]} failed\n{p.stdout[-2000:]}{p.stderr[-2000:]}")
    return p.stdout


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--build", type=Path, default=ROOT / "build")
    ap.add_argument("--days", default=",".join(FILES))
    ap.add_argument("--round", action="store_true")
    ap.add_argument("--write", action="store_true", help="put the table in m11/results")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    a.data, a.work, a.build = a.data.resolve(), a.work.resolve(), a.build.resolve()
    days = a.days.split(",")
    for m in ("m8", "m9"):
        if not (a.build / m / "CMakeCache.txt").exists():
            call("cmake", "-S", m, "-B", a.build / m, "-DCMAKE_BUILD_TYPE=Release")
        call("cmake", "--build", a.build / m)
    places, cancels = a.work / "places", a.work / "cancels"
    for folder in (places, cancels):
        folder.mkdir(parents=True, exist_ok=True)

    def record(day: str) -> None:
        file, stocks = a.data / FILES[day], ["--symbols", SYMBOLS]
        late = {k: ["--offset-ms", v] if not a.round else [] for k, v in CLOCKS.items()}
        call(a.build / "m8" / "itch-place", *stocks, *late["places"], "--out", places, "--day", day, file)
        only = ["--one-in", 1, "--quiet-ms", 10, "--light-under", 4, "--pairs", 1]
        call(a.build / "m9" / "itch-cancels", *stocks, *late["cancels"], *only, "--out", cancels / day, file)
        print(f"{day}: recorded", flush=True)

    with ThreadPoolExecutor(a.jobs) as pool:
        list(pool.map(record, days))
    name = "old_days_round.tsv" if a.round else "old_days.tsv"
    out = a.work / name
    these = ["--places", places, "--cancels", cancels, "--days", "/".join(days)]  # far apart: each is a run of its own
    print(call(sys.executable, "-B", "m11/confirm.py", *these, "--tsv", out), end="")
    print(call(sys.executable, "-B", "m11/ref/confirmref.py", *these, "--against", out), end="")
    if days != list(FILES):
        return 0
    if a.write:
        (ROOT / "m11" / "results" / name).write_text(out.read_text())
    same = out.read_text() == (ROOT / "m11" / "results" / name).read_text()
    print(f"the committed {name}: {'the same' if same else 'DIFFERENT'}")
    return int(not same)


if __name__ == "__main__":
    sys.exit(main())
