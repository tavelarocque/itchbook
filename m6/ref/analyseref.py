#!/usr/bin/env python3
"""Checks for m6/forecast.py and m6/analyse.py. Only --dir uses real days.

    analyseref.py                      forecasts, metrics, planted truth, verdicts
    analyseref.py --build build/release   the same, and the whole chain from a synthetic ITCH file
    analyseref.py --dir DIR --days A,B --rebates 2026   only the metrics of these days, against analyse.py

1. The forecasts are recomputed with plain loops over the grid, and must not
   change when anything after the decision changes.
2. Every metric is recomputed one order at a time, in plain Python, from the
   definitions in the design document.
3. Days with a planted answer must give it back: the generator's V and D are
   worked out exactly from its probabilities. With no planted edge V must be
   near zero, and so must the random side always.
4. The verdict table is checked at its boundaries.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import csv  # noqa: E402
import gzip  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import random  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import zlib  # noqa: E402
from collections import defaultdict  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

M6 = Path(__file__).resolve().parents[1]
ROOT = M6.parent
sys.path[:0] = [str(M6), str(M6 / "ref")]
import analyse  # noqa: E402
import forecast  # noqa: E402

import synth  # noqa: E402

SEC = 10**9
RULES = ("strict", "checked", "lock")
QUOTE = ("bid", "ask", "trading")


# ---- 1. forecasts ------------------------------------------------------------------------


def random_grid(rng: np.random.Generator, rows: int) -> np.ndarray:
    raw = np.zeros((rows, 56), dtype=np.int32)
    bid = 500_000 + 100 * rng.integers(-3, 4, rows).cumsum()
    for k in range(10):
        raw[:, k], raw[:, 20 + k] = bid - 100 * k, bid + 100 * (k + 1)
        raw[:, 10 + k], raw[:, 30 + k] = rng.integers(1, 3000, rows), rng.integers(1, 3000, rows)
        raw[:, 40 + k] = rng.integers(-2000, 2000, rows)
    raw[:, 50], raw[:, 51], raw[:, 54] = (
        rng.integers(0, 900, rows),
        rng.integers(0, 900, rows),
        rng.integers(0, 80, rows),
    )
    raw[:, 55] = 1
    return raw


def slow_forecast(raw, second, scale) -> list[float]:
    """Ridge at one moment, written from the feature list in tools/m5/lob.py's docstrings."""
    meta = json.loads((ROOT / "results" / "m5_ridge_meta.json").read_text())
    icpt = json.loads((M6 / "ridge_intercepts.json").read_text())
    # Row k (from 1) covers the quarter second that ends at 9:30 + k/4 s.
    k = next(k for k in range(1, len(raw) + 1) if 34_200 + k / 4 == second)
    x = []
    for w in (1, 4, 20, 120):
        past = [raw[j - 1] for j in range(max(1, k - w + 1), k + 1)]
        x += [sum(int(r[40 + m]) for r in past) / scale for m in range(10)]
        x.append(sum(int(r[50]) - int(r[51]) for r in past) / scale)
    r = [int(v) for v in raw[k - 1]]
    b5, a5 = sum(r[10:15]), sum(r[30:35])
    x += [(r[10] - r[30]) / (r[10] + r[30]), (b5 - a5) / (b5 + a5), (r[20] - r[0]) / 100, math.log(1 + r[54])]
    return [icpt[h] + sum(c * v for c, v in zip(meta[h]["coef"], x, strict=True)) for h in ("1s", "5s", "30s")]


