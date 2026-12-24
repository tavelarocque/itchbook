#!/usr/bin/env python3
"""A slow, separate version of what itch-watch records about warnings, compared with it field by field.

    watchref.py --itch-watch BIN                      synthetic days
    watchref.py --watch PREFIX --file SLICE --symbols SBUX

itch-watch keeps running totals. This one stores the whole book at the end of
every nanosecond that changed it, and then looks each order up in that history.
Fills are taken from itch-watch; against_m6.py checks those.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import bisect  # noqa: E402
import csv  # noqa: E402
import gzip  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
THRESHOLDS = {"turn_0": 0.0, "turn_25": -0.25, "turn_50": -0.5, "turn_75": -0.75}
EIGHTHS = [8, 7, 6, 5, 4, 3, 2, 1, 0]
SEC = 10**9
WINDOWS = [10_000, 100_000, 1_000_000, 10_000_000, 100_000_000]
TICK = 100


def messages(path):
    data = Path(path).read_bytes()
    at = 0
    while at < len(data):
        n = int.from_bytes(data[at : at + 2], "big")
        yield data[at + 2 : at + 2 + n]
        at += 2 + n


def num(b, at, n):
    return int.from_bytes(b[at : at + n], "big")


def coarse(data: bytes, step: int) -> bytes:
    """The same day with every time rounded down to a multiple of `step`, so that many messages share one."""
    out, at = bytearray(data), 0
    while at < len(out):
        n = int.from_bytes(out[at : at + 2], "big")
        t = int.from_bytes(out[at + 7 : at + 13], "big")
        out[at + 7 : at + 13] = (t // step * step).to_bytes(6, "big")
        at += 2 + n
    return bytes(out)


class Stock:
    """One stock's day: the book after each nanosecond, and how each real order ended."""

    def __init__(self):
        self.book = {}  # ref -> [side, price, shares], oldest first
        self.when, self.levels, self.refs = [], [], []
        self.cuts = {}  # (time, side, price) -> kinds of event that took shares from that level
        self.gone = []  # (time, ref, "cancelled" or "executed"), whole orders that left their price
        self.halts = []  # (time, trading)
        self.category = ""

    def snapshot(self, t):
        levels, refs = {"B": {}, "S": {}}, {}
        for ref, (side, price, shares) in self.book.items():
            levels[side][price] = levels[side].get(price, 0) + shares
            refs.setdefault((side, price), set()).add(ref)
        if self.when and self.when[-1] == t:
            self.levels[-1], self.refs[-1] = levels, refs
        else:
            self.when.append(t)
            self.levels.append(levels)
            self.refs.append(refs)

    def cut(self, t, ref, kind):
        side, price, _ = self.book[ref]
        self.cuts.setdefault((t, side, price), set()).add(kind)

    def quote(self, t):
        """(bid, ask, trading) at moment t, as itch-watch writes it; 0 for an empty side."""
        k = self.state(t)
        bids, asks = (self.levels[k]["B"], self.levels[k]["S"]) if k >= 0 else ({}, {})
        return str(max(bids, default=0)), str(min(asks, default=0)), "1" if self.trading(t) else "0"

    def state(self, t):
        """Index of the book as it stood at the end of moment t."""
        return bisect.bisect_right(self.when, t) - 1

    def trading(self, t):
        return next((s for at, s in reversed(self.halts) if at <= t), False)


