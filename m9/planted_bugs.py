#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in M9's code, one at a time, and check that a test notices each.

planted_bugs.py [--only WORD]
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
    ("cancels.hpp", "the ghost stands behind the withdrawn order's follower", "c.ghosts[0].behind = x.seq;", "c.ghosts[0].behind = x.seq + 1;"),
    ("cancels.hpp", "the ghost stands at the front", "c.ghosts[0].ahead = c.ghosts[0].ahead0 = a.ahead;", "c.ghosts[0].ahead = c.ghosts[0].ahead0 = 0;"),
    ("cancels.hpp", "withdrawals away from the best price count", " || x.price != (x.side == Side::buy ? q.bid : q.ask)", ""),
    ("cancels.hpp", "withdrawals at a wide spread count", "q.ask == q.bid + 100", "q.ask > q.bid"),
    ("cancels.hpp", "withdrawals after the window count", "|| ts >= o_.end_ns ", ""),
    ("cancels.hpp", "withdrawals before the window count", "ts < o_.start_ns || ", ""),
    ("cancels.hpp", "withdrawals are picked by time and not by order", "scramble(ref) % one_in_", "scramble(ts) % one_in_"),
    ("cancels.hpp", "the quiet filter needs one nanosecond more", ".changed >= quiet_ns_", ".changed > quiet_ns_"),
    ("cancels.hpp", "the quiet filter is off", ".changed >= quiet_ns_", ".changed >= 0"),
    ("cancels.hpp", "the light filter lets the limit in", "light_under_ * x.shares < ", "light_under_ * x.shares <= "),
    ("cancels.hpp", "the light filter looks across the book", "(best(s, x.side))", "(best(s, opposite(x.side)))"),
    ("cancels.hpp", "the withdrawal itself counts as a change", "    a.quiet = t - v.changed;", "    a.quiet = how == How::withdrawn ? 0 : t - v.changed;"),
    ("cancels.hpp", "trades do not count as changes", "    Ghosts::execute(ts, l, ref, n);\n    note(ts, l);", "    Ghosts::execute(ts, l, ref, n);"),
    ("cancels.hpp", "only price changes count", " || now != v.shares", ""),
    ("cancels.hpp", "changes older than a second are kept", "    while (!v.recent.empty() && v.recent.front() + m8::kSec <= t) {\n      v.recent.pop_front();\n    }\n", ""),
    ("cancels.hpp", "the order itself is left out of the level", "a.level = level(syms_[which], x.side, x.price)->shares;", "a.level = level(syms_[which], x.side, x.price)->shares - x.shares;"),
    ("cancels.hpp", "the other side is read from the own side", "best(syms_[which], opposite(x.side))", "best(syms_[which], x.side)"),
    ("cancels.hpp", "the first order is always picked", "left = random % n;", "left = random % 1;"),
    ("cancels.hpp", "both sides pick the same number", " ^ (side == Side::buy ? 0 : 1));", ");"),
    ("cancels.hpp", "the shares ahead include the order", "std::uint32_t k = x.prev; k != kNil", "std::uint32_t k = i; k != kNil"),
    ("cancels.hpp", "the state goes to the last slot", "state_[k] = a;", "state_.back() = a;"),
    ("cancels.hpp", "the twin stands on the same side", "pick(s, opposite(x.side), scramble(~ref))", "pick(s, x.side, scramble(~ref))"),
    ("cancels.hpp", "an ordinary order is its own neighbour", "pick(s, side, scramble(random), i)", "pick(s, side, scramble(random))"),
    ("cancels.hpp", "the ordinary neighbour is picked by the same number", "pick(s, side, scramble(random), i)", "pick(s, side, random, i)"),
    ("cancels.hpp", "ordinary neighbours come unasked", "pairs_ ? pick(", "true ? pick("),
    ("cancels.hpp", "ordinary neighbours look like others", "stand(t, which, next, How::ordinary_neighbour)", "stand(t, which, next, How::neighbour)"),
    ("cancels.hpp", "the twin is not picked at random", "pick(s, opposite(x.side), scramble(~ref))", "pick(s, opposite(x.side), 0)"),
    ("ghost.hpp", "a replace to another price is not a withdrawal", "      withdrawing(ts, *s, old_ref, i);\n", ""),
    ("ghost.hpp", "partial cancels are withdrawals", "if (!traded && v == real_[i].shares) {", "if (!traded) {"),
    ("ghost.hpp", "trades without a print are withdrawals", "if (!traded && v == real_[i].shares) {", "if (v == real_[i].shares) {"),
    ("ghost.hpp", "the ghost leaves too late", "due_.push({t + o_.life_ns, Do::leave", "due_.push({t + o_.life_ns + 1'000'000, Do::leave"),
    ("itch_cancels.cpp", "sides are swapped", '(c.side == book::Side::buy ? "0" : "1")', '(c.side == book::Side::buy ? "1" : "0")'),
    ("analyse.py", "sells are scored as buys", 'sign = np.where(t["side"] == 0, 1, -1)', "sign = np.ones(len(t[\"side\"]), dtype=int)"),
    ("analyse.py", "the rebate is left out", "part * (gross + rebate[who])", "part * gross"),
    ("analyse.py", "rebates of the listings are swapped", "if category in NASDAQ_CATEGORIES", "if category not in NASDAQ_CATEGORIES"),
    ("analyse.py", "every fill counts whole", 'who, part = f["row"], f["shares"] / 100', 'who, part = f["row"], np.ones(len(f["row"]))'),
    ("analyse.py", "the main mark is the later one", '(f["bid1"] + f["ask1"]) / 2', '(f["bid5"] + f["ask5"]) / 2'),
    ("analyse.py", "halted places get in", 'ok = (t["end"] == 0) & ', "ok = "),
    ("analyse.py", "fills without a quote get in", " & (add(~valid) == 0)", ""),
    ("analyse.py", "imbalance is not matched", "for x, n in ((step, 5), ", "for x, n in ("),
    ("analyse.py", "the place is not matched", "(place, 3), ", ""),
    ("analyse.py", "the queue's size is not matched", "(size, 2), ", ""),
    ("analyse.py", "the pace is not matched", "(busy, len(PACE) + 1), ", ""),
    ("analyse.py", "the time since the last change is not matched", ', (calm, len(CALM) + 1))', ")"),
    ("analyse.py", "ten and a hundred milliseconds are alike", "CALM = [QUIET, 100 * MS, 1000 * MS]", "CALM = [QUIET, 1000 * MS]"),
    ("analyse.py", "exactly ten milliseconds is not quiet", 'np.searchsorted(CALM, t["quiet"], side="right")', 'np.searchsorted(CALM, t["quiet"], side="left")'),
    ("analyse.py", "ties in the pace go up", 't["busy"], side="left")', 't["busy"], side="right")'),
    ("analyse.py", "sizes are compared across different stocks", 'if all(f"W_quiet_{size}" in x for size in SIZES):', 'x = {f"{w}_quiet_{z}": 0.0 for w in ("W", "fill", "drift") for z in SIZES} | x\n            if True:'),
    ("analyse.py", "the half hour is not matched", 'base = v["ts"] // GROUP * 2 + v["side"]', 'base = v["side"] + 0'),
    ("analyse.py", "the sides are mixed", 'base = v["ts"] // GROUP * 2 + v["side"]', 'base = v["ts"] // GROUP'),
    ("analyse.py", "the median is taken over everything", 'np.median(t["level"][ordinary])', 'np.median(t["level"]) * 3'),
    ("analyse.py", "half the queue counts as more than half", '2 * t["ahead"] <= t["level"]', '2 * t["ahead"] < t["level"]'),
    ("analyse.py", "cells with few ordinary moments are used", "(many[cell] >= MIN_ORDINARY)", "(many[cell] >= 1)"),
    ("analyse.py", "ordinary moments keep their own weights", "np.where(others, share[cell], 0.0)", "np.where(others, use.sum() / max(others.sum(), 1), 0.0)"),
    ("analyse.py", "quiet and prompt are swapped", '("quiet", p.quiet), ("prompt", ~p.quiet)', '("quiet", ~p.quiet), ("prompt", p.quiet)'),
    ("analyse.py", "light is measured against a fixed size", 'light, tiny = 4 * t["size"] < t["level"]', 'light, tiny = 4 * t["size"] < 1000'),
    ("analyse.py", "a quarter of the queue is still light", 'light, tiny = 4 * t["size"] < t["level"]', 'light, tiny = 4 * t["size"] <= t["level"]'),
    ("analyse.py", "tiny is the same as light", '10 * t["size"] < t["level"]', '4 * t["size"] < t["level"]'),
    ("analyse.py", "a twin is as light as its own order", "light[twin], tiny[twin] = light[twin - back], tiny[twin - back]", "pass"),
    ("analyse.py", "twins count as ordinary moments", "a, b = p.how == 1, p.how == 0", "a, b = p.how == 1, p.how != 1"),
    ("analyse.py", "twins count as withdrawals", "a, b = p.how == 1, p.how == 0", "a, b = p.how >= 1, p.how == 0"),
    ("analyse.py", "the sides are added", 'out[f"{k}_quiet_light"] - out[f"{k}_across"]', 'out[f"{k}_quiet_light"] + out[f"{k}_across"]'),
    ("analyse.py", "the gaps are not weighted", "(x[use].sum() - (w * x).sum()) / n)", "x[use].mean() - x[others].mean())"),
    ("analyse.py", "winning fills count as lost", "add(part * (gross < 0))", "add(part * (gross > 0))"),
    ("analyse.py", "a kind with few withdrawals gets in", "if use.sum() < MIN_CASES or ", "if "),
    ("analyse.py", "the lock rules are the checked rules", '"lock": 2', '"lock": 1'),
]  # fmt: skip


