"""Tests for M16: made-up streams with a known answer, a second, slow count from the trade messages, and, where there
are recordings of Bitcoin or Ether (M16_TRY=DIR:DIR), the same on real streams. No pair of the study is opened here.

    M16_TRY=.../btcusd:.../ethusd pytest m16/test_m16.py
"""

from __future__ import annotations

import gzip
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study
from itchsim import SEC, Day, Sim
from line import HOUR, Lines, lines_of

T0 = 1_798_588_800 * 10**6  # 30 December 2026, 0:00 UTC
DIGITS = (2, 2)
REAL = [Path(p) for p in os.environ.get("M16_TRY", "").split(":") if p]
assert not {p.name for p in REAL} & set(study.PAIRS)


class Made:
    """A made-up pair in Bitstamp's own words. It keeps its lines in plain lists, so it knows the answer."""

    def __init__(self, folder: Path, seed: int, law: str = "even"):
        self.r, self.law, self.folder = random.Random(seed), law, folder
        self.rows: list[dict] = []
        self.lines: tuple[dict, dict] = ({}, {})  # price -> [[id, amount], ...]
        self.ts, self.id, self.k = T0 - 600 * 10**6, 100, 0
        for p in range(10):
            for _ in range(6):
                self.join(0, 1000 - p, self.r.randint(1, 900))
                self.join(1, 1001 + p, self.r.randint(1, 900))

    def say(self, what, i, side, price, left, traded, first) -> None:
        d = {"id": i, "order_type": side, "microtimestamp": str(self.ts), "price_str": f"{price / 100:.2f}",
             "amount_str": f"{left / 100:.2f}", "amount_traded": f"{traded / 100:.2f}",
             "amount_at_create": f"{first / 100:.2f}"}  # fmt: skip
        m = {"event": f"order_{what}", "data": d, "pre_event_id": f"e{self.k}", "event_id": f"e{self.k + 1}"}
        self.k += 1
        self.rows.append({"at": self.ts // 1000, "m": m})

    def best(self, side):
        return min(self.lines[1]) if side else max(self.lines[0])

    def join(self, side, price, n) -> int:
        self.id += 1
        self.say("created", self.id, side, price, n, 0, n)
        self.lines[side].setdefault(price, []).append([self.id, n])
        return self.id

    def drop(self, side, price, i) -> None:
        del self.lines[side][price][i]
        if not self.lines[side][price]:
            del self.lines[side][price]

    def leave(self, side, price, i) -> None:
        k, n = self.lines[side][price][i]
        self.say("deleted", k, side, price, n, 0, n)
        self.drop(side, price, i)

    def trade(self, side, n, limit) -> None:
        """Somebody comes with an order for n that trades with the lines of `side` up to `limit`. The rest joins."""
        self.id += 1
        me, first = self.id, n
        self.say("created", me, 1 - side, limit, n, 0, first)
        while n and (self.best(side) <= limit if side else self.best(side) >= limit):
            price = self.best(side)
            line = self.lines[side][price]
            got = min(n, line[0][1])
            n -= got
            line[0][1] -= got
            t = {"microtimestamp": str(self.ts), "type": 1 - side, "amount_str": f"{got / 100:.2f}",
                 "price_str": f"{price / 100:.2f}", "buy_order_id": line[0][0] if side == 0 else me,
                 "sell_order_id": me if side == 0 else line[0][0]}  # fmt: skip
            self.rows.append({"at": self.ts // 1000, "m": {"event": "trade", "data": t}})
            self.say("changed" if n else "deleted", me, 1 - side, price, n, got, first)
            self.say("changed" if line[0][1] else "deleted", line[0][0], side, price, line[0][1], got, 0)
            if not line[0][1]:
                self.drop(side, price, 0)
        if n and self.r.random() < 0.3:  # it wanted all or nothing more
            self.say("deleted", me, 1 - side, limit, n, 0, first)
        elif n:
            self.lines[1 - side].setdefault(limit, []).append([me, n])

    def for_dollars(self, side) -> None:
        """An order for so many dollars: nobody knows its amount before it has traded. It takes from two lines."""
        self.id += 1
        me, first = self.id, 0
        self.say("created", me, 1 - side, 10**9, 0, 0, 0)
        for _ in range(self.r.randint(1, 3)):
            price = self.best(side)
            line = self.lines[side][price]
            got = line[0][1] if self.r.random() < 0.7 else self.r.randint(1, line[0][1])
            line[0][1] -= got
            first += got
            t = {"microtimestamp": str(self.ts), "type": 1 - side, "amount_str": f"{got / 100:.2f}",
                 "price_str": f"{price / 100:.2f}", "buy_order_id": line[0][0] if side == 0 else me,
                 "sell_order_id": me if side == 0 else line[0][0]}  # fmt: skip
            self.rows.append({"at": self.ts // 1000, "m": {"event": "trade", "data": t}})
            self.say("changed", me, 1 - side, price, 0, got, first)
            self.say("changed" if line[0][1] else "deleted", line[0][0], side, price, line[0][1], got, 0)
            if line[0][1]:
                break
            self.drop(side, price, 0)
        self.say("deleted", me, 1 - side, price, 0, 0, first)

    def refused(self, side) -> None:
        """An order that must not trade, but would: created and gone in the same moment."""
        self.id += 1
        price = self.best(1 - side)
        self.say("created", self.id, side, price, 50, 0, 50)
        self.say("deleted", self.id, side, price, 50, 0, 50)

    def book(self) -> dict:
        def rows(side):
            for p in sorted(self.lines[side], reverse=not side):
                yield from ([f"{p / 100:.2f}", f"{n / 100:.2f}", str(i)] for i, n in self.lines[side][p])

        return {"microtimestamp": str(self.ts), "bids": list(rows(0)), "asks": list(rows(1))}

    def ask_book(self) -> None:
        self.rows.append({"at": self.ts // 1000 + 200, "book": self.book()})

    def pick(self, line) -> int:
        k = len(line)
        return {"even": self.r.randrange(k), "back": k - 1, "front": 0}[self.law]

    def go(self, hours: float, step: int = 1_000_000) -> Made:
        """Time runs on, a whole book every ten minutes."""
        end, asked = self.ts + int(hours * HOUR), self.ts
        while self.ts < end:
            self.ts += self.r.randint(1, step // 1000) * 1000
            if self.ts - asked > 600 * 10**6:
                self.ask_book()
                asked = self.ts
                self.ts += 1000
            side = self.r.randrange(2)
            near = self.best(side) + (1 if side else -1) * min(int(self.r.expovariate(1.0)), 5)
            line = self.lines[side].get(near, [])
            x = self.r.random()
            if x < 0.47 or len(self.lines[side]) < 4:
                inside = self.best(1) - self.best(0) > 1 and self.r.random() < 0.7
                self.join(side, self.best(side) + (-1 if side else 1) if inside else near, self.r.randint(1, 900))
            elif x < 0.95:
                if len(line) > self.r.randrange(16):
                    self.leave(side, near, self.pick(line))
            elif x < 0.955:
                self.refused(side)
            elif x < 0.96 and side:  # one can only spend dollars
                self.for_dollars(side)
            else:
                n, deep = self.r.randint(1, 4000), self.r.randrange(2)
                self.trade(side, n, self.best(side) + (deep if side else -deep))
        return self

    def write(self) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        files = defaultdict(list)
        for r in self.rows:
            files[r["at"] // 3_600_000].append(json.dumps(r, separators=(",", ":")) + "\n")
        for h, rows in files.items():
            with gzip.open(self.folder / f"{h}-01.jsonl.gz", "wt") as f:
                f.writelines(rows)
        return self.folder


def read(folder: Path, digits=DIGITS) -> tuple[Lines, list[tuple], study.Who]:
    keep = study.Lines
    study.Lines = lambda f: Lines(f, digits)
    try:
        return study.steps_of(folder)
    finally:
        study.Lines = keep


# ---- the slow count ------------------------------------------------------------------------------
def slowly(folder: Path) -> dict[int, np.ndarray]:
    """The first number again, without line.py. The lines are plain lists. Who traded is taken from the trade messages
    and not from the order's own events, and for every withdrawal the whole line is walked from its front."""
    parts: list[list[dict]] = [[]]  # between two gaps
    for file in sorted(folder.glob("*.gz")):
        with gzip.open(file, "rt") as f:
            try:
                for x in f:
                    if x.endswith("\n"):
                        row = json.loads(x)
                        if "gap" in row:
                            parts.append([])
                        else:
                            parts[-1].append(row)
            except EOFError:
                parts.append([])
    out = defaultdict(lambda: np.zeros((20, 4)))
    for rows in parts:
        if any("book" in r for r in rows) and any("m" in r for r in rows):
            walk(rows, out)
    return out


def walk(rows: list[dict], out: dict[int, np.ndarray]) -> None:
    exact = lambda x: round(float(x) * 10**9)  # noqa: E731
    traded = defaultdict(int)  # (moment, id) -> amount
    for r in rows:
        if "m" in r and r["m"]["event"] == "trade":
            d = r["m"]["data"]
            for who in ("buy_order_id", "sell_order_id"):
                traded[d["microtimestamp"], d[who]] += exact(d["amount_str"])
    events = [r["m"] for r in rows if "m" in r and r["m"]["event"] != "trade"]
    first = int(events[0]["data"]["microtimestamp"])
    book = next((r["book"] for r in rows if "book" in r and int(r["book"]["microtimestamp"]) >= first), None)
    if book is None:
        return
    lines: tuple = (defaultdict(list), defaultdict(list))  # price -> [[id, amount, watched], ...]
    for side, k in ((0, "bids"), (1, "asks")):
        for p, a, i in book[k]:
            lines[side][float(p)].append([int(i), exact(a), False])
    where = {o[0]: (side, p) for side in (0, 1) for p, q in lines[side].items() for o in q}
    tops: list = [None, None]

    def best(side):
        if tops[side] is None:
            there = [p for p, q in lines[side].items() if q]
            tops[side] = min(there) if side else max(there)
        return tops[side]

    moments: list[list] = []
    for m in events:
        if int(m["data"]["microtimestamp"]) > int(book["microtimestamp"]):
            if not moments or moments[-1][0]["data"]["microtimestamp"] != m["data"]["microtimestamp"]:
                moments.append([])
            moments[-1].append(m)
    for moment in moments:
        ts = moment[0]["data"]["microtimestamp"]
        came = {}  # to trade, in this moment
        for m in moment:
            d, i = m["data"], m["data"]["id"]
            if m["event"] == "order_created":
                side, p, a = d["order_type"], float(d["price_str"]), exact(d["amount_str"])
                if (p <= best(0)) if side else (p >= best(1)):
                    came[i] = (side, p, a)
                    continue
                q = lines[side][p]
                q.append([i, a, bool(q) and p == best(side)])
                where[i], tops[side] = (side, p), None
            elif came.get(i):
                if m["event"] == "order_deleted":
                    came[i] = None
            elif i in where:
                side, p = where[i]
                q = lines[side][p]
                k = next(k for k, o in enumerate(q) if o[0] == i)
                if m["event"] == "order_deleted" and (ts, i) not in traded:
                    n, everybody, before = q[k][1], sum(o[1] for o in q), 0
                    for j, o in enumerate(q):
                        if o[2] and j != k:
                            others = everybody - o[1]
                            b = out[int(ts) // HOUR][min(int(20 * before / others), 19)]
                            b += (n, n * (k < j), n * before / others, 1)
                        before += o[1]
                if m["event"] == "order_deleted":
                    del q[k], where[i]
                else:
                    q[k][1] = exact(d["amount_str"])
                tops[side] = None
            # Whoever came to trade and has something left joins as soon as nobody is left to trade with.
            for j, x in list(came.items()):
                if x and not ((x[1] <= best(0)) if x[0] else (x[1] >= best(1))):
                    left = x[2] - traded[ts, j]
                    q = lines[x[0]][x[1]]
                    q.append([j, left, bool(q) and x[1] == best(x[0])])
                    where[j], tops[x[0]], came[j] = (x[0], x[1]), None, None


def same_count(folder: Path, digits=DIGITS) -> int:
    _, _, who = read(folder, digits)
    slow = slowly(folder)
    unit = 10 ** (9 - digits[0])
    assert slow.keys() == who.hours.keys()
    for h in slow:
        fast = who.hours[h] * (unit, unit, unit, 1)
        # An amount that falls on the edge between two bins may go either way in floating point.
        assert abs(fast.sum(axis=0) - slow[h].sum(axis=0)).max() <= 1e-9 * slow[h].sum()
        assert abs(fast - slow[h]).sum() <= 1e-3 * slow[h].sum()
    return int(sum(x[:, 3].sum() for x in slow.values()))


# ---- the tests -----------------------------------------------------------------------------------
@pytest.mark.parametrize("seed", range(4))
def test_made_up_lines_are_read_back(tmp_path, seed):
    made = Made(tmp_path / "x", seed)
    made.ts += 1000
    made.ask_book()
    lines, _, _ = read(made.go(1.5).write())
    assert lines.n["books"] >= 7 and lines.n["lines that differ"] == 0
    assert lines.n["trades with the first in line"] > 100 and lines.n["trades with somebody else"] == 0
    assert any(r["m"]["data"]["price_str"] == "10000000.00" for r in made.rows if "m" in r)
    assert lines.n["stand across the other side"] == 0
    assert lines.n["joined after trading"] > 5 and lines.n["came to trade"] > 100
    for odd in ("breaks", "gaps", "time goes back", "about unknown orders", "amounts that do not add up",
                "created twice", "moments in which the two sides of the trades differ"):  # fmt: skip
        assert lines.n[odd] == 0, odd
    end = {(s, p): [tuple(o) for o in q] for s in (0, 1) for p, q in made.lines[s].items()}
    ours = defaultdict(list)
    for i, (s, p, n) in lines.orders.items():
        ours[s, p].append((i, n))
    assert ours == end


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("law", ["even", "back"])
def test_the_slow_count_agrees(tmp_path, seed, law):
    made = Made(tmp_path / "x", seed, law)
    made.ts += 1000
    made.ask_book()
    assert same_count(made.go(1).write()) > 300


def middle(who: study.Who) -> np.ndarray:
    return who.total(list(who.hours))[study.MIDDLE].sum(axis=0)


def test_the_answer_is_known(tmp_path):
    got = {}
    for law in ("even", "back", "front"):
        made = Made(tmp_path / law, 1, law)
        made.ts += 1000
        made.ask_book()
        w, a, e, n = middle(read(made.go(12, 400_000).write())[2])
        assert n > 1000
        got[law] = a / w, e / w
    # Whoever leaves is drawn by head, not by amount, and that comes to the same on average.
    assert abs(got["even"][0] - 0.5) < 0.05
    assert got["back"][0] == 0 and got["front"][0] == 1
    assert all(abs(e - 0.5) < 0.02 for _, e in got.values())


def test_the_edges_of_the_middle(tmp_path):
    """Four orders of the same size, the third watched: one ahead of three others is 1/3, two of four are 1/2."""
    who = study.Who()
    who.step(("start", 0, [(0, 10, 1, 100)]))
    who.step(("join", 1, 0, 10, 2, 100, 100, True))  # watched: 100 ahead
    who.step(("join", 2, 0, 10, 3, 100, 200, False))  # not at the best price, not watched
    who.step(("leave", 3, 0, 10, 3, 60, 300, True))  # a part of it: 100 of 200 stood ahead, so r = 1/2
    who.step(("trade", 4, 0, 10, 1, 40, 240, True))  # 60 ahead, 40 behind
    who.step(("leave", 5, 0, 10, 1, 30, 200, True))  # r = 0.6, and it stood ahead
    bins = who.hours[0]
    assert bins[10].tolist() == [60, 0, 30, 1] and bins[12].tolist() == [30, 30, 18, 1] and bins[:, 3].sum() == 2


def test_an_order_for_dollars_never_stands(tmp_path):
    """Nobody ever saw one go a moment after its last trade. If it happens, it must not become the best price."""
    made = Made(tmp_path / "x", 4)
    made.ts += 1000
    made.ask_book()
    made.ts += 1000
    made.for_dollars(1)
    made.rows[-1]["m"]["data"]["microtimestamp"] = str(made.ts + 1000)
    made.ts += 2000
    made.ask_book()
    made.ts += 1000
    made.join(0, 5, 1)
    lines, _, _ = read(made.write())
    assert lines.n["books"] == 1 and lines.n["lines that differ"] == 0 and lines.best(0) < 10**4


def test_who_is_served(tmp_path):
    made = Made(tmp_path / "x", 2)
    made.ts += 1000
    made.ask_book()
    made.go(0.01)
    line = next(q for q in made.lines[0].values() if len(q) > 2)
    price = next(p for p, q in made.lines[0].items() if q is line)
    for p in [p for p in made.lines[0] if p > price]:
        while p in made.lines[0]:
            made.leave(0, p, 0)
    line.insert(0, line.pop())  # the last one comes first
    made.ts += 1000
    made.trade(0, line[0][1], price)
    made.ts += 1000
    made.ask_book()
    made.ts += 1000
    made.join(0, 5, 1)
    lines, _, _ = read(made.write())
    assert lines.n["trades with somebody else"] == 1 and lines.n["lines that differ"] == 0


def test_which_hours_count(tmp_path):
    def hours(change) -> set[int]:
        made = Made(tmp_path / change.__name__, 3)
        made.ts += 1000
        made.ask_book()
        made.go(4 + 1 / 4)
        change(made)
        return {h - T0 // HOUR for h in read(made.write())[0].good()}

    def at(made, hour):  # the first event half an hour into this hour
        return next(k for k, r in enumerate(made.rows) if "m" in r and r["m"]["event"] != "trade"
                    and r["at"] * 1000 > T0 + (hour + 0.5) * HOUR)  # fmt: skip

    def nothing(made):
        pass

    def a_gap(made):
        k = at(made, 1)
        made.rows.insert(k, {"at": made.rows[k]["at"], "gap": "closed 1006"})

    def a_lost_message(made):
        del made.rows[at(made, 2)]

    def a_lost_message_that_changes_nothing(made):  # both words about an order that came and went at once
        k = at(made, 2)
        while (made.rows[k].get("m", {}).get("event"), made.rows[k + 1].get("m", {}).get("event")) != (
            "order_created",
            "order_deleted",
        ) or made.rows[k]["m"]["data"]["id"] != made.rows[k + 1]["m"]["data"]["id"]:
            k += 1  # fmt: skip
        del made.rows[k : k + 2]

    def a_wrong_book(made):
        k = next(k for k, r in enumerate(made.rows) if "book" in r and r["at"] * 1000 > T0 + 1.2 * HOUR)
        made.rows[k]["book"]["bids"][0][1] = "9.99"

    def two_in_the_wrong_order(made):
        k = next(k for k, r in enumerate(made.rows) if "book" in r and r["at"] * 1000 > T0 + 2.2 * HOUR)
        b = made.rows[k]["book"]["bids"]
        j = next(j for j in range(len(b)) if b[j][0] == b[j + 1][0])
        b[j], b[j + 1] = b[j + 1], b[j]

    def no_book_for_an_hour(made):
        made.rows = [r for r in made.rows if "m" in r or not 0 <= r["at"] * 1000 - T0 < HOUR]

    def a_gap_over_the_hour(made):
        a, b = T0 + 0.95 * HOUR, T0 + 1.05 * HOUR
        k = next(k for k, r in enumerate(made.rows) if r["at"] * 1000 > a)
        made.rows = made.rows[:k] + [{"at": int(b // 1000), "gap": "silence"}] + [
            r for r in made.rows if r["at"] * 1000 > b]  # fmt: skip

    assert hours(nothing) == {0, 1, 2, 3}  # not the one before midnight, and not the last, which is not over
    assert hours(a_gap) == {0, 2, 3}
    assert hours(a_lost_message) == {0, 1, 3}
    assert hours(a_lost_message_that_changes_nothing) == {0, 1, 3}
    assert hours(a_wrong_book) == {0, 2, 3}
    assert hours(two_in_the_wrong_order) == {0, 1, 2, 3}  # the books list by number, which is not quite the line
    assert hours(no_book_for_an_hour) == {1, 2, 3}
    assert hours(a_gap_over_the_hour) == {2, 3}


def test_a_file_that_breaks_off(tmp_path):
    folder = Made(tmp_path / "x", 1).go(0.5).write()
    file = max(folder.glob("*.gz"))
    whole = list(lines_of(file))
    file.write_bytes(file.read_bytes()[:-5000])
    part = list(lines_of(file))
    assert 1 < len(part) < len(whole) and part[:-1] == whole[: len(part) - 1] and "breaks off" in part[-1]


def test_two_stretches(tmp_path):
    made = Made(tmp_path / "x", 6)
    made.ts += 1000
    made.ask_book()
    made.go(4.3)
    k = next(k for k, r in enumerate(made.rows) if r["at"] * 1000 > T0 + 1.5 * HOUR)
    made.rows.insert(k, {"at": made.rows[k]["at"], "gap": "closed 1006"})
    lines, steps, _ = read(made.write())
    cuts = study.cuts(lines, steps, lines.good())
    assert [((c.start - T0) // HOUR, (c.end - T0) // HOUR) for c in cuts] == [(0, 1), (2, 4)]
    for c in cuts:
        when = [r[0] & (1 << 48) - 1 for r in c.rows]
        assert (c.start - T0) * 1000 == when[0] and max(when) < (c.end - T0) * 1000
        assert when[-1] > (c.end - T0) * 1000 - 60 * SEC
    assert look(made.folder, lines, cuts) >= 30


def books_in_the_simulator(folder: Path, digits=DIGITS, hours=None) -> int:
    """At the time of every whole book, M12's simulator has to show the same amounts at the first ten prices."""
    lines, steps, _ = read(folder, digits)
    if hours is None:
        hours = lines.good()
    elif not hours:  # a recording of less than an hour: from its first whole book on
        _, first, orders = steps[0]
        steps = steps[1 : next((k for k, s in enumerate(steps) if s[0] == "lost"), len(steps))]
        c = study.Cut(lines, first, steps[-1][1])
        c.begin(orders)
        for s in steps:
            c.step(s)
        return look(folder, lines, [c])
    return look(folder, lines, study.cuts(lines, steps, hours))


def look(folder: Path, lines: Lines, cuts: list[study.Cut]) -> int:
    seen = 0
    for c in cuts:
        file = folder.parent / "one.ev"
        c.write(file)
        sim = Sim(Day(file))
        for at, book in sorted(x for b in lines.whole_books() for x in b.items()):
            if not c.start < at < c.end:
                continue
            sim.run((at - c.midnight) * 1000)
            for side in (0, 1):
                want = defaultdict(int)
                for s, p, _, n in book:
                    if s == side:
                        want[p * 100] += -(-n // c.unit)
                assert sim.depth("BS"[side]) == sorted(want.items(), reverse=not side)[:10]
                seen += 1
    return seen


def test_the_simulator_sees_the_same_book(tmp_path):
    made = Made(tmp_path / "x", 5)
    made.ts += 1000
    made.ask_book()
    assert books_in_the_simulator(made.go(3.5).write()) >= 30


def test_a_backtest_by_hand(tmp_path, monkeypatch):
    """The maker joins both best prices behind 6.00. The bid is sold into twice: 7.00, and then the price falls."""
    made = Made(tmp_path / "x", 0)
    made.rows, made.lines, made.k = [], ({}, {}), 0
    made.join(0, 1000, 600), made.join(0, 999, 600), made.join(0, 998, 90_000)
    made.join(1, 1001, 600), made.join(1, 1002, 90_000)
    made.ts += 1000
    made.ask_book()
    made.ts = T0 + 1000
    late = made.join(0, 1000, 5000)  # comes before the maker arrives, one millisecond after it looked
    made.ts += 10 * 10**6
    behind = made.join(0, 1000, 5000)  # behind the maker
    made.ts += 10**6
    line = made.lines[0][1000]
    made.leave(0, 1000, next(k for k, o in enumerate(line) if o[0] == late))
    made.ts += 10**6
    made.trade(0, 700, 1000)  # 6.00 from the first, 1.00 from the one behind the maker: the maker gets 1.00
    made.ts += 500_000
    made.ask_book()
    made.ts += 100_000
    made.leave(0, 1000, next(k for k, o in enumerate(made.lines[0][1000]) if o[0] == behind))
    made.leave(0, 999, 0)
    made.ts = T0 + HOUR
    made.join(0, 998, 1)
    lines, steps, _ = read(made.write())
    (c,) = study.cuts(lines, steps, {T0 // HOUR})
    assert c.unit == 1 and abs(c.dollar - 100 / 10.005) < 1e-9  # an amount of 0.01 is worth ten cents already
    file = tmp_path / "x.ev"
    c.write(file)
    start, asked, make = (c.start - c.midnight) * 1000, [], study.maker.make
    monkeypatch.setattr(study.maker, "make", lambda *a: asked.append((study.maker.SHARES, *a[1:])) or make(*a))
    ticks, units, fills = study.backtest(Day(file), start, start + 3600 * SEC, c.dollar, "exact", 1_000_000)
    # Orders of 100 dollars, 1,000 at most, and it stops a minute before the end, when the last fill can be judged.
    assert asked == [(1000, "stay", start, start + 3539 * SEC, 9995)]
    # Bought 1.00 at 10.00. A second later the best bid is 9.98 and the ask 10.01: half a tick lost on every unit.
    assert (ticks, units, fills) == (-50.0, 100.0, 1)
    ticks, units, fills = study.backtest(Day(file), start, start + 3600 * SEC, c.dollar, "uniform", 1_000_000)
    # The even guess: 56.00 ahead and 50.00 behind when 50.00 leave, so 56 - 50 * 56 / 106 = 29.58 ahead. No fill.
    assert (units, fills) == (0.0, 0)


def test_the_results_of_a_day(tmp_path, monkeypatch):
    """Both numbers, for two days of a made-up pair of which the first has too few hours."""
    made = Made(tmp_path / "x", 7)
    made.ts = T0 + 22 * HOUR - 60 * 10**6
    made.ask_book()
    lines = read(made.go(4.2, 2_000_000).write())
    monkeypatch.setattr(study, "steps_of", lambda _: lines)
    delays, asked = (1_000_000, 100_000_000), []
    inner = study.backtest
    monkeypatch.setattr(study, "backtest", lambda *a: asked.append(inner(*a)) or asked[-1])
    a, b, c = study.results(made.folder, ("2026-12-30", "2026-12-31", "2027-01-01"), 2, delays)
    assert (a["hours"], b["hours"], c["hours"]) == (2, 2, 0) and "ahead" in a and "ahead" not in c
    who = lines[2]
    t = sum(who.hours[T0 // HOUR + h] for h in (24, 25))[9:11].sum(axis=0)
    assert b["ahead"] == t[1] / t[0] and b["even"] == t[2] / t[0] and b["withdrawals"] == t[3] > 100
    assert len(asked) == 8 and all(x[2] > 20 for x in asked)
    exact, uniform, slow, _ = asked[4:]
    assert b["dm.1000000"] == uniform[0] / uniform[1] - exact[0] / exact[1]
    assert slow != exact  # a tenth of a second late is not the same
    assert study.table([a, b, c]).count("too few hours") == 1
    assert "ahead" not in study.results(made.folder, ("2026-12-30",), 3, delays)[0]


def test_nobody_looks_before_it_is_over(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["study.py", str(tmp_path)])
    monkeypatch.setattr(study.time, "time", lambda: 1_798_848_000 - 1.0)  # a second before 2 January 2027
    with pytest.raises(SystemExit, match="nobody looks"):
        study.main()
    monkeypatch.setattr(sys, "argv", ["study.py", "--try", str(tmp_path / "usdtusd")])
    with pytest.raises(SystemExit, match="in the study"):
        study.main()


def test_the_verdict():
    def rows(ahead, dm):
        return [{"pair": "usdtusd", "ahead": a, "dm.1000000": d} for a, d in zip(ahead, dm, strict=True)]

    assert "held. Claim 2 (the guess too good on every day) held" in study.verdict(rows((0.1, 0.2, 0.24), (0.1,) * 3))
    assert "Claim 1 (below 0.25 on every day) did not" in study.verdict(rows((0.1, 0.25, 0.1), (0.1,) * 3))
    assert "Claim 2 (the guess too good on every day) did not" in study.verdict(rows((0.1,) * 3, (0.1, 0.0, 0.1)))
    assert "neither claim" in study.verdict(rows((0.1,) * 2, (0.1,) * 2))
    assert "neither claim" in study.verdict([*rows((0.1,) * 2, (0.1,) * 2), {"pair": "usdtusd"}])


@pytest.mark.parametrize("folder", REAL, ids=lambda p: p.name)
def test_real_streams(folder, tmp_path):
    from line import DIGITS as real

    digits = real[folder.name]
    lines, _, _ = read(folder, digits)
    assert lines.n["lines that differ"] == 0 and lines.n["lines in books with two or more"] > 100
    assert lines.n["moments in which the two sides of the trades differ"] == 0
    assert same_count(folder, digits) > 20
    copy = tmp_path / folder.name
    copy.mkdir()
    for f in folder.glob("*.gz"):
        (copy / f.name).symlink_to(f.resolve())
    assert books_in_the_simulator(copy, digits, set()) >= 6