def read(path, symbols):
    stocks, names = {}, {}
    pending = None  # (stock, time) whose snapshot is due
    for b in messages(path):
        kind, loc, t = chr(b[0]), num(b, 1, 2), num(b, 5, 6)
        if kind == "R":
            name = b[11:19].decode().strip()
            if name in symbols:
                stocks[loc], names[loc] = Stock(), name
            continue
        if pending and pending[1] != t:
            pending[0].snapshot(pending[1])
            pending = None
        s = stocks.get(loc)
        if s is None:
            continue
        if kind == "H":
            s.halts.append((t, chr(b[19]) == "T"))
            continue
        ref = num(b, 11, 8)
        if kind in "AF":
            s.book.setdefault(ref, [chr(b[19]), num(b, 32, 4), num(b, 20, 4)])
        elif kind in "ECX" and ref in s.book:
            n = num(b, 19, 4)
            s.cut(t, ref, "cancel" if kind == "X" else "trade")
            s.book[ref][2] -= n
            if s.book[ref][2] <= 0:
                del s.book[ref]
                s.gone.append((t, ref, "cancelled" if kind == "X" else "executed"))
        elif kind == "D" and ref in s.book:
            s.cut(t, ref, "cancel")
            del s.book[ref]
            s.gone.append((t, ref, "cancelled"))
        elif kind == "U" and ref in s.book:
            s.cut(t, ref, "cancel")
            side, price, _ = s.book.pop(ref)
            new, n, p = num(b, 19, 8), num(b, 27, 4), num(b, 31, 4)
            if p != price or n == 0:
                s.gone.append((t, ref, "cancelled"))
            if n:
                s.book[new] = [side, p, n]
        else:
            continue
        if pending and pending[0] is not s:  # two stocks in one nanosecond
            pending[0].snapshot(pending[1])
        pending = (s, t)
    if pending:
        pending[0].snapshot(pending[1])
    return stocks, names


def signal(levels, side, price):
    """I from the order's side; None while a better price stands on that side."""
    own, opp = levels[side], levels["S" if side == "B" else "B"]
    first = (max(own) if side == "B" else min(own)) if own else None
    if first is not None and (first > price if side == "B" else first < price):
        return None
    if first != price:
        return -1.0
    q = opp[min(opp) if side == "B" else max(opp)] if opp else 0
    return (own[price] - q) / (own[price] + q)


def after(s, k, side, price, t):
    """Of the real orders at this price in state k, how many left within each window after t."""
    there = s.refs[k].get((side, price), set())
    out = Counter(orders=len(there))
    for at, ref, how in s.gone[bisect.bisect_right(s.gone, (t, 1 << 70)) :]:
        if at > t + WINDOWS[-1]:
            break
        if ref in there:
            for w in WINDOWS:
                out[f"{how}_{w // 1000}us"] += at <= t + w
    return out


