#!/usr/bin/env python3
"""Run M12's market maker on every stock of some days, under the exact place and under every guess.

study.py --events DIR --days 20191230,20200130 --out runs.tsv [--workers 3] [--short]

--expecting runs the guesses with the curve of fit.py, and the drawn ones, and nothing else.
--queues runs the guesses named and nothing else.
--short leaves out the other fill rules, the maker without a limit and five of the guesses.
"""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maker
from itchsim import MODELS, Day

ROOT = Path(__file__).resolve().parents[1]
SOME = ("exact", "pessimistic", "uniform", "calibrated")
FREE = 10**9  # shares: no limit on the position
MADE_OF = {"expecting": "calibrated", "drawn from the visible": "drawn"}  # the same model with another curve
MOVES = ROOT / "m12" / "results" / "moves.tsv"
PLAN = [(q, "checked", maker.LIMIT) for q in ("exact", *MODELS[:-1])]
PLAN += [(q, r, maker.LIMIT) for r in ("strict", "lock") for q in SOME] + [(q, "checked", FREE) for q in SOME]


def curve(day: str) -> list[float]:
    """M4's calibrated curve, always from the other day than the one it is used on."""
    other = "12302019" if day != "20191230" else "01302020"
    with (ROOT / "results" / "m4_cancels.tsv").open() as f:
        return [float(r["phi"]) for r in csv.DictReader(f, delimiter="\t") if r["day"] == other]


def expecting(day: str) -> list[float]:
    """The curve of fit.py, which also expects the moves nobody can see, from the other design day."""
    other = "20191230" if day != "20191230" else "20200130"
    with MOVES.open() as f:
        return [float(r["phi"]) for r in csv.DictReader(f, delimiter="\t") if r["day"] == other]


def job(args) -> list[dict]:
    path, day, plan = args
    d, out = Day(path), []
    curves = {
        q: f(day)
        for q, f in (
            ("calibrated", curve),
            ("expecting", expecting),
            ("drawn", expecting),
            ("drawn from the visible", curve),
        )
        if any(x[0] == q for x in plan)
    }
    for how in maker.MAKERS:
        for queue, rule, limit in plan:
            r = maker.one(d, how, MADE_OF.get(queue, queue), rule, curves.get(queue), limit=limit)
            out.append({"day": day, "symbol": d.symbol, "maker": how, "queue": queue,
                        "rule": rule, "limit": limit, **r})  # fmt: skip
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--short", action="store_true")
    ap.add_argument("--expecting", action="store_true")
    ap.add_argument("--queues", help="only these guesses, for the main rule")
    a = ap.parse_args()
    plan = [x for x in PLAN if x[0] in SOME and x[1:] == ("checked", maker.LIMIT)] if a.short else PLAN
    if a.expecting:
        plan = [(q, "checked", maker.LIMIT) for q in ("expecting", "drawn", "drawn from the visible")]
    if a.queues:
        plan = [(q, "checked", maker.LIMIT) for q in a.queues.split(",")]
    jobs = [(p, day, plan) for day in a.days.split(",") for p in sorted((a.events / day).glob("*.ev"))]
    if not jobs:
        raise SystemExit("no events files")
    with ProcessPoolExecutor(a.workers) as pool, a.out.open("w", newline="") as f:
        w = None
        for rows in pool.map(job, jobs):
            for r in rows:
                w = w or csv.DictWriter(f, list(r), delimiter="\t", lineterminator="\n")
                if w.fieldnames and f.tell() == 0:
                    w.writeheader()
                w.writerow({k: f"{v:.10g}" if isinstance(v, float) else v for k, v in r.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
