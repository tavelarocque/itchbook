#!/usr/bin/env python3
"""The figure of docs/src/m10_follow.md, from the committed results.

figures.py [--out docs/figures]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
BLUE, ORANGE, GREY, INK, SOFT = "#257de0", "#f47230", "#8a8a8a", "#191919", "#666666"
DELAYS = {
    "0": "none",
    "10us": "10 µs",
    "100us": "100 µs",
    "1ms": "1 ms",
    "10ms": "10 ms",
    "100ms": "0.1 s",
    "1s": "1 s",
}
WHO = (
    ("own", "The place given up", ORANGE),
    ("follow", "Another place in the queue", BLUE),
    ("placebo", "Placebo", GREY),
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("docs/figures"))
    a = ap.parse_args()
    rows = {}
    for line in (RESULTS / "every_withdrawal_six.tsv").read_text().splitlines()[1:]:
        k, *cells = line.split("\t")
        rows[k] = [float(x) for x in cells]
    fig, (left, right) = plt.subplots(1, 2, figsize=(8.6, 3.7), dpi=160, sharey=True, width_ratios=(2.3, 1))
    for i, (key, name, colour) in enumerate(WHO):
        x = [k + (i - 1) * 0.14 for k in range(len(DELAYS))]
        y = [rows[f"W_{key}_{d}"] for d in DELAYS]
        left.plot(x, [v[0] for v in y], "o-", color=colour, lw=1.6, ms=6, mec="white", mew=1, label=name, zorder=3)
        left.vlines(x, [v[1] for v in y], [v[2] for v in y], color=colour, lw=2, alpha=0.4, zorder=2)
        for k, end in enumerate(("", "_lock")):
            mean, low, high, *days = rows[f"W_{key}_1ms{end}"]
            at = k + (i - 1) * 0.24
            right.vlines(at, low, high, color=colour, lw=2, alpha=0.4, zorder=2)
            right.plot([at + 0.08] * len(days), days, "o", ms=2.6, color=colour, alpha=0.5, zorder=2)
            right.plot(at, mean, "o", color=colour, ms=7, mec="white", mew=1, zorder=3)
    left.set_xticks(range(len(DELAYS)), DELAYS.values())
    left.set_xlabel("time that a cancel needs", fontsize=8.5, color=SOFT)
    left.set_title("Profit per share standing against ordinary moments (W), ticks", loc="left", fontsize=9.5, color=INK)
    left.legend(frameon=False, fontsize=8.5, loc="lower right", labelcolor=INK)
    right.set_xticks((0, 1), ("trades reach\nthe order", "opposite quote\nis enough"))
    right.set_xlabel("when an order counts as filled", fontsize=8.5, color=SOFT)
    right.set_xlim(-0.5, 1.5)
    right.set_title("At 1 ms, by fill rule", loc="left", fontsize=9.5, color=INK)
    for ax in (left, right):
        ax.axhline(0, color="#bdbdbd", lw=1, zorder=1)
        ax.grid(axis="y", color="#e6e6e6", lw=0.8)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(colors=SOFT, labelsize=8.5, length=0)
    fig.text(
        0.012, 0.012, "large dot and bar: mean and 95% interval over six days; small dots: days", fontsize=8, color=SOFT
    )
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(a.out / "m10_follow.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
