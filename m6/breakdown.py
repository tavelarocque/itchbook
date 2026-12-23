#!/usr/bin/env python3
"""Where the pilot's V and D come from (docs/src/m6_passive.md, section 11). Exploratory.

    breakdown.py --dir DIR --days A,B,C
    breakdown.py --scales --features DIR      ridge with M5's depth scale and with the opening one

Splits the fills of the checked rules by what filled them, and by whether the
forecast favoured the order. One-tick decisions, averaged as in analyse.py.
The pieces are checked against analyse.py: they must add up to its average.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np  # noqa: E402

M6 = Path(__file__).resolve().parent
sys.path[:0] = [str(M6)]
import analyse  # noqa: E402
import forecast  # noqa: E402

GROUPS = (
    "an order behind traded",
    "a trade beyond the price",
    "a sweep, proved later",
    "a sweep, never proved",
    "the forecast's side",
    "the other side",
)


def stock(rows: dict[str, np.ndarray], signal: dict[int, float]) -> dict[str, tuple[float, float]] | None:
    """group -> (fills per 100 orders of the group's population, mean y over filled shares)."""

    def num(name):
        return rows[name].astype(np.float64)

    bid, ask, eb, ea = num("dec_bid"), num("dec_ask"), num("exit_bid"), num("exit_ask")
    g = np.array([signal.get(t, np.nan) for t in rows["decided"].astype(np.int64).tolist()])
    ok = (ask - bid == analyse.TICK) & (bid > 0) & (eb > 0) & (ea > eb) & np.isfinite(g) & (g != 0)
    ok &= (rows["dec_trading"] == "1") & (rows["exit_trading"] == "1")
    if ok.sum() < 2 * analyse.MIN_DECISIONS:
        return None
    buy = rows["side"] == "B"
    y = ((eb + ea) - (bid + ask)) / 2 / analyse.TICK * np.where(buy, 1, -1)
    w = num("checked_filled")
    rule, proved, favoured = rows["checked_rule"], num("strict_filled") > 0, (g > 0) == buy
    parts = (rule == "behind", rule == "through", (rule == "sweep") & proved, (rule == "sweep") & ~proved)
    out = {}
    for name, keep in zip(GROUPS, (*parts, favoured, ~favoured), strict=True):
        population = ok & keep if name in GROUPS[4:] else ok
        k = ok & keep & (w > 0)
        out[name] = (100 * k.sum() / population.sum(), float((y * w)[k].sum() / w[k].sum()) if k.any() else np.nan)
    out["all"] = (100 * (ok & (w > 0)).sum() / ok.sum(), float((y * w)[ok].sum() / w[ok].sum()))
    pieces = sum(float((y * w)[ok & p].sum()) for p in parts) / w[ok].sum()
    if abs(pieces - out["all"][1]) > 1e-9:
        raise SystemExit("the pieces do not add up")
    return out


def breakdown(d: Path, days: list[str]) -> None:
    table = {}
    for day in days:
        t = analyse.table(d / f"pass_{day}.tsv.gz")
        f = analyse.table(d / f"signal_{day}.tsv.gz")
        names = [line.split("\t") for line in (d / f"names_{day}.tsv").read_text().splitlines()[1:]]
        per = []
        for locate, symbol, _ in names:
            at = f["symbol"] == symbol
            signal = dict(zip(f["decided"][at].astype(np.int64).tolist(), f["ridge_5s"][at].astype(float), strict=True))
            per.append(stock({k: v[t["locate"] == locate] for k, v in t.items()}, signal))
        per = [p for p in per if p]
        table[day] = {k: tuple(np.nanmean([p[k] for p in per], axis=0)) for k in per[0]}
        main = analyse.day_metrics(
            analyse.read_day(d, day, "ridge_5s", analyse.REBATES["2019"]), day, True, (analyse.MIN_DECISIONS, 1)
        )
        if abs(main["y_both_checked"] - table[day]["all"][1]) > 1e-9:
            raise SystemExit(f"{day}: does not agree with analyse.py")
    print("checked fills\tfilled per 100 orders\tmean y, ticks\t" + "\t".join(days))
    for k in table[days[0]]:
        x = np.array([table[day][k] for day in days])
        print(f"{k}\t{x[:, 0].mean():.1f}\t{x[:, 1].mean():.3f}\t" + "\t".join(f"{v:.3f}" for v in x[:, 1]))


def scales(features: Path) -> None:
    """The 5 s edge over all one-tick decisions, with each depth scale, on M5's validation and test days."""
    st = forecast.Study.from_json(forecast.ROOT / "results" / "m5_study.json", features)
    old = st.scales()
    rows = forecast.row_at(np.arange(forecast.START, forecast.END, forecast.SPACING))
    print("day\tedge, M5 scale\tedge, opening scale\tsame side")
    for day in st.val + st.test:
        per = []
        for s in st.universe:
            sd = st.load(day, s)
            v, mid = sd.valid(), sd.mid()
            ok = v[rows] & v[rows + 20] & ((sd.ask - sd.bid)[rows] == analyse.TICK)
            if ok.sum() >= analyse.MIN_DECISIONS:
                y = (mid[rows + 20] - mid[rows]) / analyse.TICK
                a, b = (np.sign(forecast.predict(sd, x)[rows, 1]) for x in (old[s], forecast.opening_scale(sd)))
                per.append([(a * y)[ok].mean(), (b * y)[ok].mean(), (a == b)[ok].mean()])
        print(day, *(f"{x:.4f}" for x in np.mean(per, axis=0)), sep="\t")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--days")
    ap.add_argument("--scales", action="store_true")
    ap.add_argument("--features", type=Path)
    a = ap.parse_args()
    if a.scales and a.features:
        scales(a.features)
    elif a.dir and a.days:
        breakdown(a.dir, a.days.split(","))
    else:
        ap.error("--dir and --days, or --scales and --features")
    return 0


if __name__ == "__main__":
    sys.exit(main())
