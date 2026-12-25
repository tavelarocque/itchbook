#!/usr/bin/env python3
"""Was the place worse than it looked when its owner gave it up? (docs/src/m9_cancels.md)

    analyse.py --dir DIR --days A,B,C --rebates 2019 [--tsv OUT]

DIR holds what itch-cancels wrote for each day. A ghost of 100 shares stood for
five seconds in the place of an order that was withdrawn, or of an ordinary
order at an ordinary moment. Per share standing, in ticks:

    V = share filled x m,   m = mid one second after the fill - fill price, in the order's favour, + rebate

Withdrawals are compared with ordinary moments of the same cell: stock, side and
half hour, and what the public book showed just before. In each cell the
ordinary moments get the weight of the withdrawals there.

    W = mean V of the withdrawals - weighted mean V of the ordinary moments

fill_ and m_ split W into how often the ghosts fill and what the fills earn.
drift_ is the same difference for the mid five seconds later, filled or not.
gap_ is the same difference for what was matched on: what the steps leave over.
across is W for a place on the other side at the moment of a quiet, light
withdrawal, and side is the difference between the two sides.
Stocks count equally within a day, and each day is one observation.
"""

from __future__ import annotations

import argparse
import gzip
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m7"))
from analyse import NASDAQ_CATEGORIES, REBATES, TICK, interval  # noqa: E402

MS = 10**6
GROUP = 1800 * 10**9  # half an hour
QUIET = 10 * MS
CALM = [QUIET, 100 * MS, 1000 * MS]  # steps in the time since the last change
PACE = [0.2, 0.4, 0.6, 0.8]  # and in the changes of the last second, as shares of the ordinary moments
RULES = {"checked": 1, "lock": 2}
SIZES = ("tiny", "medium", "heavy")
MIN_CASES, MIN_FILLS, MIN_ORDINARY = 500, 100, 5


@dataclass
class Places:
    """Ghosts of one stock on one day."""

    how: np.ndarray  # 0 ordinary moment, 1 withdrawal, 2 its twin on the other side, 3 a neighbour in its queue
    cell: np.ndarray  # stock, side and half hour, and the state of the book
    loose: np.ndarray  # stock, side and half hour
    quiet: np.ndarray
    light: np.ndarray  # the real order was less than a quarter of its queue
    tiny: np.ndarray  # less than a tenth
    front: np.ndarray
    shares: np.ndarray  # filled, as a part of the ghost
    value: np.ndarray  # V, main mark
    late: np.ndarray  # V, marked five seconds after the ghost was put there
    lost: np.ndarray  # part of the ghost filled at a loss
    drift: np.ndarray
    book: dict[str, np.ndarray]  # what is matched on, before it is cut into steps


def table(path: Path) -> dict[str, np.ndarray]:
    with gzip.open(path, "rt") as f:
        head = f.readline().split()
        cols = np.loadtxt(f, dtype=np.int64, delimiter="\t", ndmin=2)
    return {h: cols[:, i] if len(cols) else np.zeros(0, np.int64) for i, h in enumerate(head)}


