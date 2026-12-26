#!/usr/bin/env python3
"""The numbers of M12's study from the runs of study.py.

    analyse.py RUNS.tsv [--days A,B] [--tsv OUT]

Each number is an average over the stocks of a day, with equal weights. Then the
days are averaged, and the interval is Student's t over the days.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

from maker import STEPS

ONE_TICK = ("AMD", "CRON", "EBAY", "INTC", "MU", "SBUX", "T", "VZ")
T975 = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365}  # by number of days
MEASURES = ("orders", "shares", "m", "ticks", "swept", "early", "mean_ahead", "dollars")
MIN_SHARES = 1_000  # a stock counts on a day if every run compared filled this many


def read(path) -> dict:
    """(day, symbol, maker, queue, rule, limited) -> row"""
    out = {}
    with Path(path).open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            key = (r["day"], r["symbol"], r["maker"], r["queue"], r["rule"], int(r["limit"]) < 10**9)
            if key in out:
                raise SystemExit(f"{key} is there twice")
            out[key] = {k: float(r[k]) for k in MEASURES}
    return out


def numbers(runs, day, symbols, rule, limited) -> dict[str, float]:
    """One day's averages over these stocks. Names are measure.maker.queue."""
    models = sorted({k[3] for k in runs if k[4] == rule and k[5] == limited})
    makers = [m for m in ("stay", "leave", "pause") if any(k[2] == m for k in runs)]
    sums = defaultdict(list)
    for s in symbols:
        r = {(k, q): runs[day, s, k, q, rule, limited] for k in makers for q in models}
        if min(x["shares"] for x in r.values()) < MIN_SHARES:
            continue
        for q in models:
            for k in makers:
                x, true = r[k, q], r[k, "exact"]
                put = lambda name, v, k=k, q=q: sums[f"{name}.{k}.{q}"].append(v)  # noqa: E731
                put("shares", x["shares"])
                put("m", x["m"])
                put("ticks", x["ticks"])
                put("dollars", x["dollars"])
                put("early", x["early"] / x["shares"])
                put("swept", x["swept"] / x["shares"])
                put("ahead", x["mean_ahead"])
                if q != "exact":
                    put("dF", x["shares"] / true["shares"] - 1)
                    put("dm", x["m"] - true["m"])
                    put("dT", x["ticks"] - true["ticks"])
                if q != "exact" and k == "leave" and "stay" in makers:  # what the guess hides of leaving
                    stay = r["stay", q]["m"] - r["stay", "exact"]["m"]
                    put("hidden", x["m"] - true["m"] - stay)
            for name, a, b in STEPS:
                if a in makers and b in makers:
                    sums[f"gain_m.{name}.{q}"].append(r[a, q]["m"] - r[b, q]["m"])
                    sums[f"gain_T.{name}.{q}"].append(r[a, q]["ticks"] - r[b, q]["ticks"])
                    sums[f"gain_F.{name}.{q}"].append(r[a, q]["shares"] / r[b, q]["shares"] - 1)
    out = {k: sum(v) / len(v) for k, v in sums.items()}
    out["stocks..all"] = max((len(v) for v in sums.values()), default=0)
    return out


def interval(x: list[float]) -> tuple[float, float, float]:
    n = len(x)
    mean = sum(x) / n
    if n < 2:
        return mean, math.nan, math.nan
    half = T975[n] * math.sqrt(sum((v - mean) ** 2 for v in x) / (n - 1) / n)
    return mean, mean - half, mean + half


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("--days")
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    runs = read(a.runs)
    days = a.days.split(",") if a.days else sorted({k[0] for k in runs})
    symbols = sorted({k[1] for k in runs})
    groups = {"one tick": [s for s in symbols if s in ONE_TICK], "others": [s for s in symbols if s not in ONE_TICK]}
    lines = ["group\trule\tposition\tmeasure\tmaker\tqueue\tmean\tlow\thigh\t" + "\t".join(days)]
    for group, names in groups.items():
        for rule, limited in sorted({(k[4], k[5]) for k in runs}, key=lambda x: (x[0] != "checked", not x[1], x[0])):
            per = [numbers(runs, d, names, rule, limited) for d in days]
            for name in per[0]:
                x = [p.get(name, math.nan) for p in per]
                measure, maker, queue = name.split(".")
                lines.append("\t".join([group, rule, "limited" if limited else "free", measure, maker, queue,
                                        *(f"{v:.6g}" for v in (*interval(x), *x))]))  # fmt: skip
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
