#!/usr/bin/env python3
"""The figures of docs/src/m12_simulator.md, from the committed results.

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
ORDER = ("pessimistic", "calibrated", "front3", "power3", "power2", "uniform", "log", "optimistic")


def by_length(out: Path) -> None:
    got = {}
    for line in (RESULTS / "wide.tsv").read_text().splitlines()[1:]:
        group, _, ahead, measure, *cells = line.split("\t")
        if group != "all":
            got[int(group), measure] = (int(ahead), [float(v) for v in cells[:3]])
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.9), dpi=160, sharey=True)
    for ax, maker, title in zip(axes, ("stay", "leave"), ("stays", "leaves on the signal"), strict=True):
        for queue, colour, label in (("uniform", ORANGE, "Uniform guess"), ("pessimistic", BLUE, "Pessimistic guess")):
            rows = [got[g, f"dm.{maker}.{queue}"][1] for g in range(1, 6)]
            for g, (_, low, high) in enumerate(rows):
                ax.plot([g, g], [low, high], color=colour, lw=2, alpha=0.45, solid_capstyle="round", zorder=2)
            ax.plot([r[0] for r in rows], "o-", color=colour, ms=7, lw=1.5, mec="white", mew=1.2, label=label, zorder=3)
        ax.axhline(0, color=INK, lw=1)
        ax.text(4.35, 0.003, "real place", fontsize=8.5, color=INK, ha="right", va="bottom")
        ax.set_title(f"The maker that {title}", loc="left", fontsize=10, color=INK)
        ax.set_xticks(range(5), [f"{got[g, 'm.stay'][0]:,}" for g in range(1, 6)])
        ax.set_xlabel("shares ahead on joining, middle stock of each fifth", fontsize=8.5, color=SOFT)
        ax.grid(axis="y", color="#e6e6e6", lw=0.8)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        ax.tick_params(colors=SOFT, labelsize=8.5, length=0)
    axes[0].set_ylabel("error in the profit per share, ticks", fontsize=8.5, color=SOFT)
    axes[0].legend(frameon=False, fontsize=8.5, loc="upper left")
    fig.suptitle("The truth lies between two guesses, and they move apart as the queue gets longer", x=0.012, ha="left",
                 fontsize=11, color=INK)  # fmt: skip
    fig.tight_layout()
    fig.savefig(out / "m12_length.png")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("docs/figures"))
    a = ap.parse_args()
    got = {}
    for line in (RESULTS / "six.tsv").read_text().splitlines()[1:]:
        group, rule, position, measure, maker, queue, *cells = line.split("\t")
        if (group, rule, position) == ("one tick", "checked", "limited"):
            got[measure, maker, queue] = [float(v) for v in cells[:3]]

    def draw(ax, rows, shift, colour, label):
        for y, (mean, low, high) in enumerate(rows):
            ax.plot([low, high], [y + shift] * 2, color=colour, lw=2, alpha=0.45, solid_capstyle="round", zorder=2)
            ax.plot(
                mean, y + shift, "o", color=colour, ms=7, mec="white", mew=1.2, zorder=3, label=None if y else label
            )

    fig, (left, right) = plt.subplots(1, 2, figsize=(8.6, 4.1), dpi=160)
    draw(left, [got["dm", "stay", q] for q in ORDER], -0.14, BLUE, "The maker that stays")
    draw(left, [got["dm", "leave", q] for q in ORDER], 0.14, ORANGE, "The maker that leaves on the signal")
    left.set_yticks(range(len(ORDER)), [q.capitalize() for q in ORDER])
    left.set_title("Error in the profit per share, ticks", loc="left", fontsize=10, color=INK)
    names = ("exact", *ORDER)
    draw(right, [got["gain_m", "leaving", q] for q in names], 0, GREY, "")
    draw(right, [got["gain_m", "leaving", "exact"]], 0, INK, "")
    right.set_yticks(range(len(names)), ["Real place", *(q.capitalize() for q in ORDER)])
    right.set_title("What leaving seems to change, ticks a share", loc="left", fontsize=10, color=INK)
    left.set_xticks([-0.05, 0, 0.05, 0.10, 0.15], ["-0.05", "0", "0.05", "0.10", "0.15"])
    right.set_xticks([-0.08, -0.04, 0, 0.04], ["-0.08", "-0.04", "0", "0.04"])
    for ax in (left, right):
        ax.axvline(0, color="#bdbdbd", lw=1, zorder=1)
        ax.invert_yaxis()
        ax.grid(axis="x", color="#e6e6e6", lw=0.8)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        ax.tick_params(colors=SOFT, labelsize=8.5, length=0)
    left.legend(frameon=False, fontsize=8.5, loc="lower left", bbox_to_anchor=(-0.02, -0.27))
    fig.suptitle(
        "The uniform guess hides about half of what it costs to leave", x=0.012, ha="left", fontsize=11, color=INK
    )
    fig.tight_layout()
    fig.savefig(a.out / "m12_guess.png")
    by_length(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
