#!/usr/bin/env python3
"""Checks for m6/report.py: nothing that the registration promises may be missing, or be left out quietly.

    reportref.py

The base is the committed output of the pilot, with made-up values for the
measures that were added after it. Each promised measure is then changed on
its own, which must change the report, and removed, which must be visible. Every
number must also stand beside its own label.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # a cached copy could outlive an edit made in the same second
M6 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(M6))
import report  # noqa: E402

LATER = ("fill_gap", "proof_gap", "fill_rate_front", "front_error")
# Section 9 of the registration, the confirmatory measures and the two predictions.
PROMISED = (
    ["edge", "V_signal_checked", "V_signal_lock", "D", "D_lock", "disputed", "front_error"]
    + [f"fill_rate_{r}" for r in ("strict", "checked", "lock", "front")]
    + [f"net_{w}{s}_{r}" for w in ("", "per_posted_") for s in ("signal", "both") for r in ("checked", "lock")]
    + ["V_random_checked", "V_oracle_checked", "L2_error", "y_missed_both_checked", "y_missed_signal_checked"]
    + [f"after_{ms}ms_{s}" for ms in (100, 1000, 5000, 30000) for s in ("signal", "both")]
    + ["y_both_checked_short_queue", "y_both_checked_long_queue"]
)
PREDICTIONS = ["fill_gap", "proof_gap"]  # at one-tick spreads only
# In the output and not in the report. Nothing else may be left out.
LEFT_OUT = {
    *(f"V_{s}_strict" for s in ("signal", "random", "oracle")),
    *(f"V_{s}_lock" for s in ("random", "oracle")),
    *(f"y_signal_{r}" for r in ("strict", "checked", "lock")),
    *(f"y_missed_{s}_{r}" for s in ("signal", "both") for r in ("strict", "lock")),
    "decisions",
}


def base() -> tuple:
    one, wider, notes = report.read((M6 / "results" / "pilot_4days.tsv").read_text())
    for t in (one, wider):
        for i, k in enumerate(LATER):
            t.rows.setdefault(k, [0.011 * (i + 1) + 0.001 * j for j in range(8)])
    notes |= {"prediction, forecast's side fills less": "holds", "prediction, proved sweeps are worse": "not shown"}
    return one, wider, notes


def text(b: tuple) -> str:
    return report.write(*b, "results.tsv", None, "days\n")


def all_there() -> bool:
    ok = True
    whole = text(base())
    if report.NONE in whole.replace("| front |", "", 1).split("## Money")[1].split("## Spreads")[0]:
        print("  something is not computed in a complete run")
        ok = False
    for which, keys in ((0, PROMISED + PREDICTIONS), (1, PROMISED)):
        for k in keys:
            b = base()
            for at in range(3):  # the mean and both ends of the interval
                c = base()
                c[which].rows[k][at] += 0.321
                shows_ends = not k.startswith("fill_rate_")
                if (at == 0 or shows_ends) and text(c) == whole:
                    print(f"  {k}: a change of number {at} does not show")
                    ok = False
            del b[which].rows[k]
            if text(b).count(report.NONE) <= whole.count(report.NONE):
                print(f"  {k}: its absence does not show")
                ok = False
    # Whatever else analyse.py prints is either in the report or on the list above.
    for k in base()[0].rows:
        c = base()
        c[0].rows[k][0] += 0.321
        if (text(c) == whole) != (k in LEFT_OUT):
            print(f"  {k}: {'left out without being listed' if text(c) == whole else 'listed as left out, but shown'}")
            ok = False
    return ok


def places() -> bool:
    """Every number stands beside its own label. Each measure gets a value that no other has."""
    where = {
        "| V |": ["V_signal_checked", "V_signal_lock"],
        "| D |": ["D", "D_lock"],
        "| V with a random side": ["V_random_checked"],
        "| V with perfect foresight": ["V_oracle_checked"],
        "| Effect of the level-2": ["L2_error"],
        "| Mean y of unfilled orders, forecast's side": ["y_missed_signal_checked"],
        "| Mean y of unfilled orders, both sides": ["y_missed_both_checked"],
        "| Mean y of fills, short queues": ["y_both_checked_short_queue"],
        "| Mean y of fills, long queues": ["y_both_checked_long_queue"],
        "| strict |": ["fill_rate_strict", "D", "y_both_strict", "net_both_strict", "net_per_posted_both_strict"],
        "| lock |": ["fill_rate_lock", "disputed", "y_both_lock", "net_both_lock", "net_per_posted_both_lock"],
        "| front |": ["fill_rate_front", "front_error"],
    }
    where |= {
        f"| {who}, {r} |": [f"net_{k}_{r}", f"net_per_posted_{k}_{r}"]
        for who, k in (("Forecast's side", "signal"), ("Both sides", "both"))
        for r in ("strict", "checked", "lock")
    }
    where |= {
        f"| {label} s |": [f"after_{ms}ms_signal", f"after_{ms}ms_both"]
        for label, ms in (("0.1", 100), ("1", 1000), ("5", 5000), ("30", 30000))
    }
    b = base()
    for i, t in enumerate(b[:2]):
        for n, k in enumerate(t.rows):
            t.rows[k] = [1 + i + n / 1000 + j / 100_000 for j in range(8)]
    parts = text(b).split("## Spreads wider")
    ok = True
    for t, part in zip(b[:2], parts, strict=True):
        for label, keys in where.items():
            cells = next(x for x in part.splitlines() if x.startswith(label)).split(" | ")
            for k in keys:
                want = f"{100 * t.rows[k][0]:.1f}" if k.startswith("fill_rate") else f"{t.rows[k][0]:.3f}"
                at = [i for i, c in enumerate(cells) if c.strip("| ").split(" [")[0] == want]
                if not at:
                    print(f"  {label} {k}: {want} is not in {cells}")
                    ok = False
                else:
                    cells = cells[at[0] + 1 :]  # and in this order
    for label, k in (("(a) ", "fill_gap"), ("(b) ", "proof_gap"), ("The gate for V", "edge")):
        line = next(x for x in parts[0].splitlines() if x.lstrip("| ").startswith(label))
        if f"{(100 if k == 'fill_gap' else 1) * b[0].rows[k][0]:.{1 if k == 'fill_gap' else 3}f} [" not in line:
            print(f"  {label}: {line}")
            ok = False
    for label, k in (("| V, lock rules |", "V_signal_lock"), ("| D, lock rules |", "D_lock")):
        b[0].rows[k][4:] = [7.001, 7.002, 7.003, 7.004]
        if f"{label} 7.001 | 7.002 | 7.003 | 7.004 |" not in text(b):
            print(f"  {label} by day")
            ok = False
    return ok


def verdicts() -> bool:
    ok = True
    for v in ("yes, but it is small", "no, any surviving edge is below 0.10 ticks", "depends on the disputed fills"):
        for d in ("uninformative", "no, not materially"):
            one, wider, notes = base()
            t = text((one, wider, notes | {"V": v, "D": d, "profit": "makes money in the replay"}))
            lines = [x for x in t.splitlines() if x.startswith(("| V | -0.0", "| D | -0.1"))]
            if not (lines[0].endswith(f"| {v} |") and lines[1].endswith(f"| {d} |") and "**makes money in the" in t):
                print(f"  verdicts {v}, {d}: {lines}")
                ok = False
    one, wider, notes = base()
    one.rows["edge"][1] = 0.0
    if "**failed**" not in text((one, wider, notes)) or "**passed**" not in text(base()):
        print("  the gate")
        ok = False
    t = text((one, wider, {}))  # a run in which a measure could not be computed
    return ok and t.count("no verdict, because a measure could not be computed") == 2


def files() -> bool:
    ok = True
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        one = base()[0]
        for day in [*one.days, "20990101"]:
            bad = day == "20990101"
            f = {"day": day, "file": f"{day}.gz", "verdict": "drop" if bad else "keep"}
            f["rules"] = {"gzip": ["pass", ""], "year": ["drop", "2.00% apart"] if bad else ["pass", ""]}
            (d / f"check_{day}.json").write_text(json.dumps(f))
        days = report.days_text(one, d)
        if days.count("| yes |") != 4 or "| drop | year: 2.00% apart | no |" not in days:
            print("  the dropped day")
            ok = False
        (d / f"check_{one.days[0]}.json").unlink()
        try:
            report.days_text(one, d)
            print("  a day without a check")
            ok = False
        except SystemExit:
            pass
    good = (M6 / "results" / "pilot_4days.tsv").read_text()
    for broken in (good.replace("\t-0.1749", "", 1), good.split("== wider")[0]):
        try:
            report.read(broken)
            print("  a damaged output was accepted")
            ok = False
        except SystemExit:
            pass
    return ok


def main() -> int:
    failed = 0
    for name, check in (
        ("everything promised is shown", all_there),
        ("in its place", places),
        ("verdicts", verdicts),
        ("files", files),
    ):
        ok = check()
        failed += not ok
        print(f"{name}: {'MATCH' if ok else 'FAIL'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
