#!/usr/bin/env python3
"""The two claims of docs/src/m11_registration.md, and nothing else.

    confirm.py --places DIR --cancels DIR --days A/B,C/D [--tsv OUT] [--quiet]

A slash separates runs of days, a comma the days of one run. --places holds
what itch-place wrote (M8), --cancels what itch-cancels wrote about every quiet,
light withdrawal (M9 and M10). A and W are computed by the code that found them
first, with two changes, because the old comparison finds an effect in random
markets where nobody knows anything (random_markets.py): W compares places in
finer steps (cells), and withdrawn orders only with others that pass the same
conditions, neighbours only with neighbours (chosen_alike).

Each claim says that a number lies on one side of a bound. Days that are
neighbours are alike, so each run of days counts once, with the mean of its
days. Over the runs,

    t = (mean - bound) / (standard deviation / root of the number of runs),

in the claimed direction, and p is the one-sided probability of a larger t. The
larger p of the two fill rules goes through Holm's procedure at 5%. Below the
claims stand the numbers that are reported and not tested.
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import sys
from dataclasses import dataclass
from functools import lru_cache, partial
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


def table(path: Path) -> dict[str, np.ndarray]:
    return {k: x.copy() for k, x in keep(path).items()}


NOT_USED = 9


def chosen_alike(path: Path, neighbours: bool) -> dict[str, np.ndarray]:
    """A day's table, without the orders at ordinary moments that could not have been a withdrawal that is used: they
    have to be light, with somebody behind them. With `neighbours` the neighbours of those that are left take their
    part, for W of the neighbours of real withdrawals. What the book looked like is not touched: a withdrawn order is
    gone from it (book_after in m9), and an ordinary one still stands there and counts."""
    t = table(path)
    if "how" not in t:  # the fills
        return t
    how, size, level, ahead = (t[k] for k in ("how", "size", "level", "ahead"))
    ordinary, near = np.flatnonzero(how == 0), np.flatnonzero(how == 4)
    if (how[near - 1] != 0).any() or (t["ts"][near - 1] != t["ts"][near]).any():
        raise SystemExit(f"{path}: a neighbour without its ordinary order")
    light = 4 * size < level
    use = near[light[near - 1]] if neighbours else ordinary[(light & (ahead + size < level))[ordinary]]
    how[ordinary] = how[near] = NOT_USED
    how[use] = 0
    return t


ALPHA = 0.05
SMALL = 0.02  # ticks: the size that matters, from M9; stricter than the 0.10 of M7 and M8
LEAST_STOCKS = 5  # a day with fewer has no number
LEAST_RUNS = 4
CUT = "20220601"  # in this month NASDAQ lowered the rebates of 2019 to those that M6 uses for 2025 and 2026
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
    Claim("W_own", 0.0, -1, "A place given up quietly is worse than it looks"),
)

# Reported beside the claims, without a test: A at the front, W of the neighbour, W without any rebate, and the two
# parts of W: how much more of the places is filled, as a share, and how much better a filled share does, in ticks.
PARTS = {
    "W_own": ("W_own_no_rebate", "filled_own", "per_fill_own"),
    "W_follow": ("W_follow_no_rebate", "filled_follow", "per_fill_follow"),
}
# And how much a claim's average leans on a few stocks: its middle stock, the average without the four index funds, and
# the part of the stocks that lies on the claimed side of the bound.
FUNDS = ("SPY", "QQQ", "IWM", "TQQQ")
BESIDE = {f"{c.key}_{what}": (c, what) for c in CLAIMS for what in ("middle", "companies", "part")}
NUMBERS = [c.key for c in CLAIMS] + ["A_front", "W_follow", *(k for x in PARTS.values() for k in x), *BESIDE]


def cells(p) -> np.ndarray:
    """A number for the stock, side, half hour and book: the same number means alike. Place and size have finer
    steps than in M9. Everything else is as it was."""
    usual, ahead = p.how == 0, p.book["ahead"]
    # M9 keeps logarithms. A cut between two values is another one there, so go back to shares and changes.
    queue, pace = np.rint(2 ** p.book["queue"]), np.rint(2 ** p.book["pace"] - 1)
    out = np.zeros(len(ahead), dtype=np.int64)
    for x in (
        p.loose,
        np.minimum((p.book["imbalance"] + 1) / 2 * 5 + 1e-9, 4).astype(int),  # an exact fifth goes up
        np.where(ahead == 0, 0, 1 + np.searchsorted([0.25, 0.5, 0.75], ahead, side="left")),
        np.searchsorted(np.quantile(queue[usual], [0.25, 0.5, 0.75]), queue, side="left"),
        np.searchsorted(np.quantile(pace[usual], m9.PACE), pace, side="left"),
        np.searchsorted(np.log10(1 + np.array(m9.CALM)), p.book["calm"], side="right"),
    ):
        out = np.unique(out * (x.max() + 1) + x, return_inverse=True)[1]
    return out


def day_numbers(places: Path, cancels: Path, day: str, rebates: dict[str, float]) -> dict[str, dict[str, float]]:
    """rule:number -> stock -> its value, for the stocks that meet the counts under both rules."""
    out: dict[str, dict[str, float]] = {f"{rule}:{k}": {} for rule in RULES for k in NUMBERS}
    names = [x.split("\t") for x in (cancels / f"{day}.names.tsv").read_text().splitlines()[1:]]
    nasdaq = {symbol: category in m9.NASDAQ_CATEGORIES for _, symbol, category in names}
    for place, name in ((BACK, "back"), (FRONT, "front")):
        for symbol, o in sorted(m7.read_day(places / place, day, "imbalance", rebates).items()):
            got = m7.stock_metrics(o)
            for rule in RULES:
                k = f"A_fill1_turn_0_{rule}_{m7.PRIMARY}"
                if k in got and math.isfinite(got[k]):
                    out[f"{rule}:A_{name}"][symbol] = got[k]
    for rule in RULES:
        for key, how, after in (("W_own", 1, 0), ("W_follow", 3, m9.MS)):
            m9.table = partial(chosen_alike, neighbours=how == 3)
            for symbol, p in m9.read_day(cancels, day, rebates, rule, after, book_after=True).items():
                # A place with nobody behind it has no ordinary counterpart. A neighbour's always has the neighbour.
                cases = (p.how == how) & p.quiet & p.light & (p.book["ahead"] < 1)
                if got := m9.compare(p, cells(p), cases, p.how == 0, "x"):
                    # Every filled share gets the same rebate, so what it adds to W is known.
                    rebate = rebates["nasdaq" if nasdaq[symbol] else "other"]
                    parts = (got["W_x"] - rebate * got["fill_x"], got["fill_x"], got["m_x"])
                    for k, x in zip((key, *PARTS[key]), (got["W_x"], *parts), strict=True):
                        out[f"{rule}:{k}"][symbol] = x
    for k in NUMBERS:
        both = set.intersection(*(set(out[f"{rule}:{k}"]) for rule in RULES))
        for rule in RULES:
            x = out[f"{rule}:{k}"]
            out[f"{rule}:{k}"] = {s: x[s] for s in sorted(both)}
    stand_beside(out)
    return out


def stand_beside(out: dict[str, dict[str, float]]) -> None:
    """The stocks behind the numbers that say what a claim's average leans on. of_a_day makes the numbers."""
    for name, (c, what) in BESIDE.items():
        for rule in RULES:
            x = out[f"{rule}:{c.key}"]
            out[f"{rule}:{name}"] = {s: v for s, v in x.items() if what != "companies" or s not in FUNDS}