def check_forecasts() -> list[str]:
    bad = []
    rng = np.random.default_rng(7)
    start, end = 36_000, 36_050
    raw = random_grid(rng, (end - 34_200) * 4 + 400)

    def run(grid) -> dict[int, list[float]]:
        with tempfile.TemporaryDirectory() as d:
            np.save(Path(d) / "X.AAA.npy", grid)
            forecast.write(Path(d), "X", ["AAA"], Path(d) / "s.gz", start, end, 5)
            with gzip.open(Path(d) / "s.gz", "rt") as f:
                return {int(r["decided"]): [float(r[f"ridge_{h}"]) for h in ("1s", "5s", "30s")]
                        for r in csv.DictReader(f, delimiter="\t")}  # fmt: skip

    got = run(raw)
    touch = sorted((int(r[10]) + int(r[30])) / 2 for r in raw[: 30 * 60 * 4])
    scale = (touch[len(touch) // 2 - 1] + touch[len(touch) // 2]) / 2
    if list(got) != [t * SEC for t in range(start, end, 5)]:
        bad.append("forecasts are not at the decision times")
    for t, x in got.items():
        if any(abs(a - b) > 1e-9 for a, b in zip(x, slow_forecast(raw, t // SEC, scale), strict=True)):
            bad.append(f"forecast at {t // SEC} differs from the slow one")
    # Change the first quarter second after a decision: nothing up to that decision may move.
    for t in (start, start + 20):
        later = raw.copy()
        later[(t - 34_200) * 4 :] = random_grid(np.random.default_rng(8), len(raw) - (t - 34_200) * 4)
        new = run(later)
        if any(new[u] != got[u] for u in got if u <= t * SEC):
            bad.append(f"a forecast up to {t} s uses later data")
        now = raw.copy()
        now[(t - 34_200) * 4 - 1, 40:50] += 500
        if run(now)[t * SEC] == got[t * SEC]:
            bad.append(f"the forecast at {t} s ignores the last quarter second before it")
    return bad


# ---- 2. metrics, one order at a time -----------------------------------------------------


def read(path):
    with gzip.open(path, "rt") as f:
        yield from csv.DictReader(f, delimiter="\t")


def reference(d: Path, day: str, signal: str, rebate: dict, one_tick: bool, min_dec: int, min_fill: int) -> dict:
    names = {}
    for r in csv.DictReader((d / f"names_{day}.tsv").open(), delimiter="\t"):
        names[r["locate"]] = (r["symbol"], rebate["nasdaq" if r["category"] in ("Q", "G", "S") else "other"])
    fc = {(r["symbol"], r["decided"]): float(r[signal]) for r in read(d / f"signal_{day}.tsv.gz")}
    orders = defaultdict(list)
    for r in read(d / f"pass_{day}.tsv.gz"):
        if r["locate"] not in names:
            continue
        sym, reb = names[r["locate"]]
        g = fc.get((sym, r["decided"]), math.nan)
        bid, ask, eb, ea = (int(r[k]) for k in ("dec_bid", "dec_ask", "exit_bid", "exit_ask"))
        valid = r["dec_trading"] == r["exit_trading"] == "1" and 0 < bid < ask and 0 < eb < ea
        if not valid or math.isnan(g) or g == 0 or ((ask - bid == 100) != one_tick):
            continue
        buy = r["side"] == "B"
        y = ((eb + ea) / 2 - (bid + ask) / 2) / 100 * (1 if buy else -1)
        paid, got = (bid, eb) if buy else (ea, ask)  # what the shares cost and what they fetched
        o = {"y": y, "m": (ask - bid) / 200 + y + reb, "net": (got - paid) / 100 + reb - 0.30}
        key = zlib.crc32(f"20261223:{day}:{sym}".encode())
        heads = (zlib.crc32(f"{key}:{r['decided']}".encode()) // 65536) % 2 == 0
        o |= {"signal": (g > 0) == buy, "random": heads == buy, "oracle": y > 0, "both": True}
        o |= {k: float(r[f"{k}_filled"]) for k in RULES} | {"uniform": float(r["l2_uniform_filled"])}
        o |= {"shares": int(r["shares"]), "ahead": int(r["ahead0"])}
        o["front"] = o["shares"] if r["status"] == "expired" and int(r["ahead_end"]) == 0 else 0
        o["sweep"] = r["checked_rule"] == "sweep"
        for k in ("100ms", "1000ms", "5000ms", "30000ms"):
            q0 = [int(r[f"checked_{c}"]) for c in ("bid", "ask")]
            q1 = [int(r[f"m{k}_{c}"]) for c in QUOTE]
            if o["checked"] > 0 and 0 < q0[0] < q0[1] and 0 < q1[0] < q1[1] and q1[2]:
                o[k] = (sum(q1[:2]) - sum(q0)) / 200 * (1 if buy else -1)
        orders[sym].append(o)

    per = defaultdict(list)
    for os in orders.values():
        if len(os) / 2 < min_dec:
            continue

        def avg(what, rule, keep, os=os):
            part = [o for o in os if o[rule] > 0 and keep(o)]
            if len(part) < min_fill:
                return None
            return sum(o[what] * o[rule] for o in part) / sum(o[rule] for o in part)

        def put(name, *xs):
            if None not in xs:
                per[name].append(xs[0] - xs[1] if len(xs) == 2 else xs[0])

        def anyone(o):
            return True

        put("decisions", len(os) / 2)
        put("edge", sum(o["y"] for o in os if o["signal"]) / (len(os) / 2))
        for r in RULES:
            put(f"fill_rate_{r}", sum(o[r] > 0 for o in os) / len(os))
            for a in ("signal", "random", "oracle"):
                put(f"V_{a}_{r}", avg("y", r, lambda o, a=a: o[a]), avg("y", r, anyone))
            for a in ("signal", "both"):
                put(f"y_{a}_{r}", avg("y", r, lambda o, a=a: o[a]))
                net = avg("net", r, lambda o, a=a: o[a])
                put(f"net_{a}_{r}", net)
                if net is not None:
                    mine = [o for o in os if o[a]]
                    put(f"net_per_posted_{a}_{r}", sum(o["net"] * o[r] for o in mine) / sum(o["shares"] for o in mine))
                missed = [o["y"] for o in os if o[a] and o[r] == 0]
                put(f"y_missed_{a}_{r}", sum(missed) / len(missed) if len(missed) >= min_fill else None)
        put("D", avg("m", "strict", anyone), avg("m", "checked", anyone))
        put("D_lock", avg("m", "strict", anyone), avg("m", "lock", anyone))
        put("disputed", avg("m", "lock", anyone), avg("m", "checked", anyone))
        put("L2_error", avg("m", "uniform", anyone), avg("m", "lock", anyone))
        put("front_error", avg("m", "front", anyone), avg("m", "checked", anyone))
        put("fill_rate_front", sum(o["front"] > 0 for o in os) / len(os))
        hits = [[o["checked"] > 0 for o in os if o["signal"] == want] for want in (True, False)]
        put("fill_gap", *(sum(h) / len(h) for h in hits))
        put("proof_gap", *(avg("y", "checked", lambda o, p=p: o["sweep"] and (o["strict"] > 0) == p) for p in (1, 0)))
        xs = sorted(o["ahead"] for o in os)
        mid = (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2
        put("y_both_checked_short_queue", avg("y", "checked", lambda o, mid=mid: o["ahead"] <= mid))
        put("y_both_checked_long_queue", avg("y", "checked", lambda o, mid=mid: o["ahead"] > mid))
        for k in ("100ms", "1000ms", "5000ms", "30000ms"):
            for a in ("signal", "both"):
                put(f"after_{k}_{a}", avg(k, "checked", lambda o, k=k, a=a: k in o and o[a]))
    out = {k: sum(v) / (1 if k == "decisions" else len(v)) for k, v in per.items()}
    return out | {f"stocks:{k}": len(v) for k, v in per.items()}


def compare(d: Path, day: str, signal: str, year: str, limits: tuple[int, int]) -> list[str]:
    bad = []
    stocks = analyse.read_day(d, day, signal, analyse.REBATES[year])
    rebate = {"2019": {"nasdaq": 0.15, "other": 0.20}, "2026": {"nasdaq": 0.13, "other": 0.18}}[year]
    for one_tick in (True, False):
        a = analyse.day_metrics(stocks, day, one_tick, limits)
        b = reference(d, day, signal, rebate, one_tick, *limits)
        if a.keys() != b.keys():
            bad.append(f"{day}: different metrics: {sorted(a.keys() ^ b.keys())[:5]}")
        off = [k for k in a.keys() & b.keys() if abs(a[k] - b[k]) > 1e-9]
        bad += [f"{day} one_tick={one_tick} {k}: {a[k]} and {b[k]}" for k in sorted(off)[:5]]
        if not a:
            bad.append(f"{day} one_tick={one_tick}: nothing was compared")
    return bad


# ---- 3. days with a planted answer ---------------------------------------------------------

MOVES = {-1.0: 0.15, -0.5: 0.15, 0.0: 0.4, 0.5: 0.15, 1.0: 0.15}  # mid move over the life, in ticks


def fill_chances(y: float) -> dict[str, float]:
    """Chance that an order with outcome y is filled under each rule set: bad outcomes fill more."""
    strict = 0.30 - 0.15 * y
    checked = strict + 0.10 - 0.09 * y
    return {"strict": strict, "checked": checked, "lock": strict + 0.16 - 0.15 * y, "front": checked + 0.25}


def truth(hit: float) -> dict[str, float]:
    """V and D of the generator, summed over its probabilities. `hit`: chance the signal has a move's sign right."""
    right = {y: hit if y > 0 else 1 - hit if y < 0 else 0.5 for y in MOVES}

    def avg(rule, w):
        total = sum(p * fill_chances(y)[rule] * w[y] for y, p in MOVES.items())
        return sum(y * p * fill_chances(y)[rule] * w[y] for y, p in MOVES.items()) / total

    one = dict.fromkeys(MOVES, 1.0)
    out = {f"V_signal_{r}": avg(r, right) - avg(r, one) for r in RULES}
    out |= {"D": avg("strict", one) - avg("checked", one), "D_lock": avg("strict", one) - avg("lock", one)}
    out["front_error"] = avg("front", one) - avg("checked", one)
    # The forecast changes who fills only through the outcomes it picks: its side has `right` of each,
    # the other side has the rest.
    chance = {y: fill_chances(y)["checked"] for y in MOVES}
    mine = sum(p * right[y] * chance[y] for y, p in MOVES.items())
    out["fill_gap"] = 2 * mine - 2 * sum(p * (1 - right[y]) * chance[y] for y, p in MOVES.items())
    # Half of all fills are sweeps. A sweep counts as proved when the strict rules fill it too.
    late = {y: chance[y] - fill_chances(y)["strict"] for y in MOVES}
    unproved = sum(y * p * late[y] for y, p in MOVES.items()) / sum(p * late[y] for y, p in MOVES.items())
    out["proof_gap"] = avg("strict", one) - unproved
    out["edge"] = sum(p * y * (2 * right[y] - 1) for y, p in MOVES.items() if y > 0) + sum(
        p * y * (2 * right[y] - 1) for y, p in MOVES.items() if y < 0
    )
    return out


def make_day(d: Path, day: str, seed: int, hit: float, n: int) -> None:
    rng = random.Random(seed)
    head = "locate side shares decided dec_bid dec_ask dec_trading ahead0 exit_bid exit_ask exit_trading".split()
    head += ["status", "ahead_end", "checked_rule"]
    head += [f"{r}_{c}" for r in RULES for c in ("filled", *QUOTE)] + ["l2_uniform_filled"]
    head += [f"m{k}_{c}" for k in ("100ms", "1000ms", "5000ms", "30000ms") for c in QUOTE]
    names = [(1, "AAA", "Q"), (2, "BBB", "N"), (3, "CCC", "G"), (4, "DDD", "P"), (5, "RARE", "S")]
    (d / f"names_{day}.tsv").write_text("locate\tsymbol\tcategory\n" + "".join(f"{a}\t{b}\t{c}\n" for a, b, c in names))
    rows, signals = [], []
    for loc, sym, _ in names:
        for i in range(n if sym != "RARE" else 300):  # RARE never has enough decisions
            t = (36_000 + 5 * i) * SEC
            wide = rng.random() < 0.15
            bid = 100 * rng.randint(2000, 9000)
            ask = bid + (rng.choice([200, 300, 500]) if wide else 100)
            move = rng.choices(list(MOVES), list(MOVES.values()))[0]
            total = bid + ask + int(200 * move)  # twice the new mid
            gap = 100 if (total // 100) % 2 else 200
            exit_ = [(total - gap) // 2, (total + gap) // 2, int(rng.random() > 0.01)]
            up = move > 0 if move else rng.random() < 0.5
            g = (1 if (up if rng.random() < hit else not up) else -1) * rng.uniform(0.01, 0.5)
            signals.append((sym, t, "nan" if rng.random() < 0.01 else 0.0 if rng.random() < 0.01 else repr(g)))
            for side in "BS":
                y = move if side == "B" else -move
                p, u = fill_chances(y), rng.random()
                size = rng.choice([100, 100, 40])
                r = [loc, side, 100, t, bid, ask, 1, rng.choice([100, 300, 700, 2500]), *exit_]
                # Some orders end early or never rest; the front rule must not count them.
                status = "expired" if u < p["front"] or rng.random() < 0.9 else rng.choice(["halted", "rejected"])
                left = 0 if u < p["front"] or status != "expired" else rng.randint(1, 900)
                r += [status, left, rng.choice(["sweep", "behind"]) if u < p["checked"] else "none"]
                for k in RULES:
                    quote = [bid, ask, 1] if u < p[k] else [0, 0, 0]
                    r += [size if u < p[k] else 0, *quote]
                r.append(size * rng.choice([1, 0.5]) if u < p["lock"] or rng.random() < 0.02 else 0)
                for _ in range(4):
                    j = 100 * rng.randint(-2, 2)
                    r += [bid + j, ask + j, int(rng.random() > 0.02)] if u < p["checked"] else [0, 0, 0]
                rows.append(r)
    rng.shuffle(rows)  # itch-passive writes orders as they finish, not in order of decision
    for path, h, x in ((f"pass_{day}", head, rows), (f"signal_{day}", ["symbol", "decided", "ridge_5s"], signals)):
        with gzip.open(d / f"{path}.tsv.gz", "wt", newline="") as f:
            csv.writer(f, delimiter="\t", lineterminator="\n").writerows([h, *x])


def check_planted() -> list[str]:
    bad = []
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        for hit, seeds in ((0.8, (1, 2, 3)), (0.5, (4, 5, 6))):
            want = truth(hit)
            per = []
            for s in seeds:
                make_day(d, f"day{s}", s, hit, 4000)
                stocks = analyse.read_day(d, f"day{s}", "ridge_5s", analyse.REBATES["2026"])
                per.append(analyse.day_metrics(stocks, f"day{s}", True, (500, 100)))
            r = analyse.summary(per)
            i = r["intervals"]
            for k, x in want.items():
                print(f"  signal right {hit:.0%} of the time, {k}: planted {x:+.4f}, found {i[k][0]:+.4f}")
                if abs(i[k][0] - x) > 0.02:
                    bad.append(f"{k} is {i[k][0]:.4f}, planted {x:.4f}")
            for k in ("V_random_checked", "V_random_lock"):
                if abs(i[k][0]) > 0.02:
                    bad.append(f"placebo {k} is {i[k][0]:.4f}")
            if not i["V_oracle_checked"][0] > i["V_signal_checked"][0]:
                bad.append("the oracle is not an upper bound")
            if not i["y_both_checked"][0] < 0:
                bad.append("filled orders are not adversely selected")
            v = r["verdicts"]["V"]
            if not v.startswith("yes" if hit > 0.5 else "uninformative: the forecast has no edge"):
                bad.append(f"verdict on V with a signal right {hit:.0%} of the time: {v}")
        bad += compare(d, "day1", "ridge_5s", "2026", (500, 100))
        bad += compare(d, "day4", "ridge_5s", "2019", (500, 100))
    return bad


# ---- 4. verdicts -----------------------------------------------------------------------------


def check_verdicts() -> list[str]:
    v, d, c = analyse.verdict_v, analyse.verdict_d, analyse.combine
    # Both averages are below zero, but only the first interval is.
    flat = dict.fromkeys(["V_signal_checked", "V_signal_lock", "D", "D_lock", "edge"], 0.0)
    flat |= {"net_signal_checked": -1.0, "net_signal_lock": -1.0}
    summed = analyse.summary([flat | {"fill_gap": -0.1 - 0.01 * k, "proof_gap": 0.1 - 0.1 * k} for k in range(5)])
    cases = [
        (v(0.0, 0.5, 0.6), "uninformative: the"),
        (v(0.1, 0.01, 0.3), "yes, the edge survives filling"),
        (v(0.1, 0.01, 0.09), "yes, the edge survives filling, but it is small"),
        (v(0.1, 0.0, 0.09), "no,"),
        (v(0.1, -0.5, -0.2), "no,"),
        (v(0.1, -0.01, 0.10), "uninformative"),
        (d(0.11, 0.3), "yes,"),
        (d(-0.3, -0.11), "yes,"),
        (d(-0.10, 0.10), "no,"),
        (d(0.05, 0.12), "uninformative"),
        (d(0.10, 0.12), "uninformative"),
        (c("yes, x", "yes, x, but it is small"), "yes, x"),
        (c("yes, x", "no, y"), "depends"),
        (c("yes, x", "uninformative"), "depends"),
        (c("uninformative", "yes, x"), "uninformative"),
        (analyse.verdict_below_zero(-0.01), "holds"),
        (analyse.verdict_below_zero(0.0), "not shown"),
        (summed["verdicts"]["prediction, forecast's side fills less"], "holds"),
        (summed["verdicts"]["prediction, proved sweeps are worse"], "not shown"),
        (analyse.power(0.03, 8)[1], "confirmatory"),
        (analyse.power(0.05, 8)[1], "not tested"),
        (analyse.power(0.045, 8)[1], "underpowered"),
    ]
    bad = [
        f"case {k}: got '{got}', expected '{want}'" for k, (got, want) in enumerate(cases) if not got.startswith(want)
    ]
    # Five day values worked out with a calculator: mean 0.3, sd 0.158114, half-width 3.4954 * sd / sqrt(5).
    mu, lo, hi, sd = analyse.interval([0.1, 0.2, 0.3, 0.4, 0.5], analyse.T_975)
    if max(abs(mu - 0.3), abs(sd - 0.158114), abs(hi - 0.547161), abs(lo - 0.052839)) > 1e-5:
        bad.append("the interval of five days is wrong")
    return bad


# ---- the whole chain ----------------------------------------------------------------------------


def check_chain(build: Path) -> list[str]:
    """Synthetic ITCH file -> itch-lob -> forecast.py, and -> itch-passive -> analyse.py."""
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        (d / "day.itch").write_bytes(synth.stream(60_000, 11))
        names = ",".join(synth.SYMBOLS)
        cmd = [sys.executable, M6 / "run_day.py", "--bin", build, "--file", d / "day.itch", "--day", "X"]
        cmd += ["--symbols", names + ",GONE", "--end", "36590", "--dir", d]  # GONE is not listed that day
        subprocess.run([str(c) for c in cmd], check=True, capture_output=True)
        # The quote behind each forecast must be the quote the simulator saw at the same decision.
        bad = []
        locate = {r["symbol"]: r["locate"] for r in csv.DictReader((d / "names_X.tsv").open(), delimiter="\t")}
        grid = {locate[s]: np.load(d / "features" / f"X.{s}.npy") for s in synth.SYMBOLS}
        rows = list(read(d / "pass_X.tsv.gz"))
        for r in rows:
            q = grid[r["locate"]][forecast.row_at(int(r["decided"]) // SEC)]
            if [int(q[0]), int(q[20])] != [int(r["dec_bid"]), int(r["dec_ask"])]:
                bad.append(f"forecast and simulator see different quotes at {r['decided']}")
        print(f"  whole chain: {len(rows)} orders, quotes compared at every decision")
        return bad[:3] + compare(d, "X", "ridge_5s", "2026", (5, 2))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path)
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--days", default="")
    ap.add_argument("--rebates", choices=sorted(analyse.REBATES))
    a = ap.parse_args()
    if a.dir and not (a.days and a.rebates):
        ap.error("--dir needs --days and --rebates")
    checks = [
        ("forecasts", check_forecasts),
        ("planted answers and metrics", check_planted),
        ("verdicts", check_verdicts),
    ]
    if a.build:
        checks.append(("whole chain", lambda: check_chain(a.build)))
    if a.dir:
        limits = (analyse.MIN_DECISIONS, analyse.MIN_FILLS)
        checks = [(d, lambda d=d: compare(a.dir, d, "ridge_5s", a.rebates, limits)) for d in a.days.split(",")]
    failed = 0
    for name, check in checks:
        bad = check()
        failed += bool(bad)
        print(f"{name}: {'MATCH' if not bad else 'FAIL'}")
        for b in bad[:8]:
            print("  " + b)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
