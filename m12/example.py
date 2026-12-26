#!/usr/bin/env python3
"""A first strategy: 100 shares at the best bid, sell what was bought at the best ask. And what each queue model says.

example.py events/20191230/AMD.ev
"""

from __future__ import annotations

import sys
import time

from itchsim import ORDERS, PRICE, SEC, Day, Sim

START, END = 36_000 * SEC, 57_300 * SEC


def trade(sim: Sim) -> None:
    order = None
    sim.run(START)
    while sim.now < END:
        holding = sim.position > 0
        price = sim.ask if holding else sim.bid
        if order and order.live and order.price != price:
            order.cancel()
            order = None
        if order and not order.live:
            order = None
        if order is None and sim.trading and 0 < sim.bid < sim.ask:
            order = sim.sell(price, sim.position) if holding else sim.buy(price, 100)
        sim.run(END, wake=PRICE | ORDERS)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    day = Day(sys.argv[1])
    print(f"{day.symbol}: {len(day.events):,} events")
    for queue in ("exact", "pessimistic", "uniform", "optimistic"):
        sim, began = Sim(day, queue=queue), time.perf_counter()
        trade(sim)
        took = time.perf_counter() - began
        worth = sim.cash + sim.position * float(day.mid([END])[0]) / 10_000
        fills = sim.fills()
        early = (fills["shares"] * (fills["ahead"] > 0)).sum() / max(fills["shares"].sum(), 1)
        print(
            f"{queue:12} {len(fills):6} fills {early:4.0%} too early {worth:9.2f} dollars before rebates {took:.2f} s"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
