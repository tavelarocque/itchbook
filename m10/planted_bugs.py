#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in what M10 adds, one at a time, and check that a test notices each.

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
    ("m9/cancels.hpp", "the neighbour can be the withdrawn order", "scramble(ref ^ 1), i)", "scramble(ref ^ 1))"),
    ("m9/cancels.hpp", "the neighbour is not picked at random", "pick(s, x.side, scramble(ref ^ 1), i)", "pick(s, x.side, 0, i)"),
    ("m9/cancels.hpp", "the neighbour stands on the other side", "pick(s, x.side, scramble(ref ^ 1), i)", "pick(s, opposite(x.side), scramble(ref ^ 1), i)"),
    ("m9/cancels.hpp", "the withdrawn order is still counted", "n += k != never ? 1 : 0;", "n += 1;"),
    ("m9/analyse.py", "early fills are kept", '> after, part, 0.0)', '>= 0, part, 0.0)'),
    ("m9/analyse.py", "a fill exactly at the delay counts", '> after, part, 0.0)', '>= after, part, 0.0)'),
    ("m9/analyse.py", "the neighbour is as light as its own order", "((2, 1), (3, 2))", "((2, 1),)"),
    ("m9/analyse.py", "the neighbour's queue keeps the order that left", '        t["level"][near] -= t["size"][own]\n', ""),
    ("m9/analyse.py", "the neighbour never moves up", 'np.where(t["ahead"][own] < t["ahead"][near], t["size"][own], 0)', "0"),
    ("m9/analyse.py", "the neighbour always moves up", 'np.where(t["ahead"][own] < t["ahead"][near], t["size"][own], 0)', 't["size"][own]'),
    ("m9/analyse.py", "the owner's queue keeps the order that left", '        t["level"][left] -= t["size"][left]\n', ""),
    ("m9/analyse.py", "the neighbour loses its own size", 'own = near - 2', "own = near"),
    ("m10/analyse.py", "the owner is reported as the neighbour", '("follow", (p.how == 3) & news, plain)', '("follow", (p.how == 1) & news, plain)'),
    ("m10/analyse.py", "the book before is used", "book_after=True", "book_after=False"),
    ("m10/analyse.py", "every withdrawal is news", "news, plain = p.quiet & p.light, p.how == 0", "news, plain = p.light, p.how == 0"),
    ("m10/analyse.py", "heavy orders are news too", "news, plain = p.quiet & p.light, p.how == 0", "news, plain = p.quiet, p.how == 0"),
    ("m10/analyse.py", "neighbours count as ordinary moments", "news, plain = p.quiet & p.light, p.how == 0", "news, plain = p.quiet & p.light, p.how % 3 == 0"),
    ("m10/analyse.py", "one and ten milliseconds are swapped", '"1ms": m9.MS, "10ms": 10 * m9.MS', '"1ms": m9.MS // 10, "10ms": 10 * m9.MS'),
]  # fmt: skip


def caught(bug) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in ("include", "src", "m6/ref", "m7", "m8", "m9", "m10", "tools/itchref"):
            shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "results"))
        p = root / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))

        def run(*cmd):
            return subprocess.run([str(c) for c in cmd], cwd=root, capture_output=True, text=True, check=False)

        if file.endswith(".py"):
            r = run(sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m10/test_analysis.py")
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
    with ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(caught, bugs))
    for (file, name, *_), (ok, how) in zip(bugs, results, strict=True):
        print(f"{'caught' if ok else 'MISSED'}\t{file}\t{name}\t{how}")
    n = sum(ok for ok, _ in results)
    print(f"{n} of {len(bugs)} caught")
    return int(n != len(bugs))


if __name__ == "__main__":
    sys.exit(main())
