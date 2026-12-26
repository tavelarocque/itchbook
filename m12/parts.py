#!/usr/bin/env python3
"""What is inside "the signal" and "the lost place" when the third maker measures them?

    parts.py --events DIR --days A,B [--workers 3] [--tsv OUT]

pause - stay is not the signal alone. The paused maker joins later than the one
that stays, because it waits for the signal, and a trade that would have used
its order up passes it by. Two more makers take these apart. "in" is no run of
its own: it is the fills of "stay" at the moments when "leave" would have had an
order out, so the orders and their places are the same. "held" joins whenever
"stay" joins and is paused whenever "leave" would be away.
"""

from __future__ import annotations

import argparse
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maker
import numpy as np
from analyse import ONE_TICK, interval
from itchsim import LIVE, ORDERS, PRICE, SEC, SIZE, TICK, TRADING, Day, Sim

STEPS = (
    ("the signal alone", "in", "stay"),
    ("trades pass the paused order", "held", "in"),
    ("the paused maker joins late", "pause", "held"),
    ("the lost place", "leave", "pause"),
    ("all but the signal", "leave", "in"),
    ("leaving", "leave", "stay"),
)
QUEUES = ("exact", "uniform")


def stay(sim: Sim, hold: bool, start: int = maker.START, end: int = maker.END) -> list[tuple[int, int, bool]]:
    """The staying maker, with a note of when "leave" would be away: (order, from this moment on, away)."""
    sim.run(start)
    s, notes = sim.state, []
    mine, away = [None, None], [False, False]
    while s.now < end:
        open_now = s.trading and 0 < s.bid < s.ask
        i = (s.bid_size - s.ask_size) / (s.bid_size + s.ask_size) if open_now else 0.0
        for side, best, room, signal in (
            (0, s.bid, s.position + maker.SHARES <= maker.LIMIT, i),
            (1, s.ask, s.position - maker.SHARES >= -maker.LIMIT, -i),
        ):
            o = mine[side]
            if o is not None and o.raw.status < LIVE and open_now and room and o.raw.price == best:
                now_away = signal <= 0 if away[side] else signal < maker.AGAINST
                if now_away != away[side]:
                    away[side] = now_away
                    notes.append((o.id, s.now + sim.delay, now_away))
                    if hold:
                        sim.pause(o, now_away)
                continue
            if o is not None and o.raw.status < LIVE:
                o.cancel()
            mine[side] = None
            if open_now and room:
                mine[side] = o = sim._send(side, best, maker.SHARES, False)
                away[side] = signal <= 0
                notes.append((o.id, 0, away[side]))
                if hold and away[side]:
                    sim.pause(o)
        sim.run(end, PRICE | ORDERS | TRADING | SIZE)
    for o in mine:
        if o is not None:
            o.cancel()
    sim.run(end + 60 * SEC)
    return notes


def present(fills: np.ndarray, notes) -> np.ndarray:
    """Which fills came while "leave" had an order out. A note counts for what happens after its moment."""
    by: dict[int, list[tuple[int, bool]]] = {}
    for order, since, away in notes:
        by.setdefault(order, []).append((since, away))
    return np.array([not [a for t, a in by[int(f["order"])] if t < int(f["ts"])][-1] for f in fills], dtype=bool)


def one(path: Path) -> dict:
    day, out = Day(path), {}
    rebate = maker.REBATE["nasdaq" if day.category in "QGS" else "other"]

    def put(name, queue, f):
        n, sign = f["shares"].astype(float), np.where(f["side"] == 0, 1.0, -1.0)
        m = sign * (day.mid(f["ts"] + np.uint64(SEC)) - f["price"]) / TICK + rebate
        ok = ~np.isnan(m)
        out[name, queue] = float((m[ok] * n[ok]).sum() / n[ok].sum()) if ok.any() else math.nan

    for queue in QUEUES:
        for how in maker.MAKERS:
            sim = Sim(day, queue=queue)
            maker.make(sim, how)
            put(how, queue, sim.fills())
        sim = Sim(day, queue=queue)
        notes = stay(sim, hold=False)
        f = sim.fills()
        put("stay again", queue, f)
        put("in", queue, f[present(f, notes)])
        sim = Sim(day, queue=queue)
        stay(sim, hold=True)
        put("held", queue, sim.fills())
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
    if any(r["stay", q] != r["stay again", q] for r in got for q in QUEUES):
        raise SystemExit("the maker that takes notes is not the maker that stays")
    lines = ["what\tqueue\tmean\tlow\thigh\t" + "\t".join(days)]

    def put(name, queue, value):
        x = [value(r) for r in got]
        per = [sum(x[k : k + len(ONE_TICK)]) / len(ONE_TICK) for k in range(0, len(x), len(ONE_TICK))]
        lines.append(f"{name}\t{queue}\t" + "\t".join(f"{v:.6g}" for v in (*interval(per), *per)))

    for queue in QUEUES:
        for name in ("stay", "in", "held", "pause", "leave"):
            put(f"m.{name}", queue, lambda r, n=name, q=queue: r[n, q])
        for name, x, y in STEPS:
            put(name, queue, lambda r, x=x, y=y, q=queue: r[x, q] - r[y, q])
    for name in ("stay", "in", "held", "pause", "leave"):
        put(f"dm.{name}", "uniform", lambda r, n=name: r[n, "uniform"] - r[n, "exact"])
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