def rebates_of(day: str) -> dict[str, float]:
    return m7.REBATES["2019" if day < CUT else "2026"]


def of_a_day(name: str, x: list[float]) -> float:
    c, what = BESIDE.get(name, (None, "mean"))
    if what == "part":
        return float(np.mean([c.sign * (v - c.bound) > 0 for v in x]))
    return float(np.median(x) if what == "middle" else np.mean(x))


def day_means(per: dict[str, dict[str, float]], least: int = LEAST_STOCKS) -> dict[str, float]:
    return {k: of_a_day(k.split(":")[1], list(x.values())) for k, x in per.items() if len(x) >= least}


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


def run_means(days: list[float], runs: list[list[int]]) -> list[float]:
    """The mean of the days of each run that have a number. A run without one is left out."""
    per = [[days[i] for i in run if math.isfinite(days[i])] for run in runs]
    return [float(np.mean(x)) for x in per if x]


def verdicts(days: list[dict[str, float]], runs: list[list[int]], least: int = LEAST_RUNS) -> list[dict]:
    """One row per claim. A claim with fewer than four runs gets no test, and still counts for Holm."""
    rows = []
    for c in CLAIMS:
        r = {"claim": c}
        for rule in RULES:
            x = [d.get(f"{rule}:{c.key}", float("nan")) for d in days]
            means = run_means(x, runs)
            whole = len(means) >= least
            r[rule] = {"days": x, "runs": means, "whole": whole, "p": p_value(means, c) if whole else 1.0}
            r[rule]["mean"], r[rule]["low"], r[rule]["high"] = m7.interval(means) if whole else (float("nan"),) * 3
        rows.append(r)
    alone = holm([r["checked"]["p"] for r in rows])
    both = holm([max(r[rule]["p"] for rule in RULES) for r in rows])
    for r, one, two in zip(rows, alone, both, strict=True):
        r["holm"] = {"checked": one, "both": two}
        if not all(r[rule]["whole"] for rule in RULES):
            r["verdict"] = "no test"
        elif two <= ALPHA:
            r["verdict"] = "confirmed"
        else:
            r["verdict"] = "depends on the disputed fills" if one <= ALPHA else "not shown"
    return rows


