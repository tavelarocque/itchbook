#!/usr/bin/env python3
"""The five claims of docs/src/m11_registration.md, and nothing else.

    confirm.py --places DIR --cancels DIR --days A,B,C --rebates 2026 [--tsv OUT]

--places holds what itch-place wrote (M8), --cancels what itch-cancels wrote
about every quiet, light withdrawal (M9 and M10). Every number is computed by the code that found it first. This file
only picks the five, tests them over the days and gives the verdicts.

Each claim says that a number lies on one side of a bound. Over the days,

    t = (mean - bound) / (standard deviation / root of the number of days),

in the claimed direction, and p is the one-sided probability of a larger t. The
five p values go through Holm's procedure at 5%. A claim that passes is
confirmed only if it also points the same way, at 5% by itself, with the lock
fill rules.
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


m7 = load("m11_m7", ROOT / "m7" / "analyse.py")
m9 = load("m11_m9", ROOT / "m9" / "analyse.py")
keep = lru_cache(maxsize=2)(m9.table)  # a day's two tables are read once and used for both rules and both claims
m9.table = lambda path: {k: x.copy() for k, x in keep(path).items()}

ALPHA = 0.05
SMALL = 0.02  # ticks: the size that matters, from M9; stricter than the 0.10 of M7 and M8
RULES = ("checked", "lock")
FRONT, BACK = "p0", "p4"


@dataclass(frozen=True)
class Claim:
    key: str
    bound: float
    sign: int  # +1: the number is above the bound, -1: below it
    text: str


CLAIMS = (
    Claim("A_back", -SMALL, 1, "At the back, imbalance beats the own-queue rule by less than 0.02 ticks"),
    Claim("G_front", 0.0, 1, "At the front, the warning avoids more of the losing fills than of the others"),
    Claim("A_front", -SMALL, 1, "At the front, imbalance still beats the own-queue rule by less than 0.02 ticks"),
    Claim("W_own", 0.0, -1, "A place given up quietly is worse than it looks"),
    Claim("W_follow", -SMALL, 1, "A millisecond later, another place in that queue is worse by less than 0.02 ticks"),
)


def day_numbers(places: Path, cancels: Path, day: str, rebates: dict[str, float]) -> dict[str, dict[str, float]]:
    """rule_claim -> stock -> the number, for the stocks that meet the counts."""
    out: dict[str, dict[str, float]] = {}
    for place, name in ((BACK, "back"), (FRONT, "front")):
        for symbol, o in sorted(m7.read_day(places / place, day, "imbalance", rebates).items()):
            got = m7.stock_metrics(o)
            for rule in RULES:
                k = f"turn_0_{rule}_{m7.PRIMARY}"
                if f"A_fill1_{k}" in got:
                    out.setdefault(f"{rule}:A_{name}", {})[symbol] = got[f"A_fill1_{k}"]
                if f"H_{k}" in got:
                    out.setdefault(f"{rule}:G_{name}", {})[symbol] = got[f"H_{k}"] - got[f"F_{k}"]
    for rule in RULES:
        for key, how, after in (("W_own", 1, 0), ("W_follow", 3, m9.MS)):
            for symbol, p in m9.read_day(cancels, day, rebates, rule, after, book_after=True).items():
                got = m9.compare(p, p.cell, (p.how == how) & p.quiet & p.light, p.how == 0, "x")
                if got:
                    out.setdefault(f"{rule}:{key}", {})[symbol] = got["W_x"]
    return {k: {s: v for s, v in x.items() if math.isfinite(v)} for k, x in out.items()}


def upper_tail(t: float, df: int) -> float:
    """P(T > t) for Student's t with a whole number of degrees of freedom (Abramowitz and Stegun 26.7.3 and 26.7.4)."""
    angle = math.atan(t / math.sqrt(df))
    c, s = math.cos(angle), math.sin(angle)
    if df % 2:
        term, total = c, 0.0
        for k in range(1, (df - 1) // 2 + 1):
            total += term
            term *= c * c * 2 * k / (2 * k + 1)
        inside = 2 / math.pi * (angle + s * total)
    else:
        term, total = 1.0, 0.0
        for k in range(1, df // 2 + 1):
            total += term
            term *= c * c * (2 * k - 1) / (2 * k)
        inside = s * total
    return (1 - inside) / 2


def p_value(x: list[float], claim: Claim) -> float:
    a = claim.sign * (np.array(x) - claim.bound)
    spread = a.std(ddof=1)
    if spread == 0:
        return 0.0 if a.mean() > 0 else 1.0
    return upper_tail(float(a.mean() / (spread / math.sqrt(len(a)))), len(a) - 1)


def holm(p: list[float]) -> list[float]:
    """Holm's adjusted p values."""
    out, last = [0.0] * len(p), 0.0
    for i, k in enumerate(sorted(range(len(p)), key=p.__getitem__)):
        last = max(last, min(1.0, (len(p) - i) * p[k]))
        out[k] = last
    return out


def verdicts(days: list[dict[str, float]]) -> list[dict]:
    """One row per claim. A claim without a number on every day gets no test, and still counts for Holm."""
    rows = []
    for c in CLAIMS:
        r = {"claim": c}
        for rule in RULES:
            x = [d.get(f"{rule}:{c.key}", float("nan")) for d in days]
            whole = len(x) > 1 and all(map(math.isfinite, x))
            r[rule] = {"days": x, "whole": whole, "p": p_value(x, c) if whole else 1.0}
            r[rule]["mean"], r[rule]["low"], r[rule]["high"] = m7.interval(x) if whole else (float("nan"),) * 3
        rows.append(r)
    for r, p in zip(rows, holm([r["checked"]["p"] for r in rows]), strict=True):
        r["holm"] = p
        if not r["checked"]["whole"]:
            r["verdict"] = "no test"
        elif p > ALPHA:
            r["verdict"] = "not shown"
        else:
            r["verdict"] = "confirmed" if r["lock"]["p"] <= ALPHA else "depends on the disputed fills"
        r["size"] = ""
        if r["claim"].key == "W_own" and r["checked"]["whole"]:
            within = p_value(r["checked"]["days"], Claim("", -SMALL, 1, "")) <= ALPHA
            r["size"] = "smaller than 0.02" if within else "may be 0.02 or more"
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--places", type=Path, required=True)
    ap.add_argument("--cancels", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--rebates", choices=sorted(m7.REBATES), required=True)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    names, days, stocks = a.days.split(","), [], []
    for d in names:
        per = day_numbers(a.places, a.cancels, d, m7.REBATES[a.rebates])
        days.append({k: float(np.mean(list(x.values()))) for k, x in per.items() if x})
        stocks.append({k: len(x) for k, x in per.items()})
    lines = ["claim\trule\tmean\tlow\thigh\tp\tholm\tverdict\tsize\t" + "\t".join(names) + "\tstocks"]
    for r in verdicts(days):
        for rule in RULES:
            x, key = r[rule], r["claim"].key
            main_row = rule == "checked"
            n = "/".join(str(s.get(f"{rule}:{key}", 0)) for s in stocks)
            lines.append(
                "\t".join(
                    [key, rule, *(f"{x[k]:.6f}" for k in ("mean", "low", "high")), f"{x['p']:.6f}"]
                    + ([f"{r['holm']:.6f}", r["verdict"], r["size"]] if main_row else ["", "", ""])
                    + [f"{v:.6f}" for v in x["days"]]
                    + [n]
                )
            )
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
