"""A market of pure chance in which the price moves when a queue is used up, for random_markets.py.

Orders arrive one to five ticks from the other side, each order leaves at some
rate, and trades hit the best queue, all at fixed rates and independent of each
other (Cont, Stoikov and Talreja 2010 use such a model). When a best queue is
used up, the other side usually takes its price. So a short queue is a warning
that everybody can see, and nobody knows more than that. The five kinds:

chance       everything as above
runs         a trade nearly always hits the side that the last one hit. Whoever leaves does not look at it.
deep         few and very large trades, so that fills lose money, as in life
deep_young   the same, and young orders leave four times as often
deep_lively  the same, and everything happens four times as fast in lively spells of about 20 seconds

This market was designed by the language model that reviewed the fourth draft of
M11, except for the lively spells.
"""

from __future__ import annotations

import heapq
import random

SEC = 10**9
START, END = 35_990, 57_300  # seconds after midnight
ARRIVE = (3.0, 2.0, 1.5, 1.0, 1.0)  # a second and side, by distance from the other side's best price
LEAVE = 0.35  # a second and order
SIZES = (100, 100, 100, 200, 200, 300, 500)
YOUNG = 2.0  # seconds
KINDS = {  # trades a second and side, their sizes, the chance that the other side takes a price that was used up
    "chance": (0.5, (100, 100, 200, 300, 500, 800), 0.7),
    "runs": (0.5, (100, 100, 200, 300, 500, 800), 0.7),
    "deep": (0.08, (2000, 4000), 0.95),
    "deep_young": (0.08, (2000, 4000), 0.95),
    "deep_lively": (0.08, (2000, 4000), 0.95),
}


def one_stock(kind: str, rng: random.Random):
    """Messages (time, kind, number of the order, side, shares, price) in the order of time."""
    trades, sizes, moves = KINDS[kind]
    out, book, count, now, hit = [], ({}, {}), 0, float(START), 0  # book: price -> [number, shares, time], by side
    lively, change = False, now

    def best(side):
        return (min if side else max)(book[side])

    def add(side, price):
        nonlocal count
        count, shares = count + 1, rng.choice(SIZES)
        book[side].setdefault(price, []).append([count, shares, now])
        out.append((now, "A", count, side, shares, price))

    for side in (0, 1):
        for away in range(5):
            for _ in range(6):
                add(side, 10_001 + away if side else 10_000 - away)
    while True:
        orders = [(s, p, x) for s in (0, 1) for p, q in book[s].items() for x in q]
        arrive, leave = 2 * sum(ARRIVE), LEAVE * (3 if kind == "deep_young" else 1) * len(orders)
        rate = arrive + leave + 2 * trades
        if kind == "deep_lively":
            while now >= change:
                lively = not lively
                change += rng.expovariate(1 / 20 if lively else 1 / 60)
            now += rng.expovariate(rate * (2.0 if lively else 0.5))
        else:
            now += rng.expovariate(rate)
        if now > END:
            return out
        u, side = rng.random() * rate, rng.randrange(2)
        if u < arrive:
            away = rng.choices(range(5), ARRIVE)[0] + 1
            add(side, best(1 - side) + (away if side else -away))
            continue
        if u < arrive + 2 * trades:
            if kind == "runs" and rng.random() < 0.97:
                side = hit
            hit, price, left = side, best(side), rng.choice(sizes)
            queue = book[side][price]
            while left and queue:
                got = min(left, queue[0][1])
                out.append((now, "E", queue[0][0], side, got, price))
                queue[0][1] -= got
                left -= got
                if not queue[0][1]:
                    queue.pop(0)
        else:
            side, price, x = rng.choice(orders)
            if kind == "deep_young" and now - x[2] >= YOUNG and rng.random() > 0.25:
                continue
            was_best, queue = price == best(side), book[side][price]
            queue.remove(x)
            out.append((now, "D", x[0], side, 0, price))
            if not was_best:
                if not queue:
                    del book[side][price]
                continue
        if not queue:
            del book[side][price]
            for further in range(1, 8):  # never let a side run dry
                if len(book[side]) < 3:
                    add(side, price + (1 + further if side else -1 - further))
            if rng.random() < moves:
                add(1 - side, price)


def stream(kind: str, seed: int, synth: dict) -> bytes:
    """A day of ITCH messages for the three stocks of M6's generator."""
    frame, hdr, alpha = synth["frame"], synth["hdr"], synth["alpha"]
    out, i = bytearray(), 0
    empty = synth["stream"](1, 1)
    while i < len(empty):  # its opening: the day begins, the stocks are listed and trade
        end = i + 2 + int.from_bytes(empty[i : i + 2], "big")
        m, i = empty[i:end], end
        if m[2:3] in (b"R", b"H") or (m[2:3] == b"S" and m[-1:] in (b"O", b"Q")):
            out += m
    stocks = [
        [(int(m[0] * SEC), at, *m[1:]) for m in one_stock(kind, random.Random(10 * seed + at))] for at in (1, 2, 3)
    ]
    numbers = {}
    for ts, at, what, n, side, shares, price in heapq.merge(*stocks, key=lambda m: m[:2]):
        ref = numbers.setdefault((at, n), len(numbers) + 1).to_bytes(8, "big")
        if what == "A":
            body = ref + (b"S" if side else b"B") + shares.to_bytes(4, "big") + alpha(synth["SYMBOLS"][at - 1], 8)
            out += frame(hdr("A", at, ts) + body + (price * 100).to_bytes(4, "big"))
        elif what == "D":
            out += frame(hdr("D", at, ts) + ref)
        else:
            out += frame(hdr("E", at, ts) + ref + shares.to_bytes(4, "big") + bytes(8))
    out += frame(hdr("S", 0, 57_600 * SEC) + b"M")
    return bytes(out + frame(hdr("S", 0, 72_000 * SEC) + b"C"))