def reported(days: list[dict[str, float]], runs: list[list[int]], least: int = LEAST_RUNS) -> list[list[str]]:
    """The rows without a test."""
    out = []
    for key in NUMBERS[len(CLAIMS) :]:
        for rule in RULES:
            x = [d.get(f"{rule}:{key}", float("nan")) for d in days]
            means = run_means(x, runs)
            middle = m7.interval(means) if len(means) >= least else (float("nan"),) * 3
            out.append([key, rule, *(f"{v:.6f}" for v in middle), "", "", "not tested", *(f"{v:.6f}" for v in x)])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--places", type=Path, required=True)
    ap.add_argument("--cancels", type=Path, required=True)
    ap.add_argument("--days", required=True, help="A/B,C/D: a slash between runs, a comma inside one")
    ap.add_argument("--tsv", type=Path)
    ap.add_argument("--least-runs", type=int, default=LEAST_RUNS, help="for rehearsals and tests")
    ap.add_argument("--least-stocks", type=int, default=LEAST_STOCKS, help="for tests on small made-up days")
    ap.add_argument("--quiet", action="store_true", help="show nothing: the second version has to agree first")
    a = ap.parse_args()
    split = [x.split(",") for x in a.days.split("/")]
    names = [d for x in split for d in x]
    runs = [[names.index(d) for d in x] for x in split]
    per = [day_numbers(a.places, a.cancels, d, rebates_of(d)) for d in names]
    means = [day_means(x, a.least_stocks) for x in per]

    def stocks(key: str, rule: str) -> str:
        return "/".join(str(len(d[f"{rule}:{key}"])) for d in per)

    lines = ["claim\trule\tmean\tlow\thigh\tp\tholm\tverdict\t" + "\t".join(names) + "\tstocks"]
    for r in verdicts(means, runs, a.least_runs):
        for rule in RULES:
            x, key = r[rule], r["claim"].key
            # The checked row holds Holm's p for the checked rules alone, the lock row the one for both.
            last = [f"{r['holm']['checked' if rule == 'checked' else 'both']:.6f}"]
            last += [r["verdict"] if rule == "checked" else ""]
            numbers = [f"{x[k]:.6f}" for k in ("mean", "low", "high", "p")]
            lines.append("\t".join([key, rule, *numbers, *last, *(f"{v:.6f}" for v in x["days"]), stocks(key, rule)]))
    lines += ["\t".join([*x, stocks(x[0], x[1])]) for x in reported(means, runs, a.least_runs)]
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    if not a.quiet:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
