#!/usr/bin/env python3
"""How often would claim 2 be confirmed in markets where nobody knows anything?

    no_knowledge.py [--draws 20000]

Makes the table in section 6 of docs/src/m11_registration.md. W own gets the mean
that the comparison finds in a made-up market (m11/results/random_markets.tsv),
and everything else is as in the plan's power table: the spread of the eight old
days, five runs of days, and a correlation of 0.5 between the days of a run.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import confirm
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUNS = (1, 1, 8, 2, 1)  # days in July 2021, August 2021, December 2025, May 2026, June 2026
KEYS = [f"{rule}:{c.key}" for c in confirm.CLAIMS for rule in confirm.RULES]
MARKETS = {  # W own under the checked and under the lock rules, as in the first table of section 6
    "as on the old days": None,
    "nobody knows, trades come in runs on one side": (-0.0129, -0.0128),
    "nobody knows, young orders leave more": (-0.0059, -0.0059),
    "no pattern": (0.0, 0.0),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draws", type=int, default=20_000)
    a = ap.parse_args()
    with (ROOT / "m11" / "results" / "old_days.tsv").open() as f:
        rows = {f"{r['rule']}:{r['claim']}": r for r in csv.DictReader(f, delimiter="\t")}
    days = [k for k in rows[KEYS[0]] if k.isdigit()]
    x = np.array([[float(rows[k][d]) for d in days] for k in KEYS])
    root = np.linalg.cholesky(np.cov(x) + 1e-14 * np.eye(len(KEYS)))
    scale = [np.sqrt((1 + (n - 1) * 0.5) / n) for n in RUNS]
    rng = np.random.default_rng(20261228)
    for name, w in MARKETS.items():
        mean, n = x.mean(axis=1), 0
        if w:
            mean = np.array([*mean[:2], *w])
        for _ in range(a.draws):
            runs = [dict(zip(KEYS, mean + s * (root @ rng.standard_normal(len(KEYS))), strict=True)) for s in scale]
            n += confirm.verdicts(runs, [[i] for i in range(len(RUNS))])[1]["verdict"] == "confirmed"
        print(f"{name}\t{mean[2]:.4f}\t{mean[3]:.4f}\t{n / a.draws:.3f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
