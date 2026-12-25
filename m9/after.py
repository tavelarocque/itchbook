#!/usr/bin/env python3
"""Questions asked after the results of docs/src/m9_cancels.md were known.

    after.py --dir DIR --days A,B,C --rebates 2019 [--tsv OUT]

The same comparison as analyse.py, for parts of the light withdrawals that the
design did not name: by how long the best prices had been still, and by what
imbalance showed. Nothing here was predicted, so it can suggest and not confirm.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("m9_analyse", Path(__file__).resolve().parent / "analyse.py")
m9 = importlib.util.module_from_spec(spec)
sys.modules["m9_analyse"] = m9
spec.loader.exec_module(m9)


def stock_metrics(p) -> dict[str, float]:
    a, b = (p.how == 1) & p.light, p.how == 0
    still, i = 10 ** p.book["calm"] - 1, p.book["imbalance"]
    out = {}
    for name, x in (
        ("still_10ms_to_100ms", (still >= 1e7) & (still < 1e8)),
        ("still_100ms_to_1s", (still >= 1e8) & (still < 1e9)),
        ("still_over_1s", still >= 1e9),
        ("quiet_book_against", p.quiet & (i < -0.2)),
        ("quiet_book_even", p.quiet & (i >= -0.2) & (i <= 0.2)),
        ("quiet_book_in_favour", p.quiet & (i > 0.2)),
    ):
        got = m9.compare(p, p.cell, a & x, b, name)
        out |= {k: v for k, v in got.items() if k.split("_")[0] in ("W", "V", "fill", "filled", "drift", "left")}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--rebates", choices=sorted(m9.REBATES), required=True)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    days, per = a.days.split(","), []
    for d in days:
        stocks = [stock_metrics(p) for p in m9.read_day(a.dir, d, m9.REBATES[a.rebates]).values()]
        day = {}
        for k in sorted({k for x in stocks for k in x}):
            v = [x[k] for x in stocks if k in x]
            day[k] = float(np.mean(v))
            if k.startswith("W_"):
                day["stocks" + k[1:]] = len(v)
        per.append(day)
    lines = ["metric\tmean\tlow\thigh\t" + "\t".join(days)]
    for k in sorted({k for p in per for k in p}):
        x = [p.get(k, float("nan")) for p in per]
        lines.append(f"{k}\t" + "\t".join(f"{v:.6f}" for v in (*m9.interval([v for v in x if np.isfinite(v)]), *x)))
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
