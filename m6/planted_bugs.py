#!/usr/bin/env python3
"""Plant bugs in the M6 headers and check that the tests notice each one.

Every bug is a small edit to a copy of simulator.hpp or lone.hpp. The C++ tests
and the cross-check against the Python reference are built and run against the
copy; at least one must fail. The unedited header must pass both, or the
result means nothing.

    python3 m6/planted_bugs.py --build build/release
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (name, text to find exactly once, replacement)
BUGS = [
    (
        "fills on reaching the front",
        "    if (x.seq < w.seq) {\n      w.ahead -= v;\n    } else if (w.ahead == 0) {",
        "    if (x.seq < w.seq) {\n      w.ahead -= v;\n"
        "      if (w.ahead == 0) take(ts, s, w, kStrict, Rule::behind, v);\n"
        "    } else if (w.ahead == 0) {",
    ),
    (
        "a cancel behind counts as ahead",
        "      if (x.seq < w.seq) {\n        w.ahead -= c;\n      }",
        "      w.ahead = std::max<std::int64_t>(0, w.ahead - c);",
    ),
    (
        "a same-price replace keeps its place",
        "      if (x.seq < w.seq) {\n        w.ahead -= x.shares;\n      }",
        "",
    ),
    (
        "joins the queue as it stood at the decision",
        "timer(t + o_.latency_ns, Do::join, id, s);",
        "timer(t, Do::join, id, s);",
    ),
    (
        "a C message behind V fills it",
        "        if (w.rec.twin == ref && w.rec.twin != 0) {\n          w.rec.twin_filled_c += v;\n        }",
        "        if (ords_[i].seq > w.seq && ords_[i].price == w.rec.price && ords_[i].side == w.rec.side) {\n"
        "          take(ts, *s, w, kStrict, Rule::behind, v);\n        }",
    ),
    (
        "an execution behind fills with shares still ahead",
        "    } else if (w.ahead == 0) {\n      for (const Variant k",
        "    } else if (w.ahead >= 0) {\n      for (const Variant k",
    ),
    (
        "the quote with a fill is read after the message",
        "      reduce(*s, i, ref, v);\n    }\n    book_.execute(l, ref, n);\n  }\n\n  // C:",
        "      reduce(*s, i, ref, v);\n    }\n    book_.execute(l, ref, n);\n"
        "    for (Live& w : s->active) {\n      for (Fill& f : w.rec.fill) {\n"
        "        if (f.first_msg == msg_) f.before = quote(*s);\n      }\n    }\n  }\n\n  // C:",
    ),
    (
        "the L2 arm uses the true position",
        "  void cancel_l2(Live& w, Shares c) {\n",
        "  void cancel_l2(Live& w, Shares c) {\n"
        "    w.est.fill(static_cast<double>(std::max<std::int64_t>(0, w.ahead)));\n"
        "    if (c > 0) return;\n",
    ),
    (
        "locks count in the strict rule set",
        "      if (rule != Rule::lock) {\n        take(ts, s, w, kStrict, rule, n);\n",
        "      take(ts, s, w, kStrict, rule, n);\n      if (rule != Rule::lock) {\n",
    ),
    (
        "hidden trades at the price fill the lock rule set",
        "take(ts, *s, w, kWide, Rule::hidden, n);",
        "take(ts, *s, w, kLock, Rule::hidden, n);\n        take(ts, *s, w, kWide, Rule::hidden, n);",
    ),
    (
        "sells trade through in the wrong direction",
        "return side == Side::buy ? a > b : a < b;",
        "return side == Side::buy ? a > b : a > b;",
    ),
    (
        "actions due at t run before messages at t",
        "const bool timer = !timers_.empty() && timers_.top().at < ts;",
        "const bool timer = !timers_.empty() && timers_.top().at <= ts;",
    ),
    (
        "partial fills forget what is already filled",
        "std::min<Shares>(n, w.rec.shares - f.filled)",
        "std::min<Shares>(n, w.rec.shares)",
    ),
    (
        "no post-only check on arrival",
        "if (!s.trading || marketable) {",
        "if (!s.trading) {",
    ),
    (
        "a halt does not end the order",
        "    if (!trading) {\n      while",
        "    if (!trading && s->active.empty()) {\n      while",
    ),
]


BUGS += [
    (
        "locks count in the checked rule set",
        "        take(ts, s, w, kChecked, rule, n);\n      }",
        "      }\n      take(ts, s, w, kChecked, rule, n);",
    ),
    (
        "a sweep needs only an empty queue ahead",
        "    if (w.others == 0) {\n      take(ts, s, w, kChecked",
        "    if (w.ahead == 0) {\n      take(ts, s, w, kChecked",
    ),
    (
        "a sweep fills only the size of the last print",
        "take(ts, s, w, kChecked, Rule::sweep, w.rec.shares);",
        "take(ts, s, w, kChecked, Rule::sweep, v);",
    ),
    (
        "a sweep fills the lock rule set",
        "take(ts, s, w, kChecked, Rule::sweep, w.rec.shares);",
        "take(ts, s, w, kChecked, Rule::sweep, w.rec.shares);\n      take(ts, s, w, kLock, Rule::sweep, w.rec.shares);",
    ),
    (
        "a level emptied by cancellation is a sweep",
        "      cancel_l2(w, c);\n      w.others -= c;\n",
        "      cancel_l2(w, c);\n      w.others -= c;\n"
        "      if (w.others == 0) take(0, s, w, kChecked, Rule::sweep, w.rec.shares);\n",
    ),
    (
        "mark-outs start from the lock rules' fill",
        "if (k == kChecked && w.rec.twin == 0) {",
        "if (k == kLock && w.rec.twin == 0) {",
    ),
]

LONE_BUGS = [
    (
        "a level emptied behind the best starts an episode",
        "if (!was_best || left > 1",
        "if (left > 1",
    ),
    (
        "two orders left count as one",
        "if (!was_best || left > 1",
        "if (!was_best || left > 2",
    ),
    (
        "a lone order's own resize ends it",
        "if (n >= it->second.shares) {\n      withdrawn(",
        "if (n > 0) {\n      withdrawn(",
    ),
    (
        "a move to another price is not a withdrawal",
        "    withdrawn(ts, *s, old_ref, x.shares);\n",
        "",
    ),
    (
        "a replaced lone order is lost",
        "e.ref = new_ref;",
        "e.ref = old_ref;",
    ),
    (
        "C messages count as ordinary executions",
        "type == 'E' ? Fate::executed : Fate::executed_c",
        "Fate::executed",
    ),
    (
        "a hidden trade at the price fills a ghost",
        "return e.ghost && better(e.side, e.price, p); }, Fate::through, ts, msg_,",
        "return e.ghost && (e.price == p || better(e.side, e.price, p)); }, Fate::through, ts, msg_,",
    ),
    (
        "locks also end real episodes",
        "return e.ghost && e.side != side && !better(side, e.price, p); }, Fate::lock",
        "return e.side != side && !better(side, e.price, p); }, Fate::lock",
    ),
    (
        "the horizon is exclusive",
        "if (ts > e.start_ts + o_.horizon_ns) {",
        "if (ts >= e.start_ts + o_.horizon_ns) {",
    ),
    (
        "time since the trade ignores its price",
        " && !better(e.side, p, x.price)) {",
        ") {",
    ),
]


TARGETS = [
    {
        "header": "itchbook/passive/simulator.hpp",
        "bugs": BUGS,
        "tests": "test_passive.cpp",
        "tool": "itch_passive.cpp",
        "check": "crosscheck.py",
        "flag": "--itch-passive",
    },
    {
        "header": "itchbook/passive/lone.hpp",
        "bugs": LONE_BUGS,
        "tests": "test_lone.cpp",
        "tool": "itch_lone.cpp",
        "check": "loneref.py",
        "flag": "--itch-lone",
    },
]


def run(name: str, header: str, target: dict, build: Path, tmp: Path) -> tuple[str, str]:
    """Returns (name, what failed), with '' when everything passed."""
    d = tmp / "".join(c if c.isalnum() else "_" for c in name)
    (d / "include").mkdir(parents=True)
    shutil.copytree(ROOT / "include" / "itchbook", d / "include" / "itchbook")
    (d / "include" / target["header"]).write_text(header)
    deps = build / "_deps"
    cxx = [os.environ.get("CXX", "g++"), "-std=c++20", "-O1", "-w", f"-I{d / 'include'}", f"-I{ROOT / 'tests'}"]
    cxx += [f"-I{deps / p}" for p in ("googletest-src/googletest/include", "rapidcheck-src/include")]
    cxx += [f"-I{deps / 'rapidcheck-src/extras/gtest/include'}"]
    core = [str(build / "libitchbook_core.a"), "-lz", "-lpthread"]
    libs = [str(next(build.rglob(n))) for n in ("libgtest_main.a", "libgtest.a", "librapidcheck.a")]
    jobs = [
        [*cxx, str(ROOT / "tests" / target["tests"]), *libs, *core, "-o", str(d / "tests")],
        [*cxx, str(ROOT / "m6" / target["tool"]), *core, "-o", str(d / "tool")],
    ]
    for j in jobs:
        p = subprocess.run(j, capture_output=True, text=True, check=False)
        if p.returncode:
            raise SystemExit(f"'{name}' does not compile, so it tests nothing:\n{p.stderr[:2000]}")
    failed = []
    checks = {
        "C++ tests": [str(d / "tests")],
        "reference": [sys.executable, str(ROOT / "m6/ref" / target["check"]), target["flag"], str(d / "tool")]
        + ["--synthetic", "40000"],
    }
    for what, cmd in checks.items():
        try:
            if subprocess.run(cmd, capture_output=True, check=False, timeout=600).returncode:
                failed.append(what)
        except subprocess.TimeoutExpired:
            failed.append(what + " (hung)")
    return name, " and ".join(failed)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "release")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    cases = []
    for t in TARGETS:
        clean = (ROOT / "include" / t["header"]).read_text()
        cases.append((f"unedited {Path(t['header']).name}", clean, t))
        for name, old, new in t["bugs"]:
            if clean.count(old) != 1:
                raise SystemExit(f"'{name}': the text to edit occurs {clean.count(old)} times; update this script")
            cases.append((name, clean.replace(old, new), t))
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(lambda c: run(*c, a.build.resolve(), Path(tmp)), cases))
    broken = missed = 0
    for n, f in results:
        if n.startswith("unedited"):
            broken += bool(f)
            print(f"{n:55s} {'FAILS ' + f if f else 'passes'}")
        else:
            missed += not f
            print(f"{n:55s} {'caught by ' + f if f else 'NOT CAUGHT'}")
    if broken:
        print("FAIL: an unedited header does not pass")
        return 1
    bugs = sum(len(t["bugs"]) for t in TARGETS)
    print(f"{bugs - missed} of {bugs} planted bugs caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
