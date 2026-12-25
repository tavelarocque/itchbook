#!/usr/bin/env python3
"""A slow, separate version of itch-place, and the comparison with M7 at the back of the queue.

    placeref.py --itch-place BIN --itch-watch BIN        synthetic days
    placeref.py --out DIR --day DAY --file SLICE --symbols SBUX      one real stock against this version
    placeref.py --out DIR --day DAY --watch PREFIX       a real day's back-of-queue tables against M7's

itch-place keeps a count of the shares ahead of each ghost. This version keeps
every queue as a list of names and puts the ghost into the list. A ghost trades
when no real order stands before it. It takes the times, sides and prices of
the scenes from itch-place's own table and works out everything else.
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
sys.path.insert(0, str(ROOT / "m7" / "ref"))
sys.path.insert(0, str(ROOT / "m6" / "ref"))
from watchref import coarse, messages, num  # noqa: E402

SEC = 10**9


def rows(path):
    with gzip.open(path, "rt") as f:
        yield from csv.DictReader(f, delimiter="\t")


class Ghost:
    def __init__(self, scene, place):
        self.scene, self.place = scene, place
        self.left = dict.fromkeys("SCL", scene["shares"])
        self.fills = []  # (rules, time, shares)
        self.ahead0 = 0


class Stock:
    def __init__(self, scenes, places, life, latency):
        self.queue = {"B": {}, "S": {}}  # side -> price -> names in time order: real references and Ghosts
        self.size = {}  # reference -> [side, price, shares]
        self.trading = False
        self.quotes = [(0, 0, 0, False)]  # (time, bid, ask, trading), after each message
        self.life, self.latency, self.places = life, latency, places
        self.todo = sorted(scenes, key=lambda c: c["decided"])
        self.live, self.done = [], []

    # ---- looking -------------------------------------------------------------------------
    def reals(self, side, price):
        return [x for x in self.queue[side].get(price, []) if not isinstance(x, Ghost)]

    def shares(self, side, price):
        return sum(self.size[r][2] for r in self.reals(side, price))

    def best(self, side):
        prices = [p for p in self.queue[side] if self.reals(side, p)]
        return (max(prices) if side == "B" else min(prices)) if prices else 0

    def first(self, g):
        """Does no real order stand before this ghost?"""
        return isinstance(next(iter(self.queue[g.scene["side"]][g.scene["price"]])), Ghost) and all(
            isinstance(x, Ghost) for x in self.before(g)
        )

    def before(self, g):
        q = self.queue[g.scene["side"]][g.scene["price"]]
        return q[: next(i for i, x in enumerate(q) if x is g)]

    # ---- time ------------------------------------------------------------------------------
    def until(self, t):
        """Everything that happens on its own before a message at time t."""
        while True:
            ends = min((c["decided"] + self.life for c in self.live), default=None)
            joins = self.todo[0]["decided"] + self.latency if self.todo else None
            now = min(x for x in (ends, joins, t) if x is not None)
            if now >= t:
                return
            if joins == now:
                self.join(self.todo.pop(0))
            else:
                for c in [c for c in self.live if c["decided"] + self.life == now]:
                    self.leave(c)

    def join(self, c):
        side, price = c["side"], c["price"]
        other = self.best("S" if side == "B" else "B")
        c["ghosts"] = [Ghost(c, g) for g in range(self.places + 1)]
        self.done.append(c)
        c["sizes"] = []
        if not self.trading or (other and (other <= price if side == "B" else other >= price)):
            c["end"] = "rejected"
            return
        c["end"] = "expired"
        c["level0"] = total = self.shares(side, price)
        q = self.queue[side].setdefault(price, [])
        real = self.reals(side, price)
        for g in c["ghosts"]:
            passed, k = 0, 0
            while k < len(real) and passed * self.places < g.place * total:
                passed += self.size[real[k]][2]
                k += 1
            g.ahead0 = passed
            q.insert(next(i for i, x in enumerate(q) if x == real[k]) if k < len(real) else len(q), g)
        self.live.append(c)

    def leave(self, c):
        self.live.remove(c)
        q = self.queue[c["side"]][c["price"]]
        q[:] = [x for x in q if not (isinstance(x, Ghost) and x.scene is c)]

    # ---- messages ----------------------------------------------------------------------------
    def fill(self, g, rules, t, n):
        for r in rules:
            got = min(n, g.left[r])
            if got:
                g.left[r] -= got
                g.fills.append((r, t, got))

    def ghosts(self, side):
        return [g for c in self.live if c["side"] == side for g in c["ghosts"]]

    def enter(self, t, ref, side, price, n, new=True):
        if new:
            for g in self.ghosts("S" if side == "B" else "B"):
                p = g.scene["price"]
                if (price <= p if g.scene["side"] == "B" else price >= p) and self.first(g):
                    self.fill(g, "L", t, n)
        self.size[ref] = [side, price, n]
        self.queue[side].setdefault(price, []).append(ref)

    def leave_queue(self, ref, n):
        side, price, have = self.size[ref]
        if n >= have:
            q = self.queue[side][price]
            q.pop(next(i for i, x in enumerate(q) if x == ref))
            del self.size[ref]
        else:
            self.size[ref][2] -= n

    def beyond(self, t, side, price, n):
        """Somebody traded on this side at a price that is worse than a ghost's."""
        for g in self.ghosts(side):
            p = g.scene["price"]
            if (p > price if side == "B" else p < price) and self.first(g):
                self.fill(g, "SCL", t, n)

    def execute(self, t, ref, n):
        side, price, have = self.size[ref]
        n = min(n, have)
        q = self.queue[side][price]
        for x in q:
            if not isinstance(x, Ghost):
                break
            self.fill(x, "SCL", t, n)
        self.beyond(t, side, price, n)
        self.leave_queue(ref, n)
        if not self.reals(side, price):
            for g in [x for x in q if isinstance(x, Ghost)]:
                self.fill(g, "C", t, g.scene["shares"])

    def end_of_moment(self, t):
        self.quotes.append((t, self.best("B"), self.best("S"), self.trading))
        for c in self.live:
            c["sizes"].append((t, self.shares(c["side"], c["price"])))

    def quote(self, t):
        q = self.quotes[bisect.bisect_right(self.quotes, (t, 1 << 60)) - 1]
        return str(q[1]), str(q[2]), "1" if q[3] else "0"


