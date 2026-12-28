#!/usr/bin/env python3
"""Does itch-ticks see the same spreads as the simulator? For every stock of a day that has an events file.

    ticksref.py TICKS.tsv EVENTS_DIR

itch-ticks reads the raw messages with the book of M3. The events file goes
through another reader and the exchange of M12, which keeps its own book.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from itchsim import SEC, Day  # noqa: E402

START, END = 36_000 * SEC, 57_300 * SEC


def spread(day: Day) -> tuple[float, float, float]:
    """Seconds with a valid quote, the share of them at one cent, and the average mid in dollars."""
    q = day.quotes()
    edge = np.clip(np.append(q["ts"].astype(np.int64), END), START, END)
    bid, ask = q["bid"].astype(np.int64), q["ask"].astype(np.int64)
    w = np.where((q["trading"] == 1) & (bid > 0) & (ask > bid), np.diff(edge), 0).astype(float)
    if not w.sum():
        return 0.0, 0.0, 0.0
    return w.sum() / SEC, w[ask - bid == 100].sum() / w.sum(), (w * (bid + ask)).sum() / w.sum() / 20_000


def main() -> int:
    ticks, events = Path(sys.argv[1]), Path(sys.argv[2])
    with ticks.open() as f:
        theirs = {r["symbol"]: r for r in csv.DictReader(f, delimiter="\t")}
    bad, files = 0, sorted(events.glob("*.ev"))
    for path in files:
        mine, r = spread(Day(path)), theirs[path.stem]
        for name, got, want, room in zip(("seconds", "one_tick", "mid"), mine, (r["seconds"], r["one_tick"], r["mid"]),
                                         (6e-4, 6e-7, 6e-5), strict=True):  # fmt: skip
            if abs(got - float(want)) > room:
                bad += 1
                print(f"{path.stem} {name}: {want}, by the simulator {got}")
    print(f"{len(files)} stocks, {bad} differences\n{'MATCH' if files and not bad else 'DIFFERENT'}")
    return int(bad > 0 or not files)


if __name__ == "__main__":
    sys.exit(main())
