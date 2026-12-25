#!/usr/bin/env python3
"""The figure of docs/src/m9_cancels.md, from the committed results.

figures.py [--out docs/figures]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MultipleLocator  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
BLUE, ORANGE, GREY, INK, SOFT = "#257de0", "#f47230", "#8a8a8a", "#191919", "#666666"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("docs/figures"))
    a = ap.parse_args()
    rows = {}
    for line in (RESULTS / "every_withdrawal_six.tsv").read_text().splitlines()[1:]:
        k, *cells = line.split("\t")
        rows[k] = [float(x) for x in cells]
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.5), dpi=160, sharey=True)
    names = [
        ("quiet_light", "The place given up", ORANGE),
        ("across", "A place on the other side", BLUE),
        ("placebo_quiet", "Placebo", GREY),
    ]
    for ax, what, title in (
        (axes[0], "drift", "Mid five seconds later, ticks"),
        (axes[1], "W", "Profit per share standing (W), ticks"),
    ):
        for y, (key, _, colour) in enumerate(names):
            mean, low, high, *days = rows[f"{what}_{key}"]
            ax.plot([low, high], [y, y], color=colour, lw=2, alpha=0.45, solid_capstyle="round", zorder=2)
            ax.plot(days, [y + 0.2] * len(days), "o", ms=3, color=colour, alpha=0.55, zorder=3)
            ax.plot(mean, y, "o", color=colour, ms=8, mec="white", mew=1.2, zorder=4)
            ax.annotate(f"{mean:+.3f}", (mean, y - 0.17), ha="center", va="bottom", fontsize=8.5, color=INK)
        ax.xaxis.set_major_locator(MultipleLocator(0.05 if what == "drift" else 0.01))
        ax.axvline(0, color="#bdbdbd", lw=1, zorder=1)
        ax.set_title(title, loc="left", fontsize=10, color=INK)
        ax.grid(axis="x", color="#e6e6e6", lw=0.8)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(colors=SOFT, labelsize=8.5, length=0)
        ax.set_xlabel("against matched ordinary moments", fontsize=8.5, color=SOFT)
    axes[0].set_yticks(range(3), [n for _, n, _ in names], color=INK, fontsize=9)
    axes[0].set_ylim(2.5, -0.55)
    fig.suptitle(
        "When an owner leaves quietly, the price moves against that side, and little of it is a loss avoided",
        x=0.012, ha="left", fontsize=10.5, color=INK,
    )  # fmt: skip
    fig.text(
        0.012, 0.012, "large dot and bar: mean and 95% interval over six days; small dots: days", fontsize=8, color=SOFT
    )
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(a.out / "m9_cancels.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
