#!/usr/bin/env python3
"""Compare itch-passive with the Python reference, field by field, order by order.

    crosscheck.py --itch-passive build/release/itch-passive --synthetic 40000
    crosscheck.py --itch-passive BIN --file SLICE.itch --symbols SBUX

Every column must be equal; the L2 arms, which are floating point, to 1e-6 shares.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import passiveref  # noqa: E402

import synth  # noqa: E402

SHADOW_ONLY = {"twin", "twin_filled", "twin_filled_c", "twin_msg", "twin_skipped"}


def compare(binary, path, symbols, life_ms, spacing_ms, latency_us, shares, start, end, curve) -> tuple[int, Counter]:
    with tempfile.TemporaryDirectory() as d:
        out = str(Path(d) / "o.tsv.gz")
        cmd = [binary, "--symbols", ",".join(symbols), "--out", out, "--life-ms", str(life_ms)]
        cmd += ["--spacing-ms", str(spacing_ms), "--latency-us", str(latency_us), "--shares", str(shares)]
        cmd += ["--start", str(start), "--end", str(end)] + (["--calibration", curve] if curve else [])
        subprocess.run([*cmd, path], check=True, capture_output=True)
        with gzip.open(out, "rt") as f:
            cpp = {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}
    ms, sec = 10**6, 10**9
    sim = passiveref.Simulator(
        symbols, start * sec, end * sec, spacing_ms * ms, life_ms * ms, latency_us * 1000, shares,
        passiveref.read_curve(curve) if curve else None,
    )  # fmt: skip
    ref = {str(v.uid): passiveref.row(v) for v in sim.run(path)}
    bad = 0
    seen: Counter = Counter()
    if cpp.keys() != ref.keys():
        print(f"orders differ: {len(cpp)} in C++, {len(ref)} in the reference")
        bad += 1
    for uid in sorted(cpp.keys() & ref.keys(), key=int):
        a, b = cpp[uid], ref[uid]
        if missing := (a.keys() - SHADOW_ONLY) ^ b.keys():
            raise SystemExit(f"columns differ: {sorted(missing)}")
        for k, x in b.items():
            same = abs(float(a[k]) - float(x)) <= 1e-6 if k.startswith("l2_") else a[k] == x
            if not same:
                bad += 1
                if bad <= 10:
                    print(f"order {uid} {b['side']} at {b['decided']}: {k} is {a[k]} in C++, {x} in the reference")
        seen[b["status"]] += 1
        for v in passiveref.VARIANTS:
            seen[f"{v}:{b[v + '_rule']}"] += 1
        seen["uniform_fills"] += float(b["l2_uniform_filled"]) > 0
        seen["out_of_order"] += b["out_of_order"] != "0"
    return bad, seen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--itch-passive", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--synthetic", type=int, metavar="N")
    g.add_argument("--file")
    ap.add_argument("--symbols", default=",".join(synth.SYMBOLS[:2]))
    ap.add_argument("--calibration")
    ap.add_argument("--seed", type=int, default=20261223)
    ap.add_argument("--start", type=int, default=36_000)
    ap.add_argument("--end", type=int)
    a = ap.parse_args()
    symbols = a.symbols.split(",")
    # life, spacing (ms), latency (us), shares
    settings = [(5000, 5000, 1000, 100)]
    if a.synthetic:
        settings += [(1000, 700, 0, 100), (30000, 4000, 100_000, 350)]
    failed = 0
    with tempfile.TemporaryDirectory() as d:
        path = a.file
        if a.synthetic:
            path = str(Path(d) / "day.itch")
            Path(path).write_bytes(synth.stream(a.synthetic, a.seed, a.start))
        for s in settings:
            end = a.end or (a.start + 590 if a.synthetic else 57_300)
            bad, seen = compare(a.itch_passive, path, symbols, *s, a.start, end, a.calibration)
            print(f"life {s[0]} ms, spacing {s[1]} ms, latency {s[2]} us, {s[3]} shares: {dict(sorted(seen.items()))}")
            print("  MATCH" if bad == 0 else f"  MISMATCH in {bad} fields")
            failed += bad > 0
            if a.synthetic:  # a check that exercises nothing proves nothing
                need = ["strict:behind", "strict:through", "checked:sweep", "lock:lock", "wide:hidden", "uniform_fills"]
                if idle := [k for k in need if seen[k] < 5]:
                    print(f"  FAIL: too few cases of {idle}")
                    failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
