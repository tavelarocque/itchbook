#!/usr/bin/env python3
"""The claims of M12's registration a second time, from the table of runs, without confirm.py or anything it uses.

    confirmref.py RUNS.tsv --days A/B,C/D --against RESULTS.tsv [--ticks DIR]

It works out the claims, their p values and verdicts and every reported number, and compares them with RESULTS.tsv.
With --ticks it also picks the stocks of each day again and wants a run for each of them.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import fmean, median, stdev


def rows(path):
    head, *body = [line.split("\t") for line in Path(path).read_text().splitlines()]
    return [dict(zip(head, x, strict=True)) for x in body]


def tail(t, df):
    """P(T > t): the density added up in small steps after x = sqrt(df) tan(a), where it is a power of a cosine."""
    top, n = math.pi / 2, 20_000
    low = math.atan(t / math.sqrt(df))

    def area(a, b):
        h = (b - a) / n
        x = [math.cos(a + i * h) ** (df - 1) for i in range(n + 1)]
        return h / 3 * (x[0] + x[-1] + 4 * sum(x[1:-1:2]) + 2 * sum(x[2:-1:2]))

    return area(low, top) / area(-top, top)


def half_width(x):
    """Half of the 95% interval: the t whose upper tail is 0.025, found by halving."""
    if len(x) < 2:
        return math.nan
    low, high = 0.0, 100.0
    for _ in range(45):
        mid = (low + high) / 2
        low, high = (mid, high) if tail(mid, len(x) - 1) > 0.025 else (low, mid)
    return low * stdev(x) / math.sqrt(len(x))


def picked(path):
    keep = set()
    for r in rows(path):
        company = r["category"] in ("Q", "G", "S", "N") and r["etp"] == "N" and r["authenticity"] == "P"
        company = company and r["class"] in ("A", "C", "L", "O", "S")
        dear = Fraction(r["mid"]) >= 5 and int(r["shares"]) >= 100_000
        if company and dear and Fraction(r["one_tick"]) >= Fraction(9, 10) and Fraction(r["seconds"]) >= 20_000:
            keep.add(r["symbol"])
    return keep


def one_day(table, least):
    """table: symbol -> 'maker guess rule' -> row, all text."""
    used = {}
    for s, t in table.items():
        eight = [f"{h} {g} {r}" for h in ("stay", "leave") for g in ("exact", "uniform") for r in ("checked", "lock")]
        if all(float(t[k]["shares"]) >= 1000 and t[k]["m"] != "nan" for k in eight):
            used[s] = t
    if len(used) < least:
        return {}, len(used)
    lists = defaultdict(list)
    error = {}
    for s, t in used.items():
        value = {k: (float(x["m"]) if float(x["shares"]) >= 1000 else math.nan) for k, x in t.items()}
        put = lambda name, v: lists[name].append(v)  # noqa: E731
        for rule in ("checked", "lock"):
            e = {h: value[f"{h} uniform {rule}"] - value[f"{h} exact {rule}"] for h in ("stay", "leave")}
            error[s, rule] = e
            put(f"stay {rule}", e["stay"])
            put(f"leave {rule}", e["leave"])
            put(f"leave_more {rule}", e["leave"] - e["stay"])
            put(f"leaving {rule}", value[f"leave exact {rule}"] - value[f"stay exact {rule}"])
        for h in ("stay", "leave"):
            real, uniform = value[f"{h} exact checked"], value[f"{h} uniform checked"]
            for g in ("pessimistic", "power3"):
                put(f"{h}_{g} checked", value[f"{h} {g} checked"] - real)
            other = value[f"{h} pessimistic checked"]
            outside = (real < other and real < uniform) or (real > other and real > uniform)
            put(f"{h}_between checked", math.nan if math.isnan(other) else float(not outside))
            x, y = t[f"{h} uniform checked"], t[f"{h} exact checked"]
            put(f"{h}_shares checked", float(x["shares"]) / float(y["shares"]) - 1)
            put(f"{h}_ticks checked", float(x["ticks"]) - float(y["ticks"]))
            put(f"{h}_early checked", float(x["early"]) / float(x["shares"]))
            put(f"profit_{h} checked", real)
        for seconds in ("5", "30"):
            late = {
                h: [float(t[f"{h} {g} checked"]["m" + seconds]) for g in ("uniform", "exact")]
                for h in ("stay", "leave")
            }
            put(f"stay_{seconds}s checked", late["stay"][0] - late["stay"][1])
            put(
                f"leave_more_{seconds}s checked",
                late["leave"][0] - late["leave"][1] - late["stay"][0] + late["stay"][1],
            )
        far = abs(float(t["stay exact checked"]["mid"]) - 10) > 0.5
        put("stay_not10 checked", error[s, "checked"]["stay"] if far else math.nan)
        put("leave_more_not10 checked", error[s, "checked"]["leave"] - error[s, "checked"]["stay"] if far else math.nan)
        put("place checked", value["leave exact checked"] - value["pause exact checked"])
        put("ahead checked", float(t["stay exact checked"]["mean_ahead"]))
    out = {k: fmean(y) if (y := [v for v in x if not math.isnan(v)]) else math.nan for k, x in lists.items()}
    for rule in ("checked", "lock"):

        def heap(h, g):
            rs = [t[f"{h} {g} {rule}"] for t in used.values()]  # noqa: B023
            return sum(float(x["m"]) * float(x["marked"]) for x in rs) / sum(float(x["marked"]) for x in rs)

        gap = {h: heap(h, "uniform") - heap(h, "exact") for h in ("stay", "leave")}
        out[f"stay_pooled {rule}"], out[f"leave_more_pooled {rule}"] = gap["stay"], gap["leave"] - gap["stay"]
    for name in ("stay checked", "stay lock", "leave_more checked", "leave_more lock"):
        what, rule = name.split()
        out[f"{what}_median {rule}"] = median(lists[name])
        out[f"{what}_part {rule}"] = len([v for v in lists[name] if v > 0]) / len(lists[name])
    ranked = sorted((float(t["stay exact checked"]["mean_ahead"]), s) for s, t in used.items())
    k = len(ranked) // 5
    for name, part in (("short", ranked[:k]), ("long", ranked[len(ranked) - k :])):
        for rule in ("checked", "lock"):
            for h in ("stay", "leave"):
                out[f"{h}_{name} {rule}"] = fmean(error[s, rule][h] for _, s in part)
    return out, len(used)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs")
    ap.add_argument("--days", required=True)
    ap.add_argument("--against", required=True)
    ap.add_argument("--ticks", type=Path)
    ap.add_argument("--least-runs", type=int, default=4)
    ap.add_argument("--least-stocks", type=int, default=30)
    a = ap.parse_args()
    groups = [g.split(",") for g in a.days.split("/")]
    days = [d for g in groups for d in g]
    tables = {d: defaultdict(dict) for d in days}
    for r in rows(a.runs):
        if r["day"] in tables:
            tables[r["day"]][r["symbol"]][f"{r['maker']} {r['queue']} {r['rule']}"] = r
    bad = 0
    if a.ticks:
        for d in days:
            want = picked(a.ticks / f"ticks_{d}.tsv")
            mid = {r["symbol"]: float(r["mid"]) for r in rows(a.ticks / f"ticks_{d}.tsv")}
            if any(float(r["mid"]) != mid.get(s) for s, t in tables[d].items() for r in t.values()):
                bad += 1
                print(f"{d}: a mid in the runs is not the one of the day")
            if want != set(tables[d]):
                bad += 1
                print(f"{d}: {len(want)} stocks by the rule, {len(tables[d])} with runs")
    per = {d: one_day(tables[d], a.least_stocks) for d in days}

    def summary(name):
        value = {d: per[d][0].get(name, math.nan) for d in days}
        means = [fmean(x) for g in groups if (x := [value[d] for d in g if not math.isnan(value[d])])]
        return value, means

    # The claims.
    p = {}
    for claim, bound in (("stay", 0.02), ("leave_more", 0.02)):
        for rule in ("checked", "lock"):
            _, x = summary(f"{claim} {rule}")
            enough = len(x) >= a.least_runs
            p[claim, rule] = tail((fmean(x) - bound) / (stdev(x) / math.sqrt(len(x))), len(x) - 1) if enough else 1.0

    def holm(one, two):
        small, large = min(one, two), max(one, two)
        first = min(1.0, 2 * small)
        second = max(first, large)
        return (first, second) if one <= two else (second, first)

    alone = dict(zip(("stay", "leave_more"), holm(p["stay", "checked"], p["leave_more", "checked"]), strict=True))
    worst = {c: max(p[c, "checked"], p[c, "lock"]) for c in alone}
    both = dict(zip(worst, holm(*worst.values()), strict=True))

    theirs = rows(a.against)
    names = set()
    compared = 0

    def same(what, got, want, room=2e-6):
        nonlocal bad, compared
        compared += 1
        got = float(got)
        if math.isnan(got) != math.isnan(want) or abs(got - want) > room:
            bad += 1
            print(f"{what}: {got}, second version {want}")

    for r in theirs:
        name = f"{r['number']} {r['rule']}"
        names.add(name)
        value, means = summary(name)
        # The first version has its t values with four decimals.
        enough = len(means) >= a.least_runs
        middle, half = (fmean(means), half_width(means)) if enough else (math.nan, math.nan)
        same(f"{name} mean", r["mean"], middle)
        same(f"{name} low", r["low"], middle - half, 2e-6 + 5e-5 * abs(half))
        same(f"{name} high", r["high"], middle + half, 2e-6 + 5e-5 * abs(half))
        for d in days:
            same(f"{name} {d}", r[d], value[d])
        if r["stocks"] != "/".join(str(per[d][1]) for d in days):
            bad += 1
            print(f"{name}: {r['stocks']} stocks")
        claim = r["number"]
        if claim in alone:
            same(f"{name} p", r["p"], p[claim, r["rule"]])
            same(f"{name} holm", r["holm"], (alone if r["rule"] == "checked" else both)[claim])
            enough = all(len(summary(f"{claim} {rule}")[1]) >= a.least_runs for rule in ("checked", "lock"))
            if both[claim] <= 0.05:
                verdict = "confirmed"
            elif alone[claim] <= 0.05:
                verdict = "depends on the disputed fills"
            else:
                verdict = "not shown"
            verdict = verdict if enough else "no test"
            if r["verdict"] != (verdict if r["rule"] == "checked" else ""):
                bad += 1
                print(f"{name}: {r['verdict']}, second version {verdict}")
        elif r["verdict"] != "not tested":
            bad += 1
    missing = {k for d in days for k in per[d][0]} - names
    if missing or len(names) != len(theirs):
        bad += 1
        print(f"missing or twice: {sorted(missing)}")
    print(f"{compared} numbers, {bad} differences\n{'MATCH' if bad == 0 and compared else 'DIFFERENT'}")
    return int(bad > 0 or compared == 0)


if __name__ == "__main__":
    sys.exit(main())
