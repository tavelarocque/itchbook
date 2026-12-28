#!/usr/bin/env python3
"""The stocks and the runs behind the claims of docs/src/m12_registration.md.

    confirm_runs.py pick TICKS.tsv                        the day's stocks, from what itch-ticks wrote
    confirm_runs.py run --events DIR --days A,B --out RUNS.tsv [--workers 3]

`pick` sees the spread, the price and the volume of a day and nothing of ours.
"""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maker
from itchsim import Day

LISTED = "QGSN"  # NASDAQ and NYSE
ONE_TICK, PRICE, SHARES, SECONDS = 0.90, 5.0, 100_000, 20_000
CLAIMED = ("exact", "uniform")
PLAN = [(how, q, rule) for rule in ("checked", "lock") for how in ("stay", "leave") for q in CLAIMED]
# Reported and not tested: other guesses, and the maker that keeps its place.
PLAN += [(how, q, "checked") for how in ("stay", "leave") for q in ("pessimistic", "power3")]
PLAN += [("pause", q, "checked") for q in CLAIMED]


def pick(path: Path) -> list[str]:
    with path.open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return sorted(
        r["symbol"]
        for r in rows
        if r["category"] in LISTED
        and r["etp"] != "Y"
        and float(r["one_tick"]) >= ONE_TICK
        and float(r["mid"]) >= PRICE
        and int(r["shares"]) >= SHARES
        and float(r["seconds"]) >= SECONDS
    )


def job(args) -> list[dict]:
    path, day = args
    d = Day(path)
    return [{"day": day, "symbol": d.symbol, "maker": how, "queue": queue, "rule": rule,
             **maker.one(d, how, queue, rule)} for how, queue, rule in PLAN]  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("step", choices=["pick", "run"])
    ap.add_argument("ticks", nargs="?", type=Path)
    ap.add_argument("--events", type=Path)
    ap.add_argument("--days", default="")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    if a.step == "pick":
        print(",".join(pick(a.ticks)))
        return 0
    jobs = [(p, day) for day in a.days.split(",") for p in sorted((a.events / day).glob("*.ev"))]
    if not jobs:
        raise SystemExit("no events files")
    with ProcessPoolExecutor(a.workers) as pool, a.out.open("w", newline="") as f:
        w = None
        for rows in pool.map(job, jobs):
            for r in rows:
                if w is None:
                    w = csv.DictWriter(f, list(r), delimiter="\t", lineterminator="\n")
                    w.writeheader()
                w.writerow({k: f"{v:.10g}" if isinstance(v, float) else v for k, v in r.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
