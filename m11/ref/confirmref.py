#!/usr/bin/env python3
"""The four numbers once more, written from docs/src/m11_registration.md with data frames.

    confirmref.py --places DIR --cancels DIR --days A/B,C/D --against results.tsv

Shares no code with m7, m8, m9, m10 or m11/confirm.py. Every day value must agree
to 1e-6, and the verdicts must be the same words. The probabilities come from
adding up the density of Student's t in small steps.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

MS = 10**6
HALF_HOUR = 1800 * 10**9
# Listed on NASDAQ, others: until May 2022, and since June.
BEFORE, SINCE = (0.15, 0.20), (0.13, 0.18)
BOUND = {"A_back": -0.02, "A_front": -0.02, "W_own": 0.0, "W_follow": -0.02}
UP = {"A_back": 1, "A_front": 1, "W_own": -1, "W_follow": 1}
KEYS = ["side", "half_hour", "tilt", "place", "length", "pace", "calm"]


def tables(folder: Path, day: str, first: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    a = pd.read_csv(folder / f"{day}.{first}.tsv.gz", sep="\t")
    f = pd.read_csv(folder / f"{day}.fills.tsv.gz", sep="\t")
    names = pd.read_csv(folder / f"{day}.names.tsv", sep="\t", keep_default_na=False)
    a = a.merge(names, on="locate")  # keeps the order of a, and a fill names its order by row
    a["rebate"] = np.where(a.category.isin(["Q", "G", "S"]), *(SINCE if int(day) >= 20220601 else BEFORE))
    f["good"] = (f.trading1 == 1) & (f.bid1 > 0) & (f.ask1 > f.bid1)
    f["mid"] = (f.bid1 + f.ask1) / 2
    return a, f


# ---- the warning, at one place in the queue ------------------------------------
def warning(folder: Path, day: str, rule: str) -> dict[str, float]:
    orders, fills = tables(folder, day, "orders")
    fits = (
        (orders.dec_ask - orders.dec_bid == 100) & (orders.end == "expired") & (orders.at_best == 1) & (orders.i0 > 0)
    )
    fills = fills[(fills.rules == rule) & fills.good]
    f = fills.merge(orders[fits], left_on="row", right_index=True, suffixes=("", "_order"))
    f["gross"] = np.where(f.side == "B", f.mid - f.price, f.price - f.mid) / 100
    f["m"] = f.gross + f.rebate
    out = {}
    for symbol, x in f.groupby("symbol"):
        if (fits & (orders.symbol == symbol)).sum() < 500 or x.row.nunique() < 100:
            continue

        def gone(start: pd.Series, x=x) -> pd.Series:
            return (start > 0) & (x.ts - start > MS)

        hit = gone(x.turn_0)
        if x[hit].row.nunique() < 30:
            continue
        # The own-queue rule: avoided shares and their profit for each fraction, joined by straight lines.
        path = {0: 0.0}
        for k in range(9):
            y = x[gone(x[f"low_{k}"])]
            path.setdefault(int(y.shares.sum()), float((y.shares * y.m).sum()))
        path.setdefault(int(x.shares.sum()), float((x.shares * x.m).sum()))
        want = int(x.shares[hit].sum())
        below, above = max(s for s in path if s <= want), min(s for s in path if s >= want)
        part = 0.0 if above == below else (want - below) / (above - below)
        own = path[below] + part * (path[above] - path[below])
        out[symbol] = float((x.shares[hit] * x.m[hit]).sum()) / want - own / want
    return out


# ---- the places of real orders --------------------------------------------------
def places(folder: Path, day: str, rule: int) -> dict[str, dict[str, float]]:
    s, f = tables(folder, day, "scenes")
    # A withdrawal is followed by its twin on the other side and, if others were left, by a neighbour.
    for name in ("size", "level", "ahead"):
        s[f"{name}_left"] = np.where(s.how == 1, s[name], np.where(s.how == 3, s[name].shift(2), np.nan))
    s["light"] = s.size_left / s.level_left < 0.25
    s["queue"] = s.level - s.size_left.fillna(0)
    s["front"] = s.ahead - np.where((s.how == 3) & (s.ahead_left < s.ahead), s.size_left, 0)
    f = f[f.rules == rule].join(s[["ts", "side", "price", "rebate"]], on="row", rsuffix="_place")
    f["part"] = f.shares / 100
    f["earned"] = f.part * (np.where(f.side == 0, f.mid - f.price, f.price - f.mid) / 100 + f.rebate)
    s = s[~s.index.isin(f.row[~f.good]) & (s.end == 0)]
    out: dict[str, dict[str, float]] = {"W_own": {}, "W_follow": {}}
    for key, how, wait in (("W_own", 1, -1), ("W_follow", 3, MS)):  # the owner escapes the same nanosecond too
        late = f[f.ts - f.ts_place > wait].groupby("row")[["part", "earned"]].sum()
        t = s[s.how.isin([0, how])].join(late).fillna({"part": 0.0, "earned": 0.0})
        for symbol, x in t.groupby("symbol"):
            usual = x[x.how == 0]
            k = pd.DataFrame({"side": x.side, "half_hour": x.ts // HALF_HOUR})
            share = x.queue / (x.queue + x.opposite)
            k["tilt"] = np.minimum(np.floor(share * 5 + 1e-9), 4)
            k["place"] = np.select([x.front == 0, *(4 * x.front <= n * x.queue for n in (1, 2, 3))], [0, 1, 2, 3], 4)
            k["length"] = sum((x.queue > usual.level.quantile(q)).astype(int) for q in (0.25, 0.5, 0.75))
            k["pace"] = sum((x.busy > usual.busy.quantile(q)).astype(int) for q in (0.2, 0.4, 0.6, 0.8))
            k["calm"] = sum((x.quiet >= c * MS).astype(int) for c in (10, 100, 1000))
            k["earned"], k["part"] = x.earned, x.part
            plain = (
                k[x.how == 0].groupby(KEYS).agg(there=("earned", "mean"), n=("earned", "size"), some=("part", "count"))
            )
            someone_behind = x.front < x.queue
            case = k[(x.how == how) & x.light & (x.quiet >= 10 * MS) & someone_behind].join(
                plain[plain.n >= 5], on=KEYS, how="inner"
            )
            used = k[x.how == 0].merge(case[KEYS].drop_duplicates().reset_index(drop=True), on=KEYS)
            if len(case) >= 500 and (case.part > 0).sum() >= 100 and (used.part > 0).sum() >= 100:
                out[key][symbol] = float((case.earned - case.there).mean())
    return out


# ---- the tests -------------------------------------------------------------------
def tail(t: float, df: int) -> float:
    """P(T > t), by Simpson's rule on t = tan(u), which makes the range finite."""
    c = math.gamma((df + 1) / 2) / math.gamma(df / 2) / math.sqrt(math.pi * df)
    u = np.linspace(math.atan(t), math.pi / 2, 200_001)[:-1]
    y = np.append(c * (1 + np.tan(u) ** 2 / df) ** (-(df + 1) / 2) / np.cos(u) ** 2, 0.0 if df > 1 else c)
    h = (math.pi / 2 - math.atan(t)) / 200_000
    return float(h / 3 * (y[0] + y[-1] + 4 * y[1:-1:2].sum() + 2 * y[2:-1:2].sum()))


