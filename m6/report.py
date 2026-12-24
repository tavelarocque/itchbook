#!/usr/bin/env python3
"""Write the results of the registered run as a document, from the committed output of analyse.py alone.

    report.py --results RESULTS.tsv --out REPORT.md [--checks DIR] [--exploratory "why"]

This was written before any test day was downloaded. It shows every quantity
that section 9 of docs/src/m6_registration.md promises, in a fixed order and
with fixed words, so the outcome cannot change what is shown. A quantity that
the run did not produce is shown as "not computed" and is never left out.
Nothing is recomputed here: verdicts are copied from the output word for word.

--checks takes the check_DAY.json files of check_day.py and lists the days
that were kept and dropped. Two figures are written next to the report.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RULES = ("strict", "checked", "lock", "front")
AGAINST_CHECKED = {"strict": "D", "lock": "disputed", "front": "front_error"}
SIZE = 0.10  # the difference that matters, in ticks
NONE = "not computed"


class Table:
    """One section of the output: metric -> (mean, low, high, sd) and the value of every day."""

    def __init__(self) -> None:
        self.days: list[str] = []
        self.rows: dict[str, list[float]] = {}

    def ci(self, k: str, scale: float = 1, digits: int = 3) -> str:
        if k not in self.rows:
            return NONE
        m, lo, hi = (f"{scale * x:.{digits}f}" for x in self.rows[k][:3])
        return f"{m} [{lo}, {hi}]"

    def mean(self, k: str, scale: float = 1, digits: int = 3) -> str:
        return f"{scale * self.rows[k][0]:.{digits}f}" if k in self.rows else NONE

    def by_day(self, k: str) -> list[str]:
        return [f"{x:.3f}" for x in self.rows[k][4:]] if k in self.rows else [NONE] * len(self.days)


def read(text: str) -> tuple[Table, Table, dict[str, str]]:
    tables, notes, now = {}, {}, None
    for line in text.splitlines():
        if line.startswith("== "):
            now = tables.setdefault("wider" if "wider" in line else "one", Table())
        elif "\t" in line:
            name, *cells = line.split("\t")
            if name == "metric":
                now.days = cells[4:]
            else:
                now.rows[name] = [float(x) for x in cells]
                if len(cells) != 4 + len(now.days):
                    raise SystemExit(f"{name}: {len(cells)} numbers for {len(now.days)} days")
        elif ": " in line:
            k, v = line.split(": ", 1)
            notes[k] = v
    if set(tables) != {"one", "wider"}:
        raise SystemExit("this is not the output of analyse.py")
    return tables["one"], tables["wider"], notes


def grid(head: list[str], rows: list[list[str]]) -> str:
    return "\n".join("| " + " | ".join(r) + " |" for r in [head, ["---"] * len(head), *rows]) + "\n"


def rules_table(t: Table) -> str:
    rows = []
    for r in RULES:
        diff = "0" if r == "checked" else t.ci(AGAINST_CHECKED[r])
        rows.append([r, t.mean(f"fill_rate_{r}", 100, 1), diff, t.mean(f"y_both_{r}")])
        rows[-1] += [t.ci(f"net_both_{r}"), t.ci(f"net_per_posted_both_{r}")]
    head = ["Rule", "Orders filled, %", "m, against checked", "Mean y", "Net per filled share", "Net per posted order"]
    return grid(head, rows)


def money_table(t: Table) -> str:
    rows = [
        [f"{who}, {r}", t.ci(f"net_{k}_{r}"), t.ci(f"net_per_posted_{k}_{r}")]
        for who, k in (("Forecast's side", "signal"), ("Both sides", "both"))
        for r in RULES[:3]
    ]
    return grid(["Orders and rule", "Net per filled share", "Net per posted order"], rows)


def controls_table(t: Table) -> str:
    rows = [
        ["V with a random side (should be near 0)", t.ci("V_random_checked")],
        ["V with perfect foresight (upper bound)", t.ci("V_oracle_checked")],
        ["Effect of the level-2 queue model on m", t.ci("L2_error")],
        ["Mean y of unfilled orders, forecast's side", t.ci("y_missed_signal_checked")],
        ["Mean y of unfilled orders, both sides", t.ci("y_missed_both_checked")],
        ["Mean y of fills, short queues", t.ci("y_both_checked_short_queue")],
        ["Mean y of fills, long queues", t.ci("y_both_checked_long_queue")],
    ]
    return grid(["Checked rules, ticks", "Mean and 95% interval"], rows)


def markout_table(t: Table) -> str:
    rows = [
        [f"{ms / 1000:g} s", t.ci(f"after_{ms}ms_signal"), t.ci(f"after_{ms}ms_both")]
        for ms in (100, 1000, 5000, 30_000)
    ]
    return grid(["After the fill", "Forecast's side", "Both sides"], rows)


def days_text(t: Table, checks: Path | None) -> str:
    if checks is None:
        return f"Days in the output: {', '.join(t.days)}.\n"
    found = {f["day"]: f for f in (json.loads(p.read_text()) for p in sorted(checks.glob("check_*.json")))}
    missing = [d for d in t.days if d not in found]
    if missing:
        raise SystemExit(f"no check file for {', '.join(missing)}")
    rows = []
    for d, f in sorted(found.items()):
        why = [f"{k}: {text}" for k, (v, text) in f["rules"].items() if v != "pass"]
        rows.append([d, f["file"], f["verdict"], "; ".join(why) or "passes every rule", "yes" if d in t.days else "no"])
    return grid(["Day", "File", "Check", "Reason", "In the results"], rows)


def write(one: Table, wider: Table, notes: dict[str, str], source: str, exploratory: str | None, days: str) -> str:
    verdict = {k: notes.get(k, "no verdict, because a measure could not be computed") for k in ("V", "D")}
    confirm = [
        ["V", one.ci("V_signal_checked"), one.ci("V_signal_lock"), verdict["V"]],
        ["D", one.ci("D"), one.ci("D_lock"), verdict["D"]],
    ]
    per_day = [
        [name, *one.by_day(k)]
        for name, k in (
            ("Edge before filling", "edge"),
            ("V", "V_signal_checked"),
            ("V, lock rules", "V_signal_lock"),
            ("D", "D"),
            ("D, lock rules", "D_lock"),
        )
    ]
    gate = "not computed"
    if "edge" in one.rows:
        gate = "passed" if one.rows["edge"][1] > 0 else "failed"
    a, b = (notes.get(f"prediction, {k}", NONE) for k in ("forecast's side fills less", "proved sweeps are worse"))
    predictions = [
        ["(a) The forecast's side fills less often", one.ci("fill_gap", 100, 1) + " points", a],
        ["(b) Fills proved later are worse fills", one.ci("proof_gap") + " ticks", b],
    ]
    wide = [
        ["Edge before filling", wider.ci("edge"), "the same"],
        ["V", wider.ci("V_signal_checked"), wider.ci("V_signal_lock")],
        ["D", wider.ci("D"), wider.ci("D_lock")],
    ]
    warning = f"**Exploratory: {exploratory}. Nothing here is a registered result.**\n\n" if exploratory else ""
    return f"""# M6 results: do the forecasts survive being filled?

