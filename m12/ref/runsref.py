#!/usr/bin/env python3
"""Some of the runs behind the claims a second time, from the raw messages, without the simulator.

    runsref.py RUNS.tsv --day DAY --raw FILE.gz [--stocks 5] [--slicer build/m12/itch-slice] [--workers 3]

The stocks of a day are put in the order of the SHA-256 of "DAY SYMBOL", and the
first few are taken. For each of them all fourteen runs are made again with the
makers of makerref.py on the exchange of exchref.py, and every number has to be
the one in RUNS.tsv. The exchange keeps its queues as lists. Here it also keeps
the size of every level, because adding up a whole real book after each message
would take hours; a test compares it with the one that adds up.

A guessed place is a fraction, and now and then exactly half a share gets past
it. Then the last digit of a sum decides, and the two versions add in another
order. Such a tie may be decided either way: if a run differs and has ties, it
is made again with one or two of them turned, and that has to give every number.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import csv  # noqa: E402
import hashlib  # noqa: E402
import math  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from bisect import bisect_right  # noqa: E402
from collections import Counter  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from itertools import combinations  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exchref import SlowExchange, messages, num  # noqa: E402
from makerref import slow_maker  # noqa: E402

SEC = 10**9
START, END = 36_000 * SEC, 57_300 * SEC
RUNS = [(h, q, r) for h in ("stay", "leave") for q in ("exact", "uniform") for r in ("checked", "lock")]
RUNS += [(h, q, "checked") for h in ("stay", "leave") for q in ("pessimistic", "power3")]
RUNS += [("pause", "exact", "checked"), ("pause", "uniform", "checked")]
NEAR = 1e-6  # shares
MOST = 100  # other choices that are tried for one run
NUMBERS = ("orders", "fills", "shares", "marked", "m", "ticks", "swept", "early", "mean_ahead", "position", "dollars")
NUMBERS += ("m5", "m30")


class Exchange(SlowExchange):
    """The slow exchange with the size of each level kept, and with our open orders at hand."""

    def __init__(self, queue, rule, turned=()):
        super().__init__(queue, rule)
        self.ties, self.turned = (
            {},
            turned,
        )  # each tie in the order in which it came, and which of them go the other way
        self.size, self.open = {"B": Counter(), "S": Counter()}, []

    def tie(self, key):
        """Whether this tie goes the other way. The same question about an order always gets the same answer."""
        k = self.ties.setdefault(key, len(self.ties))
        return k in self.turned

    def nobody(self, o):
        said = super().nobody(o)
        return said != self.tie((o.number, "front")) if abs(o.guess - 0.5) < NEAR else said

    def past(self, o, n):
        half = max(0.0, n - o.guess) + 0.5
        if n > o.guess and abs(half - round(half)) < NEAR:
            up = super().past(o, n) == round(half)
            return round(half) - (0 if up != self.tie((o.number, self.now, n, round(o.guess, 3))) else 1)
        return super().past(o, n)

    def shares(self, side, price):
        return self.size[side].get(price, 0)

    def change(self, side, price, n):
        self.size[side][price] += n
        if self.size[side][price] == 0:
            del self.size[side][price]

    def prices(self, side):
        return sorted(self.size[side], reverse=side == "B")

    def seen(self):
        bid, ask = max(self.size["B"], default=0), min(self.size["S"], default=0)
        return bid, ask, self.shares("B", bid), self.shares("S", ask), self.trading, self.position

    def join(self, ref, side, price, n):
        super().join(ref, side, price, n)
        self.change(side, price, n)

    def shrink(self, ref, n):
        side, price, have = self.real[ref]
        super().shrink(ref, n)
        self.change(side, price, -min(n, have))

    def arrive(self, o):
        super().arrive(o)
        if o.status == "resting":
            self.open.append(o)

    def close(self, o, status):
        super().close(o, status)
        self.open = [x for x in self.open if x is not o]

    def served(self, side):
        ours = [o for o in self.open if o.side == side]  # in the order in which they came
        return sorted(ours, key=lambda o: -o.price if side == "B" else o.price)


def differs(got, want):
    return abs(got - want) > 1e-6 * max(1, abs(want)) or math.isnan(got) != math.isnan(want)


def again(job):
    """The numbers of a run, how many ties it had, and how many other choices were tried until they agreed."""
    *run, theirs = job
    first, ties = made(*run)
    if not any(differs(theirs[k], v) for k, v in first.items()):
        return first, ties, 0
    others = [{k} for k in range(ties)] + [set(x) for x in combinations(range(ties), 2)]
    for tried, turned in enumerate(others[:MOST], start=1):
        mine, _ = made(*run, turned)
        if not any(differs(theirs[k], v) for k, v in mine.items()):
            return mine, ties, tried
    return first, ties, 0


def made(path, locate, category, how, queue, rule, turned=()):
    x, quotes = slow_maker(path, locate, how, queue, rule, 1_000_000, START, END, 1_000,
                           lambda q, r: Exchange(q, r, turned))  # fmt: skip
    times = [q[0] for q in quotes]
    rebate = 0.15 if category in "QGS" else 0.20

    def mid(t):
        _, bid, ask, trading = quotes[bisect_right(times, t) - 1]
        return (bid + ask) / 2 if trading and 0 < bid < ask else math.nan

    def per_share(seconds):
        weight = total = 0
        for t, _, price, n, side, _, _ in x.fills:
            m = mid(t + seconds * SEC)
            if not math.isnan(m):
                weight += n
                total += n * ((m - price if side == "B" else price - m) / 100 + rebate)
        return weight, total, total / weight if weight else math.nan

    shares = sum(f[3] for f in x.fills)
    cash = sum(f[2] * f[3] * (-1 if f[4] == "B" else 1) for f in x.fills)
    marked, ticks, m = per_share(1)
    ahead = [o.ahead0 for o in x.mine if o.status != "rejected"]
    out = {
        "orders": len(x.mine), "fills": len(x.fills), "shares": shares, "marked": marked, "m": m, "ticks": ticks,
        "swept": sum(f[3] for f in x.fills if f[5] == "swept"), "early": sum(f[3] for f in x.fills if f[6]),
        "mean_ahead": sum(ahead) / len(ahead) if ahead else math.nan, "position": x.position,
        "dollars": (cash + x.position * mid(END)) / 10_000 + rebate / 100 * shares,
        "m5": per_share(5)[2], "m30": per_share(30)[2],
    }  # fmt: skip
    return out, len(x.ties)


def sample(day, symbols, n):
    return sorted(symbols, key=lambda s: hashlib.sha256(f"{day} {s}".encode()).hexdigest())[:n]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("--day", required=True)
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--stocks", type=int, default=5)
    ap.add_argument("--slicer", type=Path, default=Path(__file__).resolve().parents[2] / "build" / "m12" / "itch-slice")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    theirs: dict = {}
    with a.runs.open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["day"] == a.day:
                theirs.setdefault(r["symbol"], {})[r["maker"], r["queue"], r["rule"]] = r
    names = sample(a.day, theirs, a.stocks)
    bad = numbers = fills = ties = 0
    with tempfile.TemporaryDirectory() as tmp:
        cut = Path(tmp) / "few.itch"
        with cut.open("wb") as out:
            subprocess.run([a.slicer, "--symbols", ",".join(names), a.raw], stdout=out, check=True)
        parts, known = {}, {}
        for b in messages(cut):  # one file for each stock
            locate = num(b, 1, 2)
            if chr(b[0]) == "R":
                known[locate] = (b[11:19].decode().strip(), chr(b[19]))
            if locate:
                parts.setdefault(locate, bytearray()).extend(len(b).to_bytes(2, "big") + b)
        jobs = []
        for locate, data in parts.items():
            path = Path(tmp) / f"{locate}.itch"
            path.write_bytes(data)
            symbol, category = known[locate]
            for run in RUNS:
                row = theirs[symbol].get(run, {})
                jobs.append((path, locate, category, *run, {k: float(row.get(k, "inf")) for k in NUMBERS}))
        with ProcessPoolExecutor(a.workers) as pool:
            for (_, locate, _, *run, row), (mine, had, tried) in zip(jobs, pool.map(again, jobs), strict=True):
                symbol = known[locate][0]
                fills, ties = fills + mine["fills"], ties + had
                if tried:
                    print(f"{symbol} {' '.join(run)}: the same after a tie went the other way")
                for k, want in mine.items():
                    numbers += 1
                    got = row[k]
                    if differs(got, want):
                        bad += 1
                        if bad <= 10:
                            print(f"{symbol} {' '.join(run)} {k}: {got}, slow version {want}")
    whole = len(jobs) == len(names) * len(RUNS) and all(len(theirs[s]) == len(RUNS) for s in names)
    print(f"{','.join(names)}: {len(jobs)} runs, {fills} fills, {ties} ties, {numbers} numbers, {bad} differences")
    print("MATCH" if whole and fills and not bad else "DIFFERENT")
    return int(not whole or not fills or bad > 0)


if __name__ == "__main__":
    sys.exit(main())
