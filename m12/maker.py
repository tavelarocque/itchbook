"""The market maker of M12's study, and what one day of it earned (docs/src/m12_simulator.md).

It keeps one order of 100 shares at the best bid and one at the best ask. When
the best price moves away it cancels and joins the new best at the back. It
stops adding on one side at 1,000 shares. "stay" does only that. "leave" also
cancels when imbalance turns against an order (below -0.5, M7's signal), and
joins again once the book is on its side. "pause" acts on the same signal and
keeps its place while it is away. Nobody can do that. It is there to tell the
cost of the lost place from what the signal avoids.
"""

from __future__ import annotations

import numpy as np
from itchsim import LIVE, ORDERS, PRICE, SEC, SIZE, TICK, TRADING, WHY, Day, Sim

START, END = 36_000 * SEC, 57_300 * SEC  # 10:00 to 15:55, as in M6 to M10
SHARES, LIMIT, AGAINST = 100, 1_000, -0.5
MAKERS = ("stay", "leave", "pause")
# What leaving does, the part of it that is the signal, and the part that is the lost place.
STEPS = (("leaving", "leave", "stay"), ("signal", "pause", "stay"), ("place", "leave", "pause"))
REBATE = {"nasdaq": 0.15, "other": 0.20}  # ticks per share in 2019, as in M6


def make(sim: Sim, how: str, start: int = START, end: int = END, limit: int = LIMIT) -> None:
    sim.run(start)
    signals, keeps = how != "stay", how == "pause"
    s, wake = sim.state, PRICE | ORDERS | TRADING | (SIZE if signals else 0)
    paused = [False, False]
    mine = [None, None]
    while s.now < end:
        open_now = s.trading and 0 < s.bid < s.ask
        i = (s.bid_size - s.ask_size) / (s.bid_size + s.ask_size) if signals and open_now else 0.0
        for side, best, room, signal in (
            (0, s.bid, s.position + SHARES <= limit, i),
            (1, s.ask, s.position - SHARES >= -limit, -i),
        ):
            o = mine[side]
            if o is not None:
                raw = o.raw
                if raw.status < LIVE and open_now and room and raw.price == best and (keeps or signal >= AGAINST):
                    if paused[side] != (signal <= 0 if paused[side] else signal < AGAINST):
                        paused[side] = not paused[side]
                        sim.pause(o, paused[side])
                    continue
                if raw.status < LIVE:
                    o.cancel()
                mine[side] = None
            if open_now and room and (not signals or signal > 0):
                paused[side] = False
                mine[side] = sim._send(side, best, SHARES, False)
        sim.run(end, wake)
    for o in mine:
        if o is not None:
            o.cancel()
    sim.run(end + 60 * SEC)


def result(day: Day, sim: Sim, end: int = END) -> dict[str, float]:
    f, o = sim.fills(), sim.orders()
    n = f["shares"].astype(float)
    sign = np.where(f["side"] == 0, 1.0, -1.0)
    rebate = REBATE["nasdaq" if day.category in "QGS" else "other"]
    m = sign * (day.mid(f["ts"] + np.uint64(SEC)) - f["price"]) / TICK + rebate
    ok = ~np.isnan(m)
    swept = f["why"] == WHY.index("swept")
    mark = float(day.mid([end])[0])
    rested = o["ahead0"][o["status"] != 4]
    return {
        "orders": len(o),
        "fills": len(f),
        "shares": n.sum(),
        "marked": n[ok].sum(),
        "m": float((m[ok] * n[ok]).sum() / n[ok].sum()) if ok.any() else np.nan,
        "ticks": float((m[ok] * n[ok]).sum()),
        "swept": float(n[swept].sum()),
        "early": float(n[f["ahead"] > 0].sum()),
        "mean_ahead": float(rested.mean()) if len(rested) else np.nan,
        "position": sim.position,
        "dollars": sim.cash + sim.position * mark / 10_000 + rebate / 100 * n.sum(),
    }


def compare(r: dict[tuple[str, str], dict[str, float]]) -> dict[str, float]:
    """The numbers of one stock's day from its results by (maker, queue), for chance.py."""
    out = {f"m.{k}": r[k, "exact"]["m"] for k in MAKERS}
    out |= {f"shares.{k}": r[k, "exact"]["shares"] for k in MAKERS}
    out |= {f"gain_m.{s}": r[a, "exact"]["m"] - r[b, "exact"]["m"] for s, a, b in STEPS}
    out |= {f"dm.{k}.uniform": r[k, "uniform"]["m"] - r[k, "exact"]["m"] for k in MAKERS}
    return out


def one(day: Day, how: str, queue: str = "exact", rule: str = "checked", phi=None, delay: int = 1_000_000,
        start: int = START, end: int = END, limit: int = LIMIT) -> dict[str, float]:  # fmt: skip
    sim = Sim(day, queue=queue, rule=rule, delay=delay, phi=phi)
    make(sim, how, start, end, limit)
    return result(day, sim, end)
