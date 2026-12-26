#!/usr/bin/env python3
"""The main numbers of M12 with other marks and other delays, on the eight one-tick stocks.

    sensitivity.py --events DIR --days A,B [--workers 3] [--tsv OUT]

A guess that fills too early is also marked too early. So part of its error
could come from the clock and not from the fill. If it did, it would fade when
the mark is taken later. The first setting, one second and one millisecond, has
to give the numbers of analyse.py again.
"""

from __future__ import annotations

import argparse
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maker
import numpy as np
from analyse import ONE_TICK, interval
from itchsim import SEC, TICK, Day, Sim

MS = 1_000_000
SETTINGS = [(MS, 1), (MS, 5), (MS, 30), (MS, 120), (MS // 100, 1), (20 * MS, 1)]  # delay, seconds to the mark
QUEUES = ("exact", "uniform", "pessimistic")


def one(path: Path) -> dict:
    day, out = Day(path), {}
    rebate = maker.REBATE["nasdaq" if day.category in "QGS" else "other"]
    for delay in sorted({d for d, _ in SETTINGS}):
        for how in maker.MAKERS:
            for queue in QUEUES:
                sim = Sim(day, queue=queue, delay=delay)
                maker.make(sim, how)
                f = sim.fills()
                sign, n = np.where(f["side"] == 0, 1.0, -1.0), f["shares"].astype(float)
                for mark in (m for d, m in SETTINGS if d == delay):
                    m = sign * (day.mid(f["ts"] + np.uint64(mark * SEC)) - f["price"]) / TICK + rebate
                    ok = ~np.isnan(m)
                    out[delay, mark, how, queue] = float((m[ok] * n[ok]).sum() / n[ok].sum()) if ok.any() else math.nan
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
    lines = ["delay_ms\tmark_s\tmeasure\tmean\tlow\thigh\t" + "\t".join(days)]

    def put(delay, mark, name, first, second):
        gaps = [r[delay, mark, *first] - (r[delay, mark, *second] if second else 0) for r in got]
        per = [sum(gaps[k : k + len(ONE_TICK)]) / len(ONE_TICK) for k in range(0, len(gaps), len(ONE_TICK))]
        cells = "\t".join(f"{v:.6g}" for v in (*interval(per), *per))
        lines.append(f"{delay / MS:g}\t{mark}\t{name}\t{cells}")

    for delay, mark in SETTINGS:
        for how in maker.MAKERS:
            put(delay, mark, f"m.{how}", (how, "exact"), None)
            for queue in QUEUES[1:]:
                put(delay, mark, f"dm.{how}.{queue}", (how, queue), (how, "exact"))
        for name, x, y in maker.STEPS:
            for queue in QUEUES:
                put(delay, mark, f"gain_m.{name}.{queue}", (x, queue), (y, queue))
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
