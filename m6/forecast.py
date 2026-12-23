#!/usr/bin/env python3
"""M5's frozen ridge forecasts at M6's decision times (docs/src/m6_passive.md, section 6).

    itch-lob --symbols A,B --out DIR/DAY DAYFILE
    forecast.py --features DIR --day DAY --symbols A,B --out signal_DAY.tsv.gz
    forecast.py --verify PREDS --features DIR --study results/m5_study.json

The coefficients are M5's. Only the depth scale is new: M5 used each stock's
typical depth over its training days in 2019, and here it is the median depth
at the touch from 9:30 to 10:00 on the day itself. The first forecast is made
at 10:00:00, so the scale never looks ahead.

--verify applies M5's own scales and compares with M5's saved predictions.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # the frozen study watches tools/, so leave nothing there

import argparse  # noqa: E402
import csv  # noqa: E402
import gzip  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "m5"))
from lob import HORIZONS, Study, SymbolDay  # noqa: E402

SEC = 10**9
OPEN, START, END, SPACING = 34_200, 36_000, 57_300, 5  # seconds; as itch-passive's defaults
ROWS_PER_S = 4  # itch-lob's 250 ms grid


def row_at(second):
    """The row of an itch-lob array that describes the book after every message up to `second`."""
    return (second - OPEN) * ROWS_PER_S - 1


def ridge():
    """(coefficients, intercepts), one column per horizon."""
    coef = json.loads((ROOT / "results" / "m5_ridge_meta.json").read_text())
    icpt = json.loads((ROOT / "m6" / "ridge_intercepts.json").read_text())
    return np.column_stack([coef[h]["coef"] for h in HORIZONS]), np.array([icpt[h] for h in HORIZONS])


def opening_scale(sd: SymbolDay) -> float:
    """Median depth at the touch, 9:30 to 10:00."""
    return SymbolDay(sd.symbol, sd.day, sd.raw[: row_at(START) + 1]).depth_scale()


def predict(sd: SymbolDay, scale: float) -> np.ndarray:
    beta, icpt = ridge()
    return sd.linear(scale) @ beta + icpt


def write(features: Path, day: str, symbols: list[str], out: Path, start: int, end: int, spacing: int) -> int:
    seconds = np.arange(start, end, spacing)
    n = 0
    with gzip.open(out, "wt", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["symbol", "decided"] + [f"ridge_{h}" for h in HORIZONS])
        for s in symbols:
            sd = SymbolDay.load(features, day, s)
            p = predict(sd, opening_scale(sd))[row_at(seconds)]
            for t, x in zip(seconds, p, strict=True):
                w.writerow([s, int(t) * SEC] + [repr(float(v)) for v in x])
                n += 1
    return n


def verify(features: Path, study: Path, preds: Path) -> float:
    """Largest difference from M5's saved predictions, over all its symbol-days."""
    st = Study.from_json(study, features)
    scales = st.scales()
    worst = 0.0
    for day in st.days():
        for s in st.universe:
            saved = np.load(preds / f"ridge.{day}.{s}.npy").astype(np.float64)
            worst = max(worst, float(np.abs(predict(st.load(day, s), scales[s]) - saved).max()))
    return worst


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--features", type=Path, required=True)
    ap.add_argument("--day")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--start", type=int, default=START)
    ap.add_argument("--end", type=int, default=END)
    ap.add_argument("--spacing", type=int, default=SPACING)
    ap.add_argument("--verify", type=Path, metavar="PREDS")
    ap.add_argument("--study", type=Path, default=ROOT / "results" / "m5_study.json")
    a = ap.parse_args()
    if a.verify:
        worst = verify(a.features, a.study, a.verify)
        print(f"largest difference from M5's saved predictions: {worst:.2g} ticks")
        return 0 if worst < 1e-5 else 1  # they were saved in single precision
    if not (a.day and a.symbols and a.out):
        ap.error("--day, --symbols and --out are needed")
    print(f"forecasts\t{write(a.features, a.day, a.symbols.split(','), a.out, a.start, a.end, a.spacing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
