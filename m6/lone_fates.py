#!/usr/bin/env python3
"""Check the lock rule against real orders (docs/src/m6_passive.md, section 4).

    lone_fates.py --design 20191230,20200130 --days 20190130,... --dir DIR
    lone_fates.py --self-test

DIR holds lone_DAY.tsv.gz from itch-lone and pass_DAY.tsv.gz from itch-passive,
made with the same symbols. Prints two tables per day and the verdicts over
--days. Counts fills only: no price after a fill is read.

The criteria below were fixed on 23 December 2026 after looking at the two
design days, and before the other six days were run.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import tempfile
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

TICK = 100  # one cent, in ITCH price units
MS = 10**6
LIFE, LATENCY = 5000 * MS, 1 * MS  # itch-passive's defaults
LAST_EPISODE = 57_300 * 1000 * MS  # itch-lone's default --end
TIMES = (0, MS // 10, 1000 * MS, 5000 * MS)
MIN_ORDERS = 20  # a stock counts only with this many real orders in the group
AGES = {"any": 0, "1 s": 10**9, "10 s": 10**10, "1 min": 60 * 10**9, "10 min": 600 * 10**9}

# Criterion A: a level emptied by a trade fills V at once ("sweep"). Accepted if
# at least 90% of real orders in that place trade within 5 s. The group is
# orders that had rested 10 s; the bound counts withdrawn ones as never filled.
SWEEP_AGE, SWEEP_MIN = "10 s", 90.0
# Criterion B: the lock rule is too generous after a cancellation, if its rate
# exceeds the real one even when every withdrawn order counts as filled. The
# group is orders that had rested 10 min, whose owners rarely react.
LOCK_AGE = "10 min"
# Both use a 95% t interval over days.
T95 = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365}

FILLED = {"executed", "executed_c", "lock", "through"}
GONE = {"withdrawn", "halted"}


def rows(path, columns):
    with gzip.open(path, "rt") as f:
        r = csv.reader(f, delimiter="\t")
        head = next(r)
        at = [head.index(c) for c in columns]
        for x in r:
            yield [x[i] for i in at]


def read_lone(path):
    """ghost[case][stock] and real[case, age][stock]: lists of (delay, 'F'illed, 'W'ithdrawn or 'O'ther).

    Also the ghosts by place, to say which kind each simulated order met."""
    ghost, real = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    locks, sweeps = {}, defaultdict(list)
    full = Counter()
    cols = ["kind", "locate", "side", "price", "start_ts", "cause", "opposite", "shares", "born_ts"]
    cols += ["fate", "end_ts", "end_msg", "end_shares"]
    for kind, stock, side, price, t0, cause, opposite, shares, born, fate, t1, msg, got in rows(path, cols):
        case = "trade" if cause == "E" else "cancel"
        t0, t1 = int(t0), int(t1)
        if kind == "ghost":
            if fate == "lock":
                locks[stock, side, price, msg] = case
            if case == "trade":
                sweeps[stock, side, price].append(t0)
        if abs(int(opposite) - int(price)) != TICK:
            continue
        x = (t1 - t0, "F" if fate in FILLED else "W" if fate in GONE else "O")
        if kind == "ghost":
            ghost[case][stock].append(x)
            continue
        for name, least in AGES.items():
            if t0 - int(born) >= least:
                real[case, name][stock].append(x)
        if case == "trade" and fate == "executed" and t1 == t0:
            full["all" if int(got) >= min(100, int(shares)) else "part"] += 1
    return ghost, real, locks, sweeps, full


def rates(ghost, real, t):
    """(orders, real filled %, real filled or withdrawn %, rule %) by time t, on the ghosts' mix of stocks."""
    stocks = [s for s in ghost if len(real.get(s, ())) >= MIN_ORDERS]
    total = sum(len(ghost[s]) for s in stocks)
    if not total:
        return 0, math.nan, math.nan, math.nan

    def mean(group, kinds):
        out = 0.0
        for s in stocks:
            hit = sum(k in kinds and d <= t for d, k in group[s])
            out += len(ghost[s]) / total * hit / len(group[s])
        return 100 * out

    n = sum(len(real[s]) for s in stocks)
    return n, mean(real, "F"), mean(real, "FW"), mean(ghost, "F")


