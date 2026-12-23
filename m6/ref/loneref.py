#!/usr/bin/env python3
"""Independent reference for itch-lone, and the comparison with it.

Written from the definitions in docs/src/m6_passive.md, section 4. The C++
follows orders through message rules. This one never looks at what a message
means for a level: it lists who stands at the best price before and after
each message, and compares the two lists. The book is tools/itchref/bookref.py.

    loneref.py --itch-lone build/release/itch-lone --synthetic 40000
    loneref.py --itch-lone BIN --file SLICE.itch --symbols SBUX
"""

from __future__ import annotations

import argparse
import csv
import gzip
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "itchref"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bookref  # noqa: E402
import itchref  # noqa: E402
import synth  # noqa: E402

SEC = 10**9
KEY = ("kind", "locate", "side", "price", "start_msg")


class Reference:
    def __init__(self, symbols, start, end, horizon):
        self.want, self.start, self.end, self.horizon = set(symbols), start, end, horizon
        self.book = bookref.Book()
        self.trading: dict[int, bool] = {}
        self.prices: dict[tuple[int, int], set[int]] = {}
        self.born: dict[int, int] = {}
        self.last_e: dict[tuple[int, int], tuple[int, int, int]] = {}  # (time, own message number, price)
        self.count: Counter = Counter()
        self.live: list[dict] = []
        self.done: list[dict] = []
        self.msg = 0

    # ---- views of the book ---------------------------------------------------
    def best(self, loc, side, skip=None):
        ps = [p for (lc, s, p) in self.book.levels if lc == loc and s == side and p != skip]
        return (max(ps) if side == 0 else min(ps)) if ps else 0

    def members(self, loc, side, price):
        level = self.book.levels.get((loc, side, price))
        return set(level[1]) if level else set()

    # ---- episodes ------------------------------------------------------------
    def stop(self, e, fate, ts, msg, shares):
        e |= {"fate": fate, "end_ts": ts, "end_msg": msg, "end_shares": shares}
        self.live.remove(e)
        self.done.append(e)

    def expire(self, loc, ts):
        for e in [e for e in self.live if e["locate"] == loc and ts > e["start_ts"] + self.horizon]:
            self.stop(e, "timeout", e["start_ts"] + self.horizon, 0, 0)

    def of(self, loc, kind=None):
        return [e for e in self.live if e["locate"] == loc and (kind is None or e["kind"] == kind)]

    def removal(self, ts, loc, kind, ref, act):
        """Do `act`, which only takes shares out, and see whether it left a level alone or empty."""
        o = self.book.orders[ref]
        side, price = o[1], o[2]
        at_best = self.best(loc, side) == price
        before = self.members(loc, side, price)
        act()
        after = self.members(loc, side, price)
        if at_best and len(after) < len(before) and len(after) < 2 and self.trading.get(loc):
            if not self.start <= ts < self.end:
                return
            e = {"kind": "real" if after else "ghost", "locate": loc, "side": side, "price": price, "start_ts": ts}
            e |= {"start_msg": self.msg, "cause": kind, "opposite": self.best(loc, 1 - side)}
            e |= {"behind": self.best(loc, side, skip=price), "ref": 0, "shares": 0, "born_ts": 0}
            e |= {"since_exec": -1, "msgs_since_exec": -1}
            for r in after:
                e |= {"ref": r, "shares": self.book.orders[r][3], "born_ts": self.born[r]}
            self.live.append(e)

    def arrival(self, ts, loc, side, shares, price):
        sign = 1 if side == 0 else -1
        for e in self.of(loc):
            if e["side"] == side:
                if price == e["price"]:
                    self.stop(e, "joined", ts, self.msg, shares)
                elif sign * price > sign * e["price"]:
                    self.stop(e, "improved", ts, self.msg, shares)
            elif e["kind"] == "ghost" and sign * price >= sign * e["price"]:
                x = self.last_e.get((loc, e["side"]))
                if x and sign * price >= sign * x[2]:
                    e |= {"since_exec": ts - x[0], "msgs_since_exec": self.count[loc] - x[1] - 1}
                self.stop(e, "lock", ts, self.msg, shares)

    # ---- messages --------------------------------------------------------------
    def message(self, t, ts, loc, m):
        b = self.book
        if t in "AF":
            _, ref, side, n, price = bookref.ADD.unpack_from(m)
            if side in (b"B", b"S") and ref not in b.orders:
                self.arrival(ts, loc, 0 if side == b"B" else 1, n, price)
                self.born[ref] = ts
            b.add(loc, ref, side, n, price)
            return
        if t == "P":
            price, n = int.from_bytes(m[32:36], "big"), int.from_bytes(m[20:24], "big")
            for e in self.of(loc, "ghost"):
                if price < e["price"] if e["side"] == 0 else price > e["price"]:
                    self.stop(e, "through", ts, self.msg, n)
            return
        ref = int.from_bytes(m[11:19], "big")
        o = b.orders.get(ref)
        if o is None:
            return
        side, price, held = o[1], o[2], o[3]
        mine = [e for e in self.of(loc, "real") if e["ref"] == ref]
        if t == "U":
            _, _, new, n, to = bookref.REPLACE.unpack_from(m)
            if new != ref and new in b.orders:
                return
            if to == price and n > 0:
                b.replace(loc, ref, new, n, to)
                self.born[new] = self.born[ref]
                for e in mine:
                    e["ref"] = new
                return
            for e in mine:
                self.stop(e, "withdrawn", ts, self.msg, held)
            self.removal(ts, loc, "U", ref, lambda: b.delete(loc, ref))
            if n > 0:
                self.arrival(ts, loc, side, n, to)
                b.add(loc, new, b"BS"[side : side + 1], n, to)
                self.born[new] = ts
            return
        n = held if t == "D" else min(held, int.from_bytes(m[19:23], "big"))
        if t == "E":
            for e in self.of(loc, "ghost"):
                if e["side"] == side and (price < e["price"] if side == 0 else price > e["price"]):
                    self.stop(e, "through", ts, self.msg, n)
            self.last_e[loc, side] = (ts, self.count[loc], price)
        for e in mine:
            if t in "EC":
                self.stop(e, "executed" if t == "E" else "executed_c", ts, self.msg, n)
            elif n == held:
                self.stop(e, "withdrawn", ts, self.msg, n)
        self.removal(ts, loc, t, ref, lambda: b.cancel(loc, ref, n))

    def run(self, path):
        raw = itchref.open_any(path).read()
        i = 0
        locs = set()
        while i + 2 <= len(raw):
            size = int.from_bytes(raw[i : i + 2], "big")
            m = raw[i + 2 : i + 2 + size]
            i += 2 + size
            if not size:
                continue
            t, loc, ts = chr(m[0]), int.from_bytes(m[1:3], "big"), int.from_bytes(m[5:11], "big")
            if t == "R" and m[11:19].decode().rstrip() in self.want:
                locs.add(loc)
            elif t == "H" and loc in locs:
                self.expire(loc, ts)
                self.trading[loc] = m[19:20] == b"T"
                if not self.trading[loc]:
                    for e in self.of(loc):
                        self.stop(e, "halted", ts, 0, 0)
            elif t in "AFECXDUP":
                self.msg += 1
                if loc in locs:
                    self.count[loc] += 1
                    self.expire(loc, ts)
                    self.message(t, ts, loc, m)
        for loc in locs:
            self.expire(loc, 1 << 63)
        return self.done


