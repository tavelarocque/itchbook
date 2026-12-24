#!/usr/bin/env python3
"""The figure of docs/src/m7_cancel.md, from the committed results.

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
DELAYS = ["0", "10us", "100us", "1ms", "10ms", "100ms"]
LABELS = ["none", "10 µs", "100 µs", "1 ms", "10 ms", "100 ms"]
BLUE, ORANGE, INK, SOFT = "#257de0", "#f47230", "#191919", "#666666"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("docs/figures"))
    a = ap.parse_args()
    rows = {}
    for line in (RESULTS / "six_imbalance.tsv").read_text().splitlines()[1:]:
        k, *cells = line.split("\t")
        rows[k] = [100 * float(x) for x in cells]
    fig, ax = plt.subplots(figsize=(7.2, 3.7), dpi=160)
    for letter, name, colour, shift in (("H", "Losing fills", ORANGE, -0.09), ("F", "All other fills", BLUE, 0.09)):
        got = [rows[f"{letter}_turn_0_checked_{d}"] for d in DELAYS]
        x = [i + shift for i in range(len(DELAYS))]
        for xi, (_, low, high, *days) in zip(x, got, strict=True):
            ax.plot([xi, xi], [low, high], color=colour, lw=2, alpha=0.45, solid_capstyle="round", zorder=2)
            ax.plot([xi] * len(days), days, "o", ms=2.5, color=colour, alpha=0.5, zorder=3)
        ax.plot(x, [g[0] for g in got], "o-", color=colour, ms=7, lw=1.5, mec="white", mew=1.2, label=name, zorder=4)
    ax.set_title("The signal warns before good fills as often as before bad ones", loc="left", fontsize=11, color=INK)
    ax.set_xticks(range(len(DELAYS)), LABELS)
    ax.set_ylim(0, 100)
    ax.set_ylabel("share of fills avoided, %", fontsize=9, color=SOFT)
    ax.set_xlabel(
        "time for the cancel to take effect\nlarge dot and bar: mean and 95% interval; small dots: days",
        fontsize=8.5,
        color=SOFT,
    )
    ax.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(colors=SOFT, labelsize=9, length=0)
    ax.legend(frameon=False, fontsize=9, loc="lower left")
    fig.tight_layout()
    fig.savefig(a.out / "m7_warning.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
