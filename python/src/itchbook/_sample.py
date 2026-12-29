"""A made-up day, to try things on without NASDAQ's data. Nothing in it says anything about a real market."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from random import Random

from ._read import read
from .m12.itchsim import SEC, TICK, Day

SYMBOL = "MADEUP"
OPEN, CLOSE = 34_200 * SEC, 57_600 * SEC
STEPS = 200_000
MIDDLE = 2_000  # ticks: 20 dollars
LEVELS = 10
NEWS = 400  # times a day that somebody knows more than the queue does
ORDERS = 24  # a queue has about this many orders when nothing pulls at it


class _Market:
    """Orders come, are cancelled and are traded at random, one stock, a spread of mostly one tick.

    One thing is copied from real days, because the point of this package depends on it: cancellations come mostly from
    the back of the queue. The share of cancelled orders before a place r of the way back is r to the fifth here, close
    to what milestone 4 of itchbook measured (results/m4_cancels.tsv). If they fell evenly, guessing the place in the
    queue from its size would be right on average, and there would be little to show.

    The price also jumps now and then, through one to three prices at once. Without that, resting orders would earn the
    spread for nothing, which on real days they do not.

    Only whole numbers, sums and products of random() are used, so a seed gives the same bytes on every machine.
    """

    def __init__(self, seed: int):
        self.random = Random(seed).random
        self.out = bytearray()
        self.ts = 0
        self.ref = self.match = 0
        # Bids and asks: price in ticks -> [[ref, shares], ...], the first in the queue first.
        self.queues: tuple[dict, dict] = ({}, {})

    def message(self, kind: bytes, body: bytes, stock: int = 1) -> None:
        m = kind + stock.to_bytes(2, "big") + bytes(2) + self.ts.to_bytes(6, "big") + body
        self.out += len(m).to_bytes(2, "big") + m

    def number(self, n: int) -> int:
        return int(self.random() * n)

    def size(self) -> int:
        return (100, 100, 100, 100, 200, 200, 300, 500, 40, 7)[self.number(10)]

    def best(self, side: int) -> int:
        return min(self.queues[1]) if side else max(self.queues[0])

    def level(self, side: int) -> int:
        """A price on one side, the best one most often."""
        d = 0
        while d < LEVELS - 1 and self.random() < 0.45:
            d += 1
        return self.best(side) + (d if side else -d)

    def add(self, side: int, price: int, shares: int) -> None:
        self.ref += 1
        body = self.ref.to_bytes(8, "big") + b"BS"[side : side + 1] + shares.to_bytes(4, "big")
        self.message(b"A", body + SYMBOL.ljust(8).encode() + (price * TICK).to_bytes(4, "big"))
        self.queues[side].setdefault(price, []).append([self.ref, shares])

    def drop(self, side: int, price: int, i: int) -> None:
        queue = self.queues[side][price]
        del queue[i]
        if not queue:
            del self.queues[side][price]

    def cancel(self, side: int) -> None:
        price = self.level(side)
        queue = self.queues[side].get(price, ())
        if self.random() * 2 * ORDERS >= len(queue) or len(self.queues[side]) == 1 == len(queue):
            return
        i = int(max(self.random() for _ in range(5)) * len(queue))
        ref, shares = queue[i]
        k = self.random()
        if k < 0.08 and shares > 1:
            gone = 1 + self.number(shares - 1)
            self.message(b"X", ref.to_bytes(8, "big") + gone.to_bytes(4, "big"))
            queue[i][1] -= gone
        elif k < 0.2:  # moved to the back of a queue
            self.drop(side, price, i)
            to = self.level(side)
            self.ref += 1
            body = ref.to_bytes(8, "big") + self.ref.to_bytes(8, "big") + shares.to_bytes(4, "big")
            self.message(b"U", body + (to * TICK).to_bytes(4, "big"))
            self.queues[side].setdefault(to, []).append([self.ref, shares])
        else:
            self.message(b"D", ref.to_bytes(8, "big"))
            self.drop(side, price, i)

    def trade(self, side: int, left: int) -> None:
        """Someone takes from the front of the best queue of `side`, and at most all of it."""
        price = self.best(side)
        while left and price in self.queues[side] and (len(self.queues[side]) > 1 or len(self.queues[side][price]) > 1):
            first = self.queues[side][price][0]
            got = min(left, first[1])
            self.match += 1
            self.message(b"E", first[0].to_bytes(8, "big") + got.to_bytes(4, "big") + self.match.to_bytes(8, "big"))
            left -= got
            first[1] -= got
            if not first[1]:
                self.drop(side, price, 0)

    def day(self) -> bytes:
        stock = SYMBOL.ljust(8).encode()
        self.ts = 3 * 3600 * SEC
        self.message(b"S", b"O", 0)
        # Authenticity "T": NASDAQ's own mark for a stock that is only a test.
        self.message(b"R", stock + b"QN" + (100).to_bytes(4, "big") + b"NCZ TNN1N" + bytes(4) + b"N")
        self.message(b"H", stock + b"T" + b" " + b"    ")
        self.ts = OPEN - 60 * SEC
        for d in range(LEVELS):
            for _ in range(ORDERS):
                self.add(0, MIDDLE - d, self.size())
                self.add(1, MIDDLE + 1 + d, self.size())
        self.ts = OPEN
        self.message(b"S", b"Q", 0)
        step = 2 * (CLOSE - OPEN) // STEPS
        buyers = self.random() < 0.5
        while True:
            self.ts += 1 + self.number(step)
            if self.ts >= CLOSE:
                break
            if self.random() < NEWS / STEPS:  # everything at the first prices of one side goes at once
                buyers = self.random() < 0.5
                for _ in range(1 + self.number(3)):
                    self.trade(int(buyers), 10**6)
            k, side = self.random(), self.number(2)
            if k < 0.45:
                gap = self.best(1) - self.best(0)
                # An empty price between bid and ask is taken by one side or the other, mostly the way trades went.
                if gap > 1 and self.random() < 0.6:
                    side = int((self.random() < 0.6) != buyers)
                    price = self.best(side) + (-1 if side else 1)
                else:
                    price = self.level(side)
                self.add(side, price, self.size())
            elif k < 0.965:
                self.cancel(side)
            else:
                if self.random() < 0.1:
                    buyers = not buyers
                self.trade(int(buyers), self.size() * (1 + self.number(6)))
        self.ts = CLOSE
        self.message(b"S", b"M", 0)
        self.ts = 20 * 3600 * SEC
        self.message(b"S", b"C", 0)
        return bytes(self.out)


def sample_file(path: str | os.PathLike, seed: int = 1) -> Path:
    """Write a made-up day of one stock, MADEUP, as a file of NASDAQ TotalView-ITCH 5.0."""
    path = Path(path)
    path.write_bytes(_Market(seed).day())
    return path


def sample_day(seed: int = 1) -> Day:
    """A made-up day of one stock, the same one for the same seed. It went through the same reader as a real file."""
    with tempfile.TemporaryDirectory(prefix="itchbook-") as tmp:
        return read(sample_file(Path(tmp) / "made_up.itch", seed), SYMBOL)
