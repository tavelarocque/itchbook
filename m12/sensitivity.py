#!/usr/bin/env python3
"""The main numbers of M12 with other marks, delays and signals, on the eight one-tick stocks.

    sensitivity.py --events DIR --days A,B [--workers 3] [--tsv OUT]

A guess that fills too early is also marked too early. So part of its error
could come from the clock and not from the fill. If it did, it would fade when
the mark is taken later. The first setting, one second and one millisecond, has
to give the numbers of analyse.py again. The last four change how far imbalance
has to turn against an order before the maker leaves.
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
# Delay, seconds to the mark, the imbalance at which the maker leaves.
SETTINGS = [(MS, mark, -0.5) for mark in (1, 5, 30, 120)] + [(d, 1, -0.5) for d in (MS // 100, 20 * MS)]
SETTINGS += [(MS, 1, against) for against in (-0.1, -0.3, -0.7, -0.9)]
QUEUES = ("exact", "uniform", "pessimistic")


def one(path: Path) -> dict:
    day, out = Day(path), {}
    rebate = maker.REBATE["nasdaq" if day.category in "QGS" else "other"]
    for delay, against in sorted({(d, a) for d, _, a in SETTINGS}):
        maker.AGAINST = against
        for how in maker.MAKERS:
            for queue in QUEUES:
                sim = Sim(day, queue=queue, delay=delay)
                maker.make(sim, how)
                f = sim.fills()
                sign, n = np.where(f["side"] == 0, 1.0, -1.0), f["shares"].astype(float)
                for mark in (m for d, m, a in SETTINGS if (d, a) == (delay, against)):
                    m = sign * (day.mid(f["ts"] + np.uint64(mark * SEC)) - f["price"]) / TICK + rebate
                    ok = ~np.isnan(m)
                    out[delay, mark, against, how, queue] = (
                        float((m[ok] * n[ok]).sum() / n[ok].sum()) if ok.any() else math.nan
                    )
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
    lines = ["delay_ms\tmark_s\tleaves_at\tmeasure\tmean\tlow\thigh\t" + "\t".join(days)]

    def put(setting, name, first, second):
        gaps = [r[*setting, *first] - (r[*setting, *second] if second else 0) for r in got]
        per = [sum(gaps[k : k + len(ONE_TICK)]) / len(ONE_TICK) for k in range(0, len(gaps), len(ONE_TICK))]
        cells = "\t".join(f"{v:.6g}" for v in (*interval(per), *per))
        lines.append(f"{setting[0] / MS:g}\t{setting[1]}\t{setting[2]}\t{name}\t{cells}")

    for setting in SETTINGS:
        for how in maker.MAKERS:
            put(setting, f"m.{how}", (how, "exact"), None)
            for queue in QUEUES[1:]:
                put(setting, f"dm.{how}.{queue}", (how, queue), (how, "exact"))
        for name, x, y in maker.STEPS:
            for queue in QUEUES:
                put(setting, f"gain_m.{name}.{queue}", (x, queue), (y, queue))
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
