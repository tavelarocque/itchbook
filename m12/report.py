#!/usr/bin/env python3
"""Write the results of the registered run of M12 as a document, from the committed output of confirm.py alone.

    report.py RESULTS.tsv --days A/B,C/D --out REPORT.md [--strict WITHOUT_M6.tsv] [--ticks DIR]
              [--old m12/results/old_days.tsv] [--exploratory "why"]

This was written before any test day was downloaded. What is shown, its order
and the sentence for each verdict are fixed here, so the outcome cannot change
them. A number that is missing is shown as "not computed", and a number that has
no place here is an error, so nothing can be left out in silence. Nothing is
worked out again: verdicts are copied word for word. One figure is written next
to the report.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NONE = "not computed"
BOUND = {"stay": 0.02, "leave_more": 0.01}
CLAIM = {
    "stay": "For the maker that stays, the error of the uniform guess is above 0.02 ticks a share.",
    "leave_more": "Per filled share, the error for the maker that leaves is larger than the error for the one that "
    "stays, by more than 0.01 ticks.",
}
SENTENCE = {
    ("stay", "confirmed"): "On days that nobody had looked at, the uniform guess made the maker that stays look better "
    "than it is, by more than 0.02 ticks a share. It does so under both sets of rules for the fills.",
    ("leave_more", "confirmed"): "On days that nobody had looked at, the uniform guess flattered each share of the "
    "maker that leaves by over 0.01 ticks more than a share of the one that stays. A guess that was checked with one "
    "strategy was not checked for the other.",
    ("stay", "not shown"): "These days do not show an error above 0.02 ticks a share. That is no proof of a smaller "
    "one. The interval says which sizes remain possible.",
    ("leave_more", "not shown"): "These days do not show that the guess flatters the two makers differently by more "
    "than 0.01 ticks a share. That is no proof that it treats them alike. The interval says what remains possible.",
}
for _k in CLAIM:
    SENTENCE[_k, "depends on the disputed fills"] = (
        "It holds under the checked rules and not under both. So it hangs on fills that are in doubt, and it is not "
        "confirmed."
    )
    SENTENCE[_k, "no test"] = "Fewer than four runs of days have a number, and the plan allows no verdict then."

# The table of choices: a row, the number for stay, the number for leave minus stay.
CHOICES = [
    ("As registered: the average stock, one second after the fill", "stay", "leave_more"),
    ("The middle stock of the day", "stay_median", "leave_more_median"),
    ("All filled shares in one heap", "stay_pooled", "leave_more_pooled"),
    ("Five seconds after the fill", "stay_5s", "leave_more_5s"),
    ("Thirty seconds after the fill", "stay_30s", "leave_more_30s"),
    ("Without stocks between 9.50 and 10.50 dollars", "stay_not10", "leave_more_not10"),
]
# name, what it says, times, digits, unit
OTHERS = [
    ("leave", "Error of the uniform guess, maker that leaves", 1, 3, ""),
    ("stay_short", "Error, stay, fifth with the shortest queues", 1, 3, ""),
    ("stay_long", "Error, stay, fifth with the longest queues", 1, 3, ""),
    ("leave_short", "Error, leave, fifth with the shortest queues", 1, 3, ""),
    ("leave_long", "Error, leave, fifth with the longest queues", 1, 3, ""),
    ("stay_part", "Stocks in which the error for stay is above zero", 100, 0, "%"),
    ("leave_more_part", "Stocks in which leave minus stay is above zero", 100, 0, "%"),
    ("ahead", "Shares ahead of the staying maker when it joins", 1, 0, ""),
    ("profit_stay", "Profit per share with the real place, stay", 1, 3, ""),
    ("profit_leave", "Profit per share with the real place, leave", 1, 3, ""),
    ("leaving", "What leaving costs with the real place", 1, 3, ""),
    ("place", "Of that, the lost place", 1, 3, ""),
    ("stay_ticks", "Error in ticks earned on a day, stay", 1, 0, ""),
    ("leave_ticks", "Error in ticks earned on a day, leave", 1, 0, ""),
    ("stay_pessimistic", "Error of the pessimistic guess, stay", 1, 3, ""),
    ("leave_pessimistic", "Error of the pessimistic guess, leave", 1, 3, ""),
    ("stay_power3", "Error of power3, stay", 1, 3, ""),
    ("leave_power3", "Error of power3, leave", 1, 3, ""),
    ("stay_between", "Real m between pessimistic and uniform, stay", 100, 0, "%"),
    ("leave_between", "Real m between pessimistic and uniform, leave", 100, 0, "%"),
    ("stay_shares", "More shares filled with the uniform guess, stay", 100, 1, "%"),
    ("leave_shares", "More shares filled with the uniform guess, leave", 100, 1, "%"),
    ("stay_early", "Of the shares with the uniform guess, too early, stay", 100, 0, "%"),
    ("leave_early", "Of the shares with the uniform guess, too early, leave", 100, 0, "%"),
]


class Results:
    def __init__(self, path: Path) -> None:
        with path.open() as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.days = [k for k in rows[0] if k.isdigit()]
        self.rows = {(r["number"], r["rule"]): r for r in rows}
        if len(self.rows) != len(rows):
            raise SystemExit("a number is there twice")

    def value(self, name: str, rule: str = "checked", cell: str = "mean") -> float:
        r = self.rows.get((name, rule))
        return float(r[cell]) if r and r[cell] else math.nan

    def show(self, name: str, rule: str = "checked", times: float = 1, digits: int = 3, unit: str = "") -> str:
        m, low, high = (self.value(name, rule, c) for c in ("mean", "low", "high"))
        if math.isnan(m):
            return NONE
        return f"{times * m:,.{digits}f}{unit} [{times * low:,.{digits}f}, {times * high:,.{digits}f}]"

    def alone(self, name: str, rule: str = "checked", times: float = 1, digits: int = 3, unit: str = "") -> str:
        m = self.value(name, rule)
        return NONE if math.isnan(m) else f"{times * m:,.{digits}f}{unit}"


def grid(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] + ["---:"] * (len(head) - 1), *rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in lines) + "\n"


def leftover(r: Results) -> list[str]:
    """Numbers of the output that this report would not show."""
    shown = {(k, rule) for k in ("stay", "leave_more") for rule in ("checked", "lock")}
    shown |= {(k, rule) for row in CHOICES for k in row[1:] for rule in ("checked", "lock")}
    shown |= {(o[0], rule) for o in OTHERS for rule in ("checked", "lock")}
    return sorted(f"{k} {rule}" for k, rule in r.rows if (k, rule) not in shown)


def claim_text(r: Results, old: Results, k: str, seen: bool) -> str:
    row = r.rows[k, "checked"]
    verdict = row["verdict"]
    sentence = SENTENCE[k, verdict]
    if seen:  # a rehearsal
        sentence = sentence.replace("On days that nobody had looked at", "On days that were used before")
    lines = [f"**{CLAIM[k]}**", "", f"Verdict: **{verdict}**. {sentence}", ""]
    table = []
    for rule in ("checked", "lock"):
        x = r.rows[k, rule]
        table.append([rule.capitalize() + " rules", r.show(k, rule), f"{float(x['p']):.4f}", f"{float(x['holm']):.4f}"])
    lines.append(grid(["", "Mean over the runs, 95% interval", "p against the bound", "p after Holm"], table))
    low, high, before = r.value(k, cell="low"), r.value(k, cell="high"), old.value(k)
    if not math.isnan(high) and not math.isnan(before):
        inside = "inside" if low <= before <= high else "outside"
        lines.append(f"On the old days it was {before:.3f}, which lies {inside} the interval of the checked rules.")
        if high < BOUND[k]:
            lines.append(f"The whole interval lies below the bound of {BOUND[k]}.")
    lines.append(typical(r, k))
    return "\n".join(lines) + "\n"


def typical(r: Results, k: str) -> str:
    """The average leans on stocks with long queues. So the middle stock is always named beside it."""
    middle = r.value(f"{k}_median")
    if math.isnan(middle):
        return "The middle stock was not computed."
    said, mean = f"The middle stock of a day has {middle:.3f}", r.value(k)
    if middle > BOUND[k]:
        return f"{said}, above the bound{'' if mean > BOUND[k] else ', unlike the average'}."
    if mean <= BOUND[k]:
        return f"{said}, not above the bound either."
    return (
        f"{said}, which is not above the bound. So whatever the verdict says, it is about the average of the stocks "
        "and not about a typical one, and it must be quoted that way."
    )


def repaired(results: Path) -> str:
    """Results of a repair stand beside the record of its start, and that names both commits."""
    at = results.parent / "started.json"
    record = json.loads(at.read_text()) if at.exists() else {}
    if not record.get("repair"):
        return ""
    if record["commit"] == record["registered_commit"]:
        return "**A second start with the registered code.** The reason stands in `again.txt` in the folder above."
    return (
        f"**A repair, and not the registered code.** Registered was commit {record['registered_commit']}, and these "
        f"numbers come from {record['commit']}. The reason stands in `again.txt` in the folder above, beside the first "
        "results, if there are any."
    )


def hidden(r: Results) -> str:
    real, more = r.value("leaving"), r.value("leave_more")
    if math.isnan(real) or math.isnan(more):
        return "What leaving costs was not computed."
    return f"With the real place leaving changes the profit by {real:.3f} a share. The guess shows {real + more:.3f}."


def strict_text(s: Results | None) -> str:
    if s is None:
        return NONE + "\n"
    rows = []
    for k, name in (("stay", "Error, stay"), ("leave_more", "Leave minus stay")):
        for rule in ("checked", "lock"):
            rows.append([f"{name}, {rule} rules", s.show(k, rule), f"{float(s.rows[k, rule]['p']):.4f}"])
    return grid(["", "Mean over the runs, 95% interval", "p against the bound, not a verdict"], rows)


def flips(r: Results) -> str:
    """The sentence that has to stand beside claim 2, whichever way it comes out."""
    stay, leave = r.value("stay_ticks"), r.value("leave_ticks")
    if math.isnan(stay) or math.isnan(leave):
        return "The error in ticks earned over a day was not computed."
    more = "leaves" if leave > stay else "stays"
    return (
        "Claim 2 is about one filled share. In ticks earned over a whole day the guess flattered the maker that "
        f"{more} more: {stay:,.0f} for the one that stays and {leave:,.0f} for the one that leaves."
    )


def stocks_text(r: Results, ticks: Path | None) -> str:
    counted = r.rows["stay", "checked"]["stocks"].split("/")
    head, rows = ["Day", "Stocks with a number"], [[d, n] for d, n in zip(r.days, counted, strict=True)]
    if ticks:
        sys.path.insert(0, str(ROOT / "m12"))
        from confirm_runs import CLASSES, pick

        names = {"C": "Common", "A": "ADS", "O": "Ordinary", "S": "Beneficial interest", "L": "Partnerships"}
        head = ["Day", "Picked by the rule", *(names[c] for c in CLASSES), "With a number"]
        for row, d in zip(rows, r.days, strict=True):
            path = ticks / f"ticks_{d}.tsv"
            with path.open() as f:
                kind = {x["symbol"]: x["class"] for x in csv.DictReader(f, delimiter="\t")}
            picked = pick(path)
            n = Counter(kind[s] for s in picked)
            row[1:1] = [str(len(picked)), *(str(n[c]) for c in CLASSES)]
    return grid(head, rows)


def write(
    r: Results,
    old: Results,
    strict: Results | None,
    groups: list[list[str]],
    figure: str,
    ticks: Path | None,
    why: str | None,
    other: str = "",
) -> str:
    out = ["# What a guessed place in the queue does to a backtest: the registered run", ""]
    if other:
        out += [other, ""]
    if why:
        out += [f"**EXPLORATORY, not the registered run: {why}**", ""]
    out += [
        "_Written by `m12/report.py` from the output of `m12/confirm.py`. The order, the tables and the sentence for "
        "each verdict were fixed before any of these days was downloaded. The plan is `docs/src/m12_registration.md`. "
        "All numbers are ticks of one cent a filled share if nothing else is said, and intervals are 95% over the "
        f"{len(groups)} runs of days._",
        "",
        "## The two claims",
        "",
        claim_text(r, old, "stay", bool(why)),
        claim_text(r, old, "leave_more", bool(why)),
        flips(r),
        "",
        hidden(r),
        "",
        f"![Both numbers on each day, with their bounds.]({figure})",
        "",
        "## Day by day",
        "",
    ]
    cells = [("stay", "checked"), ("stay", "lock"), ("leave_more", "checked"), ("leave_more", "lock")]
    head = ["Run", "Day", "Error, stay", "lock rules", "Leave minus stay", "lock rules"]
    rows = []
    for g, days in enumerate(groups, start=1):
        for d in days:
            values = [r.value(k, rule, d) for k, rule in cells]
            rows.append([str(g), d, *(NONE if math.isnan(v) else f"{v:.3f}" for v in values)])
    out += [grid(head, rows), "## Without M6's five days", ""]
    out += ["Not tested. M6's plan can be read so strictly that its days belong to it alone.", "", strict_text(strict)]
    out += ["## How much hangs on the choices", ""]
    out += ["Not tested. The last column says whether both means are above the two bounds.", ""]
    rows = []
    for text, stay, more in CHOICES:
        for rule in ("checked", "lock"):
            if rule == "lock" and (stay, "lock") not in r.rows:
                continue
            a, b = r.value(stay, rule), r.value(more, rule)
            above = NONE if math.isnan(a + b) else "yes" if a > BOUND["stay"] and b > BOUND["leave_more"] else "no"
            name = text if rule == "checked" else "the same, lock rules"
            rows.append(
                [name, r.show(stay, rule), old.alone(stay, rule), r.show(more, rule), old.alone(more, rule), above]
            )
    out.append(grid(["", "Error, stay", "old days", "Leave minus stay", "old days", "Both above"], rows))
    out += ["## Everything else that was promised", "", "Not tested, checked rules unless it says lock.", ""]
    rows = []
    for name, text, *form in OTHERS:
        rows.append([text, r.show(name, "checked", *form), old.alone(name, "checked", *form)])
        if (name, "lock") in r.rows:
            rows.append([text + ", lock rules", r.show(name, "lock", *form), old.alone(name, "lock", *form)])
    out.append(grid(["", "These days", "Old days"], rows))
    out += ["## The stocks", "", stocks_text(r, ticks)]
    out += [
        "## What this does not show",
        "",
        "The simulated orders change nothing in the market. Which prints fill a resting order rests on rules, and the "
        "two sets differ only in the cases that were in doubt. Both makers are simple on purpose, and a better one "
        "will have an error of another size. The claims are about the profit per share one second after the fill, not "
        "about dollars. Stocks with a wide spread are not covered. Section 8 of the plan says more.",
        "",
    ]
    return "\n".join(out)


def draw(r: Results, old: Results, groups: list[list[str]], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    blue, orange, grey, ink, soft = "#257de0", "#f47230", "#8a8a8a", "#191919", "#666666"
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.9), dpi=160, sharey=True)
    titles = {"stay": "Error of the guess, maker that stays", "leave_more": "Leave minus stay"}
    for ax, k, colour in zip(axes, ("stay", "leave_more"), (blue, orange), strict=True):
        x, ticks = 0.0, []
        for run in [old.days, *groups]:
            source, c = (old, grey) if run is old.days else (r, colour)
            at = [x + i for i in range(len(run))]
            ax.plot(at, [source.value(k, "checked", d) for d in run], "o", color=c, ms=6, mec="white", mew=1, zorder=3)
            name = "old days" if run is old.days else f"{run[0][4:6]}/{run[0][:4]}"
            ticks.append((sum(at) / len(at), name))
            x = at[-1] + 2.2
        ax.axhline(BOUND[k], color=ink, lw=1, ls=(0, (4, 3)), zorder=2)
        ax.text(x - 2, BOUND[k], f"bound {BOUND[k]}", fontsize=8, color=ink, ha="right", va="bottom")
        ax.axhline(0, color="#bdbdbd", lw=1, zorder=1)
        ax.set_title(titles[k], loc="left", fontsize=10, color=ink)
        ax.set_xticks([t for t, _ in ticks], [n for _, n in ticks], rotation=35, ha="right")
        ax.grid(axis="y", color="#e6e6e6", lw=0.8)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        ax.tick_params(colors=soft, labelsize=8, length=0)
    axes[0].set_ylabel("ticks a filled share, each dot is a day", fontsize=8.5, color=soft)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("results", type=Path)
    ap.add_argument("--days", required=True, help="A/B,C/D: a slash between runs, a comma inside one")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--strict", type=Path, help="the output for the days that are not M6's")
    ap.add_argument("--ticks", type=Path, help="folder with ticks_DAY.tsv, for the table of the stocks")
    ap.add_argument("--old", type=Path, default=ROOT / "m12" / "results" / "old_days.tsv")
    ap.add_argument("--exploratory", metavar="WHY")
    a = ap.parse_args()
    r, old, strict = Results(a.results), Results(a.old), Results(a.strict) if a.strict else None
    if strict and not set(strict.days) < set(r.days):
        raise SystemExit("--strict is not a part of these days")
    groups = [g.split(",") for g in a.days.split("/")]
    if [d for g in groups for d in g] != r.days:
        raise SystemExit("--days are not the days of the results")
    if more := leftover(r):
        raise SystemExit(f"this report has no place for {', '.join(more)}")
    figure = a.out.with_suffix(".png")
    draw(r, old, groups, figure)
    a.out.write_text(write(r, old, strict, groups, figure.name, a.ticks, a.exploratory, repaired(a.results)))
    print(f"wrote {a.out} and {figure.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
