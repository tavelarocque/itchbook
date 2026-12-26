#!/usr/bin/env python3
"""Fit a guess that also expects the moves nobody can see.

    fit.py --events DIR --days 20191230,20200130 --out m12/results/moves.tsv

M4's calibrated guess asks: of the shares that visibly left, how many stood
ahead? But an order that is replaced at its price goes to the back, and sizes
do not show it. So a real place moves up faster than any count of what is
visible. This one asks instead: when sizes fall by 100 shares without a trade,
how far does the order really move up, the unseen moves in between included?

The answer, by the share of the queue ahead of the order, is measured on the
orders of the two makers with their real places. Every stock counts the same.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maker
import numpy as np
from itchsim import Day, Sim


def flow(path: Path) -> np.ndarray:
    day, out = Day(path), np.zeros((2, 20))
    for how in ("stay", "leave"):
        sim = Sim(day)
        maker.make(sim, how)
        out += sim.flow()
    return out / out[0].sum() if out[0].sum() else out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    lines = ["day\tbin\tvisible\tmoved\tphi"]
    for day in a.days.split(","):
        with ProcessPoolExecutor(a.workers) as pool:
            seen, moved = sum(pool.map(flow, sorted((a.events / day).glob("*.ev"))))
        for k in range(20):
            lines.append(f"{day}\t{k}\t{seen[k]:.6g}\t{moved[k]:.6g}\t{min(1.0, moved[k] / seen[k]):.6f}")
    a.out.write_text("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
