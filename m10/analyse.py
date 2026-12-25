#!/usr/bin/env python3
"""When somebody leaves quietly, is it worth following? (docs/src/m10_follow.md)

    analyse.py --dir DIR --days A,B,C --rebates 2019 [--tsv OUT]

DIR holds what itch-cancels wrote for each day. For a delay L, only fills later
than L after the withdrawal count, for the neighbour in the same queue, for the
place that was given up and for ordinary moments alike:

    W(L) = mean V(L) after a quiet, light withdrawal - weighted mean V(L) of matched ordinary moments

The neighbour and the owner's place are matched on the book as it stood once the
order had left. Matching, weights and counts are M9's (m9/analyse.py).
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("m9_analyse", Path(__file__).resolve().parents[1] / "m9" / "analyse.py")
m9 = importlib.util.module_from_spec(spec)
sys.modules["m9_analyse"] = m9
spec.loader.exec_module(m9)

DELAYS = {
    "0": 0, "10us": 10_000, "100us": 100_000, "1ms": m9.MS, "10ms": 10 * m9.MS, "100ms": 100 * m9.MS,
    "1s": 1000 * m9.MS,
}  # fmt: skip
PRIMARY = "1ms"
KEEP = ("W", "V", "V_ordinary", "fill", "filled", "left_out")


def day_metrics(d: Path, day: str, rebates: dict[str, float]) -> dict[str, float]:
    out: dict[str, float] = {}
    for rule in m9.RULES:
        per: dict[str, dict[str, float]] = {}  # metric -> stock -> value
        for name, ns in DELAYS.items():
            if rule != "checked" and name != PRIMARY:
                continue
            for i, (symbol, p) in enumerate(sorted(m9.read_day(d, day, rebates, rule, ns, book_after=True).items())):
                news, plain = p.quiet & p.light, p.how == 0
                pick = plain & (np.random.default_rng(int(day) * 1000 + i).random(len(plain)) < 0.25)
                for who, cases, others in (
                    ("follow", (p.how == 3) & news, plain),
                    ("own", (p.how == 1) & news, plain),
                    ("placebo", pick & p.quiet, plain & ~pick),
                ):
                    got = m9.compare(p, p.cell, cases, others, "x")
                    for k in KEEP:
                        if f"{k}_x" in got:
                            per.setdefault(f"{k}_{who}_{name}", {})[symbol] = got[f"{k}_x"]
        # How much of the news is left, over the stocks that count at both delays.
        for who in ("follow", "own"):
            for name in DELAYS:
                now, then = per.get(f"W_{who}_0", {}), per.get(f"W_{who}_{name}", {})
                both = now.keys() & then.keys()
                if both and rule == "checked":
                    per[f"W0_{who}_{name}"] = {s: now[s] for s in both}
        end = "" if rule == "checked" else f"_{rule}"
        for k, x in per.items():
            out[k + end] = float(np.mean(list(x.values())))
            if k.startswith("W_"):
                out[f"stocks{k[1:]}{end}"] = len(x)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--rebates", choices=sorted(m9.REBATES), required=True)
    ap.add_argument("--one-in", type=int, default=4, help="the share of withdrawals that itch-cancels used")
    ap.add_argument("--seconds", type=int, default=21_300, help="how long the recorded part of a day is")
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    days, per = a.days.split(","), []
    for d in days:
        got = day_metrics(a.dir, d, m9.REBATES[a.rebates])
        # Quiet, light withdrawals per second, on one side of one stock.
        count = [
            int(((p.how == 1) & p.quiet & p.light).sum()) for p in m9.read_day(a.dir, d, m9.REBATES[a.rebates]).values()
        ]
        got["rate"] = float(np.mean(count)) * a.one_in / a.seconds / 2
        per.append(got)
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