{warning}_Written by `m6/report.py` from `{source}`. The questions, measures, rules and verdict wording are in \
`docs/src/m6_registration.md`. Units are ticks of one cent. Brackets are intervals over the days: 97.5% for V and D, \
95% for everything else. The size that matters is {SIZE:.2f} ticks._

## Days

{days}
## The two confirmatory measures

V is how much better a filled order does on the forecast's side than on both sides. D is how much the average filled \
order changes when only fills proved by a later trade are counted. A verdict must hold under the lock rules too.

{grid(["Measure", "Checked rules", "Lock rules", "Registered verdict"], confirm)}
The gate for V is the forecast's edge before filling: {one.ci("edge")}, **{gate}**.

{grid(["By day", *one.days], per_day)}
![V, D and the edge, by day](FIGURE_DAYS)

## The two registered predictions

{grid(["Prediction", "Estimate", "Outcome"], predictions)}
## The fill rules

Both sides, one-tick spreads. The first difference in the table is D.

{rules_table(one)}
![The fill rules compared](FIGURE_RULES)

## Money

Net of fees, selling at the bid or buying at the ask 5 seconds after the decision. The two columns are always shown \
together, because a rule can look worse in one and better in the other. Registered statement: \
**{notes.get("profit", NONE)}**.

{money_table(one)}
## Controls and descriptions

