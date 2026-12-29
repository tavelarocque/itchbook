"""The lines at every price, order by order, from what `record.mjs` wrote down.

`Lines(DIR)` gives one step after the other, each a tuple:

    ("start", ts, orders)                               the whole book: [(side, price, id, amount)], first in line first
    ("join", ts, side, price, id, amount, there, best)  an order gets in line behind `there`; best: at the best price
    ("trade", ts, side, price, id, amount, there, best)  so much of a waiting order traded, `there` stood there before
    ("leave", ts, side, price, id, amount, there, best)  it was withdrawn
    ("lost", ts)                                        nothing is known until the next start

Side is 0 to buy and 1 to sell. Prices and amounts are whole numbers of the pair's smallest steps, ts is the exchange's
own time in microseconds.

Three things about this stream have to be right:

- An order that trades at once is also "created", at its limit, before its trades. It never stood in line. It is kept
  in hand until its price no longer reaches the other side, and only what is left then joins.
- `amount_traded` is what this one event traded, not what the order has traded so far. An order that goes with
  nothing traded was withdrawn.
- An order to buy for so many dollars is created with an amount of zero, because nobody knows yet how much that is.

A line is in the order of joining, as the stream tells it. The whole books list the orders at a price by their numbers.
That is nearly the same: of two orders sent at once the one with the higher number can come first.
"""

from __future__ import annotations

import gzip
import heapq
import json
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

HOUR = 3600 * 10**6
# Digits after the point of an amount and of a price: https://www.bitstamp.net/api/v2/trading-pairs-info/
DIGITS = {
    "btcusd": (8, 2),
    "ethusd": (6, 2),
    "usdtusd": (5, 5),
    "usdcusd": (5, 5),
    "wlfiusd": (2, 5),
    "pepeusd": (1, 8),
    "shibusd": (0, 8),
    "bonkusd": (0, 8),
}


def whole(x: str, digits: int) -> int:
    a, _, b = x.partition(".")
    b = b.rstrip("0")
    if len(b) > digits:
        raise ValueError(f"{x} has more than {digits} digits after the point")
    return int(a + b.ljust(digits, "0"))


def lines_of(file: Path) -> Iterator[str]:
    """The lines of one file. If it broke off, what it has and then a gap: nobody knows what is missing."""
    with gzip.open(file, "rt") as f:
        try:
            for line in f:
                if line.endswith("\n"):
                    yield line
        except (EOFError, zlib.error):
            yield json.dumps({"gap": f"{file.name} breaks off"})


