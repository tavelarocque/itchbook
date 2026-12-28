#!/usr/bin/env python3
"""The two claims of docs/src/m12_registration.md, and the numbers that are reported beside them.

    confirm.py RUNS.tsv --days A/B,C/D [--tsv OUT] [--quiet]

A slash separates runs of days, a comma the days of one run. RUNS.tsv is what
confirm_runs.py wrote. The error of a guess is the profit per share that a
backtest shows with the guess, minus the one it shows with the real place in the
queue, for the same maker, stock and day. Stocks count equally within a day, days
within a run of neighbouring days, and the test is made on the runs. The test,
the two fill rules and Holm's procedure are those of M11.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def m11():
    spec = importlib.util.spec_from_file_location("m12_m11", ROOT / "m11" / "confirm.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["m12_m11"] = mod
    path, mine = sys.path[:], sys.modules.pop("analyse", None)
    spec.loader.exec_module(mod)
    sys.path[:] = path  # M7 and M9 have an analyse.py too, and it must not hide the one here
    sys.modules.pop("analyse", None)
    if mine is not None:
        sys.modules["analyse"] = mine
    return mod


test = m11()
Claim = test.Claim
RULES = ("checked", "lock")
LEAST_SHARES = 1_000  # filled, in each of the eight runs of a stock behind the claims
LEAST_STOCKS = 30  # a day with fewer has no number
LEAST_RUNS = 4
FIELDS = ("mid", "shares", "marked", "m", "ticks", "early", "mean_ahead", "m5", "m30")
# 0.02 ticks is the size that matters in M9 and M11. The bound of claim 2 is half of it.
CLAIMS = (
    Claim("stay", 0.02, 1, "The uniform guess flatters the maker that stays by more than 0.02 ticks a share"),
    Claim("leave_more", 0.01, 1, "Per share it flatters the maker that leaves by over 0.01 ticks more than that one"),
)


def read(path: Path) -> dict:
    """(day, symbol) -> (maker, guess, rule) -> row"""
    out: dict = {}
    with path.open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            stock, run = out.setdefault((r["day"], r["symbol"]), {}), (r["maker"], r["queue"], r["rule"])
            if run in stock:
                raise SystemExit(f"{r['day']} {r['symbol']} {run} is there twice")
            stock[run] = {k: float(r[k]) for k in FIELDS}
    plan = next(iter(out.values())).keys()
    for (day, symbol), stock in out.items():
        if stock.keys() != plan:
            raise SystemExit(f"{day} {symbol} does not have the same runs as the first stock")
    return out


def counts(r: dict) -> bool:
    """Every run behind the claims has filled enough, and has a profit per share."""
    need = [(how, q, rule) for how in ("stay", "leave") for q in ("exact", "uniform") for rule in RULES]
    return all(k in r and r[k]["shares"] >= LEAST_SHARES and math.isfinite(r[k]["m"]) for k in need)


def stock_numbers(r: dict) -> dict[str, float]:
    def m(how, guess, rule="checked"):
        x = r[how, guess, rule]
        return x["m"] if x["shares"] >= LEAST_SHARES else math.nan

    out = {}
    for rule in RULES:
        stay = m("stay", "uniform", rule) - m("stay", "exact", rule)
        leave = m("leave", "uniform", rule) - m("leave", "exact", rule)
        out |= {f"{rule}:stay": stay, f"{rule}:leave_more": leave - stay, f"{rule}:leave": leave}
        out[f"{rule}:leaving"] = m("leave", "exact", rule) - m("stay", "exact", rule)
    for k in ("m5", "m30"):
        stay, leave = (r[h, "uniform", "checked"][k] - r[h, "exact", "checked"][k] for h in ("stay", "leave"))
        out |= {f"checked:stay_{k[1:]}s": stay, f"checked:leave_more_{k[1:]}s": leave - stay}
    for how in ("stay", "leave"):
        real, two = m(how, "exact"), sorted((m(how, "pessimistic"), m(how, "uniform")))
        for guess in ("pessimistic", "power3"):
            out[f"checked:{how}_{guess}"] = m(how, guess) - real
        whole = all(map(math.isfinite, two))
        out[f"checked:{how}_between"] = float(two[0] <= real <= two[1]) if whole else math.nan
        out[f"checked:{how}_shares"] = r[how, "uniform", "checked"]["shares"] / r[how, "exact", "checked"]["shares"] - 1
        out[f"checked:{how}_ticks"] = r[how, "uniform", "checked"]["ticks"] - r[how, "exact", "checked"]["ticks"]
        out[f"checked:{how}_early"] = r[how, "uniform", "checked"]["early"] / r[how, "uniform", "checked"]["shares"]
    out["checked:place"] = m("leave", "exact") - m("pause", "exact")
    out["checked:profit_stay"], out["checked:profit_leave"] = m("stay", "exact"), m("leave", "exact")
    out["checked:ahead"] = r["stay", "exact", "checked"]["mean_ahead"]
    return out


def day_numbers(runs: dict, day: str, least: int = LEAST_STOCKS) -> tuple[dict[str, float], int]:
    per = {s: stock_numbers(r) for (d, s), r in runs.items() if d == day and counts(r)}
    n = len(per)
    if n < least:
        return {}, n
    out = {}
    for k in next(iter(per.values())):
        x = [p[k] for p in per.values() if math.isfinite(p[k])]
        out[k] = sum(x) / len(x) if x else math.nan
    for rule in RULES:  # is it a few stocks, or most of them?
        for k in ("stay", "leave_more"):
            x = sorted(p[f"{rule}:{k}"] for p in per.values())
            out[f"{rule}:{k}_median"] = (x[(n - 1) // 2] + x[n // 2]) / 2
            out[f"{rule}:{k}_part"] = sum(v > 0 for v in x) / n
        # All shares of the day in one heap, so that a stock counts by what the maker fills there.
        pool = {}
        for how in ("stay", "leave"):
            m = [
                sum(runs[day, s][how, q, rule][x] for s in per)
                for q in ("uniform", "exact")
                for x in ("ticks", "marked")
            ]
            pool[how] = m[0] / m[1] - m[2] / m[3]
        out[f"{rule}:stay_pooled"], out[f"{rule}:leave_more_pooled"] = pool["stay"], pool["leave"] - pool["stay"]
    # Blank-cheque companies trade near ten dollars. Nothing in the data names them.
    other = [p for s, p in per.items() if not 9.5 <= runs[day, s]["stay", "exact", "checked"]["mid"] <= 10.5]
    for k in ("stay", "leave_more"):
        out[f"checked:{k}_not10"] = sum(p[f"checked:{k}"] for p in other) / len(other) if other else math.nan
    # By the length of the queue that the maker joins on this day.
    order = sorted(per, key=lambda s: (per[s]["checked:ahead"], s))
    fifth = n // 5
    for rule in RULES:
        for k in ("stay", "leave"):
            short, long = (sum(per[s][f"{rule}:{k}"] for s in x) / fifth for x in (order[:fifth], order[-fifth:]))
            out[f"{rule}:{k}_short"], out[f"{rule}:{k}_long"] = short, long
    return out, n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("--days", required=True, help="A/B,C/D: a slash between runs, a comma inside one")
    ap.add_argument("--tsv", type=Path)
    ap.add_argument("--least-runs", type=int, default=LEAST_RUNS, help="for rehearsals and tests")
    ap.add_argument("--least-stocks", type=int, default=LEAST_STOCKS, help="for tests on small made-up days")
    ap.add_argument("--empty", default="", help="days on which the rule finds no stock: they have no number")
    ap.add_argument("--quiet", action="store_true", help="show nothing: the second version has to agree first")
    a = ap.parse_args()
    split = [x.split(",") for x in a.days.split("/")]
    names = [d for x in split for d in x]
    groups = [[names.index(d) for d in x] for x in split]
    runs = read(a.runs)
    if gone := (set(names) - {d for d, _ in runs}) ^ {d for d in a.empty.split(",") if d}:
        raise SystemExit(f"no runs at all, or runs of a day without stocks: {', '.join(sorted(gone))}")
    got = [day_numbers(runs, d, a.least_stocks) for d in names]
    days, stocks = [g[0] for g in got], "/".join(str(g[1]) for g in got)
    test.CLAIMS = CLAIMS

    lines = ["number\trule\tmean\tlow\thigh\tp\tholm\tverdict\t" + "\t".join(names) + "\tstocks"]
    for r in test.verdicts(days, groups, a.least_runs):
        for rule in RULES:
            x = r[rule]
            last = [f"{r['holm']['checked' if rule == 'checked' else 'both']:.6f}"]
            last += [r["verdict"] if rule == "checked" else ""]
            cells = [f"{x[k]:.6f}" for k in ("mean", "low", "high", "p")]
            lines.append("\t".join([r["claim"].key, rule, *cells, *last, *(f"{v:.6f}" for v in x["days"]), stocks]))
    claimed = {f"{rule}:{c.key}" for rule in RULES for c in CLAIMS}
    for k in sorted({k for d in days for k in d} - claimed, key=lambda k: (k.split(":")[1], k)):
        x = [d.get(k, math.nan) for d in days]
        means = test.run_means(x, groups)
        middle = test.m7.interval(means) if len(means) >= a.least_runs else (math.nan,) * 3
        rule, name = k.split(":")
        cells = [f"{v:.6f}" for v in middle]
        lines.append("\t".join([name, rule, *cells, "", "", "not tested", *(f"{v:.6f}" for v in x), stocks]))
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    if not a.quiet:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
