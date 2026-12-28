#!/usr/bin/env python3
"""A slow, separate exchange, and a comparison with m12/exchange.hpp under a strategy that does everything.

    exchref.py [--days N] [--messages N]                     synthetic days
    exchref.py --file SLICE.itch --symbol SBUX [--seconds N]   one real stock from an itch-slice file

exchange.hpp counts the shares ahead of an order. This version keeps every queue
as a list of names and puts our orders into the list. An order of ours is first
when no real order stands before it. It reads the ITCH messages themselves and
not the events file, so it checks itch-events too.

The strategy is random: it joins, improves, crosses, stacks several orders at
one price, takes and cancels. It runs on the fast version. What it sent, and
when, is then played again on the slow one. Every fill, every order and
everything the strategy saw at every stop has to agree.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import math  # noqa: E402
import random  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "m12"), str(ROOT / "m7" / "ref"), str(ROOT / "m6" / "ref")]
from itchsim import MODELS, RULES, SEC, STATUS, WHY, Day, Sim  # noqa: E402
from watchref import coarse, messages, num  # noqa: E402

PHI = [round(0.8 * ((i + 0.5) / 20) ** 2, 4) for i in range(20)]  # any curve will do for the check


# ---- the slow exchange ---------------------------------------------------------------------


def share_from_ahead(model: str, a: float, b: float) -> float:
    """The part of a withdrawal that the model takes from the a shares ahead and not from the b behind."""
    if a + b <= 0:
        return 0.0
    r = a / (a + b)
    if model == "calibrated":
        knots = [(0.0, 0.0)] + [((i + 0.5) / 20, PHI[i]) for i in range(20)] + [(1.0, 1.0)]
        (x0, y0), (x1, y1) = next(k for k in zip(knots, knots[1:], strict=False) if r <= k[1][0])
        return y0 + (y1 - y0) * (r - x0) / (x1 - x0)
    if model == "log":
        return math.log1p(a) / (math.log1p(a) + math.log1p(b))
    return {
        "pessimistic": 0.0,
        "optimistic": 1.0,
        "uniform": r,
        "power2": a**2 / (a**2 + b**2),
        "power3": a**3 / (a**3 + b**3),
        "front3": r**3,
    }[model]


def scramble(x: int) -> int:
    """splitmix64, written out."""
    x = (x + 0x9E3779B97F4A7C15) % 2**64
    x = (x ^ x >> 30) * 0xBF58476D1CE4E5B9 % 2**64
    x = (x ^ x >> 27) * 0x94D049BB133111EB % 2**64
    return x ^ x >> 31


class Mine:
    def __init__(self, number, side, price, shares, take):
        self.number, self.side, self.price, self.left, self.take = number, side, price, shares, take
        self.paused, self.draws = False, 0
        self.status, self.ended, self.ahead0, self.ahead, self.guess = "sent", 0, 0, 0, 0.0


class SlowExchange:
    def __init__(self, queue, rule):
        self.model, self.rule = queue, rule
        self.queues = {"B": {}, "S": {}}  # side -> price -> names in time order: references and Mine
        self.real = {}  # reference -> [side, price, shares]
        self.mine, self.fills = [], []
        self.trading, self.now, self.position = False, 0, 0
        self.seen_gone, self.moved = [0] * 20, [0] * 20

    # ---- looking -----------------------------------------------------------------------
    def shares(self, side, price):
        return sum(self.real[x][2] for x in self.queues[side].get(price, []) if not isinstance(x, Mine))

    def prices(self, side):
        """Prices of a side with real orders, best first."""
        return sorted((p for p in self.queues[side] if self.shares(side, p)), reverse=side == "B")

    def seen(self):
        b, s = self.prices("B")[:1], self.prices("S")[:1]
        bid, ask = (b[0] if b else 0), (s[0] if s else 0)
        return bid, ask, self.shares("B", bid), self.shares("S", ask), self.trading, self.position

    def before(self, o):
        q = self.queues[o.side][o.price]
        return [x for x in q[: next(i for i, x in enumerate(q) if x is o)] if not isinstance(x, Mine)]

    def ahead_of(self, o):
        q = self.queues[o.side].get(o.price, [])
        return sum(self.real[x][2] for x in self.before(o)) if any(x is o for x in q) else 0

    def first(self, o):
        return not self.before(o) if self.model == "exact" else self.nobody(o)

    def nobody(self, o):
        return o.guess < 0.5

    def past(self, o, n):
        """The whole shares of a trade of n that get past a guessed place."""
        return math.floor(max(0.0, n - o.guess) + 0.5)

    def served(self, side):
        """Our orders on a side in the order in which a trade would meet them."""
        out = []
        for p in sorted(self.queues[side], reverse=side == "B"):
            out += [x for x in self.queues[side][p] if isinstance(x, Mine)]
        return out

    # ---- our orders ----------------------------------------------------------------------
    def fill(self, o, n, why, price=None):
        n = 0 if o.paused else min(n, o.left)
        if n <= 0:
            return 0
        o.left -= n
        self.position += n if o.side == "B" else -n
        self.fills.append((self.now, o.number, price or o.price, n, o.side, why, self.ahead_of(o)))
        if o.left == 0:
            self.close(o, "filled")
        return n

    def close(self, o, status):
        q = self.queues[o.side].get(o.price, [])
        if any(x is o for x in q):
            o.ahead = self.ahead_of(o)
            q[:] = [x for x in q if x is not o]
        o.status, o.ended = status, self.now

    def arrive(self, o):
        other = "S" if o.side == "B" else "B"
        open_to_us = [p for p in self.prices(other) if (p <= o.price if o.side == "B" else p >= o.price)]
        if not self.trading or (open_to_us and not o.take):
            self.close(o, "rejected")
        elif o.take:
            for p in open_to_us:
                self.fill(o, self.shares(other, p), "took", p)
            if o.left:
                self.close(o, "cancelled")
        else:
            o.status = "resting"
            o.ahead0 = o.guess = self.shares(o.side, o.price)
            self.queues[o.side].setdefault(o.price, []).append(o)

    def withdraw(self, o):
        if o.status == "resting":
            self.close(o, "cancelled")

    # ---- messages --------------------------------------------------------------------------
    def join(self, ref, side, price, n):
        self.real[ref] = [side, price, n]
        self.queues[side].setdefault(price, []).append(ref)

    def meet(self, side, price, n):
        """A newcomer on `side` would have traded with those of ours that it reaches."""
        if self.rule == "lock":
            for o in self.served("S" if side == "B" else "B"):
                if (o.price >= price if side == "S" else o.price <= price) and self.first(o):
                    n -= self.fill(o, n, "locked")

    def shrink(self, ref, n):
        side, price, have = self.real[ref]
        if n < have:
            self.real[ref][2] -= n
        else:
            del self.real[ref]
            q = self.queues[side][price]
            del q[next(i for i, x in enumerate(q) if not isinstance(x, Mine) and x == ref)]

    def count(self, ref, total, gone, visible):
        """`gone` shares of an order leave and sizes fall by `visible`, by the share of the queue ahead of ours."""
        side, price, _ = self.real[ref]
        q = self.queues[side][price]
        at = next(i for i, x in enumerate(q) if not isinstance(x, Mine) and x == ref)
        for i, o in enumerate(q):
            if isinstance(o, Mine):
                k = min(19, 20 * self.ahead_of(o) // total)
                self.seen_gone[k] += visible
                self.moved[k] += gone if at < i else 0

    def think(self, side, price, total, n):
        """n of `total` shares at a price were withdrawn, and each model decides from where."""
        for o in [x for x in self.queues[side].get(price, []) if isinstance(x, Mine)]:
            model = "pessimistic" if self.model == "exact" else self.model
            a = o.guess
            if model == "drawn":  # all of it stood ahead, or none
                u = (scramble(o.number * 2**32 + o.draws) >> 11) / 2**53
                o.draws += 1
                a -= n if u < share_from_ahead("calibrated", a, total - a) else 0
            else:
                a -= n * share_from_ahead(model, a, total - a)
            o.guess = min(max(a, 0.0, o.guess - n), o.guess, total - n)

    def execute(self, ref, n):
        side, price, have = self.real[ref]
        n = min(n, have)
        total = self.shares(side, price)
        budget = n
        ours = [o for o in self.served(side) if (o.price >= price if side == "B" else o.price <= price)]
        for o in ours:
            if o.price != price:
                budget -= self.fill(o, budget if self.first(o) else 0, "through")
                continue
            if self.model == "exact":
                can = n if self.first(o) else 0
            else:
                can = self.past(o, n)
            o.guess = min(max(0.0, o.guess - n), total - n)
            o.about = 0 if o.paused else can - (n - budget)
            budget -= max(0, min(o.about, o.left))
        self.shrink(ref, n)
        for o in ours:
            if o.price == price:
                self.fill(o, o.about, "print")
                if total == n and self.rule == "checked" and o.left:
                    self.fill(o, o.left, "swept")

    def message(self, b, t):
        kind = chr(b[0])
        self.now = t
        if kind == "H":
            self.trading = chr(b[19]) == "T"
            if not self.trading:
                for o in self.served("B") + self.served("S"):
                    self.close(o, "halted")
            return
        ref = num(b, 11, 8)
        if kind in "AF":
            if ref not in self.real:
                side, price, n = chr(b[19]), num(b, 32, 4), num(b, 20, 4)
                self.join(ref, side, price, n)
                self.meet(side, price, n)
        elif kind == "P":
            price = num(b, 32, 4)
            for side in "BS":
                n = num(b, 20, 4)
                for o in self.served(side):
                    if (o.price > price if side == "B" else o.price < price) and self.first(o):
                        n -= self.fill(o, n, "hidden")
        elif ref in self.real:
            side, price, have = self.real[ref]
            total = self.shares(side, price)
            if kind == "E":
                self.execute(ref, num(b, 19, 4))
            elif kind in "CXD":
                n = have if kind == "D" else min(have, num(b, 19, 4))
                self.count(ref, total, n, n)
                self.think(side, price, total, n)
                self.shrink(ref, n)
            elif kind == "U":
                new, n, p = num(b, 19, 8), num(b, 27, 4), num(b, 31, 4)
                if new != ref and new in self.real:
                    return
                self.count(ref, total, have, have if p != price or n == 0 else max(0, have - n))
                if p != price or n < have:
                    self.think(side, price, total, have if p != price or n == 0 else have - n)
                self.shrink(ref, have)
                if n:
                    self.join(new, side, p, n)
                    if p != price:
                        self.meet(side, p, n)


def replay(path, locate, sent, stops, delay, queue, rule):
    """Play the log of what was sent (in order) on the slow exchange, and look at the book at each stop."""
    x = SlowExchange(queue, rule)
    looks = []
    todo = [(t + delay, what, k) for t, what, k in sent]
    x.mine = [Mine(k, *what) for _, what, k in sent if not isinstance(what, str)]
    at = look = 0

    def ours(until):
        nonlocal at, look
        while True:
            a = todo[at][0] if at < len(todo) else None
            s, before = stops[look] if look < len(stops) else (None, len(todo))
            if a is not None and a < until and (s is None or (a <= s and at < before)):
                x.now = a
                o = x.mine[todo[at][2]]
                what = todo[at][1]
                if what in ("pause", "resume"):
                    o.paused = what == "pause"
                else:
                    x.withdraw(o) if what == "cancel" else x.arrive(o)
                at += 1
            elif s is not None and s < until:
                looks.append((s, *x.seen()))
                look += 1
            else:
                return

    for b in messages(path):
        if num(b, 1, 2) == locate and chr(b[0]) in "HAFECXDUP":
            t = num(b, 5, 6)
            ours(t)
            x.message(b, t)
    ours(1 << 62)
    return x, looks


# ---- a strategy that does everything ----------------------------------------------------------


def play(day, start, end, seed, queue, rule, delay):
    rng = random.Random(seed)
    sim = Sim(day, queue=queue, rule=rule, delay=delay, phi=PHI if queue in ("calibrated", "drawn") else None)
    sim.run(start)
    sent, stops, looks, orders = [], [], [], []
    gap = (end - start) // 400
    while sim.now < end:
        stops.append((sim.now, len(sent)))  # with no delay, what is sent now arrives in this same moment
        looks.append((sim.now, sim.bid, sim.ask, sim.bid_size, sim.ask_size, sim.trading, sim.position))
        live = [o for o in orders if o.live and not o.raw.cancelling]
        if live and rng.random() < 0.35:
            o = rng.choice(live)
            sent.append((sim.now, "cancel", o.id))
            o.cancel()
        if live and rng.random() < 0.2:
            o, on = rng.choice(live), rng.random() < 0.5
            sent.append((sim.now, "pause" if on else "resume", o.id))
            sim.pause(o, on)
        for _ in range(rng.choice([0, 1, 1, 2])):
            side = rng.choice("BS")
            best = (sim.bid if side == "B" else sim.ask) or 100_000
            off = rng.choice([0, 0, 0, 0, 1, 1, 2, -1, -2, 40])
            price = best - 100 * off * (1 if side == "B" else -1)
            if price > 0:
                n, take = rng.choice([1, 40, 100, 100, 250, 700]), rng.random() < 0.08
                sent.append((sim.now, (side, price, n, take), len(orders)))
                orders.append((sim.buy if side == "B" else sim.sell)(price, n, take=take))
        sim.run(sim.now + rng.randint(0, 2 * gap), wake=rng.choice([0, 1, 2, 4, 4, 5, 15]))
    sim.run(1 << 60)
    return sim, sent, stops, looks


def compare(path, day, locate, start, end, seed, queue, rule, delay) -> tuple[int, Counter]:
    sim, sent, stops, looks = play(day, start, end, seed, queue, rule, delay)
    slow, slow_looks = replay(path, locate, sent, stops, delay, queue, rule)
    bad, seen = 0, Counter()

    def same(what, got, want):
        nonlocal bad
        if got != want:
            bad += 1
            if bad <= 5:
                print(f"  {queue} {rule} {what}: {got}, slow version {want}")

    fills = [(int(f["ts"]), int(f["order"]), int(f["price"]), int(f["shares"]), "BS"[f["side"]], WHY[f["why"]],
              int(f["ahead"])) for f in sim.fills()]  # fmt: skip
    same("fills", len(fills), len(slow.fills))
    for a, b in zip(fills, slow.fills, strict=False):
        same("fill", a, b)
        seen[a[5]] += 1
        seen["too early"] += a[6] > 0
    same("looks", len(looks), len(slow_looks))
    for a, b in zip(looks, slow_looks, strict=False):
        same("look", a, b)
    for k, (o, m) in enumerate(zip(sim.orders(), slow.mine, strict=True)):
        same(f"order {k}", (STATUS[o["status"]], int(o["ended"]), int(o["left"]), int(o["ahead0"])),
             (m.status, m.ended, m.left, m.ahead0))  # fmt: skip
        if m.status not in ("sent", "resting", "rejected") and not m.take:
            same(f"order {k} ahead", int(o["ahead"]), m.ahead)
            if abs(o["guess"] - m.guess) > 1e-6 * max(1.0, m.guess):
                same(f"order {k} guess", float(o["guess"]), m.guess)
            seen["ended with a queue ahead"] += m.ahead > 0
        seen[m.status] += 1
    same("shares gone", sim.flow().round().astype(int).tolist(), [slow.seen_gone, slow.moved])
    seen["moves nobody can see"] += sum(slow.moved) > 0
    paid = sum(f[2] * f[3] * (-1 if f[4] == "B" else 1) for f in slow.fills)
    same("cash", sim.state.cash, paid)
    seen["stops"] += len(stops)
    return bad, seen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "m12")
    ap.add_argument("--days", type=int, default=6)
    ap.add_argument("--messages", type=int, default=6000)
    ap.add_argument("--file", type=Path)
    ap.add_argument("--symbol", default="AAA")
    ap.add_argument("--start", type=int, default=36_000)
    ap.add_argument("--seconds", type=int, default=600)
    a = ap.parse_args()
    bad, seen, runs = 0, Counter(), 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cases = []
        if a.file:
            cases.append((a.file, [a.symbol], 1))
        else:
            import synth

            for k in range(a.days):
                data = synth.stream(a.messages, seed=100 + k, start=a.start, seconds=a.seconds)
                if k % 2:  # many messages in one moment
                    data = coarse(data, 100_000_000)
                path = tmp / f"day{k}.itch"
                path.write_bytes(data)
                cases.append((path, ["AAA", "BBB"], 100 + k))
        for path, symbols, seed in cases:
            out = tmp / f"events{seed}"
            subprocess.run([a.build / "itch-events", "--symbols", ",".join(symbols), "--out", out, path], check=True,
                           stdout=subprocess.DEVNULL)  # fmt: skip
            locates = {b[11:19].decode().strip(): num(b, 1, 2) for b in messages(path) if b[:1] == b"R"}
            for s in symbols:
                day = Day(out / f"{s}.ev")
                for q, queue in enumerate(("exact", *MODELS)):
                    for r, rule in enumerate(RULES):
                        if queue != "exact" and a.file and rule != "checked":
                            continue
                        delay = (0, 1_000_000, 250_000_000)[(q + r + seed) % 3]
                        n, c = compare(path, day, locates[s], a.start * SEC, (a.start + a.seconds) * SEC,
                                       seed * 100 + 10 * q + r, queue, rule, delay)  # fmt: skip
                        bad, runs = bad + n, runs + 1
                        seen += c
    print(f"{runs} runs, {bad} differences")
    print("  ".join(f"{k} {v}" for k, v in sorted(seen.items())))
    need = [*WHY, "too early", "filled", "cancelled", "rejected", "ended with a queue ahead"] + (
        [] if a.file else ["halted"]
    )
    never = [k for k in need if not seen[k]]
    if never and not a.file:
        print(f"never happened: {', '.join(never)}")
        return 1
    print("MATCH" if bad == 0 else "DIFFERENT")
    return bad > 0


if __name__ == "__main__":
    sys.exit(main())
