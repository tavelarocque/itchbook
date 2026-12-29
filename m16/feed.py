"""Bitstamp's order stream, read back, and the book that it makes.

`check` starts from one whole book, applies the stream and compares with the next whole book, order by order:

    python m16/feed.py DIR/usdtusd
"""

from __future__ import annotations

import gzip
import json
import sys
import zlib
from collections import Counter
from collections.abc import Iterator
from pathlib import Path


def rows(folder: str | Path) -> Iterator[dict]:
    """Everything that was recorded, in the order in which it came. A file that broke off gives what it has, and then a
    gap, because nobody knows what is missing."""
    for file in sorted(Path(folder).glob("*.jsonl.gz")):
        with gzip.open(file, "rt") as f:
            try:
                for line in f:
                    if line.endswith("\n"):
                        yield json.loads(line)
            except (EOFError, zlib.error):
                yield {"gap": f"{file.name} breaks off"}


def is_order(row: dict) -> bool:
    return "m" in row and row["m"]["event"].startswith("order_")


def picture(book: dict) -> dict[int, tuple]:
    """id -> (0 to buy or 1 to sell, price, amount), numbers as exact text without zeros at the end."""
    return {int(i): (s, plain(p), plain(a)) for s, k in ((0, "bids"), (1, "asks")) for p, a, i in book[k]}


def plain(x: str) -> str:
    return x.rstrip("0").rstrip(".") if "." in x else x


class Stretch:
    """What lies between two whole books: the first one with every later event applied up to the time of the second."""

    def __init__(self, book: dict, before: list[dict]):
        self.start = int(book["microtimestamp"])
        self.orders = picture(book)
        for m in before:  # the stream was running already when the book was asked for
            self.apply(m)

    def apply(self, m: dict) -> None:
        d = m["data"]
        if int(d["microtimestamp"]) <= self.start:
            return
        if m["event"] == "order_deleted" or plain(d["amount_str"]) == "0":
            self.orders.pop(d["id"], None)
        else:
            self.orders[d["id"]] = (d["order_type"], plain(d["price_str"]), plain(d["amount_str"]))


def check(folder: str | Path) -> Counter:
    """Counts: events, breaks in the chain of numbers, books compared, orders compared and orders that differ."""
    n: Counter = Counter()
    recent: list[dict] = []  # events since the last whole book
    chain, now = None, None
    for r in rows(folder):
        if "gap" in r:
            n["gaps"] += 1
            chain, now, recent = None, None, []
        elif is_order(r):
            m = r["m"]
            n["events"] += 1
            if chain is not None and m["pre_event_id"] != chain:
                n["breaks"] += 1
            chain = m["event_id"]
            recent.append(m)
        elif "book" in r:
            if chain is None and now is None and not recent:
                n["books before any event"] += 1  # such a one cannot start a stretch: the stream may not be running yet
            book = r["book"]
            at = int(book["microtimestamp"])
            if now is not None:
                for m in recent:
                    if int(m["data"]["microtimestamp"]) <= at:
                        now.apply(m)
                want = picture(book)
                n["books"] += 1
                n["orders"] += len(want)
                n["different"] += sum(now.orders.get(i) != want.get(i) for i in now.orders.keys() | want.keys())
            recent = [m for m in recent if int(m["data"]["microtimestamp"]) > at]
            now = Stretch(book, [])
        elif "m" in r:
            n["trades"] += 1
    return n


if __name__ == "__main__":
    for folder in sys.argv[1:]:
        c = check(folder)
        print(
            folder,
            ", ".join(f"{k} {c[k]:,}" for k in ("events", "trades", "gaps", "breaks", "books", "orders", "different")),
        )
