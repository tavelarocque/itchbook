#!/usr/bin/env python3
"""The figure of docs/src/m8_place.md, from the committed results.

figures.py [--out docs/figures]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m7"))
from analyse import interval  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
KEY = "turn_0_checked_1ms"
BLUE, ORANGE, GREY, INK, SOFT = "#257de0", "#f47230", "#8a8a8a", "#191919", "#666666"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("docs/figures"))
    a = ap.parse_args()
    days = {}
    for line in (RESULTS / "six.tsv").read_text().splitlines()[1:]:
        k, _, _, _, *cells = line.split("\t")
        days[k] = [float(x) for x in cells]
    x = [days[f"p{p}:ahead"] for p in range(5)]
    x = [sum(v) / len(v) for v in x]
    # Behind three quarters is almost the back, and is left out of the picture.
    places = [0, 1, 2, 4]
    x = [x[p] for p in places]

    def draw(ax, rows, colour, label, shift, scale=1.0):
        got = [interval([scale * v for v in r]) for r in rows]
        at = [i + shift for i in x]
        for i, (_, low, high) in zip(at, got, strict=True):
            ax.plot([i, i], [low, high], color=colour, lw=2, alpha=0.45, solid_capstyle="round", zorder=2)
        ax.plot(at, [g[0] for g in got], "o-", color=colour, ms=7, lw=1.5, mec="white", mew=1.2, label=label, zorder=3)

    fig, (left, right) = plt.subplots(1, 2, figsize=(8.6, 3.9), dpi=160)
    draw(left, [days[f"p{p}:H_{KEY}"] for p in places], ORANGE, "Losing fills", -0.012, 100)
    draw(left, [days[f"p{p}:F_{KEY}"] for p in places], BLUE, "All other fills", 0.012, 100)
    left.set_ylim(0, 100)
    left.set_title("Share of fills avoided, %", loc="left", fontsize=10, color=INK)
    signal = [days[f"p{p}:K_fill1_{KEY}"] for p in places]
    own = [[k - b for k, b in zip(days[f"p{p}:K_fill1_{KEY}"], days[f"p{p}:B_{KEY}"], strict=True)] for p in places]
    draw(right, signal, ORANGE, "Cancel on imbalance", -0.024)
    draw(right, own, BLUE, "Cancel on the own queue, equal shares", 0)
    draw(right, [days[f"p{p}:K_blind_fill1_{KEY}"] for p in places], GREY, "Cancel at a shuffled age", 0.024)
    right.axhline(0, color="#bdbdbd", lw=1)
    right.set_title("How much better the fills left are, ticks a share", loc="left", fontsize=10, color=INK)
    for ax in (left, right):
        ax.set_xlabel("share of the queue ahead of the order", fontsize=8.5, color=SOFT)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1], ["0, front", "0.25", "0.50", "0.75", "1, back"])
        ax.grid(axis="y", color="#e6e6e6", lw=0.8)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(colors=SOFT, labelsize=8.5, length=0)
    left.legend(frameon=False, fontsize=8.5, loc="lower left")
    right.legend(frameon=False, fontsize=8.5, loc="upper right")
    fig.suptitle(
        "Only at the front does the warning favour losing fills, and the own queue says as much",
        x=0.012, ha="left", fontsize=11, color=INK,
    )  # fmt: skip
    fig.tight_layout()
    fig.savefig(a.out / "m8_place.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