def reference(path, scenes, places, life, latency):
    stocks = {loc: Stock(s, places, life, latency) for loc, s in scenes.items()}
    last = None  # (stock, time) whose moment is not over
    for b in messages(path):
        kind, loc, t = chr(b[0]), num(b, 1, 2), num(b, 5, 6)
        if last and t != last[1]:
            last[0].end_of_moment(last[1])
            last = None
        for s in stocks.values():
            if s.todo or s.live:
                s.until(t)
        s = stocks.get(loc)
        if s is None or kind not in "HAFECXDUP":
            continue
        if last and last[0] is not s:
            last[0].end_of_moment(last[1])
        last = (s, t)
        if kind == "H":
            s.trading = chr(b[19]) == "T"
            if not s.trading:
                for c in list(s.live):
                    c["end"] = "halted"
                    s.leave(c)
            continue
        ref = num(b, 11, 8)
        if kind in "AF":
            if ref not in s.size:
                s.enter(t, ref, chr(b[19]), num(b, 32, 4), num(b, 20, 4))
        elif kind == "P":
            price = num(b, 32, 4)
            s.beyond(t, "B", price, num(b, 20, 4))
            s.beyond(t, "S", price, num(b, 20, 4))
        elif ref not in s.size:
            continue
        elif kind == "E":
            s.execute(t, ref, num(b, 19, 4))
        elif kind in "CX":
            s.leave_queue(ref, num(b, 19, 4))
        elif kind == "D":
            s.leave_queue(ref, 1 << 40)
        elif kind == "U":
            side, price, _ = s.size[ref]
            new, n, p = num(b, 19, 8), num(b, 27, 4), num(b, 31, 4)
            if new != ref and new in s.size:
                continue
            s.leave_queue(ref, 1 << 40)
            if n:
                s.enter(t, new, side, p, n, new=p != price)
    if last:
        last[0].end_of_moment(last[1])
    for s in stocks.values():
        s.until(1 << 62)
    return stocks