{controls_table(one)}
Mid move after the fill, in the order's favour, checked rules:

{markout_table(one)}
## Spreads wider than one tick

Secondary, with no verdicts. The checked rule was not tested on real orders here.

{grid(["Measure", "Checked rules", "Lock rules"], wide)}
{rules_table(wider)}
{money_table(wider)}
{controls_table(wider)}
{markout_table(wider)}
## Limits

The replay runs as if the simulated order had not been there. The results are for 100 shares, five seconds, NASDAQ's \
own book and very active stocks. After a cancellation the feed cannot show whether the order would have traded.
"""


# ---- figures ------------------------------------------------------------------
INK, SOFT, GRID, AXIS, BLUE, ORANGE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0", "#f47230"


def style(ax, title: str) -> None:
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.axvspan(-SIZE, SIZE, color="#f1f1f1", lw=0, zorder=0)
    ax.axvline(0, color=AXIS, lw=1, zorder=1)
    ax.grid(axis="x", color=GRID, lw=0.6, zorder=0)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.tick_params(colors=SOFT, labelsize=8.5, length=0)


def interval_row(ax, y: float, row: list[float], colour: str) -> None:
    m, lo, hi, _, *days = row
    ax.plot([lo, hi], [y, y], color=colour, lw=2, solid_capstyle="round", zorder=3)
    ax.plot([m], [y], "o", color=colour, ms=8, mec="white", mew=1.5, zorder=4)
    ax.plot(days, [y - 0.26] * len(days), "o", color=colour, ms=4, alpha=0.55, mew=0, zorder=3)
    ax.annotate(f"{m:.3f}", (m, y), (0, 8), textcoords="offset points", ha="center", fontsize=8.5, color=INK)


def figures(one: Table, stem: Path) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = []
    plans = [
        (
            "days",
            [
                ("Edge before filling", "edge", SOFT),
                ("V, checked rules", "V_signal_checked", BLUE),
                ("V, lock rules", "V_signal_lock", ORANGE),
                ("D, checked rules", "D", BLUE),
                ("D, lock rules", "D_lock", ORANGE),
            ],
            "Edge, V and D over the days",
            "ticks per filled share (the edge: per decision)",
        ),
        (
            "rules",
            [
                ("Strict: only fills proved later", "D", BLUE),
                ("Lock: also when a price locks", "disputed", BLUE),
                ("Front: reaching the front counts", "front_error", BLUE),
            ],
            "How much better the average fill looks than under the checked rules",
            "ticks per filled share",
        ),
    ]
    for name, rows, title, unit in plans:
        fig, ax = plt.subplots(figsize=(7.2, 0.95 + 0.62 * len(rows)), dpi=160)
        for i, (_, k, colour) in enumerate(rows):
            if k in one.rows:
                interval_row(ax, -i, one.rows[k], colour)
            else:
                ax.annotate(NONE, (0, -i), (6, -3), textcoords="offset points", fontsize=8.5, color=SOFT)
        style(ax, title)
        ax.set_yticks([-i for i in range(len(rows))], [r[0] for r in rows])
        ax.tick_params(axis="y", labelcolor=INK)
        ax.set_ylim(-len(rows) + 0.45, 0.6)
        lo, hi = ax.get_xlim()
        ax.set_xlim(min(lo, -1.6 * SIZE), max(hi, 1.6 * SIZE))
        note = "large dot and bar: mean and interval; small dots: days; grey band: below the size that matters"
        ax.set_xlabel(f"{unit}\n{note}", fontsize=8, color=SOFT)
        fig.tight_layout()
        path = stem.with_name(f"{stem.name}_{name}.png")
        fig.savefig(path)
        plt.close(fig)
        out.append(path)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--checks", type=Path)
    ap.add_argument("--exploratory", help="why this is not the registered run")
    a = ap.parse_args()
    one, wider, notes = read(a.results.read_text())
    text = write(one, wider, notes, a.results.name, a.exploratory, days_text(one, a.checks))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    days, rules = figures(one, a.out.with_suffix(""))
    a.out.write_text(text.replace("FIGURE_DAYS", days.name).replace("FIGURE_RULES", rules.name))
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
