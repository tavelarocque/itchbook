#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in m6/forecast.py and m6/analyse.py and check that m6/ref/analyseref.py notices each one.

python3 m6/planted_bugs_analysis.py --build build/release
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (file, name, text to find exactly once, replacement)
BUGS = [
    ("analyse.py", "sells are scored as buys", "q = np.array([1.0, -1.0])", "q = np.array([1.0, 1.0])"),
    (
        "analyse.py",
        "the rebate is paid on unfilled orders",
        "float((net * arm).sum() / (posted * side[name]).sum())",
        "float(((net - s.rebate) * arm + s.rebate * posted * side[name]).sum() / (posted * side[name]).sum())",
    ),
    ("analyse.py", "rebates of the listings are swapped", '"nasdaq" if category in', '"nasdaq" if category not in'),
    ("analyse.py", "the exit costs nothing", " + s.rebate - REMOVE_FEE", " + s.rebate"),
    (
        "analyse.py",
        "a sell is bought back at the bid",
        "s.ask - s.exit_ask]",
        "s.ask - s.exit_bid]",
    ),
    ("analyse.py", "wide spreads get into the main table", "(spread == 1) if one_tick", "(spread >= 1) if one_tick"),
    ("analyse.py", "fills count once whatever their size", "return float((x * w).sum() / w.sum())", "return float(x[w > 0].mean())"),
    (
        "analyse.py",
        "stocks are weighted by their orders",
        "sum(xs) / len(xs)\n        out[f",
        'sum(p[k] * p["decisions"] for p in per if k in p) / sum(p["decisions"] for p in per if k in p)\n        out[f',
    ),
    ("analyse.py", "V is compared with the unfilled average", "mean(y, arm) - mean(y, f[r])", "mean(y, arm) - float(y.mean())"),
    ("analyse.py", "D has the wrong sign", '("D", "strict", "checked")', '("D", "checked", "strict")'),
    ("analyse.py", "the checked and lock rules are swapped", '("D", "strict", "checked")', '("D", "strict", "lock")'),
    ("analyse.py", "an invalid exit quote is used", "& (eb > 0) & (ea > eb)", ""),
    ("analyse.py", "a halt at the exit is ignored", ' & (pair("exit_trading")[:, 0] == 1)', ""),
    ("analyse.py", "too few fills are accepted", "int((a > 0).sum()) >= min_fills", "int((a > 0).sum()) >= 0"),
    ("analyse.py", "too few decisions are accepted", "if n < min_decisions:", "if n < 1:"),
    ("analyse.py", "the gate is skipped", "if not gate_low > 0:", "if False:"),
    (
        "analyse.py",
        "the forecasts are matched to the next decision",
        'forecast["decided"][at].astype(np.int64).tolist()',
        '(forecast["decided"][at].astype(np.int64) - 5 * 10**9).tolist()',
    ),
    ("analyse.py", "the random side follows the forecast", '"random": placebo_buys(s.symbol, day, s.decided[use])', '"random": s.signal[use] > 0'),
    ("analyse.py", "the interval uses the wrong degrees of freedom", "h = quantiles[n] * sd", "h = quantiles[n + 1] * sd"),
    ("analyse.py", "the sensitivity run cannot change a verdict", 'return "depends on the disputed fills"', "return main"),
    ("analyse.py", "mark-outs start from the decision", 'b0, a0 = pair("checked_bid"), pair("checked_ask")', 'b0, a0 = pair("dec_bid"), pair("dec_ask")'),
    (
        "analyse.py",
        "the front rule counts orders that never rested",
        'pair("shares") * (rested & (pair("ahead_end") == 0))',
        'pair("shares") * (pair("ahead_end") == 0)',
    ),
    (
        "analyse.py",
        "the fill gap compares with all orders",
        '(c > 0)[~side["signal"]].mean()',
        "(c > 0).mean()",
    ),
    (
        "analyse.py",
        "proved sweeps include other fills",
        'c * (swept & (f["strict"] > 0))',
        'c * (f["strict"] > 0)',
    ),
    ("analyse.py", "a prediction holds on its average alone", "verdict_below_zero(i[k][2])", "verdict_below_zero(i[k][0])"),
    ("forecast.py", "the forecast reads one row ahead", "(second - OPEN) * ROWS_PER_S - 1", "(second - OPEN) * ROWS_PER_S"),
    ("forecast.py", "the forecast is one row stale", "(second - OPEN) * ROWS_PER_S - 1", "(second - OPEN) * ROWS_PER_S - 2"),
    ("forecast.py", "the depth scale uses the whole day", "sd.raw[: row_at(START) + 1]", "sd.raw"),
    ("forecast.py", "the intercept is forgotten", "@ beta + icpt", "@ beta"),
]  # fmt: skip


def run(case, build: Path, tmp: Path) -> tuple[str, str]:
    i, (file, name, old, new) = case
    d = tmp / str(i)
    shutil.copytree(ROOT / "m6", d / "m6", ignore=shutil.ignore_patterns("__pycache__"))
    for part in ("tools/m5", "tools/itchref", "results"):
        shutil.copytree(ROOT / part, d / part, ignore=shutil.ignore_patterns("__pycache__"))
    if file:
        text = (d / "m6" / file).read_text()
        if text.count(old) != 1:
            raise SystemExit(f"'{name}': the text to edit occurs {text.count(old)} times; update this script")
        (d / "m6" / file).write_text(text.replace(old, new))
    p = subprocess.run(
        [sys.executable, str(d / "m6/ref/analyseref.py"), "--build", str(build)],
        capture_output=True,
        text=True,
        check=False,
    )
    if p.returncode == 0:
        return name, ""
    caught = [x.split(":")[0] for x in p.stdout.splitlines() if x.endswith(": FAIL")]
    return name, " and ".join(caught) or "a crash: " + p.stderr.strip().splitlines()[-1][:90]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "release")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    cases = list(enumerate([("", "unedited", "", ""), *BUGS]))
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(lambda c: run(c, a.build.resolve(), Path(t)), cases))
    if results[0][1]:
        print(f"FAIL: the unedited scripts do not pass: {results[0][1]}")
        return 1
    for n, f in results[1:]:
        print(f"{n:50s} {'caught by ' + f if f else 'NOT CAUGHT'}")
    missed = sum(not f for _, f in results[1:])
    print(f"{len(BUGS) - missed} of {len(BUGS)} planted bugs caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