def split_orders(path, locks, sweeps):
    """How the simulated orders at one-tick decisions fare under each rule."""
    c = Counter()
    cols = ["locate", "side", "price", "decided", "dec_bid", "dec_ask", "status"]
    cols += ["strict_ts", "checked_ts", "lock_ts", "lock_msg", "lock_rule"]
    for stock, side, price, t, bid, ask, status, strict, checked, lock, msg, rule in rows(path, cols):
        if int(ask) - int(bid) != TICK:
            continue
        c["orders"] += 1
        t, strict, checked, lock = int(t), int(strict), int(checked), int(lock)
        # The first sweep that emptied V's level while V rested. V joins after
        # every message up to t + L and leaves after every message up to t + life.
        sweep = 0
        if status != "rejected":
            starts = sweeps.get((stock, side, price), [])
            i = bisect_right(starts, t + LATENCY)
            if i < len(starts) and starts[i] <= t + LIFE:
                sweep = starts[i]
        case = locks.get((stock, side, price, msg), "unmatched") if rule == "lock" else ""
        c["strict"] += strict > 0
        c["lock rule"] += lock > 0
        c["checked rule"] += checked > 0
        c["lock rule only"] += lock > 0 and not checked
        c["checked rule only"] += checked > 0 and not lock
        # The simulator found its sweeps in the queue; the episodes found them in the book. Episodes stop
        # starting at 15:55, so the last orders cannot be compared.
        if t + LIFE < LAST_EPISODE:
            c["compared"] += 1
            c["disagree"] += checked != min((x for x in (strict, sweep) if x), default=0)
        if case:
            c["lock after " + case] += 1
    return c


def interval(xs):
    n, m = len(xs), sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    h = T95[n] * sd / math.sqrt(n)
    return m, m - h, m + h


def day_report(day, d):
    ghost, real, locks, sweeps, full = read_lone(d / f"lone_{day}.tsv.gz")
    print(f"\n== {day}: real lone orders against the lock rule, one-tick spread, % filled")
    print("level emptied by\trested\torders\tby\treal: at least\tat most\tlock rule")
    out = {}
    for case in ("trade", "cancel"):
        for age in AGES:
            for t in TIMES:
                n, lo, hi, rule = rates(ghost[case], real[case, age], t)
                out[case, age, t] = (lo, hi, rule)
                print(f"{case}\t{age}\t{n}\t{t / MS:g} ms\t{lo:.1f}\t{hi:.1f}\t{rule:.1f}")
    print(f"traded in the sweep itself, for all of their size (up to 100 shares)\t{full['all'] / full.total():.4f}")
    c = split_orders(d / f"pass_{day}.tsv.gz", locks, sweeps)
    print(f"-- {day}: simulated orders at one-tick decisions, % filled within 5 s ({c['orders']} orders)")
    for k in ("strict", "lock rule", "checked rule", "lock rule only", "checked rule only"):
        print(f"{k}\t{100 * c[k] / c['orders']:.2f}")
    print(f"first fill differs between the simulator and the episodes\t{c['disagree']} of {c['compared']}")
    for k in ("trade", "cancel", "unmatched"):
        n = c["lock after " + k]
        print(f"lock fills, level emptied by {k}\t{n}\t{100 * n / c['lock rule']:.1f}% of the lock rule's fills")
    out["counts"] = c
    return out


def verdicts(res):
    end = TIMES[-1]
    a = [r["trade", SWEEP_AGE, end][0] for r in res]
    b = [r["cancel", LOCK_AGE, end][2] - r["cancel", LOCK_AGE, end][1] for r in res]
    print(f"\n== verdicts over {len(res)} days")
    m, lo, hi = interval(a)
    print(f"A. real fills after a trade, lower bound: {m:.1f}% [{lo:.1f}, {hi:.1f}]; days {[round(x, 1) for x in a]}")
    ok_a = lo >= SWEEP_MIN
    print(f"   sweep rule {'ACCEPTED' if ok_a else 'NOT ACCEPTED'} (needs the interval at or above {SWEEP_MIN}%)")
    m, lo, hi = interval(b)
    print(f"B. lock rule minus real upper bound after a cancellation: {m:.1f} points [{lo:.1f}, {hi:.1f}];", end=" ")
    print(f"days {[round(x, 1) for x in b]}")
    ok_b = lo > 0
    print(f"   lock rule {'TOO GENEROUS' if ok_b else 'NOT SHOWN too generous'} after a cancellation")
    return ok_a, ok_b


