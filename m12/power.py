#!/usr/bin/env python3
"""How often would the test of docs/src/m12_registration.md say what, if the new days are like the old ones?

    power.py [--draws 40000]

The eight old days give the means and covariances of the four numbers behind the
claims. The days of a run are alike with a correlation of 0.5. `wrong` puts the
true mean of a claim on its bound, so it counts how often a claim that is just
not true would be confirmed.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

import confirm
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUNS = (1, 1, 8, 2, 1)  # days in July 2021, August 2021, December 2025, May 2026, June 2026
YEARS = (0, 0, 1, 2, 2)
KEYS = [f"{rule}:{c.key}" for c in confirm.CLAIMS for rule in confirm.RULES]


def old_days() -> np.ndarray:
    with (ROOT / "m12" / "results" / "old_days.tsv").open() as f:
        rows = {f"{r['rule']}:{r['number']}": r for r in csv.DictReader(f, delimiter="\t")}
    days = [k for k in next(iter(rows.values())) if k.isdigit()]
    return np.array([[float(rows[k][d]) for d in days] for k in KEYS])


def frequencies(mean, cov, runs, draws, rng, alike=0.5, year=0.0) -> list[Counter]:
    confirm.test.CLAIMS = confirm.CLAIMS
    scale = [np.sqrt((1 + (n - 1) * alike) / n) for n in runs]
    root, out = np.linalg.cholesky(cov + 1e-14 * np.eye(len(mean))), [Counter(), Counter(), Counter()]
    for _ in range(draws):
        z = rng.standard_normal((len(runs), len(mean)))
        if year:  # a part of the variance is common to the runs of a year
            z = np.sqrt(1 - year) * z + np.sqrt(year) * rng.standard_normal((3, len(mean)))[list(YEARS)]
        x = [mean + s * (root @ v) for s, v in zip(scale, z, strict=True)]
        got = confirm.test.verdicts([dict(zip(KEYS, v, strict=True)) for v in x], [[i] for i in range(len(runs))])
        said = [r["verdict"] for r in got]
        for c, v in zip(out, [*said, "confirmed" if set(said) == {"confirmed"} else "not both"], strict=True):
            c[v] += 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draws", type=int, default=20_000)
    a = ap.parse_args()
    x, rng = old_days(), np.random.default_rng(20261227)
    mean, cov = x.mean(axis=1), np.cov(x)
    bounds = np.array([c.bound for c in confirm.CLAIMS for _ in confirm.RULES])
    print("case\t" + "\t".join([*(c.key for c in confirm.CLAIMS), "both"]))
    half = bounds + (mean - bounds) / 2
    for name, m, c, runs, year in (
        ("five runs", mean, cov, RUNS, 0),
        ("four runs", mean, cov, RUNS[1:], 0),
        ("days that vary twice as much", mean, 4 * cov, RUNS, 0),
        ("four runs, twice as much", mean, 4 * cov, RUNS[1:], 0),
        ("half the effect", half, cov, RUNS, 0),
        ("half the effect, twice as much", half, 4 * cov, RUNS, 0),
        ("wrong", bounds, cov, RUNS, 0),
        ("wrong, half of the variance common to a year", bounds, cov, RUNS, 0.5),
    ):
        got = frequencies(m, c, runs, a.draws, rng, year=year)
        print(f"{name}\t" + "\t".join(f"{x['confirmed'] / a.draws:.3f}" for x in got))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