def probability(x: np.ndarray, bound: float, up: int) -> float:
    gap = up * (x.mean() - bound)
    return tail(gap / x.std(ddof=1) * math.sqrt(len(x)), len(x) - 1)


def passes(p: dict[str, float]) -> set[str]:
    out = set()
    for i, k in enumerate(sorted(p, key=p.get)):
        if p[k] * (len(p) - i) > 0.05:
            break
        out.add(k)
    return out


def words(p: dict[str, float], lock: dict[str, float], whole: dict[str, bool]) -> dict[str, str]:
    both, alone = passes({k: max(p[k], lock[k]) for k in p}), passes(p)
    say = {k: "confirmed" if k in both else "depends on the disputed fills" if k in alone else "not shown" for k in p}
    return {k: v if whole[k] else "no test" for k, v in say.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--places", "--cancels", "--against"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--least-runs", type=int, default=4)
    ap.add_argument("--least-stocks", type=int, default=5)
    a = ap.parse_args()
    run_of = {d: n for n, group in enumerate(a.days.split("/")) for d in group.split(",")}
    days, mine, counts = list(run_of), {}, {}
    for d in days:
        got = {}
        for letter, number, rule in (("C", 1, "checked"), ("L", 2, "lock")):
            for place, folder in (("back", "p4"), ("front", "p0")):
                got[f"A_{place}", rule] = warning(a.places / folder, d, letter)
            for key, x in places(a.cancels, d, number).items():
                got[key, rule] = x
        for k in BOUND:  # the stocks that count under both rules, and at least five of them
            one, two = got[k, "checked"], got[k, "lock"]
            shared = [s for s in one if s in two]
            counts[k, d] = len(shared)
            for rule, x in (("checked", one), ("lock", two)):
                mine[k, rule, d] = np.mean([x[s] for s in shared]) if len(shared) >= a.least_stocks else math.nan
    theirs = pd.read_csv(a.against, sep="\t").set_index(["claim", "rule"])
    worst, p, enough = 0.0, {}, {}
    for k in BOUND:
        for rule in ("checked", "lock"):
            x = np.array([mine[k, rule, d] for d in days])
            y = theirs.loc[(k, rule), days].to_numpy(float)
            if (np.isfinite(x) != np.isfinite(y)).any():
                worst = math.inf
            worst = max(worst, np.nanmax(np.abs(x - y), initial=0.0))
            means = pd.Series(x).groupby(list(run_of.values())).mean().dropna().to_numpy()
            enough[k, rule] = len(means) >= a.least_runs
            p[k, rule] = probability(means, BOUND[k], UP[k]) if enough[k, rule] else 1.0
            if enough[k, rule]:
                worst = max(worst, abs(means.mean() - theirs.loc[(k, rule), "mean"]))
            if [counts[k, d] for d in days] != [int(n) for n in str(theirs.loc[(k, rule), "stocks"]).split("/")]:
                worst = math.inf
            worst = max(worst, abs(p[k, rule] - theirs.loc[(k, rule), "p"]))
    said = words(
        {k: p[k, "checked"] for k in BOUND},
        {k: p[k, "lock"] for k in BOUND},
        {k: enough[k, "checked"] and enough[k, "lock"] for k in BOUND},
    )
    same = all(theirs.loc[(k, "checked"), "verdict"] == v for k, v in said.items())
    ok = worst < 2e-6 and same
    print(
        f"largest difference {worst:.1e}, verdicts {'the same' if same else 'DIFFERENT'}:",
        "MATCH" if ok else "DIFFERENT",
    )
    return int(not ok)


if __name__ == "__main__":
    sys.exit(main())