def check(prefix, path, symbols, life, latency):
    stocks, names = read(path, symbols)
    with gzip.open(prefix + ".fills.tsv.gz", "rt") as f:
        first, parts = {}, {}
        for r in csv.DictReader(f, delimiter="\t"):
            parts.setdefault(int(r["row"]), []).append(r)
            if r["rules"] == "C":
                first.setdefault(int(r["row"]), int(r["ts"]))
    bad, seen, react = 0, Counter(), {}
    with gzip.open(prefix + ".orders.tsv.gz", "rt") as f:
        for i, r in enumerate(csv.DictReader(f, delimiter="\t")):
            s, side, price = stocks[int(r["locate"])], r["side"], int(r["price"])
            joined, ends = int(r["decided"]) + latency, int(r["decided"]) + life
            want = {"at_best": "0", "i0": 0.0, "thin_since": 0, **dict.fromkeys(THRESHOLDS, 0)}
            want |= {f"low_{e}": 0 for e in EIGHTHS}
            if r["end"] != "rejected":
                k = s.state(joined)
                levels = s.levels[k]
                i0 = signal(levels, side, price)
                there = levels[side].get(price, 0)
                counted = False
                if there and i0 is not None:
                    want["at_best"], want["i0"] = "1", i0
                    counted = i0 > 0 and int(r["dec_ask"]) - int(r["dec_bid"]) == TICK
                halt = next((t for t, on in s.halts if t > joined and not on), None)
                history = [
                    (s.when[j], s.levels[j])
                    for j in range(k + 1, s.state(ends) + 1)
                    if halt is None or s.when[j] < halt
                ]
                for t, now in [(joined, levels), *history]:
                    size = now[side].get(price, 0)
                    for e in EIGHTHS:
                        if not want[f"low_{e}"] and (size < there * e / 8 or size == 0):
                            want[f"low_{e}"] = t
                for t, now in [(joined, levels), *history]:
                    x = signal(now, side, price)
                    if x is None:
                        continue
                    for name, th in THRESHOLDS.items():
                        if x < th and not want[name]:
                            want[name] = t
                            if name == "turn_0" and counted:
                                cuts = s.cuts.get((t, side, price), set())
                                why = "trade" if "trade" in cuts else "cancel" if cuts else "other"
                                c = react.setdefault((names[int(r["locate"])], why, (t - joined) // SEC), Counter())
                                got = after(s, s.state(t), side, price, t)
                                c.update(got)
                                c["moments"] += 1
                                c["empty"] += got["orders"] == 0
                for age in range(5):
                    t = joined + age * SEC + SEC // 2
                    if counted and t < ends and (halt is None or t < halt) and not 0 < want["turn_0"] <= t:
                        now = s.state(t)
                        if signal(s.levels[now], side, price) is not None:
                            c = react.setdefault((names[int(r["locate"])], "calm", age), Counter())
                            c.update(after(s, now, side, price, t))
                            c["moments"] += 1
                if i in first:
                    thin = first[i]
                    for t, now in reversed([(joined, levels), *history]):
                        if t < first[i]:
                            if 2 * now[side].get(price, 0) >= there:
                                break
                            thin = t
                    want["thin_since"] = thin
                    seen["drained before the fill"] += thin < first[i]
            for q in parts.get(i, []):
                for h in (1, 5):
                    got = (q[f"bid{h}"], q[f"ask{h}"], q[f"trading{h}"])
                    seen["marks"] += 1
                    if got != s.quote(int(q["ts"]) + h * SEC):
                        bad += 1
                        print(f"row {i}: the quote {h} s after {q['ts']} is {got}")
            for name, x in want.items():
                same = float(r[name]) == x if name == "i0" else r[name] == str(x)
                if not same:
                    bad += 1
                    if bad <= 8:
                        print(f"order {i} {side} {price} decided {r['decided']}: {name} is {r[name]}, reference {x}")
            seen["orders"] += 1
            seen["joined with the signal"] += float(r["i0"]) > 0
            for name in THRESHOLDS:
                seen[name] += r[name] != "0"
    with open(prefix + ".react.tsv") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            c = react.get((r["symbol"], r["why"], int(r["age"])), Counter())
            for name, x in r.items():
                if name not in ("symbol", "why", "age"):
                    seen[f"{r['why']} {name}"] += int(x)
                    if int(x) != c[name]:
                        bad += 1
                        print(f"{r['symbol']} {r['why']} {r['age']}: {name} is {x}, reference {c[name]}")
    return bad, seen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--itch-watch")
    ap.add_argument("--watch")
    ap.add_argument("--file")
    ap.add_argument("--symbols")
    ap.add_argument("--messages", type=int, default=60_000)
    ap.add_argument("--seconds", type=int, default=60, help="how long the synthetic day lasts: less is busier")
    a = ap.parse_args()
    if a.watch:
        bad, seen = check(a.watch, a.file, a.symbols.split(","), 5 * 10**9, 10**6)
        print(dict(seen))
        print("MATCH" if not bad else f"{bad} differences")
        return int(bad > 0)
    sys.path.insert(0, str(ROOT / "m6" / "ref"))
    import synth

    total = 0
    with tempfile.TemporaryDirectory() as d:
        for life, spacing, latency, seed, step in (
            (5000, 1000, 1000, 1, 1),
            (500, 100, 10, 2, 1),
            (2000, 200, 50_000, 3, 1),
            (500, 100, 10, 4, 5 * 10**6),
        ):
            f = Path(d) / "x.itch"
            f.write_bytes(coarse(synth.stream(a.messages, seed, seconds=a.seconds), step))
            symbols = synth.SYMBOLS[:2]
            cmd = [a.itch_watch, "--symbols", ",".join(symbols), "--life-ms", str(life), "--spacing-ms", str(spacing)]
            cmd += ["--latency-us", str(latency), "--end", str(36_000 + a.seconds), "--out", d + "/w", str(f)]
            subprocess.run(cmd, check=True, capture_output=True)
            bad, seen = check(d + "/w", f, symbols, life * 10**6, latency * 1000)
            print(
                f"life {life} ms, latency {latency} us: {dict(seen)}\n  {'MATCH' if not bad else f'{bad} differences'}"
            )
            total += bad
    return int(total > 0)


if __name__ == "__main__":
    sys.exit(main())