def self_test():
    """Small files whose answers are worked out by hand."""
    head = "kind locate side price start_ts start_msg cause opposite behind shares born_ts fate end_ts end_msg"
    head += " end_shares since_exec msgs_since_exec"
    s = 10**9
    lone = []

    def ep(kind, cause, fate, dt, n, stock=1, born=0, opposite=1100, price=1000, t0=1000 * s, msg=0):
        lone.extend(
            [[kind, stock, "B", price, t0, 1, cause, opposite, 900, 100, born, fate, t0 + dt, msg, 100, 0, 0]] * n
        )

    # Stock 1: 30 ghosts, 15 locked at 1 ms. Stock 2: 10 ghosts, none locked. Weights 3/4 and 1/4.
    ep("ghost", "D", "lock", MS, 15)
    ep("ghost", "D", "joined", MS, 15)
    ep("ghost", "D", "joined", MS, 10, stock=2)
    # Real, rested 1000 s: stock 1 has 10 executed, 4 withdrawn, 6 joined; stock 2 has 5, 5, 10.
    for stock, x, w, o in ((1, 10, 4, 6), (2, 5, 5, 10)):
        ep("real", "D", "executed", 2 * MS, x, stock)
        ep("real", "X", "withdrawn", 2 * MS, w, stock)
        ep("real", "U", "joined", 2 * MS, o, stock)
    ep("real", "D", "executed", 0, 100, stock=3)  # a stock without ghosts carries no weight
    ep("real", "D", "executed", 0, 100, opposite=1200)  # wide spread: ignored
    # One sweep on stock 1 at price 2000, and one lock after a trade.
    ep("ghost", "E", "lock", 1, 1, price=2000, opposite=2100, t0=2000 * s, msg=77)
    ep("real", "E", "executed", 0, 1)
    orders = []

    def order(t, strict, checked, lock, rule, msg=0, ask=2100, status="expired"):
        orders.append([1, "B", 2000, t, 2000, ask, status, strict, checked, lock, msg, rule])

    t = 2000 * s
    order(t - LIFE, 0, t, t + 1, "lock", 77)  # sweep at the last instant of its life; lock after a trade
    order(t - LIFE - 1, 0, 0, 0, "none")  # sweep one ns too late
    order(t - LATENCY, 0, 0, 0, "none")  # joins after the sweep, not in it
    order(t - LATENCY - 1, 0, t, 0, "none")  # filled by the sweep only
    order(t + s, t + 2 * s, t + 2 * s, t + 2 * s, "behind")
    order(t + s, 0, 0, t + 2 * s, "lock", 5)  # a lock that matches no ghost
    order(t - s, 0, 0, 0, "none", status="rejected")
    order(t + 9 * s, 0, t + 10 * s, 0, "none")  # a simulator that saw a sweep nobody else did
    order(t - s, 0, 0, 0, "none", ask=2200)
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "a.gz", Path(d) / "b.gz"
        with gzip.open(a, "wt") as f:
            csv.writer(f, delimiter="\t").writerows([head.split(), *lone])
        with gzip.open(b, "wt") as f:
            cols = "locate side price decided dec_bid dec_ask status strict_ts checked_ts lock_ts lock_msg"
            csv.writer(f, delimiter="\t").writerows([[*cols.split(), "lock_rule"], *orders])
        ghost, real, locks, sweeps, full = read_lone(a)
        c = split_orders(b, locks, sweeps)
    got = rates(ghost["cancel"], real["cancel", "10 min"], 5000 * MS)
    want = (40, 100 * (0.75 * 0.5 + 0.25 * 0.25), 100 * (0.75 * 0.7 + 0.25 * 0.5), 37.5)
    assert all(abs(x - y) < 1e-9 for x, y in zip(got, want, strict=True)), (got, want)
    assert rates(ghost["cancel"], real["cancel", "10 min"], MS)[1:] == (0, 0, 37.5)  # real ones came at 2 ms
    assert full == {"all": 1}, full
    want = {"orders": 8, "strict": 1, "lock rule": 3, "checked rule": 4, "lock rule only": 1}
    want |= {"compared": 8, "disagree": 1}
    want |= {"checked rule only": 2, "lock after trade": 1, "lock after unmatched": 1}
    assert dict(c) == want, c
    m, lo, hi = interval([1.0, 2.0, 3.0])
    assert abs(m - 2) < 1e-12 and abs(hi - lo - 2 * 4.303 / math.sqrt(3)) < 1e-9
    print("self-test passed")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--design", default="", help="days the rules were designed on: shown, never counted")
    ap.add_argument("--days", default="", help="days the verdicts use")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return 0
    if not a.dir or not a.days:
        ap.error("--dir and --days are needed")
    for day in filter(None, a.design.split(",")):
        day_report(day, a.dir)
    res = [day_report(day, a.dir) for day in a.days.split(",")]
    if len(res) > 1:
        verdicts(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
