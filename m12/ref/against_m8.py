#!/usr/bin/env python3
"""The orders of M7 and M8 at the back of the queue, sent through the exchange. The fills have to be the same ones.

    against_m8.py --itch-place BIN                                     synthetic days
    against_m8.py --m8 DIR --events DIR --day 20191230 [--symbols A,B]   a real day

M8 keeps thousands of orders at once, in its own book, and none of them knows of
the others. Here one strategy sends the same orders one after the other: at
every fifth second it joins the best bid and the best ask, and it takes back what
is left five seconds later. Prices, shares ahead, ends and every fill (time and
shares) under all three rules are compared with M8's tables.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import csv  # noqa: E402
import gzip  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "m12"), str(ROOT / "m6" / "ref")]
from itchsim import RULES, SEC, Day, Sim  # noqa: E402

LIFE, DELAY, SHARES = 5 * SEC, 1_000_000, 100
END = {"filled": "expired", "cancelled": "expired", "rejected": "rejected", "halted": "halted"}


def rows(path):
    with gzip.open(path, "rt") as f:
        yield from csv.DictReader(f, delimiter="\t")


def play(day, rule, start, end):
    """(moment, side) -> (price, shares ahead, end, fills)"""
    sim, sent = Sim(day, rule=rule, delay=DELAY), []
    for t in range(start * SEC, end * SEC, LIFE):
        sim.run(t)
        new = []
        if sim.trading and 0 < sim.bid < sim.ask:
            new = [(t, "B", sim.buy(sim.bid, SHARES)), (t, "S", sim.sell(sim.ask, SHARES))]
        sim.run(t + LIFE - DELAY)
        for _, _, o in new:
            o.cancel()
        sent += new
    sim.run((end + 60) * SEC)
    fills = {}
    for f in sim.fills():
        fills.setdefault(int(f["order"]), []).append((int(f["ts"]), int(f["shares"])))
    # M8 calls an order that was filled before a halt halted too. Here it is simply gone.
    return {(t, s): (o.price, o.raw.ahead0, o.status, fills.get(o.id, [])) for t, s, o in sent}


def check(folder, day, events, symbols, start, end) -> tuple[int, int, int]:
    folder = Path(folder)
    locate = {}
    for r in (folder / f"{day}.names.tsv").read_text().split("\n")[1:]:
        if r:
            locate[r.split("\t")[1]] = r.split("\t")[0]
    want, by_row = {}, {}
    for i, r in enumerate(rows(folder / f"{day}.orders.tsv.gz")):
        k = (r["locate"], int(r["decided"]), r["side"])
        by_row[i] = k
        want[k] = (int(r["price"]), int(r["ahead0"]), r["end"], {q: [] for q in "SCL"})
    for r in rows(folder / f"{day}.fills.tsv.gz"):
        want[by_row[int(r["row"])]][3][r["rules"]].append((int(r["ts"]), int(r["shares"])))
    bad = n = filled = 0
    for s in symbols:
        d = Day(Path(events) / f"{s}.ev")
        theirs = {k[1:]: v for k, v in want.items() if k[0] == locate[s]}
        for rule in RULES:
            ours = play(d, rule, start, end)
            n += len(ours)
            if ours.keys() != theirs.keys():
                bad += 1
                print(f"{s} {rule}: {len(ours)} orders, M8 has {len(theirs)}")
            for k in ours.keys() & theirs.keys():
                price, ahead, status, fills = ours[k]
                p, a, e, f = theirs[k]
                filled += bool(fills)
                same_end = END[status] == e or (status == "filled" and e == "halted")
                if (price, ahead, fills) != (p, a, f[rule[0].upper()]) or not same_end:
                    bad += 1
                    if bad <= 8:
                        print(f"{s} {rule} {k}: {ours[k]}, M8 {theirs[k]}")
    return bad, n, filled


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "m12")
    ap.add_argument("--itch-place", type=Path, default=ROOT / "build" / "m8" / "itch-place")
    ap.add_argument("--m8", type=Path)
    ap.add_argument("--events", type=Path)
    ap.add_argument("--day", default="X")
    ap.add_argument("--symbols", default="")
    a = ap.parse_args()
    bad = n = filled = 0
    if a.m8:
        symbols = a.symbols.split(",") if a.symbols else sorted(p.stem for p in (a.events / a.day).glob("*.ev"))
        bad, n, filled = check(a.m8 / "p4", a.day, a.events / a.day, symbols, 36_000, 57_300)
    else:
        import synth

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for k in range(8):
                (tmp / "day.itch").write_bytes(synth.stream(30_000, seed=500 + k))
                quiet = {"check": True, "stdout": subprocess.DEVNULL}
                subprocess.run([a.itch_place, "--symbols", "AAA,BBB", "--out", tmp / "m8", "--day", "X", "--start",
                                "36000", "--end", "36590", tmp / "day.itch"], **quiet)  # fmt: skip
                subprocess.run([a.build / "itch-events", "--symbols", "AAA,BBB", "--out", tmp, tmp / "day.itch"],
                               **quiet)  # fmt: skip
                b, m, f = check(tmp / "m8" / "p4", "X", tmp, ["AAA", "BBB"], 36_000, 36_590)
                bad, n, filled = bad + b, n + m, filled + f
    print(f"{n} orders, {filled} filled at least in part, {bad} differences from M8")
    print("MATCH" if bad == 0 and filled > 0 else "DIFFERENT")
    return bad > 0 or filled == 0


if __name__ == "__main__":
    sys.exit(main())
