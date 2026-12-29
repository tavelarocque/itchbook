"""One order and one strategy, with the real place in the queue and with a guessed one.

python -m itchbook                                    on a made-up day, a few seconds
python -m itchbook 12302019.NASDAQ_ITCH50.gz AMD      on a day of NASDAQ's, about a minute to read it
"""

from __future__ import annotations

import argparse
import signal
import sys

from . import ORDERS, PRICE, SEC, Day, Sim, read, sample_day
from ._sim import clock

START, END = 36_000 * SEC, 57_300 * SEC  # 10:00 to 15:55
MINUTE = 60 * SEC


def maker(sim: Sim) -> None:
    """100 shares at the best bid, what was bought at the best ask, and move along when the price does."""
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


def follow(day: Day) -> tuple[int, list[tuple[int, int, float | None]], int, int] | None:
    """One order a minute at the best bid, in two backtests side by side, until the guess fills one too early.

    Returns its price, what each backtest knew every tenth of a second (the time, the shares really ahead, the shares
    ahead by the guess or None once that filled it), when it was really filled, and when the guess had it filled."""
    real, guess = Sim(day), Sim(day, queue="uniform")
    for start in range(START, END, MINUTE):
        if start < real.now:  # the last order rested for longer than a minute
            continue
        for sim in (real, guess):
            sim.run(start)
        price = real.bid
        if not real.trading or not 0 < price < real.ask:
            continue
        a, b = real.buy(price, 100), guess.buy(price, 100)
        seen = []
        now = start + 2 * real.delay
        while now < END:
            for sim in (real, guess):
                sim.run(now)
            if a.status == "resting":
                seen.append((now, int(a.ahead), b.ahead if b.live else None))
            if not a.live or real.bid != price:
                break
            now += SEC // 10
        if a.status == "filled" and seen and seen[0][2] is not None and seen[-1][2] is None:
            return price, seen, int(real.fills()[-1]["ts"]), next(t for t, _, g in seen if g is None)
        for order in (a, b):
            if order.live:
                order.cancel()
    return None


def show_order(day: Day) -> None:
    found = follow(day)
    if found is None:
        print(
            "One order was sent every minute from 10:00 on. The guess filled none of those that were really filled well"
        )
        print("before its turn.\n")
        return
    price, seen, filled, early = found
    print(f"One order: buy 100 at {price / 10_000:.2f}. One is sent every minute from 10:00 on, and this is the first")
    print("that was really filled and that the guess had filled well before its turn.\n")
    print("  time       shares ahead    guessed from sizes and trades")
    n = min(len(seen), 8)
    rows = sorted({round(i * (len(seen) - 1) / max(n - 1, 1)) for i in range(n)} | {[s[0] for s in seen].index(early)})
    for i in rows:
        ts, ahead, guessed = seen[i]
        what = f"{guessed:12,.0f}" if guessed is not None else "      filled"
        print(f"  {clock(ts // SEC * SEC)}   {ahead:12,}    {what}")
    print(f"  {clock(filled // SEC * SEC)}         filled\n")
    ahead = next(a for t, a, _ in seen if t == early)
    print(f"The guess had it filled while {ahead:,} shares were still ahead of it.\n")


def show_day(day: Day) -> None:
    print("One strategy, 10:00 to 15:55: bid for 100 shares at the best price, then offer them at the best price.\n")
    print("  place in the queue    fills    filled before their turn    dollars, before fees and rebates")
    for queue in ("exact", "pessimistic", "uniform", "optimistic"):
        sim = Sim(day, queue=queue)
        maker(sim)
        fills = sim.fills()
        early = (fills["shares"] * (fills["ahead"] > 0)).sum() / max(fills["shares"].sum(), 1)
        name = "real" if queue == "exact" else f"guess: {queue}"
        print(f"  {name:20} {len(fills):6,} {early:23.0%} {sim.worth():20,.2f}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m itchbook", description=__doc__.partition("\n")[0])
    p.add_argument("file", nargs="?", help="a day of NASDAQ TotalView-ITCH 5.0, .gz or unpacked")
    p.add_argument("stock", nargs="?", help="such as AMD")
    p.add_argument("--seed", type=int, default=1, help="another made-up day")
    a = p.parse_args(argv)
    if a.file and not a.stock:
        p.error("which stock? python -m itchbook FILE AMD")
    if a.file:
        try:
            day = read(a.file, a.stock)
        except (OSError, ValueError, LookupError) as e:
            print(f"itchbook: {e}", file=sys.stderr)
            return 1
        print(f"{day.symbol}: {len(day.events):,} events\n")
    else:
        day = sample_day(a.seed)
        print(f"A made-up day of a made-up stock, {len(day.events):,} events. It says nothing about a real market.\n")
    show_order(day)
    show_day(day)
    return 0


if __name__ == "__main__":
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # `| head` is no error
    sys.exit(main())
