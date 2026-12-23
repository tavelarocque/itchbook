#!/usr/bin/env python3
"""M6's answers from simulated orders and forecasts (docs/src/m6_passive.md, sections 3 to 10).

    analyse.py --dir DIR --days A,B,C --rebates 2026 [--json OUT]
    analyse.py --dir DIR --days ... --rebates 2019 --power

DIR holds, for each day, pass_DAY.tsv.gz and names_DAY.tsv from itch-passive
(--out and --directory) and signal_DAY.tsv.gz from forecast.py.

The unit is one share of a filled order. All amounts are in ticks of one cent.
For an order of side q (+1 buy, -1 sell) decided at time t:

    y    = q * (mid at t + life  -  mid at t)
    m    = spread / 2 + y + rebate          marked at the mid
    net  = what is left after selling (buying) at the bid (ask) at t + life
           and paying the fee to remove liquidity

Averages go over filled shares within a stock and day, then over stocks with
equal weight, then over days. Intervals are t intervals over days.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

TICK = 100  # one cent, in ITCH price units
RULES = ("strict", "checked", "lock")
MARKOUTS = ("100ms", "1000ms", "5000ms", "30000ms")
MIN_DECISIONS, MIN_FILLS = 500, 100
PLACEBO_SEED = 20261223

# Ticks per share, lowest tier: adding displayed liquidity, by listing (section 7).
REBATES = {"2019": {"nasdaq": 0.15, "other": 0.20}, "2026": {"nasdaq": 0.13, "other": 0.18}}
REMOVE_FEE = 0.30
NASDAQ_CATEGORIES = "QGS"  # Global Select, Global Market, Capital Market

SIZE_THAT_MATTERS = 0.10
SD_CONFIRMATORY, SD_UNDERPOWERED = 0.049, 0.064
# Quantiles by number of days: t at 98.75% and 97.5%, and chi-square at 20%.
T_975 = {2: 25.4517, 3: 6.2053, 4: 4.1765, 5: 3.4954, 6: 3.1634, 7: 2.9687, 8: 2.8412}
T_95 = {2: 12.7062, 3: 4.3027, 4: 3.1824, 5: 2.7764, 6: 2.5706, 7: 2.4469, 8: 2.3646}
CHI2_20 = {2: 0.0642, 3: 0.4463, 4: 1.0052, 5: 1.6488, 6: 2.3425, 7: 3.0701, 8: 3.8223}


# ---- reading ----------------------------------------------------------------------


@dataclass
class StockDay:
    """One stock on one day. Arrays have one row per decision and, where it matters, a column for buy and sell."""

    symbol: str
    rebate: float
    decided: np.ndarray
    bid: np.ndarray  # at the decision
    ask: np.ndarray
    exit_bid: np.ndarray  # at the end of the order's life
    exit_ask: np.ndarray
    usable: np.ndarray  # trading with a valid quote at both moments
    shares: np.ndarray
    ahead: np.ndarray  # (n, 2)
    filled: dict[str, np.ndarray]  # rule -> (n, 2) shares; also "uniform", the L2 arm, and "front"
    swept: np.ndarray  # (n, 2) the first checked fill was a sweep
    after: dict[str, np.ndarray]  # mark-out -> (n, 2) mid after the first checked fill, minus the mid before it
    signal: np.ndarray


def table(path: Path) -> dict[str, np.ndarray]:
    with gzip.open(path, "rt") as f:
        r = csv.reader(f, delimiter="\t")
        head = next(r)
        cols = list(zip(*r, strict=True))
    return {h: np.array(c) for h, c in zip(head, cols, strict=True)}


def read_day(d: Path, day: str, signal: str, rebates: dict[str, float]) -> list[StockDay]:
    t = table(d / f"pass_{day}.tsv.gz")
    names = [line.split("\t") for line in (d / f"names_{day}.tsv").read_text().splitlines()[1:]]
    forecast = table(d / f"signal_{day}.tsv.gz")
    out = []
    for locate, symbol, category in names:
        mine = t["locate"] == locate
        rows = {k: v[mine] for k, v in t.items()}
        # A decision posts a buy and then a sell; put them side by side.
        when = rows["decided"].astype(np.int64)
        order = np.lexsort((rows["side"] != "B", when))
        if len(order) % 2:
            raise SystemExit(f"{day} {symbol}: a decision without both orders")

        def pair(name, rows=rows, order=order):
            return rows[name][order].astype(np.float64).reshape(-1, 2)

        side = rows["side"][order].reshape(-1, 2)
        decided = when[order].reshape(-1, 2)
        if not ((side == ["B", "S"]).all() and (decided[:, 0] == decided[:, 1]).all()):
            raise SystemExit(f"{day} {symbol}: a decision without both orders")
        decided = decided[:, 0]
        bid, ask = pair("dec_bid")[:, 0], pair("dec_ask")[:, 0]
        eb, ea = pair("exit_bid")[:, 0], pair("exit_ask")[:, 0]
        ok = (pair("dec_trading")[:, 0] == 1) & (pair("exit_trading")[:, 0] == 1)
        ok &= (bid > 0) & (ask > bid) & (eb > 0) & (ea > eb)

        filled = {r: pair(f"{r}_filled") for r in RULES}
        filled["uniform"] = pair("l2_uniform_filled")
        # The front rule calls an order filled once nothing is ahead of it. The queue ahead never grows, so
        # that has happened if and only if it is empty when the order ends.
        rested = rows["status"][order].reshape(-1, 2) == "expired"
        filled["front"] = pair("shares") * (rested & (pair("ahead_end") == 0))
        swept = rows["checked_rule"][order].reshape(-1, 2) == "sweep"
        b0, a0 = pair("checked_bid"), pair("checked_ask")
        good0 = (filled["checked"] > 0) & (b0 > 0) & (a0 > b0)
        after = {}
        for m in MARKOUTS:
            b1, a1 = pair(f"m{m}_bid"), pair(f"m{m}_ask")
            good = good0 & (b1 > 0) & (a1 > b1) & (pair(f"m{m}_trading") == 1)
            after[m] = np.where(good, ((b1 + a1) - (b0 + a0)) / 2 / TICK, np.nan)

        at = forecast["symbol"] == symbol
        s = dict(zip(forecast["decided"][at].astype(np.int64).tolist(), forecast[signal][at].tolist(), strict=True))
        listing = "nasdaq" if category in NASDAQ_CATEGORIES else "other"
        out.append(
            StockDay(
                symbol, rebates[listing], decided, bid, ask, eb, ea, ok, pair("shares"), pair("ahead0"), filled, swept,
                after,
                np.array([float(s.get(x, "nan")) for x in decided.tolist()]),
            )
        )  # fmt: skip
    return out


# ---- one stock and day --------------------------------------------------------------


def mean(x: np.ndarray, w: np.ndarray) -> float:
    return float((x * w).sum() / w.sum())


def placebo_buys(symbol: str, day: str, decided: np.ndarray) -> np.ndarray:
    """A fair coin for each decision, the same on every run."""
    key = zlib.crc32(f"{PLACEBO_SEED}:{day}:{symbol}".encode())
    return np.array([zlib.crc32(f"{key}:{t}".encode()) >> 16 & 1 == 0 for t in decided.tolist()])


def stock_metrics(s: StockDay, day: str, one_tick: bool, min_decisions: int, min_fills: int) -> dict[str, float]:
    """Every metric this stock qualifies for."""
    spread = (s.ask - s.bid) / TICK
    use = s.usable & np.isfinite(s.signal) & (s.signal != 0)
    use &= (spread == 1) if one_tick else (spread > 1)
    n = int(use.sum())
    if n < min_decisions:
        return {}
    q = np.array([1.0, -1.0])  # buy, sell
    spread = spread[use]
    move = ((s.exit_bid + s.exit_ask) - (s.bid + s.ask))[use] / 2 / TICK
    y = move[:, None] * q
    m = spread[:, None] / 2 + y + s.rebate
    # Out at the far side of the book at the end: a buy is sold at the bid, a sell is bought back at the ask.
    net = np.column_stack([s.exit_bid - s.bid, s.ask - s.exit_ask])[use] / TICK + s.rebate - REMOVE_FEE
    f = {k: v[use] for k, v in s.filled.items()}
    posted = s.shares[use]
    ahead = s.ahead[use]

    buys = {"signal": s.signal[use] > 0, "random": placebo_buys(s.symbol, day, s.decided[use])}
    side = {k: np.column_stack([b, ~b]) for k, b in buys.items()}
    side["oracle"] = y > 0
    side["both"] = np.ones_like(y, dtype=bool)

    out: dict[str, float] = {"decisions": n, "edge": float(y[side["signal"]].mean())}

    def enough(*arms: np.ndarray) -> bool:
        return all(int((a > 0).sum()) >= min_fills for a in arms)

    for r in RULES:
        out[f"fill_rate_{r}"] = float((f[r] > 0).mean())
        for name in ("signal", "random", "oracle"):
            arm = f[r] * side[name]
            if enough(arm, f[r]):
                out[f"V_{name}_{r}"] = mean(y, arm) - mean(y, f[r])
        for name in ("signal", "both"):
            arm = f[r] * side[name]
            if enough(arm):
                out[f"y_{name}_{r}"] = mean(y, arm)
                out[f"net_{name}_{r}"] = mean(net, arm)
                out[f"net_per_posted_{name}_{r}"] = float((net * arm).sum() / (posted * side[name]).sum())
            missed = side[name] & (f[r] == 0)
            if missed.sum() >= min_fills:
                out[f"y_missed_{name}_{r}"] = float(y[missed].mean())
    for name, a, b in (
        ("D", "strict", "checked"),
        ("D_lock", "strict", "lock"),
        ("disputed", "lock", "checked"),
        ("L2_error", "uniform", "lock"),
        ("front_error", "front", "checked"),
    ):
        if enough(f[a], f[b]):
            out[name] = mean(m, f[a]) - mean(m, f[b])

    # The two registered predictions. Both are expected below zero.
    c = f["checked"]
    out["fill_gap"] = float((c > 0)[side["signal"]].mean() - (c > 0)[~side["signal"]].mean())
    swept = s.swept[use]
    proved, unproved = c * (swept & (f["strict"] > 0)), c * (swept & (f["strict"] == 0))
    if enough(proved, unproved):
        out["proof_gap"] = mean(y, proved) - mean(y, unproved)
    out["fill_rate_front"] = float((f["front"] > 0).mean())

    middle = np.median(ahead)
    for name, part in (("short_queue", ahead <= middle), ("long_queue", ahead > middle)):
        if enough(f["checked"] * part):
            out[f"y_both_checked_{name}"] = mean(y, f["checked"] * part)
    for k, v in s.after.items():
        x = v[use] * q
        for name in ("signal", "both"):
            w = np.where(np.isfinite(x), f["checked"] * side[name], 0)
            if enough(w):
                out[f"after_{k}_{name}"] = mean(np.nan_to_num(x), w)
    return out


def day_metrics(stocks: list[StockDay], day: str, one_tick: bool, limits: tuple[int, int]) -> dict[str, float]:
    """Equal weight on every stock that has the metric."""
    per = [stock_metrics(s, day, one_tick, *limits) for s in stocks]
    out = {}
    for k in sorted({k for p in per for k in p}):
        xs = [p[k] for p in per if k in p]
        out[k] = sum(xs) if k == "decisions" else sum(xs) / len(xs)
        out[f"stocks:{k}"] = len(xs)
    return out


# ---- days to verdicts ------------------------------------------------------------------


def interval(xs: list[float], quantiles: dict[int, float]) -> tuple[float, float, float, float]:
    """(mean, low, high, standard deviation) over days."""
    n = len(xs)
    mu = sum(xs) / n
    if n < 2:
        return mu, -math.inf, math.inf, math.nan
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1))
    h = quantiles[n] * sd / math.sqrt(n)
    return mu, mu - h, mu + h, sd


def verdict_v(gate_low: float, low: float, high: float) -> str:
    if not gate_low > 0:
        return "uninformative: the forecast has no edge left on these days"
    if low > 0:
        return "yes, the edge survives filling" + (", but it is small" if high < SIZE_THAT_MATTERS else "")
    if high < SIZE_THAT_MATTERS:
        return "no, any surviving edge is below 0.10 ticks"
    return "uninformative"


def verdict_d(low: float, high: float) -> str:
    if low > SIZE_THAT_MATTERS or high < -SIZE_THAT_MATTERS:
        return "yes, the fill rule materially changes the answer"
    if low >= -SIZE_THAT_MATTERS and high <= SIZE_THAT_MATTERS:
        return "no, not materially"
    return "uninformative"


def verdict_below_zero(high: float) -> str:
    """A registered prediction that something is negative holds when its whole interval is."""
    return "holds" if high < 0 else "not shown"


def combine(main: str, sensitivity: str) -> str:
    """A verdict has to hold under the lock rules as well."""
    if main.startswith("uninformative") or main.split(",")[0] == sensitivity.split(",")[0]:
        return main
    return "depends on the disputed fills"


def power(sd: float, n: int) -> tuple[float, str]:
    """The rule of section 9: an 80% upper limit on the day-to-day standard deviation."""
    upper = sd * math.sqrt((n - 1) / CHI2_20[n])
    if upper <= SD_CONFIRMATORY:
        return upper, "confirmatory"
    return upper, "underpowered, goes ahead with that label" if upper <= SD_UNDERPOWERED else "not tested"


def summary(days: list[dict[str, float]]) -> dict:
    def over(name, quantiles):
        xs = [d[name] for d in days if name in d]
        return interval(xs, quantiles) if len(xs) == len(days) else None

    out = {"intervals": {}, "verdicts": {}}
    confirmatory = ("V_signal_checked", "V_signal_lock", "D", "D_lock")
    for k in sorted({k for d in days for k in d if not k.startswith("stocks:")}):
        if (x := over(k, T_975 if k in confirmatory else T_95)) is not None:
            out["intervals"][k] = x
    i = out["intervals"]
    if all(k in i for k in confirmatory) and "edge" in i:
        gate = i["edge"][1]
        v = [verdict_v(gate, *i[f"V_signal_{r}"][1:3]) for r in ("checked", "lock")]
        d = [verdict_d(*i[k][1:3]) for k in ("D", "D_lock")]
        out["verdicts"] = {"V": combine(*v), "D": combine(*d)}
        pays = all(i[f"net_signal_{r}"][1] > 0 for r in ("checked", "lock"))
        for name, k in (("forecast's side fills less", "fill_gap"), ("proved sweeps are worse", "proof_gap")):
            if k in i:
                out["verdicts"][f"prediction, {name}"] = verdict_below_zero(i[k][2])
        out["verdicts"]["profit"] = "makes money in the replay" if pays else "not shown to make money"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--signal", default="ridge_5s")
    ap.add_argument("--rebates", choices=sorted(REBATES), required=True)
    ap.add_argument("--power", action="store_true", help="report the power rule for V and D")
    ap.add_argument("--min-decisions", type=int, default=MIN_DECISIONS)
    ap.add_argument("--min-fills", type=int, default=MIN_FILLS)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    days = a.days.split(",")
    result = {}
    loaded = {day: read_day(a.dir, day, a.signal, REBATES[a.rebates]) for day in days}
    for name, one_tick in (("one-tick", True), ("wider", False)):
        per = [day_metrics(loaded[d], d, one_tick, (a.min_decisions, a.min_fills)) for d in days]
        result[name] = {"days": dict(zip(days, per, strict=True)), **summary(per)}
    for name, r in result.items():
        print(f"\n== {name} spread" + ("" if name == "one-tick" else " (secondary, no verdicts)"))
        print("metric\tmean\tlow\thigh\tsd\t" + "\t".join(days))
        for k, (mu, lo, hi, sd) in r["intervals"].items():
            print(f"{k}\t{mu:.4f}\t{lo:.4f}\t{hi:.4f}\t{sd:.4f}\t" + "\t".join(f"{r['days'][d][k]:.4f}" for d in days))
    result["wider"]["verdicts"] = {}
    print()
    for k, v in result["one-tick"]["verdicts"].items():
        print(f"{k}: {v}")
    if a.power:
        for k in ("V_signal_checked", "D"):
            if len(days) > 1 and k in result["one-tick"]["intervals"]:
                upper, what = power(result["one-tick"]["intervals"][k][3], len(days))
                print(f"power, {k}: the day sd is at most {upper:.4f} (80% limit), so it is {what}")
    if a.json:
        a.json.write_text(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