def caught(bug) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in ("include", "src", "m6/ref", "m7", "m8", "m9", "tools/itchref"):
            shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "results"))
        p = root / ("m8" if file == "ghost.hpp" else "m9") / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))

        def run(*cmd):
            return subprocess.run([str(c) for c in cmd], cwd=root, capture_output=True, text=True, check=False)

        if file.endswith(".py"):
            r = run(sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m9/test_analysis.py")
            return r.returncode == 1, "a test failed" if r.returncode == 1 else r.stdout[-300:]
        made = run(
            "c++", "-std=c++20", "-O1", "-Iinclude", "-Im8", "-Im9", "m9/itch_cancels.cpp", "src/source.cpp", "-lz", "-o", "x"
        )  # fmt: skip
        if made.returncode:
            return False, "does not compile: " + made.stderr[-300:]
        b = run(sys.executable, "-B", "m9/ref/cancelref.py", "--itch-cancels", root / "x")
        return b.returncode != 0, "differs from the reference" if b.returncode else "nothing noticed"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    bugs = [b for b in BUGS if a.only in b[0] + " " + b[1]]
    for file, text in (("cancels.hpp", "namespace itchbook::m9 {"), ("analyse.py", "MIN_ORDINARY = 5")):
        if caught((file, "", text, text))[0]:
            print("the checks fail without a bug, so they say nothing")
            return 1
    with ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(caught, bugs))
    for (file, name, *_), (ok, how) in zip(bugs, results, strict=True):
        print(f"{'caught' if ok else 'MISSED'}\t{file}\t{name}\t{how}")
    n = sum(ok for ok, _ in results)
    print(f"{n} of {len(bugs)} caught")
    return int(n != len(bugs))


if __name__ == "__main__":
    sys.exit(main())
