"""M16's two numbers for the days that were recorded (docs/src/m16_second_exchange.md).

    python m16/study.py DIR                 the study: six pairs, three days. Refuses before the last day is over
    python m16/study.py --try DIR/btcusd    any other pair, whatever hours there are

DIR holds what record.mjs wrote. For the second number m12 has to be built: cmake -S m12 -B build/m12 -G Ninja &&
cmake --build build/m12
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from line import HOUR, Lines

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m12"))
import maker
from itchsim import EVENT, SEC, TICK, Day, Sim

PAIRS = ("usdtusd", "usdcusd", "wlfiusd", "pepeusd", "shibusd", "bonkusd")
DAYS = ("2026-12-30", "2026-12-31", "2027-01-01")
GOOD_HOURS = 20  # a day needs so many
BINS = 20
MIDDLE = slice(9, 11)  # r from 0.45 to 0.55
DOLLARS, MOST = 100, 1_000  # the maker's orders, and where it stops adding on one side
ADD, EXECUTE, CANCEL, STATE = 0, 1, 3, 6  # m12/events.hpp


# ---- 1. who leaves -------------------------------------------------------------------------------
class Who:
    """Withdrawals seen from every order that joined the best price behind others, as in M4: by how far back it stood
    (r, in 20 bins), how much was withdrawn at its price, how much of that stood ahead of it, and how much an even
    guess would put there. A withdrawal counts once for each such order that it was next to."""

    def __init__(self):
        self.hours = defaultdict(lambda: np.zeros((BINS, 4)))  # withdrawn, ahead, ahead by an even guess, how many
        self.reset()

    def reset(self) -> None:
        self.rank: dict[int, int] = {}  # who joined when
        self.next = 0
        self.watched = defaultdict(dict)  # (side, price) -> id -> [ahead, all others]

    def step(self, s: tuple) -> None:
        if s[0] == "start":
            self.reset()
            for _, _, i, _ in s[2]:
                self.enter(i)
        elif s[0] != "lost":
            what, ts, side, price, i, amount, there, best = s
            here = self.watched.get((side, price), {})
            if what == "join":
                for w in here.values():
                    w[1] += amount
                self.enter(i)
                if best:  # so somebody is there already
                    self.watched[side, price][i] = [there, there]
                return
            for k, w in here.items():
                if k == i:
                    continue
                before = self.rank[i] < self.rank[k]
                if what == "leave":
                    b = self.hours[ts // HOUR][min(BINS * w[0] // w[1], BINS - 1)]
                    b += (amount, amount * before, amount * w[0] / w[1], 1)
                w[0] -= amount * before
                w[1] -= amount

    def enter(self, i: int) -> None:
        self.rank[i] = self.next
        self.next += 1

    def gone(self, s: tuple) -> None:
        """An order that has left its line is not watched any more."""
        _, _, side, price, i, *_ = s
        here = self.watched.get((side, price))
        if here:
            here.pop(i, None)
            if not here:
                del self.watched[side, price]
        del self.rank[i]

    def total(self, hours) -> np.ndarray:
        return sum((self.hours[h] for h in hours if h in self.hours), np.zeros((BINS, 4)))


# ---- 2. what the guess does to a backtest --------------------------------------------------------
def stretches(hours: set[int]) -> list[tuple[int, int]]:
    """Hours that follow each other, as (first, one past the last)."""
    out: list[list[int]] = []
    for h in sorted(hours):
        if out and out[-1][1] == h:
            out[-1][1] = h + 1
        else:
            out.append([h, h + 1])
    return [(a, b) for a, b in out]


class Cut:
    """The steps between two times as a day for M12's simulator. A tick is 100 there. An amount is a u32, so it is
    counted in units worth a cent at most, rounded up order by order, so that nobody vanishes before he is gone."""

    def __init__(self, lines: Lines, start: int, end: int):
        self.lines, self.start, self.end = lines, start, end
        self.midnight = start - start % (24 * HOUR)
        self.rows: list[tuple] = []
        self.ids: dict[int, int] = {}
        self.left: dict[int, int] = {}
        self.open = False

    def begin(self, orders: list) -> None:
        bid = max(p for s, p, _, _ in orders if s == 0)
        ask = min(p for s, p, _, _ in orders if s == 1)
        price = (bid + ask) / 2 / 10**self.lines.price_digits
        self.unit = 1
        while price * self.unit * 10 / 10**self.lines.amount_digits <= 0.01:
            self.unit *= 10
        self.dollar = 10**self.lines.amount_digits / self.unit / price  # units for a dollar
        self.open = True
        self.put(self.start, STATE, 0, 0, 0, 1)
        for side, price, i, amount in orders:
            self.add(self.start, side, price, i, amount, price in (bid, ask))

    def put(self, ts: int, kind: int, side: int, i: int, price: int, n: int) -> None:
        self.rows.append(((ts - self.midnight) * 1000 | kind << 48 | side << 56, i, 0, price, n))

    def units(self, amount: int) -> int:
        return -(-amount // self.unit)

    def add(self, ts: int, side: int, price: int, i: int, amount: int, best: bool) -> None:
        # Somebody offers at a thousand times the price, or bids a cent for 5,000 Bitcoin. Such an order does not fit
        # into 32 bits, and it stands in nobody's way.
        if price * TICK >= 2**32 or self.units(amount) >= 2**32:
            if best:
                raise OverflowError(f"{amount} at the best price {price}")
            return
        self.ids[i], self.left[i] = len(self.ids), amount
        self.put(ts, ADD, side, self.ids[i], price * TICK, self.units(amount))

    def step(self, s: tuple) -> None:
        what, ts, side, price, i, amount, _, best = s
        if what == "join":
            self.add(ts, side, price, i, amount, best)
        elif i in self.left:
            left = self.left[i] - amount
            n = self.units(self.left[i]) - self.units(left)
            if n:
                self.put(ts, EXECUTE if what == "trade" else CANCEL, side, self.ids[i], 0, n)
            self.left[i] = left
            if not left:
                del self.left[i]

    def write(self, path: Path) -> None:
        events = np.array(self.rows, dtype=EVENT)
        head = b"ITCHEV1\0" + b"BITSTAMP" + len(self.ids).to_bytes(4, "little") + b"X" + bytes(3)
        path.write_bytes(head + len(events).to_bytes(8, "little") + events.tobytes())


def backtest(day: Day, start: int, end: int, dollar: float, queue: str, delay: int) -> tuple[float, float, int]:
    """M12's maker that stays: profit in ticks one second after the fill times units, units, and fills."""
    maker.SHARES = max(1, round(DOLLARS * dollar))
    sim = Sim(day, queue=queue, delay=delay)
    maker.make(sim, "stay", start, end - 61 * SEC, round(MOST * dollar))
    f = sim.fills()
    n = f["shares"].astype(float)
    m = np.where(f["side"] == 0, 1.0, -1.0) * (day.mid(f["ts"] + np.uint64(SEC)) - f["price"]) / TICK
    ok = ~np.isnan(m)
    return float((m[ok] * n[ok]).sum()), float(n[ok].sum()), len(f)


