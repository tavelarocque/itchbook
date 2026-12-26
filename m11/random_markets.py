#!/usr/bin/env python3
"""What do the numbers of M7 to M11 show in markets where nobody knows anything?

    random_markets.py --work DIR [--markets young,impact] [--days 48] [--jobs 8] [--tsv OUT]

M6's synthetic days have no information in them: every order, trade and
withdrawal is drawn without a look at what comes next. A number that is meant to
show knowledge should be zero there. Nine versions of such a market:

young    young orders are withdrawn most
impact   the same, and a trade now and then moves the market with it
best     as impact, and every order at the best price is withdrawn alike
last     as impact, and the last order of the best queue is withdrawn most
visible  as impact, and orders leave when the two best sizes lean against them, which everybody can see

In these five an order that fills earns money, and in life it loses. In the next
four most trades scare away the rest of the queue at once, and the other side
takes its price, so fills lose. They differ in who leaves in quiet times:

lose_best     every order at the best price alike
lose_young    the younger half of the best queue
lose_tape     more often on the side that was last hit by a trade, which everybody can see
lose_visible  more often when the two best sizes lean against them, as in visible

For each, the mean over the days and its standard error, in ticks (G as a
fraction): V of the ordinary places, W of the owner's place and of the
neighbour's as M9 and M10 compared them and as M11 does, and, from the recorder
of M8, A and G. These days are smaller than real ones, so for V and W a stock
needs 100 withdrawals here, and 20 fills on either side.
"""

from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from confirm import BACK, FRONT, as_if_withdrawn, cells, m7, m9, table  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SYNTH = ROOT / "m6" / "ref" / "synth.py"
m9.MIN_CASES, m9.MIN_FILLS = 100, 20
MESSAGES, SECONDS = 240_000, 21_300  # to 15:55
TRADE = "            left, limit = size, best(loc, side)\n"
LEAVES = "ref = refs[-rng.randint(1, min(len(refs), 15))]  # young orders are cancelled most"
MOVES = '            if rng.random() < 0.12:\n                mid[loc] += -1 if side == b"B" else 1\n'
QUEUE = """queue = bk.at(side, best(loc, side)) or refs
            """
LEAN = """other = b"S" if side == b"B" else b"B"
            own = sum(bk[r][2] for r in queue)
            opp = sum(bk[r][2] for r in bk.at(other, best(loc, other)))
            often = 0.55 * math.exp(-1.5 * (own - opp) / max(own + opp, 1)) / 1.8
            """
FLED = "            if limit is not None and best(loc, side) != limit and rng.random() < 0.3:\n"
FLEE = """            bk.hit = side
            if limit is not None and rng.random() < 0.8:
                for ref in bk.at(side, limit):
                    out += frame(hdr("D", loc, ts) + ref.to_bytes(8, "big"))
                    del bk[ref]
                mid[loc] += -1 if side == b"B" else 1
                add(loc, b"S" if side == b"B" else b"B", limit, 300)
"""
TAPE = """s = bk.hit if bk.hit and rng.random() < 0.5 else side
            queue = bk.at(s, best(loc, s)) or refs
            """
ANY = "ref = rng.choice(queue) if rng.random() < 0.6 else rng.choice(refs)"
MARKETS = {
    "young": LEAVES,
    "impact": LEAVES,
    "best": QUEUE + ANY,
    "last": QUEUE + "ref = queue[-1] if rng.random() < 0.5 else rng.choice(refs)",
    "visible": QUEUE + LEAN + "ref = rng.choice(queue) if rng.random() < often else rng.choice(refs)",
    "lose_best": QUEUE + ANY,
    "lose_young": QUEUE + ANY.replace("rng.choice(queue)", "queue[-rng.randint(1, (len(queue) + 1) // 2)]"),
    "lose_tape": TAPE + ANY,
}
MARKETS["lose_visible"] = MARKETS["visible"]


# The generator looks through the whole book for its best price. A book that knows its prices makes the same days
# in seconds, byte for byte (test_confirm.py).
FASTER = {
    "books = {i: {} for i": "books = {i: Book() for i",
    """        prices = [o[1] for o in books[loc].values() if o[0] == side]
        return (max(prices) if side == b"B" else min(prices)) if prices else None
""": "        return books[loc].top(side)\n",
    "refs = [r for r, o in bk.items() if o[0] == side and o[1] == px]": "refs = bk.at(side, px)",
}


