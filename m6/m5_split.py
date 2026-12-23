#!/usr/bin/env python3
"""M5's edge before costs, split by the spread at the decision (the table in docs/src/m5_forecasting.md).

    m5_split.py --features DIR --preds DIR [--study results/m5_study.json]

Same decisions, forecasts and test days as M5's own evaluation: round trips a
horizon apart, taken at the mid, in the direction of the forecast.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # the frozen study watches tools/, so leave nothing there

import argparse  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "m5"))
from lob import HORIZONS, LOOKBACK, Study  # noqa: E402


def class_means(st: Study, symbol: str, h: int) -> np.ndarray:
    """Mean move in ticks when the mid falls, stays and rises, over M5's training days."""
    ys = np.concatenate([y[ok] for y, ok in (st.load(d, symbol).targets(h) for d in st.train)])
    return np.array([ys[c].mean() if c.any() else 0.0 for c in (ys < 0, ys == 0, ys > 0)])


def expected(st: Study, preds: Path, model: str, day: str, symbol: str, j: int, h: int) -> np.ndarray:
    """Expected move in ticks. The deep models predict classes; M5 weighs them by the class means."""
    p = np.load(preds / f"{model}.{day}.{symbol}.npy").astype(np.float32)
    return p[:, j] if p.ndim == 2 else p[:, j, :] @ class_means(st, symbol, h)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--features", type=Path, required=True)
    ap.add_argument("--preds", type=Path, required=True)
    ap.add_argument("--study", type=Path, default=ROOT / "results" / "m5_study.json")
    a = ap.parse_args()
    st = Study.from_json(a.study, a.features)
    print("model\thorizon\tdecisions\tone-tick share\tedge, all\tedge, one tick\tedge, wider\tmedian wider spread")
    for model in ("ridge", "deeplob", "deepofi"):
        for j, (name, h) in enumerate(HORIZONS.items()):
            gains, spreads = [], []
            for day in st.test:
                for s in st.universe:
                    sd = st.load(day, s)
                    e = expected(st, a.preds, model, day, s, j, h)
                    v, mid, tick = sd.valid(), sd.mid(), sd.tick()
                    t = np.arange(LOOKBACK, len(e) - h, h)
                    t = t[v[t] & v[t + h] & ~np.isnan(e[t]) & (e[t] != 0)]
                    gains.append(np.sign(e[t]) * (mid[t + h] - mid[t]) / tick[t])
                    spreads.append((sd.ask - sd.bid)[t] / tick[t])
            g, w = np.concatenate(gains), np.concatenate(spreads)
            one = w == 1
            cells = [f"{one.mean():.3f}", *(f"{x.mean():.3f}" for x in (g, g[one], g[~one])), f"{np.median(w[~one]):g}"]
            print(model, name, len(g), *cells, sep="\t")
    return 0


if __name__ == "__main__":
    sys.exit(main())