# ---- both ----------------------------------------------------------------------------------------
def steps_of(folder: Path) -> tuple[Lines, list[tuple], Who]:
    lines, who, steps = Lines(folder), Who(), []
    for s in lines:
        steps.append(s)
        who.step(s)
        if s[0] in ("trade", "leave") and s[4] not in lines.orders:
            who.gone(s)
    return lines, steps, who


def cuts(lines: Lines, steps: list[tuple], hours: set[int]) -> list[Cut]:
    """One for every stretch of hours, each beginning with the whole book of that moment."""
    todo = [Cut(lines, a * HOUR, b * HOUR) for a, b in stretches(hours)]
    done: list[Cut] = []
    orders: dict[int, list] = {}
    for s in steps:
        while todo and s[1] >= todo[0].start and not todo[0].open:
            todo[0].begin([(side, price, i, amount) for i, (side, price, amount) in orders.items()])
        if todo and todo[0].open and s[1] >= todo[0].end:
            done.append(todo.pop(0))
            while todo and s[1] >= todo[0].start and not todo[0].open:
                todo[0].begin([(side, price, i, amount) for i, (side, price, amount) in orders.items()])
        if s[0] == "start":
            orders = {i: [side, price, amount] for side, price, i, amount in s[2]}
        elif s[0] == "join":
            orders[s[4]] = [s[2], s[3], s[5]]
        elif s[0] != "lost":
            orders[s[4]][2] -= s[5]
            if not orders[s[4]][2]:
                del orders[s[4]]
        if todo and todo[0].open and s[0] in ("join", "trade", "leave"):
            todo[0].step(s)
    return done + [c for c in todo if c.open]