class Book(dict):
    """Orders by number, [side, price, shares], in order of arrival, and the numbers at each price."""

    hit = None  # the side of the last trade

    def __init__(self):
        super().__init__()
        self.prices = {b"B": {}, b"S": {}}

    def __setitem__(self, ref, order):
        super().__setitem__(ref, order)
        self.prices[order[0]].setdefault(order[1], {})[ref] = None

    def pop(self, ref):
        order = super().pop(ref)
        there = self.prices[order[0]][order[1]]
        del there[ref]
        if not there:
            del self.prices[order[0]][order[1]]
        return order

    __delitem__ = pop

    def top(self, side):
        there = self.prices[side]
        return (max(there) if side == b"B" else min(there)) if there else None

    def at(self, side, price):
        return list(self.prices[side].get(price, ()))


def market(name: str):
    """M6's generator, with other rules for who leaves and what a trade does."""
    text = SYNTH.read_text()
    changes = FASTER | {LEAVES: MARKETS[name]}
    if name.startswith("lose_"):
        changes |= {FLED: FLEE + FLED}
    elif name != "young":
        changes |= {TRADE: TRADE + MOVES}
    for old, new in changes.items():
        if text.count(old) != 1:
            raise SystemExit(f"{SYNTH} has changed")
        text = text.replace(old, new)
    space = {"__name__": name, "__file__": str(SYNTH), "math": math, "Book": Book}
    exec(compile(text, str(SYNTH), "exec"), space)
    return space


def day_of(job: tuple[str, int, Path, Path]) -> dict[str, float]:
    name, seed, work, build = job
    space, day = market(name), str(20310000 + seed)
    d = work / name / day
    (d / "cancels").mkdir(parents=True, exist_ok=True)
    (d / "places").mkdir(exist_ok=True)
    file = d / "day.itch"
    file.write_bytes(space["stream"](MESSAGES, seed, seconds=SECONDS))
    these = ["--symbols", ",".join(space["SYMBOLS"])]
    only = ["--one-in", "1", "--quiet-ms", "10", "--light-under", "4", "--pairs", "1"]
    for cmd in (
        [build / "m9" / "itch-cancels", *these, *only, "--out", d / "cancels" / day, file],
        [build / "m8" / "itch-place", *these, "--out", d / "places", "--day", day, file],
    ):
        subprocess.run([str(c) for c in cmd], check=True, capture_output=True)
    file.unlink()
    rebates, out = m7.REBATES["2026"], {}

    def put(key: str, value: float) -> None:
        out.setdefault(key, []).append(value)

    for rule in ("checked", "lock"):
        for key, how, after in (("W_own", 1, 0), ("W_follow", 3, m9.MS)):
            for study, read in (("M9", table), ("M11", partial(as_if_withdrawn, neighbours=how == 3))):
                m9.table = read
                for p in m9.read_day(d / "cancels", day, rebates, rule, after, book_after=True).values():
                    cases, cell = (p.how == how) & p.quiet & p.light, p.cell
                    if study == "M11":
                        cases, cell = cases & (p.book["ahead"] < 1), cells(p)
                    if got := m9.compare(p, cell, cases, p.how == 0, "x"):
                        put(f"{key} {rule}, {study}", got["W_x"])
                        if study == "M11" and how == 1:
                            put(f"V of ordinary places {rule}", got["V_ordinary_x"])
        for place, where in ((BACK, "back"), (FRONT, "front")):
            for o in m7.read_day(d / "places" / place, day, "imbalance", rebates).values():
                got, k = m7.stock_metrics(o), f"turn_0_{rule}_{m7.PRIMARY}"
                if f"A_fill1_{k}" in got:
                    put(f"A_{where} {rule}", got[f"A_fill1_{k}"])
                    put(f"G_{where} {rule}", got[f"H_{k}"] - got[f"F_{k}"])
    shutil.rmtree(d)
    return {k: float(np.nanmean(v)) for k, v in out.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--build", type=Path, default=ROOT / "build")
    ap.add_argument("--markets", default=",".join(MARKETS))
    ap.add_argument("--days", type=int, default=48)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    lines = ["market\tnumber\tmean\tstandard error\tdays\tdays below 0"]
    for name in a.markets.split(","):
        jobs = [(name, 200 + i, a.work.resolve(), a.build.resolve()) for i in range(a.days)]
        with ProcessPoolExecutor(a.jobs) as pool:
            days = list(pool.map(day_of, jobs))
        for k in sorted({k for d in days for k in d}):
            x = np.array([d[k] for d in days if k in d])
            error = x.std(ddof=1) / math.sqrt(len(x)) if len(x) > 1 else math.nan
            lines.append(f"{name}\t{k}\t{x.mean():.5f}\t{error:.5f}\t{len(x)}\t{(x < 0).sum()}")
        print("\n".join(x for x in lines if x.startswith((name, "market"))), flush=True)
    if a.tsv:
        a.tsv.write_text("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
