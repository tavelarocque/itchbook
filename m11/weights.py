#!/usr/bin/env python3
"""Does W hang on every stock counting the same, and how fast does it fade? Looked at after the results, old days.

    weights.py --cancels DIR --days A,B,C [--tsv OUT]

DIR is the cancels folder of m11/old_days.py. For each day the stocks are put
together in three ways: the mean, the median, and weighted by their withdrawals.
Then W for both places, if only fills later than some delay count.
"""

from __future__ import annotations

import argparse
import sys
from functools import partial
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from confirm import RULES, as_if_withdrawn, cells, m7, m9  # noqa: E402

DELAYS = {"0": 0, "1 ms": m9.MS, "100 ms": 100 * m9.MS, "1 s": 1000 * m9.MS}
FUNDS = ("IWM", "QQQ", "SPY", "TQQQ")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cancels", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    days = a.days.split(",")
    per: dict[str, list[float]] = {}
    below: dict[str, list[bool]] = {}
    for day in days:
        for rule in RULES:
            for key, how, after in (("W_own", 1, 0), ("W_follow", 3, m9.MS)):
                w, n = {}, {}
                m9.table = partial(as_if_withdrawn, neighbours=how == 3)
                for symbol, p in m9.read_day(a.cancels, day, m7.REBATES["2019"], rule, after, book_after=True).items():
                    cases = (p.how == how) & p.quiet & p.light & (p.book["ahead"] < 1)
                    if got := m9.compare(p, cells(p), cases, p.how == 0, "x"):
                        w[symbol], n[symbol] = got["W_x"], int(cases.sum())
                x, k = np.array(list(w.values())), f"{key}\t{rule}"
                per.setdefault(f"{k}\tmean", []).append(float(x.mean()))
                per.setdefault(f"{k}\tmedian", []).append(float(np.median(x)))
                per.setdefault(f"{k}\tby withdrawals", []).append(float(np.average(x, weights=list(n.values()))))
                per.setdefault(f"{k}\tindex funds", []).append(float(np.mean([w[s] for s in FUNDS if s in w])))
                per.setdefault(f"{k}\tother stocks", []).append(float(np.mean([w[s] for s in w if s not in FUNDS])))
                below.setdefault(k, []).extend(x < 0)
        for how, key in ((1, "W_own"), (3, "W_follow")):
            m9.table = partial(as_if_withdrawn, neighbours=how == 3)
            for name, after in DELAYS.items():
                w = []
                for p in m9.read_day(a.cancels, day, m7.REBATES["2019"], "checked", after, book_after=True).values():
                    cases = (p.how == how) & p.quiet & p.light & (p.book["ahead"] < 1)
                    if got := m9.compare(p, cells(p), cases, p.how == 0, "x"):
                        w.append(got["W_x"])
                per.setdefault(f"{key}\tchecked\tafter {name}", []).append(float(np.mean(w)))
    lines = ["claim\trule\tstocks\tmean\tlow\thigh\t" + "\t".join(days)]
    lines += [f"{k}\t" + "\t".join(f"{v:.6f}" for v in (*m7.interval(x), *x)) for k, x in per.items()]
    lines += [f"{k}\tstock-days below 0\t{sum(x)} of {len(x)}" for k, x in below.items()]
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
