#!/usr/bin/env python3
"""itch-watch must find the fills that M6's itch-passive finds: same orders, same shares, same first moment.

against_m6.py --watch PREFIX --passive pass_DAY.tsv.gz      two outputs that already exist
against_m6.py --itch-watch BIN --itch-passive BIN           synthetic days
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import csv  # noqa: E402
import gzip  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RULES = {"S": "strict", "C": "checked", "L": "lock"}


def rows(path):
    with gzip.open(path, "rt") as f:
        yield from csv.DictReader(f, delimiter="\t")


def compare(prefix: str, passive) -> tuple[int, Counter]:
    parts: dict[int, dict[str, list[tuple[int, int]]]] = {}
    for r in rows(prefix + ".fills.tsv.gz"):
        parts.setdefault(int(r["row"]), {}).setdefault(r["rules"], []).append((int(r["ts"]), int(r["shares"])))
    mine, seen = {}, Counter()
    for i, r in enumerate(rows(prefix + ".orders.tsv.gz")):
        got = [r[c] for c in ("price", "shares", "dec_bid", "dec_ask", "exit_bid", "exit_ask", "exit_trading", "end")]
        got.append(r["ahead0"])
        for k in RULES:
            p = parts.get(i, {}).get(k, [])
            got += [str(sum(n for _, n in p)), str(min((t for t, _ in p), default=0))]
            seen[f"{RULES[k]} fills"] += bool(p)
            seen[f"{RULES[k]} in parts"] += len({t for t, _ in p}) > 1
        seen[r["end"]] += 1
        seen["turned"] += r["turn_0"] != "0"
        mine[r["locate"], r["decided"], r["side"]] = got
    bad = 0
    n = 0
    for r in rows(passive):
        n += 1
        want = [r[c] for c in ("price", "shares", "dec_bid", "dec_ask", "exit_bid", "exit_ask", "exit_trading")]
        want += [r["status"], r["ahead0"]]
        for v in RULES.values():
            want += [r[f"{v}_filled"], r[f"{v}_ts"]]
        got = mine.get((r["locate"], r["decided"], r["side"]))
        if got != want:
            bad += 1
            if bad <= 5:
                print(f"differs at {r['locate']} {r['decided']} {r['side']}:\n  M6 {want}\n  M7 {got}")
    if n != len(mine):
        print(f"{n} orders in M6, {len(mine)} here")
        bad += 1
    seen["orders"] = n
    return bad, seen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--watch")
    ap.add_argument("--passive")
    ap.add_argument("--itch-watch")
    ap.add_argument("--itch-passive")
    ap.add_argument("--messages", type=int, default=120_000)
    a = ap.parse_args()
    if a.watch:
        bad, seen = compare(a.watch, a.passive)
        print(dict(seen))
        print("MATCH" if not bad else f"{bad} orders differ")
        return int(bad > 0)
    sys.path.insert(0, str(ROOT / "m6" / "ref"))
    import synth

    total = 0
    with tempfile.TemporaryDirectory() as d:
        # life, spacing, latency in microseconds; shares; seed
        for life, spacing, latency, shares, seed in (
            (5_000_000, 5_000_000, 1000, 100, 1),
            (2_000_000, 1_000_000, 0, 100, 2),
            (5_000_000, 1_000_000, 100_000, 350, 3),
            (500_000, 500_000, 10_000, 100, 4),
        ):
            f = Path(d) / "x.itch"
            f.write_bytes(synth.stream(a.messages, seed))
            common = ["--symbols", ",".join(synth.SYMBOLS[:2]), "--life-ms", str(life // 1000), "--spacing-ms"]
            common += [str(spacing // 1000), "--latency-us", str(latency), "--shares", str(shares), "--end", "36600"]
            subprocess.run([a.itch_watch, *common, "--out", d + "/w", f], check=True, capture_output=True)
            subprocess.run([a.itch_passive, *common, "--out", d + "/p.tsv.gz", f], check=True, capture_output=True)
            bad, seen = compare(d + "/w", d + "/p.tsv.gz")
            print(f"life {life} us, latency {latency} us, {shares} shares: {dict(seen)} {'MATCH' if not bad else bad}")
            total += bad
    return int(total > 0)


if __name__ == "__main__":
    sys.exit(main())
