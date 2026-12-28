#!/usr/bin/env python3
"""The stocks and the runs behind the claims of docs/src/m12_registration.md.

    confirm_runs.py pick TICKS.tsv                        the day's stocks, from what itch-ticks wrote
    confirm_runs.py run --events DIR --ticks DIR --days A,B --out RUNS.tsv [--workers 3]

`pick` sees the spread, the price and the volume of a day and nothing of ours.
"""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maker
import numpy as np
from itchsim import SEC, TICK, Day, Sim

LISTED = "QGSN"  # NASDAQ and NYSE
# Common stock, ADS, ordinary shares, shares of beneficial interest, limited partnerships.
CLASSES = "CAOSL"
ONE_TICK, PRICE, SHARES, SECONDS = 0.90, 5.0, 100_000, 20_000
CLAIMED = ("exact", "uniform")
PLAN = [(how, q, rule) for rule in ("checked", "lock") for how in ("stay", "leave") for q in CLAIMED]
# Reported and not tested: other guesses, and the maker that keeps its place.
PLAN += [(how, q, "checked") for how in ("stay", "leave") for q in ("pessimistic", "power3")]
PLAN += [("pause", q, "checked") for q in CLAIMED]
LATER = (5, 30)  # seconds after the fill, reported and not tested


def pick(path: Path) -> list[str]:
    with path.open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return sorted(
        r["symbol"]
        for r in rows
        if r["category"] in LISTED
        and r["etp"] == "N"
        and r["class"] in CLASSES
        and r["authenticity"] == "P"
        and float(r["one_tick"]) >= ONE_TICK
        and float(r["mid"]) >= PRICE
        and int(r["shares"]) >= SHARES
        and float(r["seconds"]) >= SECONDS
    )


def one(day: Day, how: str, queue: str, rule: str) -> dict[str, float]:
    """maker.one with everything written out, and the profit per share again with later marks."""
    sim = Sim(day, queue=queue, rule=rule, delay=1_000_000)
    maker.make(sim, how, start=36_000 * SEC, end=57_300 * SEC, limit=1_000)
    out = maker.result(day, sim, 57_300 * SEC)
    f = sim.fills()
    n, sign = f["shares"].astype(float), np.where(f["side"] == 0, 1.0, -1.0)
    rebate = maker.REBATE["nasdaq" if day.category in "QGS" else "other"]
    for s in LATER:
        m = sign * (day.mid(f["ts"] + np.uint64(s * SEC)) - f["price"]) / TICK + rebate
        ok = ~np.isnan(m)
        out[f"m{s}"] = float((m[ok] * n[ok]).sum() / n[ok].sum()) if ok.any() else np.nan
    return out


def job(args) -> list[dict]:
    path, day, mid = args
    d = Day(path)
    head = {"day": day, "symbol": d.symbol, "mid": mid}
    return [head | {"maker": how, "queue": q, "rule": rule} | one(d, how, q, rule) for how, q, rule in PLAN]


def mids(path: Path) -> dict[str, str]:
    with path.open() as f:
        return {r["symbol"]: r["mid"] for r in csv.DictReader(f, delimiter="\t")}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("step", choices=["pick", "run"])
    ap.add_argument("table", nargs="?", type=Path)
    ap.add_argument("--ticks", type=Path, help="folder with ticks_DAY.tsv")
    ap.add_argument("--events", type=Path)
    ap.add_argument("--days", default="")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    if a.step == "pick":
        print(",".join(pick(a.table)))
        return 0
    jobs = []
    for day in a.days.split(","):
        table = a.ticks / f"ticks_{day}.tsv"
        mid = mids(table)
        for s in pick(table):
            jobs.append((a.events / day / f"{s}.ev", day, mid[s]))
    if not jobs:
        raise SystemExit("no stocks")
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
