#!/usr/bin/env python3
"""The main numbers of M9 once more, by other means, and one harder comparison.

    rebuild.py --dir DIR --days A,B,C [--against m9/results/six.tsv]

Written from docs/src/m9_cancels.md and not from analyse.py, with data frames
and joins where that uses counting arrays.

The harder comparison matches a withdrawal on the book as it stood once the
order was gone. The owner's queue is then shorter in both groups, so a loss that
comes only from the missing shares cannot show up as W.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

LISTED_ON_NASDAQ = ("Q", "G", "S")
KEYS = ["side", "half_hour", "imbalance", "place", "long_queue", "pace", "calm"]
T = {1: 12.7062, 5: 2.5706, 7: 2.3646}


def places(d: Path, day: str) -> pd.DataFrame:
    s = pd.read_csv(d / f"{day}.scenes.tsv.gz", sep="\t")
    f = pd.read_csv(d / f"{day}.fills.tsv.gz", sep="\t")
    names = pd.read_csv(d / f"{day}.names.tsv", sep="\t", keep_default_na=False)
    s = s.merge(names, on="locate")  # in the order of s
    s["rebate"] = np.where(s.category.isin(LISTED_ON_NASDAQ), 0.15, 0.20)
    s["up"] = 1 - 2 * s.side
    f = f[f.rules == 1].join(s[["price", "rebate", "up"]], on="row")
    f["scored"] = (f.trading1 == 1) & (f.bid1 > 0) & (f.ask1 > f.bid1)
    f["profit"] = f.shares / 100 * (f.up * ((f.bid1 + f.ask1) / 2 - f.price) / 100 + f.rebate)
    f["part"] = f.shares / 100
    per = f.groupby("row").agg(profit=("profit", "sum"), part=("part", "sum"), scored=("scored", "all"))
    s = s.join(per)
    s = s.fillna({"profit": 0.0, "part": 0.0})
    s["scored"] = s.scored.isna() | (s.scored == True)  # noqa: E712
    # What a twin belongs to: the withdrawal in the row before.
    share = s["size"] / s.level
    s["of_queue"] = np.where(s.how == 2, share.shift(1), share)
    return s[(s.end == 0) & s.scored].copy()


def describe(s: pd.DataFrame, level: pd.Series) -> pd.DataFrame:
    """The matching table of the document, for one stock. `level` is the queue that is matched on."""
    plain = s[s.how == 0]
    edges = [plain.busy.quantile(q) for q in (0.2, 0.4, 0.6, 0.8)]
    out = pd.DataFrame(index=s.index)
    out["side"] = s.side
    out["half_hour"] = s.ts // (1800 * 10**9)
    tilt = (level - s.opposite) / (level + s.opposite)
    out["imbalance"] = np.clip(np.floor((tilt + 1) / 0.4 + 1e-9), 0, 4)
    ahead = s.ahead / level
    out["place"] = np.where(s.ahead == 0, 0, np.where(ahead <= 0.5, 1, 2))
    out["long_queue"] = level > plain.level.median()
    out["pace"] = sum((s.busy > e).astype(int) for e in edges)
    out["calm"] = sum((s.quiet >= t).astype(int) for t in (10**7, 10**8, 10**9))
    return out


def difference(s: pd.DataFrame, k: pd.DataFrame, cases: pd.Series) -> float | None:
    plain = s.how == 0
    usual = pd.concat([k[plain], s.loc[plain, ["profit"]]], axis=1).groupby(KEYS).profit.agg(["mean", "size"])
    usual = usual[usual["size"] >= 5]["mean"].rename("usual")
    got = pd.concat([k[cases], s.loc[cases, ["profit", "part"]]], axis=1).merge(usual, left_on=KEYS, right_index=True)
    if len(got) < 500 or (got.part > 0).sum() < 100:
        return None
    return float((got.profit - got.usual).mean())


def day_numbers(d: Path, day: str) -> dict[str, float]:
    per: dict[str, list[float]] = {}
    for _, s in places(d, day).groupby("symbol"):
        quiet_light = (s.quiet >= 10**7) & (s.of_queue < 0.25)
        before = describe(s, s.level)
        # Afterwards the order is gone from the owner's queue, and from the other side as seen by its twin.
        gone = s["size"].where(s.how == 1, 0)
        after = describe(s, s.level - gone)
        for name, k, cases in (
            ("W_quiet_light", before, (s.how == 1) & quiet_light),
            ("W_across", before, (s.how == 2) & quiet_light),
            ("W_quiet_light_book_after", after, (s.how == 1) & quiet_light),
            ("W_quiet_tiny_book_after", after, (s.how == 1) & quiet_light & (s.of_queue < 0.1)),
        ):
            x = difference(s, k, cases)
            if x is not None:
                per.setdefault(name, []).append(x)
    return {k: float(np.mean(v)) for k, v in per.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--against", type=Path)
    a = ap.parse_args()
    days = a.days.split(",")
    per = [day_numbers(a.dir, d) for d in days]
    want = {}
    if a.against:
        head, *body = [line.split("\t") for line in a.against.read_text().splitlines()]
        want = {r[0]: dict(zip(head[4:], map(float, r[4:]), strict=True)) for r in body}
    worst = 0.0
    for k in per[0]:
        x = np.array([p[k] for p in per])
        half = T[len(x) - 1] * x.std(ddof=1) / np.sqrt(len(x))
        print(
            f"{k:26} {x.mean():8.4f} [{x.mean() - half:.4f}, {x.mean() + half:.4f}]  " + " ".join(f"{v:.4f}" for v in x)
        )
        if k in want:
            worst = max(worst, *(abs(v - want[k][d]) for v, d in zip(x, days, strict=True)))
    if want:
        print(f"largest difference from {a.against}: {worst:.1e}", "MATCH" if worst < 1e-6 else "DIFFERENT")
    return int(worst >= 1e-6)


if __name__ == "__main__":
    sys.exit(main())
