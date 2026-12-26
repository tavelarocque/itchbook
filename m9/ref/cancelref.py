#!/usr/bin/env python3
"""A slow, separate version of itch-cancels, compared with it field by field.

    cancelref.py --itch-cancels BIN                          synthetic days
    cancelref.py --out PREFIX --file SLICE --symbols SBUX    one real stock

Built on M8's reference (m8/ref/placeref.py), which keeps every queue as a list
of names with the ghosts standing in it. Which orders are withdrawn, which
ordinary orders are picked, and what the book looked like are worked out again
here from the raw messages.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "m8" / "ref"))
from placeref import SEC, Ghost, Stock, by_hand, coarse, messages, num, rows  # noqa: E402

START = 36_000 * SEC
RULES = {"S": "0", "C": "1", "L": "2"}
MASK = (1 << 64) - 1


def scramble(x):
    x = (x + 0x9E3779B97F4A7C15) & MASK
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & MASK
    return x ^ (x >> 31)


class Watched(Stock):
    def __init__(self, loc, life):
        super().__init__([], 0, life, 0)
        self.loc = loc
        self.changes = []  # times of changes at the best prices
        self.top = (0, 0, 0, 0)

    def look(self, t):
        bid, ask = self.best("B"), self.best("S")
        top = (bid, ask, self.shares("B", bid) if bid else 0, self.shares("S", ask) if ask else 0)
        if top != self.top:
            self.top = top
            self.changes.append(t)

    def one_tick(self):
        bid, ask = self.best("B"), self.best("S")
        return self.trading and bid and ask - bid == 100

    def stand(self, t, ref, how, shares):
        side, price, size = self.size[ref]
        q = self.queue[side][price]
        k = next(i for i, x in enumerate(q) if x == ref)
        before = [x for x in q[:k] if not isinstance(x, Ghost)]
        c = {
            "side": side, "price": price, "shares": shares, "decided": t, "how": how, "end": "0", "sizes": [],
            "size": size, "level": self.shares(side, price), "ahead": sum(self.size[r][2] for r in before),
            "opposite": self.shares("S" if side == "B" else "B", self.best("S" if side == "B" else "B")),
            "quiet": t - (self.changes[-1] if self.changes else 0),
            "busy": sum(t - SEC < x <= t for x in self.changes[-5000:]),
            "stock": self,
        }  # fmt: skip
        g = Ghost(c, 0)
        c["ghosts"] = [g]
        q.insert(k, g)
        self.live.append(c)
        return c

    def withdrawal(self, ref):
        side, price, _ = self.size[ref]
        return self.one_tick() and price == self.best(side)


def reference(path, symbols, life, spacing, one_in, shares, end, quiet, light, offset, pairs):
    stocks, by_name, scenes = {}, {}, []
    last, tick, found = None, START + offset, 0

    def until(t):
        nonlocal tick
        while tick < min(t, end):
            for name in symbols:
                s = by_name.get(name)
                if s is None:
                    continue
                s.until(tick)
                if not s.one_tick():
                    continue
                for k, side in enumerate("BS"):
                    there = s.reals(side, s.best(side))
                    luck = scramble(tick ^ (s.loc << 48) ^ k)
                    pick = there[luck % len(there)]
                    scenes.append(s.stand(tick, pick, "0", shares))
                    if pairs and (others := [r for r in there if r != pick]):
                        scenes.append(s.stand(tick, others[scramble(luck) % len(others)], "4", shares))
            tick += spacing
        for s in stocks.values():
            s.until(t)

    for b in messages(path):
        kind, loc, t = chr(b[0]), num(b, 1, 2), num(b, 5, 6)
        if last and t != last[1]:
            last[0].end_of_moment(last[1])
            last = None
        until(t)
        if kind == "R":
            name = b[11:19].decode().strip()
            if name in symbols:
                stocks[loc] = by_name[name] = Watched(loc, life)
            continue
        s = stocks.get(loc)
        if s is None or kind not in "HAFECXDUP":
            continue
        if last and last[0] is not s:
            last[0].end_of_moment(last[1])
        last = (s, t)
        if kind == "H":
            s.trading = chr(b[19]) == "T"
            if not s.trading:
                for c in list(s.live):
                    c["end"] = "2"
                    s.leave(c)
            continue
        ref = num(b, 11, 8)
        if kind in "AF":
            if ref not in s.size:
                s.enter(t, ref, chr(b[19]), num(b, 32, 4), num(b, 20, 4))
        elif kind == "P":
            for side in "BS":
                s.beyond(t, side, num(b, 32, 4), num(b, 20, 4))
        elif ref in s.size:
            side, price, have = s.size[ref]
            new, n, p = (num(b, 19, 8), num(b, 27, 4), num(b, 31, 4)) if kind == "U" else (None, 0, 0)
            if kind == "U" and new != ref and new in s.size:
                continue
            whole = kind == "D" or (kind == "X" and num(b, 19, 4) >= have) or (kind == "U" and (p != price or not n))
            if whole and START + offset <= t < end and s.withdrawal(ref):
                found += 1
                still = t - (s.changes[-1] if s.changes else 0) >= quiet
                small = not light or have / s.shares(side, price) < 1 / light
                if scramble(ref) % one_in == 0 and still and small:
                    away = "S" if side == "B" else "B"
                    there = s.reals(away, s.best(away))
                    twin = there[scramble(ref ^ MASK) % len(there)]
                    scenes += [s.stand(t, ref, "1", shares), s.stand(t, twin, "2", shares)]
                    if others := [r for r in s.reals(side, price) if r != ref]:
                        scenes.append(s.stand(t, others[scramble(ref ^ 1) % len(others)], "3", shares))
            if kind == "E":
                s.execute(t, ref, num(b, 19, 4))
            elif kind in "CX":
                s.leave_queue(ref, num(b, 19, 4))
            else:
                s.leave_queue(ref, 1 << 40)
                if n:
                    s.enter(t, new, side, p, n, new=p != price)
        s.look(t)
    if last:
        last[0].end_of_moment(last[1])
    until(1 << 62)
    return scenes, found


def check(prefix, path, symbols, life, spacing, one_in, shares, end, quiet=0, light=0, offset=0, pairs=0):
    scenes, found = reference(path, symbols, life, spacing, one_in, shares, end, quiet, light, offset, pairs)
    fills = {}
    for r in rows(prefix + ".fills.tsv.gz"):
        fills.setdefault(int(r["row"]), []).append(r)
    bad, seen, n = 0, Counter(), 0
    for i, r in enumerate(rows(prefix + ".scenes.tsv.gz")):
        n += 1
        if i >= len(scenes):
            continue
        c = scenes[i]
        s, g = c["stock"], c["ghosts"][0]
        want = {k: str(c[k]) for k in ("price", "how", "size", "level", "opposite", "ahead", "quiet", "busy", "end")}
        want |= {"locate": str(s.loc), "side": "01"["BS".index(c["side"])], "ts": str(c["decided"])}
        want |= dict(zip(("exit_bid", "exit_ask", "exit_trading"), s.quote(c["decided"] + life), strict=True))
        got = [(q["rules"], int(q["ts"]), int(q["shares"])) for q in fills.get(i, [])]
        mine = [(RULES[k], t, m) for k, t, m in g.fills]
        quotes = [
            (tuple(q[f"{x}{h}"] for x in ("bid", "ask", "trading")), s.quote(int(q["ts"]) + h * SEC))
            for q in fills.get(i, [])
            for h in (1, 5)
        ]
        wrong = [f"{k} is {r[k]}, reference {x}" for k, x in want.items() if r[k] != x]
        wrong += [f"fills {sorted(got)}, reference {sorted(mine)}"] if sorted(got) != sorted(mine) else []
        wrong += [f"quote {a}, reference {b}" for a, b in quotes if a != b]
        if wrong:
            bad += 1
            if bad <= 6:
                print(f"row {i} at {r['ts']}: " + "; ".join(wrong[:4]))
        seen[("ordinary", "withdrawals", "across", "neighbours", "ordinary neighbours")[int(r["how"])]] += 1
        seen["filled"] += bool(got)
        seen["with orders ahead"] += r["ahead"] != "0"
        seen["halted"] += r["end"] == "2"
    if n != len(scenes):
        print(f"{n} scenes, reference {len(scenes)}")
        bad += 1
    return bad, seen, found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--itch-cancels", "--out", "--file", "--symbols"):
        ap.add_argument(name)
    ap.add_argument("--messages", type=int, default=30_000)
    ap.add_argument("--seconds", type=int, default=40, help="how long the synthetic day lasts: less is busier")
    a = ap.parse_args()
    if a.out:
        bad, seen, _ = check(a.out, a.file, a.symbols.split(","), 5 * SEC, SEC // 4, 4, 100, 57_300 * SEC)
        print(dict(seen), "MATCH" if not bad else f"{bad} differences")
        return int(bad > 0)
    import synth

    total = 0
    with tempfile.TemporaryDirectory() as d:
        # life, spacing in ms; one in; shares; seed; clock step in ns; only quiet ms; only light, less than one in;
        # clock offset in ms; neighbours for ordinary orders too
        for life, spacing, one_in, shares, seed, step, quiet, light, offset, pairs in (
            (5000, 1000, 1, 350, None, 1, 0, 0, 0, 0),  # the day made by hand
            (1000, 250, 4, 100, 1, 1, 0, 0, 0, 0),
            (300, 100, 2, 100, 2, 1, 0, 0, 0, 0),
            (2000, 500, 7, 350, 3, 1, 0, 0, 0, 0),
            (300, 100, 3, 100, 4, 5 * 10**6, 0, 0, 0, 0),
            (300, 100, 1, 100, 5, 1, 1, 4, 37, 1),
            (300, 100, 1, 100, 6, 5 * 10**6, 5, 3, 0, 1),
        ):
            f = Path(d) / "x.itch"
            f.write_bytes(coarse(synth.stream(a.messages, seed, seconds=a.seconds), step) if seed else by_hand())
            symbols, end = (
                synth.SYMBOLS[:2],
                36_000 + (a.seconds * 3 // 4 if seed else 5),
            )  # the stream goes on after it
            cmd = ["--symbols", ",".join(symbols), "--life-ms", life, "--spacing-ms", spacing, "--one-in", one_in]
            cmd += ["--shares", shares, "--end", end, "--out", d + "/c"]
            cmd += ["--quiet-ms", quiet, "--light-under", light, "--offset-ms", offset, "--pairs", pairs, f]
            p = subprocess.run([a.itch_cancels, *map(str, cmd)], check=True, capture_output=True, text=True)
            bad, seen, found = check(
                d + "/c", f, symbols, life * 10**6, spacing * 10**6, one_in, shares, end * SEC,
                quiet * 10**6, light, offset * 10**6, pairs,
            )  # fmt: skip
            bad += f"withdrawals\t{found}\n" not in p.stdout
            what = f"life {life} ms, 1 in {one_in}, {shares} shares, quiet {quiet} ms, light {light}"
            print(f"{what}: {dict(seen)} {'MATCH' if not bad else bad}")
            total += bad
    print("MATCH" if not total else "DIFFERENT")
    return int(total > 0)


if __name__ == "__main__":
    sys.exit(main())
