#!/usr/bin/env python3
"""At which moments is the uniform guess wrong? The staying maker's fills, sorted by the book just before each fill.

    when.py --events DIR --days A,B [--workers 3] [--tsv OUT]

Imbalance is taken from the order's side, at the end of the last moment before
the one that filled it: near -1 its own side is almost empty, near +1 it is
full. The explanation to be tested says that the guess is about right when the
own side is thin and wrong when it is full.
"""

from __future__ import annotations

import argparse
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maker
import numpy as np
from analyse import ONE_TICK, interval
from itchsim import PRICE, SEC, SIZE, TICK, Day, Sim

EDGES = (-1.0, -0.5, 0.0, 0.5, 1.0)


def books(day: Day) -> tuple[np.ndarray, np.ndarray]:
    """The time of every change of the best sizes, and the imbalance from then on."""
    sim, ts, value = Sim(day), [], []
    s = sim.state
    sim.run(maker.START - 60 * SEC)
    while s.now < maker.END + 60 * SEC:
        total = s.bid_size + s.ask_size
        ts.append(s.now)
        value.append((s.bid_size - s.ask_size) / total if total else 0.0)
        sim.run(maker.END + 60 * SEC, PRICE | SIZE)
    return np.array(ts, dtype=np.uint64), np.array(value)


def one(path: Path) -> dict[str, float]:
    day, out = Day(path), {}
    ts, value = books(day)
    rebate = maker.REBATE["nasdaq" if day.category in "QGS" else "other"]
    for queue in ("exact", "uniform"):
        sim = Sim(day, queue=queue)
        maker.make(sim, "stay")
        f = sim.fills()
        n, sign = f["shares"].astype(float), np.where(f["side"] == 0, 1.0, -1.0)
        own = sign * value[np.searchsorted(ts, f["ts"], side="left") - 1]
        m = sign * (day.mid(f["ts"] + np.uint64(SEC)) - f["price"]) / TICK + rebate
        ok = ~np.isnan(m)
        for k, low in enumerate(EDGES[:-1]):
            here = (own >= low) & ((own < EDGES[k + 1]) | (k == len(EDGES) - 2))
            out[k, queue, "part"] = n[here].sum() / n.sum()
            out[k, queue, "shares"] = n[here].sum()
            out[k, queue, "early"] = n[here & (f["ahead"] > 0)].sum() / max(n[here].sum(), 1)
            marked = here & ok
            out[k, queue, "m"] = (m[marked] * n[marked]).sum() / n[marked].sum() if marked.any() else math.nan
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    days = a.days.split(",")
    with ProcessPoolExecutor(a.workers) as pool:
        got = list(pool.map(one, [a.events / d / f"{s}.ev" for d in days for s in ONE_TICK]))
    lines = ["imbalance_from\tto\tmeasure\tqueue\tmean\tlow\thigh\t" + "\t".join(days)]

    def put(k, name, queue, value):
        rows = [[value(r) for r in got[i : i + len(ONE_TICK)]] for i in range(0, len(got), len(ONE_TICK))]
        per = [float(np.nanmean(x)) for x in rows]
        cells = "\t".join(f"{v:.6g}" for v in (*interval(per), *per))
        lines.append(f"{EDGES[k]:g}\t{EDGES[k + 1]:g}\t{name}\t{queue}\t{cells}")

    for k in range(len(EDGES) - 1):
        for queue in ("exact", "uniform"):
            for name in ("part", "early", "m"):
                put(k, name, queue, lambda r, k=k, q=queue, n=name: r[k, q, n])
        put(k, "more", "uniform", lambda r, k=k: r[k, "uniform", "shares"] / max(r[k, "exact", "shares"], 1) - 1)
        put(k, "dm", "uniform", lambda r, k=k: r[k, "uniform", "m"] - r[k, "exact", "m"])
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