class Lines:
    def __init__(self, folder: str | Path, digits: tuple[int, int] | None = None):
        self.files = sorted(Path(folder).glob("*.jsonl.gz"))
        self.amount_digits, self.price_digits = digits or DIGITS[Path(folder).name]
        self.n: Counter = Counter()
        self.bad: set[int] = set()  # hours since 1970 in which something was missing or wrong
        self.books: Counter = Counter()  # hour -> whole books that the lines were compared with
        self.orders: dict[int, list] = {}  # id -> [side, price, amount], in the order of joining
        self.size: tuple[dict, dict] = ({}, {})  # price -> amount there
        self.line: tuple[dict, dict] = ({}, {})  # price -> the numbers of the orders there, the first in line first
        self.heap: tuple[list, list] = ([], [])
        self.hand: dict[int, list] = {}
        self.known = False
        self.ts = 0
        self.taken = 0  # in this moment, by orders that came to trade, less what waiting orders gave

    # ---- the book ----------------------------------------------------------------------------
    def best(self, side: int) -> int | None:
        heap, size = self.heap[side], self.size[side]
        while heap and (heap[0] if side else -heap[0]) not in size:
            heapq.heappop(heap)
        return None if not heap else heap[0] if side else -heap[0]

    def reaches(self, side: int, price: int) -> bool:
        other = self.best(1 - side)
        return other is not None and (price <= other if side else price >= other)

    def join(self, i: int, side: int, price: int, amount: int) -> tuple:
        there, best = self.size[side].get(price, 0), price == self.best(side)
        if not there:
            heapq.heappush(self.heap[side], price if side else -price)
        self.orders[i] = [side, price, amount]
        self.size[side][price] = there + amount
        self.line[side].setdefault(price, {})[i] = True
        return "join", self.ts, side, price, i, amount, there, best

    def take(self, what: str, i: int, amount: int) -> tuple:
        side, price, left = o = self.orders[i]
        there, best = self.size[side][price], price == self.best(side)
        line = self.line[side][price]
        if what == "trade":
            first, lowest = next(iter(line)) == i, min(line) == i
            self.n["trades with the first in line"] += first
            self.n["trades with somebody else"] += not first
            if first != lowest:
                self.n["of these the lowest number" if lowest else "trades with the first, not the lowest number"] += 1
        o[2] = left - amount
        if not o[2]:
            del self.orders[i], line[i]
        if there == amount:
            del self.size[side][price], self.line[side][price]
        else:
            self.size[side][price] = there - amount
        return what, self.ts, side, price, i, amount, there, best

    def begin(self, book: list) -> tuple:
        self.orders, self.size, self.line, self.heap, self.hand = {}, ({}, {}), ({}, {}), ([], []), {}
        for side, price, i, amount in book:
            self.join(i, side, price, amount)
        self.known = True
        return "start", self.ts, book

    def compare(self, book: list) -> bool:
        """The same orders with the same amounts at every price? The order in line cannot be compared: see above."""
        ours, theirs = defaultdict(list), defaultdict(list)
        for i, (side, price, amount) in self.orders.items():
            ours[side, price].append((i, amount))
        for side, price, i, amount in book:
            theirs[side, price].append((i, amount))
        wrong = [k for k in ours.keys() | theirs.keys() if sorted(ours.get(k, ())) != sorted(theirs.get(k, ()))]
        self.n["lines in another order than by number"] += sum(
            ours.get(k) != q and k not in wrong for k, q in theirs.items()
        )
        self.n["books"] += 1
        self.n["orders in books"] += len(book)
        self.n["lines in books with two or more"] += sum(len(q) > 1 for q in theirs.values())
        self.n["lines that differ"] += len(wrong)
        return not wrong

    # ---- the stream --------------------------------------------------------------------------
    def lose(self, ts: int) -> Iterator[tuple]:
        self.lost_from = self.ts if self.known else getattr(self, "lost_from", ts)
        self.hand, self.taken = {}, 0
        if self.known:
            self.known = False
            yield "lost", self.ts

    def whole_books(self) -> list[dict[int, list]]:
        """For every connection, the time of each whole book in it and the book."""
        out: list[dict] = [{}]
        for file in self.files:
            for line in lines_of(file):
                if '"gap":' in line[:40]:
                    out.append({})
                elif '"book":' in line[:40]:
                    b = json.loads(line)["book"]
                    out[-1][int(b["microtimestamp"])] = [
                        (side, whole(p, self.price_digits), int(i), whole(a, self.amount_digits))
                        for side, k in ((0, "bids"), (1, "asks"))
                        for p, a, i in b[k]
                    ]
        return out

    def __iter__(self) -> Iterator[tuple]:
        books = iter(self.whole_books())
        ahead = sorted(next(books).items())
        chain, seen = None, False  # the last number of the chain, and whether this connection gave an event yet
        for file in self.files:
            for line in lines_of(file):
                if '"book":' in line[:40]:
                    continue
                row = json.loads(line)
                if "gap" in row:
                    self.n["gaps"] += 1
                    yield from self.lose(self.ts)
                    ahead, chain, seen = sorted(next(books).items()), None, False
                    continue
                m = row["m"]
                if m["event"] == "trade":
                    self.n["trades"] += 1
                    continue
                self.n["events"] += 1
                if chain is not None and m["pre_event_id"] != chain:
                    self.n["breaks"] += 1
                    yield from self.lose(self.ts)
                chain = m["event_id"]
                ts = int(m["data"]["microtimestamp"])
                if ts < self.ts:
                    self.n["time goes back"] += 1
                    ts = self.ts
                if ts > self.ts:
                    yield from self.moment()
                    while ahead and ahead[0][0] < ts:
                        at, book = ahead.pop(0)
                        if at < self.ts or not seen:
                            continue  # from before the stream was running
                        yield from self.whole_book(at, book)
                self.ts, seen = ts, True
                if self.known:
                    yield from self.event(m["event"], m["data"])
        yield from self.moment()
        for at, book in ahead:
            if at >= self.ts and seen:
                yield from self.whole_book(at, book)
        self.bad.update(range(self.ts // HOUR, self.ts // HOUR + 1))  # the last hour is not over

    def whole_book(self, at: int, book: list) -> Iterator[tuple]:
        hour = at // HOUR
        if self.known:
            self.books[hour] += 1
            if self.compare(book):
                return
            yield from self.lose(at)
        first = getattr(self, "lost_from", None)
        # From where nothing was known until now; at the very start, everything before.
        self.bad.update(range((first if first else at) // HOUR, hour + 1))
        self.ts = at
        yield self.begin(book)

    def event(self, what: str, d: dict) -> Iterator[tuple]:
        i, left = d["id"], whole(d["amount_str"], self.amount_digits)
        if what == "order_created":
            side, price = d["order_type"], whole(d["price_str"], self.price_digits)
            if i in self.orders or i in self.hand:
                self.n["created twice"] += 1
            elif self.reaches(side, price):
                self.hand[i] = [side, price, left]
                self.n["came to trade"] += 1
            else:
                yield self.join(i, side, price, left)
            return
        traded = whole(d["amount_traded"], self.amount_digits)
        gone = what == "order_deleted"
        mine = self.hand.get(i) or self.orders.get(i)
        if mine is None:
            self.n["about unknown orders"] += 1
            return
        # What an order had is what traded, what was withdrawn and what stays.
        stays = 0 if gone else left
        withdrawn = mine[2] - traded - stays
        for_dollars = i in self.hand and not mine[2]
        if not for_dollars and (withdrawn < 0 or (gone and withdrawn != left) or (withdrawn and not gone)):
            self.n["amounts that do not add up"] += 1
        if i in self.hand:
            self.taken += traded
            mine[2] = stays
            if gone:
                del self.hand[i]
        else:
            if whole(d["price_str"], self.price_digits) != mine[1]:
                self.n["price of a waiting order changed"] += 1
            if traded:
                self.taken -= traded
                yield self.take("trade", i, min(traded, mine[2]))
            if withdrawn > 0:
                yield self.take("leave", i, withdrawn)
        for k, (side, price, amount) in list(self.hand.items()):
            if not self.reaches(side, price):
                del self.hand[k]
                self.n["joined after trading"] += 1
                yield self.join(k, side, price, amount)

    def moment(self) -> Iterator[tuple]:
        """A moment is over. Whoever is still in hand has to stand somewhere."""
        for k, (side, price, amount) in list(self.hand.items()):
            if amount:
                self.n["stand across the other side"] += 1
                yield self.join(k, side, price, amount)
        self.hand = {}
        self.n["moments in which the two sides of the trades differ"] += self.taken != 0
        self.taken = 0

    def good(self) -> set[int]:
        """The hours that count, once all steps were taken: whole, and matched by every whole book in them."""
        return {h for h in self.books if h not in self.bad}


if __name__ == "__main__":
    import sys

    for folder in sys.argv[1:]:
        x = Lines(folder)
        steps = Counter(s[0] for s in x)
        print(folder, dict(steps), dict(x.n), "good hours", len(x.good()))
