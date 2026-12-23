#!/usr/bin/env python3
"""Independent reference for itch-passive, written from docs/src/m6_passive.md.

It shares no code with the C++ simulator and works differently on purpose. The
book is tools/itchref/bookref.py, whose queues are insertion-ordered dicts. A
simulated order remembers WHICH orders were in its level when it arrived, and
its position is recomputed at every event by adding up what is left of them.
Nothing is updated incrementally, so an update rule cannot be wrong the same
way in both programs.

Slow: use it on synthetic days, or on a one-symbol slice of a real day
(itch-slice).
"""

from __future__ import annotations

import csv
import heapq
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "itchref"))
import bookref  # noqa: E402
import itchref  # noqa: E402

SEC = 10**9
MARKOUTS = [SEC // 10, SEC, 5 * SEC, 30 * SEC]
VARIANTS = ["strict", "checked", "lock", "wide"]
MODELS = ["pessimistic", "optimistic", "uniform", "power2", "power3", "log", "front3", "calibrated"]
BUY, SELL = 0, 1


def phi(model: str, a: float, b: float, curve: list[float] | None) -> float:
    """Share of a cancellation that came from ahead (A shares ahead, B behind)."""
    if a + b <= 0:
        return 0.0
    r = a / (a + b)
    if model == "pessimistic":
        return 0.0
    if model == "optimistic":
        return 1.0
    if model == "uniform":
        return r
    if model in ("power2", "power3"):
        n = int(model[-1])
        return a**n / (a**n + b**n)
    if model == "log":
        la, lb = math.log1p(a), math.log1p(b)
        return la / (la + lb) if la + lb > 0 else 0.0
    if model == "front3":
        return r**3
    # calibrated: straight lines through (0, 0), the bin centres, and (1, 1)
    n = 20
    knots = [(0.0, 0.0)]
    knots += [((i + 0.5) / n, curve[i] if curve else (i + 0.5) / n) for i in range(n)]
    knots += [(1.0, 1.0)]
    for (x0, y0), (x1, y1) in zip(knots, knots[1:], strict=False):
        if r <= x1:
            return y0 + (y1 - y0) * (r - x0) / (x1 - x0)
    return 1.0


class Simulated:
    def __init__(self, uid, loc, side, price, shares, t, quote):
        self.uid, self.loc, self.side, self.price, self.shares, self.t = uid, loc, side, price, shares, t
        self.dec = quote
        self.status = "pending"
        self.queue: list[tuple[int, list]] = []  # (ref, order) of everything displayed on arrival
        self.ahead0 = self.orders0 = self.ahead_end = 0
        self.exit = (0, 0, 0)
        self.fill = {v: [0, 0, 0, "none", (0, 0, 0)] for v in VARIANTS}  # shares, ts, message, rule, quote before
        self.l2 = {m: [0.0, 0] for m in MODELS}
        self.est: dict[str, float] = {}
        self.marks = [(0, 0, 0)] * len(MARKOUTS)
        self.odd = 0
        self.waiting = 1

    def key(self):
        return (self.loc, self.side, self.price)

    def worse(self, price) -> bool:
        """`price` is behind this order's price, on its own side of the book."""
        return price < self.price if self.side == BUY else price > self.price


class Simulator:
    def __init__(self, symbols, start, end, spacing, life, latency, shares, curve=None):
        self.want, self.start, self.end = set(symbols), start, end
        self.spacing, self.life, self.latency, self.shares, self.curve = spacing, life, latency, shares, curve
        self.order = {s: i for i, s in enumerate(symbols)}
        self.book = bookref.Book()
        self.locs: dict[int, str] = {}
        self.trading: dict[int, int] = {}
        self.live: dict[int, list[Simulated]] = {}
        self.agenda: list = []
        self.n = self.uid = self.msg = 0
        self.done: list[Simulated] = []
        self.push(start, self.decide)

    # ---- time ------------------------------------------------------------------
    def push(self, t, what, *args):
        self.n += 1
        heapq.heappush(self.agenda, (t, self.n, what, args))

    def run_until(self, ts):
        """Everything due before a message at ts: the state is that after all messages <= the due time."""
        while self.agenda and (ts is None or self.agenda[0][0] < ts):
            t, _, what, args = heapq.heappop(self.agenda)
            what(t, *args)

    def quote(self, loc):
        bids = [p for (lc, s, p) in self.book.levels if lc == loc and s == BUY]
        asks = [p for (lc, s, p) in self.book.levels if lc == loc and s == SELL]
        return (max(bids, default=0), min(asks, default=0), self.trading.get(loc, 0))

    # ---- life of an order --------------------------------------------------------
    def decide(self, t):
        if t >= self.end:
            return
        for loc in sorted(self.locs, key=lambda lc: self.order[self.locs[lc]]):
            q = self.quote(loc)
            if not (q[2] and q[0] > 0 and q[1] > q[0]):
                continue
            for side in (BUY, SELL):
                self.uid += 1
                v = Simulated(self.uid, loc, side, q[side], self.shares, t, q)
                self.push(t + self.latency, self.join, v)
                self.push(t + self.life, self.leave, v)
        self.push(t + self.spacing, self.decide)

    def join(self, t, v):
        if t > v.t + self.life:
            return
        q = self.quote(v.loc)
        opposite = q[1] if v.side == BUY else q[0]
        if not q[2] or (opposite and (opposite <= v.price if v.side == BUY else opposite >= v.price)):
            v.status = "rejected"
            return
        level = self.book.levels.get(v.key())
        if level:
            v.queue = [(ref, self.book.orders[ref]) for ref in level[1]]
        v.ahead0, v.orders0 = self.ahead(v), len(v.queue)
        v.est = dict.fromkeys(MODELS, float(v.ahead0))
        v.status = "resting"
        self.live[v.loc].append(v)

    def leave(self, t, v):
        if v.status == "resting":
            self.stop(v, "expired")
        v.exit = self.quote(v.loc)
        self.settle(v)

    def stop(self, v, status):
        v.ahead_end = self.ahead(v)
        v.status = status
        self.live[v.loc].remove(v)

    def mark(self, t, v, k):
        v.marks[k] = self.quote(v.loc)
        self.settle(v)

    def settle(self, v):
        v.waiting -= 1
        if v.waiting == 0:
            self.done.append(v)

    # ---- position and fills --------------------------------------------------------
    def ahead(self, v) -> int:
        """What is left of the orders that were there on arrival. A replaced order is a new list object."""
        return sum(o[3] for ref, o in v.queue if self.book.orders.get(ref) is o)

    def others(self, v) -> int:
        level = self.book.levels.get(v.key())
        return level[0] if level else 0

    def fill(self, ts, v, variants, rule, n):
        for name in variants:
            f = v.fill[name]
            got = min(n, v.shares - f[0])
            if got <= 0:
                continue
            if f[1] == 0:
                f[1:] = [ts, self.msg, rule, self.quote(v.loc)]
                if name == "checked":
                    v.waiting += len(MARKOUTS)
                    for k, d in enumerate(MARKOUTS):
                        self.push(ts + d, self.mark, v, k)
            f[0] += got

    def fill_l2(self, ts, v, m, n):
        got = min(n, v.shares - v.l2[m][0])
        if got > 0:
            v.l2[m][1] = v.l2[m][1] or ts
            v.l2[m][0] += got

    def reached(self, ts, v, variants, rule, n):
        """Evidence away from V's own queue that n shares got to its price."""
        if self.ahead(v) == 0:
            self.fill(ts, v, variants, rule, n)
        else:
            v.odd += 1
        for m in MODELS:
            if v.est[m] <= 0:
                self.fill_l2(ts, v, m, n)

    def l2_cancel(self, v, c, after):
        """c shares left V's level without a print; `after` is the level's size once the message is done."""
        q = self.others(v)
        for m in MODELS:
            a = min(max(v.est[m], 0.0), q)
            e = a - c * phi(m, a, q - a, self.curve)
            v.est[m] = min(max(e, max(0.0, a - c)), min(a, q - c), after)

    # ---- messages: called before the book changes --------------------------------------
    def printed(self, ts, loc, ref, n):  # E
        o = self.book.orders.get(ref)
        if o is None:
            return
        n = min(n, o[3])
        for v in self.live[loc]:
            if v.side != o[1]:
                continue
            if v.worse(o[2]):
                self.reached(ts, v, VARIANTS, "through", n)
            elif v.price == o[2]:
                in_front = any(x is o for _, x in v.queue)
                if not in_front and self.ahead(v) == 0:
                    self.fill(ts, v, VARIANTS, "behind", n)
                elif not in_front:
                    v.odd += 1
                if n == o[3] and len(self.book.levels[v.key()][1]) == 1:  # it was the last order there
                    self.fill(ts, v, ["checked"], "sweep", v.shares)
                q = self.others(v) - n
                for m in MODELS:
                    if n > v.est[m]:
                        self.fill_l2(ts, v, m, n - v.est[m])
                    v.est[m] = min(max(0.0, v.est[m] - n), q)

    def shrank(self, loc, ref, n):  # C, X, D, and U to another price
        o = self.book.orders.get(ref)
        if o is None:
            return
        n = min(n, o[3])
        for v in self.live[loc]:
            if v.side == o[1] and v.price == o[2]:
                self.l2_cancel(v, n, self.others(v) - n)

    def arrived(self, ts, loc, side, n, price):  # A, F, and U to another price
        for v in self.live[loc]:
            if v.side != side and (price == v.price or v.worse(price)):
                self.reached(ts, v, ["lock", "wide"], "lock", n)

    def hidden(self, ts, loc, n, price):  # P
        for v in self.live[loc]:
            if v.worse(price):
                self.reached(ts, v, VARIANTS, "through", n)
            elif v.price == price and self.ahead(v) == 0:
                self.fill(ts, v, ["wide"], "hidden", n)

    def replaced(self, ts, loc, old, new, n, price):  # U
        o = self.book.orders.get(old)
        if o is None or (new != old and new in self.book.orders):
            return
        if price != o[2]:
            self.shrank(loc, old, o[3])
            if n > 0:
                self.arrived(ts, loc, o[1], n, price)
            return
        for v in self.live[loc]:
            if v.side == o[1] and v.price == price and n < o[3]:
                self.l2_cancel(v, o[3] - n, self.others(v) - (o[3] - n))

    # ---- the stream ------------------------------------------------------------------
    def run(self, path):
        f = itchref.open_any(path)
        raw = f.read()
        i = 0
        while i + 2 <= len(raw):
            n = int.from_bytes(raw[i : i + 2], "big")
            m = raw[i + 2 : i + 2 + n]
            i += 2 + n
            if n == 0:
                continue
            t, loc, ts = chr(m[0]), int.from_bytes(m[1:3], "big"), int.from_bytes(m[5:11], "big")
            if t == "R":
                name = m[11:19].decode().rstrip()
                if name in self.want:
                    self.locs[loc] = name
                    self.live[loc] = []
            elif t == "H" and loc in self.locs:
                self.run_until(ts)
                self.trading[loc] = int(m[19:20] == b"T")
                if not self.trading[loc]:
                    for v in list(self.live[loc]):
                        self.stop(v, "halted")
            elif t in "AFECXDUP":
                self.run_until(ts)
                self.msg += 1
                if loc in self.locs:
                    self.book_message(t, ts, loc, m)
        self.run_until(None)
        return self.done

    def book_message(self, t, ts, loc, m):
        if t in "AF":
            _, ref, side, n, price = bookref.ADD.unpack_from(m)
            if side in (b"B", b"S") and ref not in self.book.orders:
                self.arrived(ts, loc, BUY if side == b"B" else SELL, n, price)
            self.book.add(loc, ref, side, n, price)
        elif t == "D":
            ref = bookref.REF.unpack_from(m)[1]
            self.shrank(loc, ref, 1 << 62)
            self.book.delete(loc, ref)
        elif t == "U":
            _, old, new, n, price = bookref.REPLACE.unpack_from(m)
            self.replaced(ts, loc, old, new, n, price)
            self.book.replace(loc, old, new, n, price)
        elif t == "P":
            self.hidden(ts, loc, int.from_bytes(m[20:24], "big"), int.from_bytes(m[32:36], "big"))
        else:
            _, ref, n = bookref.REF_SHARES.unpack_from(m)
            if t == "E":
                self.printed(ts, loc, ref, n)
            else:
                self.shrank(loc, ref, n)
            (self.book.cancel if t == "X" else self.book.execute)(loc, ref, n)


def row(v: Simulated) -> dict[str, str]:
    r = {
        "id": v.uid, "locate": v.loc, "side": "BS"[v.side], "price": v.price, "shares": v.shares, "decided": v.t,
        "dec_bid": v.dec[0], "dec_ask": v.dec[1], "dec_trading": v.dec[2], "status": v.status, "ahead0": v.ahead0,
        "orders0": v.orders0, "ahead_end": v.ahead_end, "exit_bid": v.exit[0], "exit_ask": v.exit[1],
        "exit_trading": v.exit[2], "out_of_order": v.odd,
    }  # fmt: skip
    for name, (n, ts, msg, rule, q) in v.fill.items():
        r |= {f"{name}_filled": n, f"{name}_ts": ts, f"{name}_msg": msg, f"{name}_rule": rule}
        r |= {f"{name}_bid": q[0], f"{name}_ask": q[1], f"{name}_trading": q[2]}
    for m, (n, ts) in v.l2.items():
        r |= {f"l2_{m}_filled": repr(n), f"l2_{m}_ts": ts}
    for d, q in zip(MARKOUTS, v.marks, strict=True):
        p = f"m{d // 10**6}ms_"
        r |= {p + "bid": q[0], p + "ask": q[1], p + "trading": q[2]}
    return {k: str(x) for k, x in r.items()}


def read_curve(path: str) -> list[float]:
    with open(path) as f:
        lines = [x for x in f if not x.startswith("#")]
    return [min(max(float(r["phi"]), 0.0), 1.0) for r in csv.DictReader(lines, delimiter="\t")]
