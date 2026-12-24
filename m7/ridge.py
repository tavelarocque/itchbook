#!/usr/bin/env python3
"""The slower signal: when M5's frozen ridge forecast stops favouring the side it favoured at the decision.

    itch-lob --symbols A,B --out DIR/DAY DAYFILE
    ridge.py --features DIR --day DAY --symbols A,B --out PREFIX.ridge.tsv.gz

One row per decision: the side the five-second forecast favours, and the first
moment it favours the other one (0 = never within the order's life). The
forecast exists every 250 ms, so these moments are multiples of that.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import csv  # noqa: E402
import gzip  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m6"))
import forecast  # noqa: E402

SEC = 10**9
STEP = SEC // forecast.ROWS_PER_S
COLUMN = list(forecast.HORIZONS).index("5s")


def flips(f: np.ndarray, rows: np.ndarray, life_rows: int) -> list[tuple[str, int]]:
    """(side, grid steps until the forecast favours the other side; 0 = never) for the decision at each row."""
    out = []
    for r in rows.tolist():
        side = np.sign(f[r])
        ahead = np.sign(f[r + 1 : r + 1 + life_rows]) == -side
        out.append(("B" if side > 0 else "S" if side < 0 else "", int(ahead.argmax()) + 1 if ahead.any() else 0))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--features", type=Path, required=True)
    ap.add_argument("--day", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    seconds = np.arange(forecast.START, forecast.END, forecast.SPACING)
    with gzip.open(a.out, "wt", newline="") as g:
        w = csv.writer(g, delimiter="\t", lineterminator="\n")
        w.writerow(["symbol", "decided", "side", "turned"])
        for s in a.symbols.split(","):
            sd = forecast.SymbolDay.load(a.features, a.day, s)
            f = forecast.predict(sd, forecast.opening_scale(sd))[:, COLUMN]
            got = flips(f, forecast.row_at(seconds), 5 * forecast.ROWS_PER_S)
            for t, (side, k) in zip(seconds.tolist(), got, strict=True):
                if side:
                    w.writerow([s, t * SEC, side, t * SEC + k * STEP if k else 0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
