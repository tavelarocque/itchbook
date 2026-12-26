#!/usr/bin/env python3
"""How long must a queue be before guessing the place in it matters? The question of M12 over many stocks.

    wide.py --symbols                     the stocks, picked by a rule from data/universe.tsv
    wide.py DESIGN_RUNS.tsv RUNS.tsv [--tsv OUT]   the numbers by length of queue, from study.py --short

The length of a stock's queue is the number of shares ahead of the staying
maker when it joins, averaged over its orders and the two design days. The
stocks are cut into five equal groups by it, and stay in their group on the
other days.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

from analyse import MIN_SHARES, interval, read
from maker import STEPS

ROOT = Path(__file__).resolve().parents[1]
GUESSES = ("pessimistic", "calibrated", "uniform")
FIRST_EIGHT = ("AMD", "CRON", "EBAY", "INTC", "MU", "SBUX", "T", "VZ")


def pick() -> list[str]:
    """Stocks above 5 dollars that nearly always trade at a one-tick spread and trade 100,000 shares on every day."""
    out = []
    with (ROOT / "data" / "universe.tsv").open() as f:
        for r in csv.DictReader((line for line in f if not line.startswith("#")), delimiter="\t"):
            if r["eligible"] == "1" and r["frac_spread1"] and float(r["frac_spread1"]) >= 0.9:
                if min(float(v) for k, v in r.items() if k.startswith("vol_")) >= 100_000:
                    out.append(r["symbol"])
    return sorted(out)


def ranks(x: list[float]) -> list[float]:
    order = sorted(range(len(x)), key=x.__getitem__)
    out = [0.0] * len(x)
    for place, i in enumerate(order):
        out[i] = float(place)
    return out


def correlation(x: list[float], y: list[float]) -> float:
    """Spearman's, for values without ties."""
    a, b = ranks(x), ranks(y)
    mean = (len(x) - 1) / 2
    top = sum((p - mean) * (q - mean) for p, q in zip(a, b, strict=True))
    return top / sum((p - mean) ** 2 for p in a)


def errors(runs, day, symbol, guesses) -> dict[str, float] | None:
    r = {(k, q): runs.get((day, symbol, k, q, "checked", True))
         for k in ("stay", "leave", "pause") for q in ("exact", *guesses)}  # fmt: skip
    if any(x is None or x["shares"] < MIN_SHARES or math.isnan(x["m"]) for x in r.values()):
        return None
    out = {"m.stay": r["stay", "exact"]["m"], "swept.stay": r["stay", "exact"]["swept"] / r["stay", "exact"]["shares"]}
    for k in ("stay", "leave"):
        for q in guesses:
            out[f"dm.{k}.{q}"] = r[k, q]["m"] - r[k, "exact"]["m"]
            out[f"dF.{k}.{q}"] = r[k, q]["shares"] / r[k, "exact"]["shares"] - 1
            out[f"early.{k}.{q}"] = r[k, q]["early"] / r[k, q]["shares"]
    for name, a, b in STEPS:
        out[f"gain_m.{name}"] = r[a, "exact"]["m"] - r[b, "exact"]["m"]
    return out


def between(runs, days, symbols, what: str) -> dict[str, tuple[int, int]]:
    """How often the real place gives a number between the pessimistic and the uniform guess: stock-days and stocks."""

    def value(day, symbol, how, queue) -> float:
        if how == "leave - stay":
            return value(day, symbol, "leave", queue) - value(day, symbol, "stay", queue)
        r = runs.get((day, symbol, how, queue, "checked", True))
        return math.nan if r is None or math.isnan(r["m"]) else r[what]

    out = {}
    for how in ("stay", "leave", "leave - stay"):
        inside, n, stocks = 0, 0, 0
        for s in symbols:
            rows = [[value(d, s, how, q) for q in ("pessimistic", "exact", "uniform")] for d in days]
            rows = [r for r in rows if not any(math.isnan(v) for v in r)]
            inside += sum(min(a, b) <= real <= max(a, b) for a, real, b in rows)
            n += len(rows)
            a, real, b = (sum(x) / len(rows) for x in zip(*rows, strict=True))
            stocks += min(a, b) <= real <= max(a, b)
        out[f"{how}, stock-days"], out[f"{how}, stocks"] = (inside, n), (stocks, len(symbols))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="*", type=Path)
    ap.add_argument("--symbols", action="store_true")
    ap.add_argument("--without-the-first-eight", action="store_true")
    ap.add_argument("--groups", type=int, default=5)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    if a.symbols:
        print(",".join(pick()))
        return 0
    design, runs = read(a.runs[0]), read(a.runs[1])
    length = {}
    for s in {k[1] for k in design}:
        x = [v["mean_ahead"] for k, v in design.items() if k[1:] == (s, "stay", "exact", "checked", True)]
        if len(x) == 2 and not any(math.isnan(v) for v in x) and not (a.without_the_first_eight and s in FIRST_EIGHT):
            length[s] = sum(x) / 2
    days = sorted({k[0] for k in runs})
    guesses = [
        q
        for q in (*GUESSES, "expecting", "drawn", "drawn from the visible", "front3", "power3")
        if any(k[3] == q for k in runs)
    ]
    got = {(d, s): errors(runs, d, s, guesses) for d in days for s in length}
    stocks = sorted((s for s in length if any(got[d, s] for d in days)), key=length.__getitem__)
    lines = ["group\tstocks\tshares ahead\tmeasure\tmean\tlow\thigh\t" + "\t".join(days)]
    n = len(stocks)
    for g in range(a.groups + 1):
        part = stocks if g == a.groups else stocks[g * n // a.groups : (g + 1) * n // a.groups]
        middle = sorted(length[s] for s in part)[len(part) // 2]
        name = "all" if g == a.groups else str(g + 1)
        for k in next(v for v in got.values() if v):
            per = []
            for d in days:
                x = [got[d, s][k] for s in part if got[d, s]]
                per.append(sum(x) / len(x) if x else math.nan)
            cells = "\t".join(f"{v:.6g}" for v in (*interval(per), *per))
            lines.append(f"{name}\t{len(part)}\t{middle:.0f}\t{k}\t{cells}")
    for k in ("dm.stay.uniform", "dm.leave.uniform", "dm.stay.pessimistic", "gain_m.place"):
        per = []
        for d in days:
            both = [(length[s], got[d, s][k]) for s in stocks if got[d, s]]
            per.append(correlation([x for x, _ in both], [y for _, y in both]))
        cells = "\t".join(f"{v:.6g}" for v in (*interval(per), *per))
        lines.append(f"all\t{n}\t\trank correlation of the length and {k}\t{cells}")
    for what in ("m", "ticks", "dollars"):
        for name, (inside, of) in between(runs, days, stocks, what).items():
            lines.append(
                f"all\t{of}\t\t{what} lies between the pessimistic and the uniform guess: {name}\t{inside / of:.4g}"
            )
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
