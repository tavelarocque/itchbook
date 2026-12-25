#!/usr/bin/env python3
"""Does the warning separate good fills from bad ones nearer the front of the queue? (docs/src/m8_place.md)

    analyse.py --dir DIR --days A,B,C --rebates 2019 [--places 4] [--tsv OUT]

DIR/p0 (front) to DIR/pN (back) hold what itch-place wrote, in M7's layout. Each
place goes through M7's stock_metrics unchanged, so A, S, H, F and K mean what
they mean there (m7/analyse.py). Rows are named place:metric. New here, per
stock and with m in ticks at a mark:

    G  = H - F, the losing fills avoided minus the others avoided
    m_avoided, m_kept = mean m of the fills the signal avoids and leaves
    V  = shares filled x their m, per share posted;  V_kept = the same after cancelling
    B  = mean m of the fills the signal leaves - mean m of those the own-queue rule leaves, at equal shares.
         A says the same about the avoided fills. With a the share avoided, B = -A x a / (1 - a).
    place-back:metric = the difference to the back, over stocks that count at both

The split. Every share that fills at the back fills at a nearer place too, at
the same price. At a mark that does not depend on when the fill came (five
seconds after posting) those shares earn the same, so

    D = V at the place - V at the back = extra x m_extra

with extra the shares that fill only at the nearer place, per share posted.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m7"))
import analyse as m7  # noqa: E402

DIFFERENCES = ("A_", "B_", "S_", "G_", "K_", "V_", "m_", "H_", "F_", "fill_", "net_")


def more(o: m7.Orders, base: dict[str, float]) -> dict[str, float]:
    """The numbers of one stock at one place that M7 does not have."""
    out = {}
    posted = o.shares.sum()
    for rule, f in o.fills.items():
        if f"fill_{rule}" not in base:
            continue
        m = f.gross["fill1"] + o.rebate
        out[f"V_{rule}"] = float((f.shares * m).sum() / posted)
        for sig, turned in o.turned.items():
            behind = m7.late(f, turned)
            for name, ns in m7.DELAYS.items():
                k = f"{sig}_{rule}_{name}"
                if f"H_{k}" not in base:
                    continue
                out[f"G_{k}"] = base[f"H_{k}"] - base[f"F_{k}"]
                gone = f.shares * (behind > ns)
                out[f"V_kept_{k}"] = float(((f.shares - gone) * m).sum() / posted)
                if f"S_fill1_{k}" in base:
                    out[f"m_avoided_{k}"] = m7.ratio(m, gone)
                    out[f"m_kept_{k}"] = m7.ratio(m, f.shares - gone)
                    a = gone.sum() / f.shares.sum()
                    if a < 1:
                        out[f"B_{k}"] = float(-base[f"A_fill1_{k}"] * a / (1 - a))
    return out


def filled(d: Path, day: str) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Shares filled under the checked rules by every order, and the orders' own table."""
    t, f = m7.table(d / f"{day}.orders.tsv.gz"), m7.table(d / f"{day}.fills.tsv.gz")
    n = np.zeros(len(t["side"]))
    pick = f["rules"] == "C"
    np.add.at(n, f["row"][pick].astype(np.int64), f["shares"][pick].astype(float))
    return t, n


def split(root: Path, day: str, places: int, rebates: dict[str, float]) -> dict[str, dict[str, float]]:
    """D, extra and m_extra for every place but the last: metric -> stock -> value."""
    t, back = filled(root / f"p{places}", day)
    v = {k: t[k].astype(np.int64) for k in ("locate", "price", "shares", "dec_bid", "dec_ask", "exit_bid", "exit_ask")}
    use = (v["dec_ask"] - v["dec_bid"] == m7.TICK) & (t["end"] == "expired") & (t["at_best"] == "1")
    use &= t["i0"].astype(float) > 0
    use &= (t["exit_trading"] == "1") & (v["exit_bid"] > 0) & (v["exit_ask"] > v["exit_bid"])
    sign = np.where(t["side"] == "B", 1, -1)
    gross = sign * ((v["exit_bid"] + v["exit_ask"]) / 2 - v["price"]) / m7.TICK
    out: dict[str, dict[str, float]] = {}
    names = [x.split("\t") for x in (root / f"p{places}" / f"{day}.names.tsv").read_text().splitlines()[1:]]
    for place in range(places):
        _, near = filled(root / f"p{place}", day)
        if (near < back).any():
            raise SystemExit(f"{day}: an order at place {place} filled less than at the back")
        for locate, symbol, category in names:
            mine = use & (v["locate"] == int(locate))
            rebate = rebates["nasdaq" if category in m7.NASDAQ_CATEGORIES else "other"]
            if mine.sum() < m7.MIN_ORDERS or (back[mine] > 0).sum() < m7.MIN_FILLS:
                continue
            m, posted = gross[mine] + rebate, v["shares"][mine].sum()
            extra = near[mine] - back[mine]
            out.setdefault(f"p{place}:D_split", {})[symbol] = float((extra * m).sum() / posted)
            out.setdefault(f"p{place}:extra", {})[symbol] = float(extra.sum() / posted)
            if (extra > 0).sum() >= m7.MIN_AVOIDED:
                out.setdefault(f"p{place}:m_extra", {})[symbol] = m7.ratio(m, extra)
                out.setdefault(f"p{place}:m_both", {})[symbol] = m7.ratio(m, back[mine])
    return out


def day_metrics(root: Path, day: str, places: int, rebates: dict[str, float]) -> dict[str, float]:
    per: list[dict[str, dict[str, float]]] = []
    for place in range(places + 1):
        stocks = m7.read_day(root / f"p{place}", day, "imbalance", rebates)
        got = {}
        for i, (symbol, o) in enumerate(sorted(stocks.items())):
            base = m7.stock_metrics(o, int(day) * 1000 + i)
            got[symbol] = base | more(o, base)
        per.append(got)
    table = split(root, day, places, rebates)
    for place, got in enumerate(per):
        for symbol, metrics in got.items():
            for k, x in metrics.items():
                table.setdefault(f"p{place}:{k}", {})[symbol] = x
                last = per[places].get(symbol, {})
                if place < places and k in last and k.startswith(DIFFERENCES):
                    table.setdefault(f"p{place}-back:{k}", {})[symbol] = x - last[k]
    ahead = m7.table(root / f"{day}.ahead.tsv.gz")
    level = ahead["level0"].astype(float)
    out = {}
    for place in range(places + 1):
        out[f"p{place}:ahead"] = float((ahead[f"p{place}"].astype(float)[level > 0] / level[level > 0]).mean())
    for k, stocks in table.items():
        x = np.array([v for v in stocks.values() if np.isfinite(v)])
        if len(x):
            out[k] = float(x.mean())
            if ":A_fill1_" in k:
                out[k.replace(":A_fill1_", ":stocks_")] = len(x)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--days", required=True)
    ap.add_argument("--rebates", choices=sorted(m7.REBATES), required=True)
    ap.add_argument("--places", type=int, default=4)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    days = a.days.split(",")
    per = [day_metrics(a.dir, d, a.places, m7.REBATES[a.rebates]) for d in days]
    lines = ["metric\tmean\tlow\thigh\t" + "\t".join(days)]
    for k in sorted({k for p in per for k in p}):
        x = [p.get(k, float("nan")) for p in per]
        lines.append(f"{k}\t" + "\t".join(f"{v:.6f}" for v in (*m7.interval([v for v in x if np.isfinite(v)]), *x)))
    text = "\n".join(lines) + "\n"
    if a.tsv:
        a.tsv.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
