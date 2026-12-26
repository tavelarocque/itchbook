#!/usr/bin/env python3
"""The same orders through hftbacktest's order-by-order exchange, as an outside opinion.

    pip install hftbacktest==2.4.4
    against_hftbacktest.py events/20191230/T.ev events/20191230/SBUX.ev ...

Every five seconds, and again every minute, a strategy joins the best bid and
the best ask, and takes back what is left at the next turn. Both simulators get
the same book messages, one millisecond of delay and orders of one share.

One share, because hftbacktest's order-by-order exchange always fills an order
whole. Its rules are otherwise those of our lock rule: a trade that gets past
the queue fills, and so does an order from the other side that reaches the
price. Hidden trades are left out for both, because its format has none.

One difference in the rules is expected. When our order is alone at its price
and a trade takes place beyond it, we count a fill. hftbacktest compares the
trade with the best price of the others, sees nothing better there, and waits.
Those orders are listed apart.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hftbacktest import GTX, LIMIT, BacktestAsset, HashMapMarketDepthBacktest  # noqa: E402
from hftbacktest import types as t  # noqa: E402
from itchsim import SEC, WHY, Day, Sim  # noqa: E402
from numba import njit  # noqa: E402

START, END, DELAY = 36_000 * SEC, 57_300 * SEC, 1_000_000
FILLED = 3


def convert(events, orders) -> np.ndarray:
    """Our events in hftbacktest's format. A trade is a fill, and then a smaller order or none."""
    both = t.EXCH_EVENT | t.LOCAL_EVENT
    left, price, out = [0] * orders, [0] * orders, []
    for when, i, new, p, n in events.tolist():
        ts, kind, side = when & ((1 << 48) - 1), when >> 48 & 255, t.SELL_EVENT if when >> 56 else t.BUY_EVENT

        def put(what, k, shares, ts=ts, side=side):
            out.append((what | both | side, ts, ts, price[k] / 10_000, shares, k + 1, 0, 0))

        if kind == 0:
            left[i], price[i] = n, p
            put(t.ADD_ORDER_EVENT, i, n)
        elif kind in (1, 2, 3):
            if kind == 1:
                put(t.FILL_EVENT, i, n)
            left[i] -= n
            put(t.MODIFY_ORDER_EVENT if left[i] else t.CANCEL_ORDER_EVENT, i, left[i])
        elif kind == 4:
            put(t.CANCEL_ORDER_EVENT, i, 0)
            left[new], price[new] = n, p
            put(t.ADD_ORDER_EVENT, new, n)
    return np.array(out, t.event_dtype)


@njit
def play(hbt, life, out):
    hbt.elapse(1)
    hbt.elapse(START - hbt.current_timestamp)
    k = 0
    for now in range(START, END, life):
        d = hbt.depth(0)
        best = (d.best_bid_tick, d.best_ask_tick)
        if 0 < best[0] < best[1]:
            hbt.submit_buy_order(0, 2 * k + 1, best[0] * d.tick_size, 1.0, GTX, LIMIT, False)
            hbt.submit_sell_order(0, 2 * k + 2, best[1] * d.tick_size, 1.0, GTX, LIMIT, False)
        hbt.elapse(life - DELAY)
        for side in (0, 1):
            o = hbt.orders(0).get(2 * k + 1 + side)
            if o is not None and o.cancellable:
                hbt.cancel(0, 2 * k + 1 + side, False)
        hbt.elapse(DELAY)
        for side in (0, 1):
            o = hbt.orders(0).get(2 * k + 1 + side)
            if o is not None:
                row = out[2 * k + side]
                row[0], row[1], row[2], row[3] = now, best[side], o.status, o.exch_timestamp
        hbt.clear_inactive_orders(0)
        k += 1


def theirs(data, life) -> dict:
    asset = BacktestAsset().data([data]).linear_asset(1.0).constant_order_latency(DELAY, 0).l3_fifo_queue_model()
    asset = asset.no_partial_fill_exchange().trading_value_fee_model(0.0, 0.0).tick_size(0.01).lot_size(1.0)
    hbt = HashMapMarketDepthBacktest([asset.last_trades_capacity(0)])
    out = np.zeros((2 * ((END - START) // life + 1), 4), np.int64)
    play(hbt, life, out)
    hbt.close()
    rows = enumerate(out.tolist())
    return {(now, k % 2): (price, at if status == FILLED else None) for k, (now, price, status, at) in rows if now}


def ours(day, life) -> dict:
    sim, sent = Sim(day, rule="lock", delay=DELAY), []
    for now in range(START, END, life):
        sim.run(now)
        new = []
        if 0 < sim.bid < sim.ask:
            new = [(now, 0, sim.buy(sim.bid, 1)), (now, 1, sim.sell(sim.ask, 1))]
        sim.run(now + life - DELAY)
        for *_, o in new:
            o.cancel()
        sent += new
    sim.run(END + 60 * SEC)
    fills = {int(f["order"]): (int(f["ts"]), WHY[f["why"]]) for f in sim.fills()}
    return {(now, side): (o.price // 100, *fills.get(o.id, (None, ""))) for now, side, o in sent}


def main() -> int:
    total = Counter()
    for path in sys.argv[1:]:
        day = Day(path)
        day.events = day.events[(day.events["when"] >> np.uint64(48) & np.uint64(255)) != 5].copy()
        data = convert(day.events, day.orders)
        for life in (5 * SEC, 60 * SEC):
            a, b, count = ours(day, life), theirs(data, life), Counter()
            count["only one of them sent it"] = len(a.keys() ^ b.keys())
            for k in a.keys() & b.keys():
                (p, at, why), (q, other) = a[k], b[k]
                if p != q:
                    count["other price"] += 1
                elif at == other:
                    count["same fill" if at else "no fill"] += 1
                elif why == "through" and (other is None or other > at):
                    count["alone at its price, traded beyond"] += 1
                else:
                    count["DIFFERENT"] += 1
            print(f"{day.symbol}, {life // SEC} s: " + ", ".join(f"{k} {v}" for k, v in sorted(count.items()) if v))
            total += count
    bad = total["DIFFERENT"] + total["other price"] + total["only one of them sent it"]
    print(f"{sum(total.values())} orders, {total['same fill']} filled at the same nanosecond, {bad} unexplained")
    return bad > 0 or total["same fill"] == 0


if __name__ == "__main__":
    sys.exit(main())
