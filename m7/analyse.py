#!/usr/bin/env python3
"""Does cancelling on a signal avoid worse fills than simpler ways of cancelling? (docs/src/m7_cancel.md)

    analyse.py --dir DIR --days A,B,C --rebates 2019 [--signal ridge] [--tsv OUT]

DIR holds what itch-watch wrote for each day. Per share, in ticks:

    gross = the mid at the mark, minus the fill price, in the order's favour
    m     = gross + rebate

The main mark is one second after the fill. Five seconds after the fill and, as
in M6, five seconds after the decision are reported beside it.

A cancel works L after the signal turned. A fill later than that is avoided.
What the signal avoids is compared with two other ways of cancelling.

Blind. The ages at which the signal turned are shuffled among orders that began
alike: same stock, side and half hour, same third by imbalance and same half by
queue length when they joined. The average over all shuffles needs no random
numbers. In a shuffle each order is equally likely to get any age of its group,
so a fill is avoided with a probability equal to the share of the group's ages
that would have been early enough.

    S = mean m avoided by the signal - mean m avoided blind

Own queue. The order is cancelled when its own level falls below a fraction of
its starting size, whatever the other side does. A fraction that avoids exactly
as many fills as the signal rarely exists, so the two nearest are mixed.

    A = mean m avoided by the signal - mean m avoided by the own-queue rule,
        at the same number of avoided shares

    H = share of losing shares (gross < 0) avoided;  F = the same for the others
    K = mean m of the fills that are left - mean m of all fills

Stocks count equally within a day, and each day is one observation.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

TICK = 100
MS = 10**6
DELAYS = {"0": 0, "10us": 10_000, "100us": 100_000, "1ms": MS, "10ms": 10 * MS, "100ms": 100 * MS}  # ns
PRIMARY = "1ms"
THRESHOLDS = ["turn_0", "turn_25", "turn_50", "turn_75"]
FRACTIONS = [f"low_{e}" for e in range(8, -1, -1)]  # the level below 8/8, 7/8, ... of its start, then empty
RULES = {"checked": "C", "lock": "L"}
MARKS = ["fill1", "fill5", "post5"]  # the first is the main one
WINDOWS = ["10us", "100us", "1000us", "10000us", "100000us"]
GROUP = 1800 * 10**9  # half an hour
NASDAQ_CATEGORIES = "QGS"
# Dollars per share in ticks: the lowest tier for adding displayed liquidity, and the fee for removing it.
REBATES = {"2019": {"nasdaq": 0.15, "other": 0.20}, "2026": {"nasdaq": 0.13, "other": 0.18}}
REMOVE_FEE = 0.30
MIN_ORDERS, MIN_FILLS, MIN_AVOIDED = 500, 100, 30
# 97.5% points of Student's t, by degrees of freedom: 95% intervals over 2 to 8 days.
T = {1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706, 6: 2.4469, 7: 2.3646}
NEVER = np.iinfo(np.int64).max


@dataclass
class Fills:
    order: np.ndarray
    when: np.ndarray
    shares: np.ndarray
    gross: dict[str, np.ndarray]  # mark -> ticks; nan without a valid quote
    net: np.ndarray  # after leaving at the far side of the book one second later


@dataclass
class Orders:
    """One stock on one day: the orders the study is about, and their fills."""

    rebate: float
    decided: np.ndarray
    buy: np.ndarray
    i0: np.ndarray
    ahead0: np.ndarray
    shares: np.ndarray
    turned: dict[str, np.ndarray]  # signal -> moment it turned, NEVER if it did not
    low: list[np.ndarray]  # moments the own level fell below each fraction
    thin: np.ndarray
    fills: dict[str, Fills]


def table(path: Path) -> dict[str, np.ndarray]:
    with gzip.open(path, "rt") as f:
        r = csv.reader(f, delimiter="\t")
        head = next(r)
        cols = list(zip(*r, strict=True)) or [()] * len(head)
    return {h: np.array(c) for h, c in zip(head, cols, strict=True)}


def never(x: np.ndarray) -> np.ndarray:
    return np.where(x == 0, NEVER, x)


def read_day(d: Path, day: str, signal: str, rebates: dict[str, float]) -> dict[str, Orders]:
    t = table(d / f"{day}.orders.tsv.gz")
    f = table(d / f"{day}.fills.tsv.gz")
    ridge = table(d / f"{day}.ridge.tsv.gz") if signal == "ridge" else None
    v = {k: t[k].astype(np.int64) for k in t if k not in ("side", "end", "i0")}
    g = {k: f[k].astype(np.int64) for k in f if k != "rules"}
    i0 = t["i0"].astype(float)
    out = {}
    for line in (d / f"{day}.names.tsv").read_text().splitlines()[1:]:
        locate, symbol, category = line.split("\t")
        # Orders that rested their whole life at a one-tick spread. A halt ends an order early, and is left out.
        use = (v["locate"] == int(locate)) & (v["dec_ask"] - v["dec_bid"] == TICK) & (t["end"] == "expired")
        use &= v["at_best"] == 1
        if ridge is None:
            use &= i0 > 0
            turned = {k: never(v[k]) for k in THRESHOLDS}
        else:
            # The side the forecast favoured when the order was posted, and when it stopped doing so.
            mine = ridge["symbol"] == symbol
            when = dict(
                zip(
                    zip(ridge["decided"][mine].astype(np.int64).tolist(), ridge["side"][mine].tolist(), strict=True),
                    ridge["turned"][mine].astype(np.int64).tolist(),
                    strict=True,
                )
            )
            got = np.array([when.get(x, -1) for x in zip(v["decided"].tolist(), t["side"].tolist(), strict=True)])
            use &= got >= 0
            turned = {"ridge": never(got)}
        rows = np.flatnonzero(use)
        at = np.full(len(use), -1)
        at[rows] = np.arange(len(rows))
        buy = t["side"][rows] == "B"
        o = {k: x[rows] for k, x in v.items()}
        rebate = rebates["nasdaq" if category in NASDAQ_CATEGORIES else "other"]
        fills = {}
        for rule, code in RULES.items():
            pick = np.flatnonzero((f["rules"] == code) & (at[g["row"]] >= 0))
            who = at[g["row"][pick]]
            sign = np.where(buy[who], 1, -1)
            quotes = {
                "fill1": [g[c][pick] for c in ("bid1", "ask1", "trading1")],
                "fill5": [g[c][pick] for c in ("bid5", "ask5", "trading5")],
                "post5": [o[c][who] for c in ("exit_bid", "exit_ask", "exit_trading")],
            }
            gross = {}
            for name, (bid, ask, on) in quotes.items():
                x = sign * ((bid + ask) / 2 - o["price"][who]) / TICK
                gross[name] = np.where((on == 1) & (bid > 0) & (ask > bid), x, np.nan)
            bid, ask, _ = quotes["fill1"]
            net = sign * (np.where(buy[who], bid, ask) - o["price"][who]) / TICK + rebate - REMOVE_FEE
            # A fill without a valid quote at the main mark cannot be scored, and is dropped.
            ok = np.isfinite(gross["fill1"])
            fills[rule] = Fills(
                who[ok], g["ts"][pick][ok], g["shares"][pick][ok].astype(float), {k: x[ok] for k, x in gross.items()},
                net[ok],
            )  # fmt: skip
        out[symbol] = Orders(
            rebate, o["decided"], buy, i0[rows], o["ahead0"], o["shares"].astype(float),
            {k: x[rows] for k, x in turned.items()}, [never(o[k]) for k in FRACTIONS], o["thin_since"], fills,
        )  # fmt: skip
    return out


def group(o: Orders, alike: bool) -> np.ndarray:
    """The orders whose ages may be exchanged: same side and half hour and, if alike, a similar start."""
    g = o.decided // GROUP * 2 + o.buy
    if not alike:
        return g
    cell = np.zeros(len(g), dtype=np.int64)
    for x in np.unique(g):
        i = np.flatnonzero(g == x)
        third = np.empty(len(i), dtype=np.int64)
        third[np.lexsort((o.decided[i], o.i0[i]))] = np.arange(len(i)) * 3 // len(i)
        for k in range(3):
            j = i[third == k]
            if len(j):
                half = np.empty(len(j), dtype=np.int64)
                half[np.lexsort((o.decided[j], o.ahead0[j]))] = np.arange(len(j)) * 2 // len(j)
                cell[j] = 2 * k + half
    return g * 6 + cell


def blind(o: Orders, groups: np.ndarray, turned: np.ndarray, f: Fills, delay: int) -> np.ndarray:
    """For each fill, the probability that a cancel with a shuffled age comes before it."""
    age = np.where(turned == NEVER, NEVER, turned - o.decided)
    p = np.zeros(len(f.order))
    for g in np.unique(groups):
        ages = np.sort(age[groups == g])
        mine = groups[f.order] == g
        p[mine] = np.searchsorted(ages, f.when[mine] - o.decided[f.order[mine]] - delay, side="left") / len(ages)
    return p


def late(f: Fills, turned: np.ndarray) -> np.ndarray:
    """How long after the turn each fill came; -1 if the signal never turned or turned later."""
    start = turned[f.order]
    return np.where(start == NEVER, -1, f.when - np.where(start == NEVER, 0, start))


def own_queue(f: Fills, lates: list[np.ndarray], m: np.ndarray, n: np.ndarray, delay: int, shares: float) -> float:
    """Mean m of the fills an own-queue rule avoids when it avoids this many shares."""
    size, value = [0.0], [0.0]
    for x in reversed(lates):  # from the strictest fraction to the loosest: each avoids at least what the last did
        hit = x > delay
        size.append(float((n * hit).sum()))
        value.append(float((n * hit * m).sum()))
    size.append(float(n.sum()))
    value.append(float((n * m).sum()))
    return float(np.interp(shares, *steps(size, value))) / shares


def steps(size: list[float], value: list[float]) -> tuple[list[float], list[float]]:
    """Drop repeated sizes, which np.interp does not allow."""
    keep = [i for i in range(len(size)) if i == 0 or size[i] > size[i - 1]]
    return [size[i] for i in keep], [value[i] for i in keep]


def ratio(x: np.ndarray, w: np.ndarray) -> float:
    return float((x * w).sum() / w.sum()) if w.sum() > 0 else float("nan")


def stock_metrics(o: Orders, seed: int = 0) -> dict[str, float]:
    out: dict[str, float] = {}
    if len(o.decided) < MIN_ORDERS:
        return out
    posted = o.shares.sum()
    alike, plain = group(o, True), group(o, False)
    main = next(iter(o.turned))
    # A signal that knows nothing: the control's own ages, handed out once.
    rng = np.random.default_rng(seed)
    age = np.where(o.turned[main] == NEVER, NEVER, o.turned[main] - o.decided)
    mixed = age.copy()
    for g in np.unique(alike):
        i = np.flatnonzero(alike == g)
        mixed[i] = age[rng.permutation(i)]
    signals = {**o.turned, "noise": np.where(mixed == NEVER, NEVER, mixed + o.decided)}

    for rule, f in o.fills.items():
        if len(np.unique(f.order)) < MIN_FILLS:
            continue
        lost = f.gross["fill1"] < 0
        n = f.shares
        if rule == "checked":
            out["orders"] = len(o.decided)
            out["turned_share"] = float((o.turned[main] != NEVER).mean())
            out["losing_share"] = ratio(lost, n)
            # Losing fills by how long their level had been thin: the first part of each fill only.
            first = np.full(len(o.decided), NEVER)
            np.minimum.at(first, f.order, f.when)
            start = lost & (f.when == first[f.order])
            thin = (f.when - o.thin[f.order])[start]
            for name, ns in DELAYS.items():
                out[f"thin_longer_{name}"] = float((thin > ns).mean()) if len(thin) else float("nan")
        out[f"fill_{rule}"] = float(n.sum() / posted)
        out[f"net_all_{rule}"] = ratio(f.net, n)
        for mark in MARKS:
            ok = np.isfinite(f.gross[mark])
            out[f"m_all_{mark}_{rule}"] = ratio(f.gross[mark][ok] + o.rebate, n[ok])
        lows = [late(f, x) for x in o.low]
        for sig, turned in signals.items():
            behind = late(f, turned)
            # Which stocks count is settled at the primary delay, so every delay describes the same stocks.
            if len(np.unique(f.order[behind > DELAYS[PRIMARY]])) < MIN_AVOIDED:
                continue
            for name, ns in DELAYS.items():
                hit = behind > ns
                k = f"{sig}_{rule}_{name}"
                a, b = n * hit, n * blind(o, alike, turned, f, ns)
                out[f"avoided_{k}"], out[f"avoided_blind_{k}"] = float(a.sum() / n.sum()), float(b.sum() / n.sum())
                out[f"H_{k}"], out[f"H_blind_{k}"] = ratio(hit, n * lost), ratio(b / n, n * lost)
                out[f"F_{k}"], out[f"F_blind_{k}"] = ratio(hit, n * ~lost), ratio(b / n, n * ~lost)
                out[f"net_kept_{k}"] = ratio(f.net, n - a)
                out[f"net_per_posted_{k}"] = float((f.net * (n - a)).sum() / posted)
                if len(np.unique(f.order[hit])) < MIN_AVOIDED:
                    continue
                for mark in MARKS:
                    ok = np.isfinite(f.gross[mark])
                    m = np.where(ok, f.gross[mark], 0.0) + o.rebate
                    w, x, y = n * ok, a * ok, b * ok
                    mine = ratio(m, x)
                    out[f"S_{mark}_{k}"] = mine - ratio(m, y)
                    out[f"A_{mark}_{k}"] = mine - own_queue(f, lows, m, w, ns, float(x.sum()))
                    out[f"K_{mark}_{k}"] = ratio(m, w - x) - ratio(m, w)
                    out[f"K_blind_{mark}_{k}"] = ratio(m, w - y) - ratio(m, w)
                loose = n * blind(o, plain, turned, f, ns)
                m = f.gross["fill1"] + o.rebate
                out[f"S_loose_{k}"] = ratio(m, a) - ratio(m, loose)
    return out


def reactions(d: Path, day: str) -> dict[str, float]:
    """Of the real orders at the price, the share withdrawn and the share traded within each window (Q3).

    "after" is after a turn of the signal. "calm" is the same at moments without
    one, weighted to the same ages of the simulated order. Stocks count equally.
    """
    count: dict[str, dict[tuple[str, int], dict[str, int]]] = {}
    with (d / f"{day}.react.tsv").open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            count.setdefault(r["symbol"], {})[r["why"], int(r["age"])] = {
                k: int(x) for k, x in r.items() if k not in ("symbol", "why", "age")
            }
    per: dict[str, list[float]] = {}
    for c in count.values():
        ages = sorted({a for _, a in c})
        turns = {a: sum(c[w, a]["orders"] for w in ("trade", "cancel", "other")) for a in ages}
        if sum(turns.values()) < MIN_ORDERS or any(turns[a] and not c["calm", a]["orders"] for a in ages):
            continue
        for how in ("cancelled", "executed"):
            for w in WINDOWS:
                k = f"{how}_{w}"
                after = sum(c[why, a][k] for why in ("trade", "cancel", "other") for a in ages) / sum(turns.values())
                calm = sum(turns[a] * c["calm", a][k] / c["calm", a]["orders"] for a in ages if turns[a])
                per.setdefault(f"react_after_{k}", []).append(after)
                per.setdefault(f"react_calm_{k}", []).append(calm / sum(turns.values()))
                for why in ("trade", "cancel", "other"):
                    there = sum(c[why, a]["orders"] for a in ages)
                    if there >= MIN_FILLS:
                        per.setdefault(f"react_{why}_{k}", []).append(sum(c[why, a][k] for a in ages) / there)
    return {k: float(np.mean(x)) for k, x in per.items()}


def day_metrics(stocks: dict[str, Orders], day: str) -> dict[str, float]:
    per = [stock_metrics(o, int(day) * 1000 + i) for i, (_, o) in enumerate(sorted(stocks.items()))]
    out = {}
    for k in sorted({k for p in per for k in p}):
        x = np.array([p[k] for p in per if k in p])
        x = x[np.isfinite(x)]
        if len(x):
            out[k] = float(x.mean())
            if k.startswith("S_fill1_"):
                out["stocks_" + k[8:]] = len(x)
    return out


def interval(x: list[float]) -> tuple[float, float, float]:
    a = np.array(x)
    if len(a) < 2:
        return float(a.mean()), float("nan"), float("nan")
    half = T[len(a) - 1] * a.std(ddof=1) / np.sqrt(len(a))
    return float(a.mean()), float(a.mean() - half), float(a.mean() + half)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--rebates", choices=sorted(REBATES), required=True)
    ap.add_argument("--signal", choices=["imbalance", "ridge"], default="imbalance")
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    days = a.days.split(",")
    per = [day_metrics(read_day(a.dir, d, a.signal, REBATES[a.rebates]), d) | reactions(a.dir, d) for d in days]
    lines = ["metric\tmean\tlow\thigh\t" + "\t".join(days)]
    for k in sorted({k for p in per for k in p}):
        x = [p.get(k, float("nan")) for p in per]
        lines.append(f"{k}\t" + "\t".join(f"{v:.6f}" for v in (*interval([v for v in x if np.isfinite(v)]), *x)))
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