def check(out, day, path, symbols, places, life, latency):
    """Everything that depends on the place: shares ahead, fills, quotes after them, and the thin time."""
    out = Path(out)
    names = {
        r.split("\t")[1]: int(r.split("\t")[0]) for r in (out / "p0" / f"{day}.names.tsv").read_text().split("\n")[1:-1]
    }
    locs = {names[s] for s in symbols}
    scenes, by_row = {loc: [] for loc in locs}, {}
    for i, r in enumerate(rows(out / "p0" / f"{day}.orders.tsv.gz")):
        if int(r["locate"]) in locs:
            c = {"side": r["side"], "price": int(r["price"]), "shares": int(r["shares"]), "decided": int(r["decided"])}
            scenes[int(r["locate"])].append(c)
            by_row[i] = c
    stocks = reference(path, scenes, places, life, latency)
    of = {id(c): stocks[loc] for loc in locs for c in scenes[loc]}
    bad, seen = 0, Counter()

    def differs(what, got, want):
        nonlocal bad
        if got != want:
            bad += 1
            if bad <= 8:
                print(f"{what}: {got}, reference {want}")

    for i, r in enumerate(rows(out / f"{day}.ahead.tsv.gz")):
        if i in by_row:
            for g in by_row[i]["ghosts"]:
                differs(f"row {i} place {g.place} ahead", int(r[f"p{g.place}"]), g.ahead0)
                seen["between front and back"] += 0 < g.ahead0 < int(r["level0"])
    for place in range(places + 1):
        fills = {}
        for r in rows(out / f"p{place}" / f"{day}.fills.tsv.gz"):
            fills.setdefault(int(r["row"]), []).append(r)
        for i, r in enumerate(rows(out / f"p{place}" / f"{day}.orders.tsv.gz")):
            if i not in by_row:
                continue
            c = by_row[i]
            g, s = c["ghosts"][place], of[id(c)]
            differs(f"row {i} end", r["end"], c["end"])
            got = [(q["rules"], int(q["ts"]), int(q["shares"])) for q in fills.get(i, [])]
            differs(f"row {i} place {place} fills", sorted(got), sorted(g.fills))
            for q in fills.get(i, []):
                for h in (1, 5):
                    want = s.quote(int(q["ts"]) + h * SEC)
                    differs(f"row {i} quote", (q[f"bid{h}"], q[f"ask{h}"], q[f"trading{h}"]), want)
            thin = 0
            checked = [t for k, t, _ in g.fills if k == "C"]
            if checked:
                thin = checked[0]
                for t, size in reversed([x for x in c["sizes"] if x[0] < checked[0]]):
                    if 2 * size >= c["level0"]:
                        break
                    thin = t
            differs(f"row {i} place {place} thin_since", int(r["thin_since"]), thin)
            seen[f"filled at {place}"] += bool(checked)
            seen["scenes"] += place == 0
    return bad, seen


def same(a, b) -> bool:
    with gzip.open(a) as f, gzip.open(b) as g:
        while True:
            x, y = f.read(1 << 22), g.read(1 << 22)
            if x != y:
                return False
            if not x:
                return True


def against_m7(out, day, watch, places) -> int:
    ok = [same(Path(out) / f"p{places}" / f"{day}.{k}.tsv.gz", f"{watch}.{k}.tsv.gz") for k in ("orders", "fills")]
    return ok.count(False)


def nested(out, day, places) -> int:
    """An order nearer the front never has fewer shares than one behind it, at any time, under any rules."""
    held = []
    for place in range(places + 1):
        h = {}
        for r in rows(Path(out) / f"p{place}" / f"{day}.fills.tsv.gz"):
            h.setdefault((int(r["row"]), r["rules"]), []).append((int(r["ts"]), int(r["shares"])))
        held.append(h)
    bad = 0
    for front, back in zip(held, held[1:], strict=False):
        for k, late in back.items():
            soon = front.get(k, [])
            total = 0
            for t, n in late:
                total += n
                bad += sum(m for s, m in soon if s <= t) < total
    return bad