def compare(binary, path, symbols, horizon_ms, start, end) -> tuple[int, Counter]:
    with tempfile.TemporaryDirectory() as d:
        out = str(Path(d) / "o.tsv.gz")
        cmd = [binary, "--symbols", ",".join(symbols), "--horizon-ms", str(horizon_ms)]
        cmd += ["--start", str(start), "--end", str(end), "--out", out, path]
        subprocess.run(cmd, check=True, capture_output=True)
        with gzip.open(out, "rt") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
    ref = []
    for e in Reference(symbols, start * SEC, end * SEC, horizon_ms * 10**6).run(path):
        ref.append({k: str(v) for k, v in e.items() if k != "ref"} | {"side": "BS"[e["side"]]})
    bad = 0
    a = {tuple(r[k] for k in KEY): r for r in rows}
    b = {tuple(r[k] for k in KEY): r for r in ref}
    if len(a) != len(rows) or a.keys() != b.keys():
        print(f"episodes differ: {len(rows)} in C++, {len(ref)} in the reference")
        bad += 1
    for k in sorted(a.keys() & b.keys()):
        if a[k] != b[k]:
            bad += 1
            if bad <= 5:
                print(f"{k}\n  C++       {a[k]}\n  reference {b[k]}")
    return bad, Counter(f"{r['kind']}:{r['fate']}" for r in ref)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--itch-lone", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--synthetic", type=int, metavar="N")
    g.add_argument("--file")
    ap.add_argument("--symbols", default=",".join(synth.SYMBOLS[:2]))
    ap.add_argument("--seed", type=int, default=20261223)
    a = ap.parse_args()
    failed = 0
    with tempfile.TemporaryDirectory() as d:
        path, end, horizons = a.file, 57_300, [5000]
        if a.synthetic:
            path, end, horizons = str(Path(d) / "day.itch"), 36_590, [5000, 200]
            Path(path).write_bytes(synth.stream(a.synthetic, a.seed))
        for h in horizons:
            bad, seen = compare(a.itch_lone, path, a.symbols.split(","), h, 36_000, end)
            print(f"horizon {h} ms: {dict(sorted(seen.items()))}")
            print("  MATCH" if bad == 0 else f"  MISMATCH in {bad} episodes")
            failed += bad > 0
            for k in ("executed", "withdrawn", "joined", "improved"):
                if a.synthetic and seen[f"real:{k}"] < 5:
                    print(f"  FAIL: too few cases of real:{k}")
                    failed += 1
            for k in ("lock", "through", "joined", "improved"):
                if a.synthetic and seen[f"ghost:{k}"] < 5:
                    print(f"  FAIL: too few cases of ghost:{k}")
                    failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