def results(folder: Path, days: tuple[str, ...], need: int, delays=(1_000_000, 100_000_000)) -> list[dict]:
    lines, steps, who = steps_of(folder)
    good = lines.good()
    print(f"{folder.name}: {dict(lines.n)}", file=sys.stderr)
    out = []
    for day in days:
        first = int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()) // 3600
        hours = {h for h in good if first <= h < first + 24}
        r = {"pair": folder.name, "day": day, "hours": len(hours)}
        out.append(r)
        if len(hours) < need:
            continue
        t = who.total(hours)
        r["bins"] = t
        middle = t[MIDDLE].sum(axis=0)
        r["withdrawals"] = int(middle[3])
        r["ahead"], r["even"] = middle[1:3] / middle[0] if middle[0] else (np.nan, np.nan)
        sums = defaultdict(lambda: np.zeros(3))
        with tempfile.TemporaryDirectory(prefix="m16-") as tmp:
            for c in cuts(lines, steps, hours):
                file = Path(tmp) / "day.ev"
                c.write(file)
                d = Day(file)
                a, b = ((x - c.midnight) * 1000 for x in (c.start, c.end))
                for delay in delays:
                    for queue in ("exact", "uniform"):
                        sums[delay, queue] += backtest(d, a, b, c.dollar, queue, delay)
        for delay in delays:
            for queue in ("exact", "uniform"):
                ticks, units, fills = sums[delay, queue]
                r[f"{queue}.{delay}"] = ticks / units if units else np.nan
                r[f"fills.{queue}.{delay}"] = int(fills)
            r[f"dm.{delay}"] = r[f"uniform.{delay}"] - r[f"exact.{delay}"]
    return out


def table(rows: list[dict]) -> str:
    head = "| Pair | Day | Good hours | Withdrawals | Stood ahead | Even guess | Fills, real and guessed | Maker, real "
    head += "| Maker, guessed | Guess too good by | The same at 100 ms |\n" + "|---" * 11 + "|\n"
    body = ""
    for r in rows:
        body += f"| {r['pair']} | {r['day']} | {r['hours']} |"
        if "ahead" in r:
            a, b = "1000000", "100000000"
            body += f" {r['withdrawals']:,} | {r['ahead']:.3f} | {r['even']:.3f} | {r[f'fills.exact.{a}']:,} and "
            body += f"{r[f'fills.uniform.{a}']:,} | {r[f'exact.{a}']:+.3f} | {r[f'uniform.{a}']:+.3f} | "
            body += f"{r[f'dm.{a}']:+.3f} | {r[f'dm.{b}']:+.3f} |\n"
        else:
            body += " too few hours" + " |" * 8 + "\n"
    return head + body


def verdict(rows: list[dict]) -> str:
    main = [r for r in rows if r["pair"] == PAIRS[0]]
    if any("ahead" not in r for r in main) or len(main) != len(DAYS):
        return "Not every day of USDT/USD has enough good hours, so neither claim can be judged as written.\n"
    one = all(r["ahead"] < 0.25 for r in main)
    two = all(r["dm.1000000"] > 0 for r in main)
    say = {True: "held", False: "did not hold"}
    return f"Claim 1 (below 0.25 on every day) {say[one]}. Claim 2 (the guess too good on every day) {say[two]}.\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("dir", type=Path)
    p.add_argument("--try", dest="trial", action="store_true")
    a = p.parse_args()
    if a.trial:
        if a.dir.name in PAIRS:
            sys.exit(f"{a.dir.name} is in the study. Try things on another pair.")
        lines = Lines(a.dir)
        for _ in lines:
            pass
        days = tuple(sorted({datetime.fromtimestamp(h * 3600, UTC).date().isoformat() for h in lines.good()}))
        print(table(results(a.dir, days, 1)))
        return
    over = datetime.fromisoformat(DAYS[-1]).replace(tzinfo=UTC) + timedelta(days=1)
    if time.time() < over.timestamp():
        sys.exit(f"The last day is over at {over:%d %B %Y %H:%M} UTC. Until then nobody looks.")
    rows = [r for pair in PAIRS for r in results(a.dir / pair, DAYS, GOOD_HOURS)]
    print(table(rows))
    print(verdict(rows))


if __name__ == "__main__":
    main()