def cells(t: dict[str, np.ndarray]) -> np.ndarray:
    """A number for what the public book showed: the same number means alike."""
    ordinary = t["how"] == 0
    size = t["level"] > np.median(t["level"][ordinary])
    busy = np.searchsorted(np.quantile(t["busy"][ordinary], PACE), t["busy"], side="left")
    calm = np.searchsorted(CALM, t["quiet"], side="right")
    # Imbalance from -1 to 1 in five equal steps, without rounding.
    step = np.minimum(5 * t["level"] // (t["level"] + t["opposite"]), 4)
    place = np.where(t["ahead"] == 0, 0, np.where(2 * t["ahead"] <= t["level"], 1, 2))
    out = np.zeros(len(size), dtype=np.int64)
    for x, n in ((step, 5), (place, 3), (size, 2), (busy, len(PACE) + 1), (calm, len(CALM) + 1)):
        out = out * n + x
    return out


def read_day(
    d: Path, day: str, rebates: dict[str, float], rule: str = "checked", after: int = 0, book_after: bool = False
) -> dict[str, Places]:
    """`after` leaves out fills up to that many ns after a ghost was put there. With `book_after`, a withdrawal and
    its neighbour are matched on the queue without the withdrawn order. M9 uses neither; both are for M10."""
    t, f = table(d / f"{day}.scenes.tsv.gz"), table(d / f"{day}.fills.tsv.gz")
    sign = np.where(t["side"] == 0, 1, -1)
    n = len(sign)
    rebate = np.zeros(n)
    names = [x.split("\t") for x in (d / f"{day}.names.tsv").read_text().splitlines()[1:]]
    for locate, _, category in names:
        rebate[t["locate"] == int(locate)] = rebates["nasdaq" if category in NASDAQ_CATEGORIES else "other"]

    f = {k: x[f["rules"] == RULES[rule]] for k, x in f.items()}
    who, part = f["row"], f["shares"] / 100
    valid = (f["trading1"] == 1) & (f["bid1"] > 0) & (f["ask1"] > f["bid1"])
    gross = sign[who] * ((f["bid1"] + f["ask1"]) / 2 - t["price"][who]) / TICK

    def add(x):
        return np.bincount(who, weights=x, minlength=n)

    ok = (t["end"] == 0) & (add(~valid) == 0)
    if after:
        part = np.where(f["ts"] - t["ts"][who] > after, part, 0.0)
    shares = add(part)
    end = (t["exit_trading"] == 1) & (t["exit_bid"] > 0) & (t["exit_ask"] > t["exit_bid"])
    move = np.where(end, sign * ((t["exit_bid"] + t["exit_ask"]) / 2 - t["price"]) / TICK, np.nan)
    value, lost = add(part * (gross + rebate[who])), add(part * (gross < 0))
    # A twin is as light as the withdrawal it belongs to, one row before it, and so is a neighbour, two rows before.
    light, tiny = 4 * t["size"] < t["level"], 10 * t["size"] < t["level"]
    for how, back in ((2, 1), (3, 2)):
        twin = np.flatnonzero(t["how"] == how)
        if (t["how"][twin - back] != 1).any() or (t["ts"][twin - back] != t["ts"][twin]).any():
            raise SystemExit(f"{day}: a twin without its withdrawal")
        light[twin], tiny[twin] = light[twin - back], tiny[twin - back]
    if book_after:
        near, left = np.flatnonzero(t["how"] == 3), t["how"] == 1
        own = near - 2
        t["ahead"][near] -= np.where(t["ahead"][own] < t["ahead"][near], t["size"][own], 0)
        t["level"][near] -= t["size"][own]
        t["level"][left] -= t["size"][left]
    out = {}
    for locate, symbol, _ in names:
        i = np.flatnonzero(ok & (t["locate"] == int(locate)))
        if not (t["how"][i] == 0).any():
            continue
        v = {k: x[i] for k, x in t.items()}
        base = v["ts"] // GROUP * 2 + v["side"]
        base -= base.min()
        cell = cells(v)
        out[symbol] = Places(
            how=v["how"],
            cell=base * (cell.max() + 1) + cell,
            loose=base,
            quiet=v["quiet"] >= QUIET,
            light=light[i],
            tiny=tiny[i],
            front=v["ahead"] == 0,
            shares=shares[i],
            value=value[i],
            late=np.where(shares[i] > 0, shares[i] * (move[i] + rebate[i]), 0.0),
            lost=lost[i],
            drift=move[i] - 0.5,
            book={
                "ahead": v["ahead"] / np.maximum(v["level"], 1),
                "imbalance": (v["level"] - v["opposite"]) / (v["level"] + v["opposite"]),
                "queue": np.log2(np.maximum(v["level"], 1)),  # an order alone leaves an empty queue
                "pace": np.log2(1 + v["busy"]),
                "calm": np.log10(1 + v["quiet"]),
            },
        )
    return out


def matched(cell: np.ndarray, cases: np.ndarray, others: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Which cases have enough others in their cell, and the weight of each of the others."""
    size = int(cell.max()) + 1
    many = np.bincount(cell[others], minlength=size)
    use = cases & (many[cell] >= MIN_ORDINARY)
    share = np.bincount(cell[use], minlength=size) / np.maximum(many, 1)
    return use, np.where(others, share[cell], 0.0)


def compare(p: Places, cell: np.ndarray, cases: np.ndarray, others: np.ndarray, name: str) -> dict[str, float]:
    use, w = matched(cell, cases, others)
    if use.sum() < MIN_CASES or (p.shares[use] > 0).sum() < MIN_FILLS or (p.shares[w > 0] > 0).sum() < MIN_FILLS:
        return {}
    n = use.sum()
    out = {f"left_out_{name}": 1 - n / cases.sum()}
    mine, theirs = p.shares[use].sum(), (w * p.shares).sum()
    out[f"V_{name}"] = float(p.value[use].sum() / n)
    out[f"V_ordinary_{name}"] = float((w * p.value).sum() / n)
    out[f"W_{name}"] = out[f"V_{name}"] - out[f"V_ordinary_{name}"]
    out[f"filled_{name}"] = float(mine / n)
    out[f"fill_{name}"] = float((mine - theirs) / n)
    out[f"mean_m_{name}"] = float(p.value[use].sum() / mine)
    out[f"m_{name}"] = out[f"mean_m_{name}"] - float((w * p.value).sum() / theirs)
    out[f"lost_{name}"] = float(p.lost[use].sum() / n)
    out[f"loss_{name}"] = float((p.lost[use].sum() - (w * p.lost).sum()) / n)
    for what, x in p.book.items():
        out[f"gap_{what}_{name}"] = float((x[use].sum() - (w * x).sum()) / n)
    for what, x in (("drift", p.drift), ("late", p.late)):
        good = np.isfinite(x)
        u, v = matched(cell, cases & good, others & good)
        out[f"{what}_{name}"] = float((x[u].sum() - (v[good] * x[good]).sum()) / u.sum())
    return out


def stock_metrics(p: Places, seed: int) -> dict[str, float]:
    a, b = p.how == 1, p.how == 0
    if not a.any():
        return {}
    out = {
        "withdrawals": float(a.sum()),
        "quiet_share": float(p.quiet[a].mean()),
        "light_share": float(p.light[a].mean()),
    }
    out |= compare(p, p.cell, a, b, "all")
    out |= compare(p, p.loose, a, b, "loose")
    for name, x in (
        ("quiet_light", p.quiet & p.light), ("quiet_tiny", p.quiet & p.tiny), ("quiet_heavy", p.quiet & ~p.light),
        ("quiet_medium", p.quiet & p.light & ~p.tiny),
        ("prompt_light", ~p.quiet & p.light), ("quiet", p.quiet), ("prompt", ~p.quiet), ("light", p.light),
        ("heavy", ~p.light), ("front", p.light & p.front), ("behind", p.light & ~p.front),
    ):  # fmt: skip
        out |= compare(p, p.cell, a & x, b, name)
    out |= compare(p, p.loose, a & p.quiet & p.light, b, "loose_quiet_light")
    out |= compare(p, p.cell, (p.how == 2) & p.quiet & p.light, b, "across")
    if "W_across" in out and "W_quiet_light" in out:
        out |= {f"{k}_side": out[f"{k}_quiet_light"] - out[f"{k}_across"] for k in ("W", "fill", "m", "drift")}
    # The placebo: a quarter of the ordinary moments, picked blindly, against the rest.
    pick = b & (np.random.default_rng(seed).random(len(b)) < 0.25)
    out |= compare(p, p.cell, pick, b & ~pick, "placebo")
    out |= compare(p, p.cell, pick & p.quiet, b & ~pick, "placebo_quiet")
    return out


def day_metrics(d: Path, day: str, rebates: dict[str, float]) -> dict[str, float]:
    out = {}
    for rule in RULES:
        per = [
            stock_metrics(p, int(day) * 1000 + i)
            for i, (_, p) in enumerate(sorted(read_day(d, day, rebates, rule).items()))
        ]
        # The same stocks for every size of order: those that count for all three.
        for x in per:
            if all(f"W_quiet_{size}" in x for size in SIZES):
                x |= {
                    f"{what}_same_{size}": x[f"{what}_quiet_{size}"]
                    for size in SIZES
                    for what in ("W", "fill", "drift")
                }
        for k in sorted({k for x in per for k in x}):
            v = [x[k] for x in per if k in x]
            name = k if rule == "checked" else f"{k}_lock"
            out[name] = float(np.mean(v))
            if k.startswith("W_"):
                out["stocks" + name[1:]] = len(v)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--rebates", choices=sorted(REBATES), required=True)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    days = a.days.split(",")
    per = [day_metrics(a.dir, d, REBATES[a.rebates]) for d in days]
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