def by_hand() -> bytes:
    """Ten seconds with two things the random days never have: a trade below a price where real orders still
    stand, and an order that locks the market and is then replaced at the same price."""
    from crosscheck_book import alpha, frame, hdr

    out = bytearray()
    for i, name in enumerate(("AAA", "BBB"), start=1):
        out += frame(hdr("R", i, 4 * 3600 * SEC) + alpha(name, 8) + b"QN" + (100).to_bytes(4, "big") + b"NCZ PNN1N"
                     + bytes(4) + b"N")  # fmt: skip
        out += frame(hdr("H", i, 4 * 3600 * SEC) + alpha(name, 8) + b"T" + b" " + b"    ")

    def at(ms, kind, body):
        out.extend(frame(hdr(kind, 1, 36_000 * SEC + ms * 10**6) + body))

    def add(ms, ref, side, ticks, shares):
        at(ms, "A", ref.to_bytes(8, "big") + side + shares.to_bytes(4, "big") + alpha("AAA", 8)
           + (ticks * 100).to_bytes(4, "big"))  # fmt: skip

    def execute(ms, ref, shares):
        at(ms, "E", ref.to_bytes(8, "big") + shares.to_bytes(4, "big") + bytes(8))

    for ref, side, ticks, shares in ((1, b"B", 1000, 100), (2, b"B", 1000, 200), (3, b"B", 999, 100),
                                     (4, b"S", 1001, 100), (5, b"S", 1001, 300), (6, b"S", 1002, 100)):  # fmt: skip
        add(-1000 + ref, ref, side, ticks, shares)
    execute(100, 3, 50)  # below 1000, with orders still standing there
    execute(110, 6, 40)
    add(200, 7, b"S", 1000, 100)  # locks
    at(
        300,
        "U",
        (7).to_bytes(8, "big") + (8).to_bytes(8, "big") + (100).to_bytes(4, "big") + (100_000).to_bytes(4, "big"),
    )
    execute(400, 1, 60)
    at(500, "D", (2).to_bytes(8, "big"))
    execute(600, 1, 40)
    add(9000, 9, b"B", 990, 100)
    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--itch-place", "--itch-watch", "--out", "--day", "--file", "--symbols", "--watch"):
        ap.add_argument(name)
    ap.add_argument("--places", type=int, default=4)
    ap.add_argument("--messages", type=int, default=40_000)
    ap.add_argument("--seconds", type=int, default=60, help="how long the synthetic day lasts: less is busier")
    a = ap.parse_args()
    if a.out and a.watch:
        bad = against_m7(a.out, a.day, a.watch, a.places)
        worse = nested(a.out, a.day, a.places)
        print(f"{a.day}: back of the queue {'MATCH' if not bad else 'DIFFERS from M7'}, {worse} orders out of order")
        return int(bad + worse > 0)
    if a.out:
        bad, seen = check(a.out, a.day, a.file, a.symbols.split(","), a.places, 5 * SEC, 10**6)
        print(dict(seen), "MATCH" if not bad else f"{bad} differences")
        return int(bad > 0)
    import synth

    total = 0
    with tempfile.TemporaryDirectory() as d:
        # life, spacing in ms; latency in us; shares; places; seed; clock step in ns
        for life, spacing, latency, shares, places, seed, step in (
            (5000, 5000, 1000, 350, 4, None, 1),  # the day made by hand
            (5000, 1000, 1000, 100, 4, 1, 1),
            (500, 100, 10, 100, 4, 2, 1),
            (2000, 200, 50_000, 350, 3, 3, 1),
            (500, 100, 10, 100, 4, 4, 5 * 10**6),
        ):
            f = Path(d) / "x.itch"
            f.write_bytes(coarse(synth.stream(a.messages, seed, seconds=a.seconds), step) if seed else by_hand())
            symbols = synth.SYMBOLS[:2]
            cmd = ["--symbols", ",".join(symbols), "--life-ms", str(life), "--spacing-ms", str(spacing)]
            cmd += [
                "--latency-us",
                str(latency),
                "--shares",
                str(shares),
                "--end",
                str(36_000 + (a.seconds if seed else 5)),
            ]
            subprocess.run(
                [a.itch_place, *cmd, "--places", str(places), "--out", d, "--day", "x", f],
                check=True,
                capture_output=True,
            )
            subprocess.run([a.itch_watch, *cmd, "--out", d + "/w", f], check=True, capture_output=True)
            m7, worse = against_m7(d, "x", d + "/w", places), nested(d, "x", places)
            bad, seen = check(d, "x", f, symbols, places, life * 10**6, latency * 1000)
            print(f"life {life} ms, latency {latency} us, {shares} shares, {places + 1} places: {dict(seen)}")
            print(f"  reference {bad} differences, M7 {m7} tables differ, {worse} orders out of order")
            total += bad + m7 + worse
    print("MATCH" if not total else "DIFFERENT")
    return int(total > 0)


if __name__ == "__main__":
    sys.exit(main())
