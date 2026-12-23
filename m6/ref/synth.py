"""Synthetic ITCH days for the M6 cross-check.

Unlike the uniform stream of crosscheck_book.py, which is crossed most of the
time, this one behaves like a market: bids below asks, executions mostly at
the head of the best queue, sweeps, same-price replaces, orders that lock an
emptied level, hidden trades, C messages, a halt, and a few executions out of
order. That is what makes simulated orders fill, by every rule.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "itchref"))
from crosscheck_book import alpha, frame, hdr  # noqa: E402

SYMBOLS = ["AAA", "BBB", "OTHER"]
SEC = 10**9
TICK = 100


def stream(n: int, seed: int, start: int = 36_000, seconds: int = 600) -> bytes:
    rng = random.Random(seed)
    out = bytearray()
    t0 = 34_200 * SEC
    out += frame(hdr("S", 0, 3 * 3600 * SEC) + b"O")
    for i, s in enumerate(SYMBOLS, start=1):
        out += frame(
            hdr("R", i, 4 * 3600 * SEC)
            + alpha(s, 8)
            + b"QN"
            + (100).to_bytes(4, "big")
            + b"NCZ PNN1N"
            + bytes(4)
            + b"N"
        )
        out += frame(hdr("H", i, 4 * 3600 * SEC) + alpha(s, 8) + b"T" + b" " + b"    ")
    out += frame(hdr("S", 0, t0) + b"Q")

    books = {i: {} for i in range(1, len(SYMBOLS) + 1)}  # locate -> {ref: [side, price, shares]} in time order
    mid = dict.fromkeys(books, 1000)  # in ticks; bids at or below it, asks above
    next_ref = 1
    halt_at, resume_at = int(0.55 * n), int(0.57 * n)
    ts = (start - 2) * SEC
    step = (seconds + 4) * SEC // n

    def add(loc, side, price, shares, kind="A"):
        nonlocal next_ref
        body = next_ref.to_bytes(8, "big") + side + shares.to_bytes(4, "big") + alpha(SYMBOLS[loc - 1], 8)
        body += (price * TICK).to_bytes(4, "big") + (b"NSDQ" if kind == "F" else b"")
        out.extend(frame(hdr(kind, loc, ts) + body))
        books[loc][next_ref] = [side, price, shares]
        next_ref += 1

    def take(loc, ref, shares):
        o = books[loc][ref]
        o[2] -= shares
        if o[2] <= 0:
            del books[loc][ref]

    def best(loc, side):
        prices = [o[1] for o in books[loc].values() if o[0] == side]
        return (max(prices) if side == b"B" else min(prices)) if prices else None

    for i in range(n):
        # Bursts share a timestamp, as sweeps do on the real feed.
        ts += 0 if rng.random() < 0.15 else rng.randint(1, 2 * step)
        if i in (halt_at, resume_at):
            state = b"H" if i == halt_at else b"T"
            out += frame(hdr("H", 1, ts) + alpha(SYMBOLS[0], 8) + state + b" " + b"    ")
        loc = rng.randint(1, len(SYMBOLS))
        bk, side = books[loc], rng.choice([b"B", b"S"])
        if rng.random() < 0.004:
            mid[loc] += rng.choice([-1, 1])
        k = rng.random()
        size = rng.choice([1, 40, 100, 100, 100, 200, 300, 500])
        if k < 0.44 or len(bk) < 12:
            off = min(rng.randint(0, 5), rng.randint(0, 5))
            price = mid[loc] - off if side == b"B" else mid[loc] + 1 + off
            opp = best(loc, b"S" if side == b"B" else b"B")
            if opp is not None and rng.random() < 0.97:  # rarely, let it cross
                price = min(price, opp - 1) if side == b"B" else max(price, opp + 1)
            add(loc, side, price, size, "F" if rng.random() < 0.1 else "A")
        elif k < 0.62:  # an aggressor takes the front of the best queue, perhaps more than one order
            left, limit = size, best(loc, side)
            sweeps = rng.random() < 0.5  # through deeper prices; otherwise limited to the first one
            while left > 0 and (px := best(loc, side)) is not None and (sweeps or px == limit):
                refs = [r for r, o in bk.items() if o[0] == side and o[1] == px]
                ref = refs[0] if rng.random() < 0.97 else rng.choice(refs)
                got = min(left, bk[ref][2])
                kind = "C" if rng.random() < 0.04 else "E"
                body = ref.to_bytes(8, "big") + got.to_bytes(4, "big") + bytes(8)
                if kind == "C":
                    body += b"Y" + (px * TICK).to_bytes(4, "big")
                out += frame(hdr(kind, loc, ts) + body)
                take(loc, ref, got)
                left -= got
            if limit is not None and best(loc, side) != limit and rng.random() < 0.3:
                body = bytes(8) + b"B" + size.to_bytes(4, "big") + alpha(SYMBOLS[loc - 1], 8)  # hidden, same price
                out += frame(hdr("P", loc, ts) + body + (limit * TICK).to_bytes(4, "big") + bytes(8))
            elif limit is not None and best(loc, side) != limit and (left > 0 or rng.random() < 0.3):
                add(loc, b"S" if side == b"B" else b"B", limit, left or size)  # rests at the price just cleared
        elif k < 0.70:
            ref = rng.choice(list(bk))
            got = rng.randint(1, bk[ref][2])
            out += frame(hdr("X", loc, ts) + ref.to_bytes(8, "big") + got.to_bytes(4, "big"))
            take(loc, ref, got)
        elif k < 0.86:
            refs = list(bk)
            ref = refs[-rng.randint(1, min(len(refs), 15))]  # young orders are cancelled most
            out += frame(hdr("D", loc, ts) + ref.to_bytes(8, "big"))
            del bk[ref]
        elif k < 0.95:
            ref = rng.choice(list(bk))
            s, px, _ = bk.pop(ref)
            new = px if rng.random() < 0.4 else px + rng.choice([-1, 1])
            n_sh = 0 if rng.random() < 0.02 else size
            body = ref.to_bytes(8, "big") + next_ref.to_bytes(8, "big") + n_sh.to_bytes(4, "big")
            out += frame(hdr("U", loc, ts) + body + (new * TICK).to_bytes(4, "big"))
            if n_sh:
                bk[next_ref] = [s, new, n_sh]
            next_ref += 1
        else:
            px = (best(loc, side) or mid[loc]) + rng.choice([-1, 0, 0, 1])
            body = bytes(8) + b"B" + size.to_bytes(4, "big") + alpha(SYMBOLS[loc - 1], 8)
            out += frame(hdr("P", loc, ts) + body + (px * TICK).to_bytes(4, "big") + bytes(8))
    out += frame(hdr("S", 0, 57_600 * SEC) + b"M")
    out += frame(hdr("S", 0, 72_000 * SEC) + b"C")
    return bytes(out)
