#!/usr/bin/env python3
"""What do the numbers of M7 to M11 show in markets where nobody knows anything?

    random_markets.py --work DIR [--markets young,impact] [--days 16] [--jobs 8] [--tsv OUT]

M6's synthetic days have no information in them: every order, trade and
withdrawal is drawn without a look at what comes next. A number that is meant to
show knowledge should be zero there. Five versions of such a market:

young    young orders are withdrawn most
impact   the same, and a trade often moves the market with it, so that fills lose, as in life
best     as impact, and every order at the best price is withdrawn alike
last     as impact, and the last order of the best queue is withdrawn most
visible  as impact, and orders leave when the two best sizes lean against them, which everybody can see

For each, the mean over the days and its standard error, in ticks (G as a
fraction): W of the owner's place and of the neighbour's with the steps of M9 and
M10 and with those of M11, and, from the recorder of M8, A and G.
"""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from confirm import BACK, FRONT, cells, m7, m9  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SYNTH = ROOT / "m6" / "ref" / "synth.py"
MESSAGES, SECONDS = 240_000, 21_300  # to 15:55
TRADE = "            left, limit = size, best(loc, side)\n"
LEAVES = "ref = refs[-rng.randint(1, min(len(refs), 15))]  # young orders are cancelled most"
MOVES = '            if rng.random() < 0.12:\n                mid[loc] += -1 if side == b"B" else 1\n'
QUEUE = """top = best(loc, side)
            queue = [r for r, o in bk.items() if o[0] == side and o[1] == top] or refs
            """
LEAN = """far = best(loc, b"S" if side == b"B" else b"B")
            own = sum(bk[r][2] for r in queue)
            opp = sum(o[2] for o in bk.values() if o[0] != side and o[1] == far)
            often = 0.55 * math.exp(-1.5 * (own - opp) / max(own + opp, 1)) / 1.8
            """
MARKETS = {
    "young": LEAVES,
    "impact": LEAVES,
    "best": QUEUE + "ref = rng.choice(queue) if rng.random() < 0.6 else rng.choice(refs)",
    "last": QUEUE + "ref = queue[-1] if rng.random() < 0.5 else rng.choice(refs)",
    "visible": QUEUE + LEAN + "ref = rng.choice(queue) if rng.random() < often else rng.choice(refs)",
}


def market(name: str):
    """M6's generator, with other rules for who leaves and what a trade does."""
    text = SYNTH.read_text()
    if text.count(TRADE) != 1 or text.count(LEAVES) != 1:
        raise SystemExit(f"{SYNTH} has changed")
    if name != "young":
        text = text.replace(TRADE, TRADE + MOVES)
    space = {"__name__": name, "__file__": str(SYNTH), "math": math}
    exec(compile(text.replace(LEAVES, MARKETS[name]), str(SYNTH), "exec"), space)
    return space


def day_of(job: tuple[str, int, Path, Path]) -> dict[str, float]:
    name, seed, work, build = job
    space, day = market(name), str(20310000 + seed)
    d = work / name / day
    (d / "cancels").mkdir(parents=True, exist_ok=True)
    (d / "places").mkdir(exist_ok=True)
    file = d / "day.itch"
    file.write_bytes(space["stream"](MESSAGES, seed, seconds=SECONDS))
    these = ["--symbols", ",".join(space["SYMBOLS"])]
    only = ["--one-in", "1", "--quiet-ms", "10", "--light-under", "4"]
    for cmd in (
        [build / "m9" / "itch-cancels", *these, *only, "--out", d / "cancels" / day, file],
        [build / "m8" / "itch-place", *these, "--out", d / "places", "--day", day, file],
    ):
        subprocess.run([str(c) for c in cmd], check=True, capture_output=True)
    file.unlink()
    rebates, out = m7.REBATES["2026"], {}

    def put(key: str, value: float) -> None:
        out.setdefault(key, []).append(value)

    for rule in ("checked", "lock"):
        for key, how, after in (("W_own", 1, 0), ("W_follow", 3, m9.MS)):
            for p in m9.read_day(d / "cancels", day, rebates, rule, after, book_after=True).values():
                old = (p.how == how) & p.quiet & p.light
                for steps, cell, cases in (("old", p.cell, old), ("new", cells(p), old & (p.book["ahead"] < 1))):
                    if got := m9.compare(p, cell, cases, p.how == 0, "x"):
                        put(f"{key} {rule}, {steps} steps", got["W_x"])
        for place, where in ((BACK, "back"), (FRONT, "front")):
            for o in m7.read_day(d / "places" / place, day, "imbalance", rebates).values():
                got, k = m7.stock_metrics(o), f"turn_0_{rule}_{m7.PRIMARY}"
                if f"A_fill1_{k}" in got:
                    put(f"A_{where} {rule}", got[f"A_fill1_{k}"])
                    put(f"G_{where} {rule}", got[f"H_{k}"] - got[f"F_{k}"])
    return {k: float(np.nanmean(v)) for k, v in out.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--build", type=Path, default=ROOT / "build")
    ap.add_argument("--markets", default=",".join(MARKETS))
    ap.add_argument("--days", type=int, default=16)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--tsv", type=Path)
    a = ap.parse_args()
    lines = ["market\tnumber\tmean\tstandard error\tdays\tdays below 0"]
    for name in a.markets.split(","):
        jobs = [(name, 200 + i, a.work.resolve(), a.build.resolve()) for i in range(a.days)]
        with ProcessPoolExecutor(a.jobs) as pool:
            days = list(pool.map(day_of, jobs))
        for k in sorted({k for d in days for k in d}):
            x = np.array([d[k] for d in days if k in d])
            error = x.std(ddof=1) / math.sqrt(len(x)) if len(x) > 1 else math.nan
            lines.append(f"{name}\t{k}\t{x.mean():.5f}\t{error:.5f}\t{len(x)}\t{(x < 0).sum()}")
        print("\n".join(x for x in lines if x.startswith((name, "market"))), flush=True)
    if a.tsv:
        a.tsv.write_text("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
