#!/usr/bin/env python3
"""The three makers in made-up markets in which nobody knows anything (m11/random_markets.py describes them).

    chance.py --work DIR [--days 10] [--jobs 2] [--tsv OUT]

A difference between two makers that also shows up here says something about how
queues empty, and nothing about knowledge. Means over the days and their
standard errors, in ticks a share.
"""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "m11"))
from queue_market import KINDS  # noqa: E402
from random_markets import MARKETS, market  # noqa: E402

sys.path.insert(0, str(ROOT / "m12"))  # after the others, because M7 has an analyse.py too
import maker  # noqa: E402
from itchsim import Day  # noqa: E402


def in_order(data: bytes) -> bytes:
    """M11's queue markets open the stock a few seconds after its first orders. Here a day has to be in order."""
    out, i = [], 0
    while i < len(data):
        end = i + 2 + int.from_bytes(data[i : i + 2], "big")
        out.append(data[i:end])
        i = end
    return b"".join(sorted(out, key=lambda m: m[7:13]))


def one_day(job) -> dict[str, float]:
    name, seed, work, build = job
    space, d = market(name), work / f"{name}{seed}"
    d.mkdir(parents=True, exist_ok=True)
    file = d / "day.itch"
    file.write_bytes(in_order(space["day"](seed)))
    subprocess.run([build / "itch-events", "--symbols", ",".join(space["SYMBOLS"]), "--out", d, file], check=True,
                   stdout=subprocess.DEVNULL)  # fmt: skip
    file.unlink()
    out = {}
    for path in sorted(d.glob("*.ev")):
        day = Day(path)
        r = {(k, q): maker.one(day, k, q) for k in maker.MAKERS for q in ("exact", "uniform")}
        path.unlink()
        if not r["stay", "exact"]["shares"]:  # the first stock of the queue markets is halted all day
            continue
        now = {f"m.{k}": r[k, "exact"]["m"] for k in maker.MAKERS}
        now |= {f"shares.{k}": r[k, "exact"]["shares"] for k in maker.MAKERS}
        now |= {f"gain_m.{s}": r[a, "exact"]["m"] - r[b, "exact"]["m"] for s, a, b in maker.STEPS}
        now |= {f"dm.{k}.uniform": r[k, "uniform"]["m"] - r[k, "exact"]["m"] for k in maker.MAKERS}
        for k, v in now.items():
            out.setdefault(k, []).append(v)
    return {k: sum(v) / len(v) for k, v in out.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "m12")
    ap.add_argument("--markets", default=",".join([*MARKETS, *KINDS]))
    ap.add_argument("--days", type=int, default=10)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    lines = []
    with ProcessPoolExecutor(a.jobs) as pool:
        for name in a.markets.split(","):
            days = list(pool.map(one_day, [(name, 900 + k, a.work, a.build) for k in range(a.days)]))
            for k in days[0]:
                x = [d[k] for d in days]
                mean = sum(x) / len(x)
                se = math.sqrt(sum((v - mean) ** 2 for v in x) / (len(x) - 1) / len(x))
                lines.append(f"{name}\t{k}\t{mean:.6g}\t{se:.3g}")
                print(lines[-1], flush=True)
    if a.tsv:
        a.tsv.write_text("market\tmeasure\tmean\tstandard error\n" + "\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
