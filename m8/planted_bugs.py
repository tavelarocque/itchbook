#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in M8's code, one at a time, and check that a test notices each.

planted_bugs.py --itch-watch build/m7/itch-watch [--only WORD]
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
    ("ghost.hpp", "places are counted from the whole queue and not from their share", "passed * o_.places < static_cast<std::int64_t>(g) * c.level0", "passed < static_cast<std::int64_t>(g) * o_.shares"),
    ("ghost.hpp", "a place is the gap before its share is reached", "passed * o_.places < static_cast<std::int64_t>(g) * c.level0", "(passed + real_[i].shares) * o_.places <= static_cast<std::int64_t>(g) * c.level0"),
    ("ghost.hpp", "the order behind the ghost counts as ahead of it", "if (x.seq < g.behind) {", "if (x.seq <= g.behind) {"),
    ("ghost.hpp", "withdrawals behind the ghost move it up", "g.ahead -= x.seq < g.behind ? v : 0;", "g.ahead -= v;"),
    ("ghost.hpp", "withdrawals ahead do not move it up", "g.ahead -= x.seq < g.behind ? v : 0;", "g.ahead -= 0;"),
    ("ghost.hpp", "every ghost shares one count of fills", "const Shares got = std::min(n, c.shares - g.filled[r]);", "const Shares got = std::min(n, c.shares - std::max(g.filled[r], c.ghosts[0].filled[r]));"),
    ("ghost.hpp", "the size of a trade is ignored", "fill(ts, c, g, {kStrict, kChecked, kLock}, v);\n          }\n          if (emptied)", "fill(ts, c, g, {kStrict, kChecked, kLock}, c.shares);\n          }\n          if (emptied)"),
    ("ghost.hpp", "an emptied level fills only the back", "if (emptied) {", "if (emptied && &g == &c.ghosts.back()) {"),
    ("ghost.hpp", "an emptied level fills under the strict rules", "fill(ts, c, g, {kChecked}, c.shares);", "fill(ts, c, g, {kStrict, kChecked}, c.shares);"),
    ("ghost.hpp", "a level emptied by a withdrawal is a sweep", "    gone(*s, real_[i], v);\n    reduce(*s, ref, i, v);\n  }", "    gone(*s, real_[i], v);\n    const Real x = real_[i];\n    if (reduce(*s, ref, i, v)) {\n      for (const std::uint32_t k : s->live) {\n        if (pool_[k].resting && pool_[k].side == x.side && pool_[k].price == x.price) {\n          for (Ghost& g : pool_[k].ghosts) {\n            fill(ts, pool_[k], g, {kChecked}, 1);\n          }\n        }\n      }\n    }\n  }"),
    ("ghost.hpp", "a trade beyond the price fills a ghost with orders ahead", "        for (Ghost& g : c.ghosts) {\n          if (g.ahead == 0) {\n            fill(ts, c, g, {kStrict, kChecked, kLock}, v);\n          }\n        }", "        for (Ghost& g : c.ghosts) {\n          fill(ts, c, g, {kStrict, kChecked, kLock}, v);\n        }"),
    ("ghost.hpp", "hidden trades are ignored", "fill(ts, c, g, {kStrict, kChecked, kLock}, n);", ";"),
    ("ghost.hpp", "a locking order fills ghosts with orders ahead", "          if (g.ahead == 0) {\n            fill(ts, c, g, {kLock}, n);\n          }", "          fill(ts, c, g, {kLock}, n);"),
    ("ghost.hpp", "a same-price replace keeps its place", "      enter(*s, new_ref, x.side, n, p);\n", "      enter(*s, new_ref, x.side, n, p);\n      if (p == x.price) {\n        real_[index_.find(new_ref)].seq = x.seq;\n      }\n"),
    ("ghost.hpp", "a same-price replace counts as an arrival", "      if (p != x.price) {\n        arrived", "      if (true) {\n        arrived"),
    ("ghost.hpp", "the queue is walked from its end", "std::uint32_t i = lv != nullptr ? lv->head : kNil;", "std::uint32_t i = lv != nullptr ? lv->tail : kNil;"),
    ("ghost.hpp", "the thin time is shared by all places", "g.thin_since = c.thin == 0 ? ts : c.thin;", "g.thin_since = &g != c.ghosts.data() && c.ghosts[0].thin_done ? c.ghosts[0].thin_since : c.thin == 0 ? ts : c.thin;"),
    ("ghost.hpp", "the quotes go to the wrong ghost", "c.ghosts[d.ghost].parts[d.part / 2].after[d.part % 2]", "c.ghosts[d.ghost].parts[d.part / 2].after[0]"),
    ("ghost.hpp", "a halt does not end the order", "            pool_[i].resting = false;\n", ""),
    ("ghost.hpp", "the ghosts join at the decision", "due_.push({t + o_.latency_ns, Do::join", "due_.push({t, Do::join"),
    ("ghost.hpp", "a removed order stays linked", "(x.prev == kNil ? it->second.head : real_[x.prev].next) = x.next;", "if (x.prev == kNil) {\n        it->second.head = x.next;\n      }"),
    ("ghost.hpp", "the signal is read between messages of one nanosecond", "    if (ts <= now_) {\n      return;\n    }", "    if (ts <= now_) {\n      for (Sym& s : syms_) {\n        for (const std::uint32_t i : s.live) {\n          if (pool_[i].resting) {\n            look(s, pool_[i], now_);\n          }\n        }\n      }\n      return;\n    }"),
    ("itch_place.cpp", "places are written in reverse", "write(orders[g], fills[g], row, c, c.ghosts[g]);", "write(orders[g], fills[g], row, c, c.ghosts[c.ghosts.size() - 1 - g]);"),
    ("itch_place.cpp", "the shares ahead are the ones at the end", "c.ghosts[g].ahead0);", "c.ghosts[g].ahead);"),
    ("analyse.py", "the gap has the wrong sign", 'base[f"H_{k}"] - base[f"F_{k}"]', 'base[f"F_{k}"] - base[f"H_{k}"]'),
    ("analyse.py", "the profit leaves out the rebate", 'm = f.gross["fill1"] + o.rebate', 'm = f.gross["fill1"]'),
    ("analyse.py", "the profit is per filled share", "float((f.shares * m).sum() / posted)", "float((f.shares * m).sum() / f.shares.sum())"),
    ("analyse.py", "cancelling knows no delay", "gone = f.shares * (behind > ns)", "gone = f.shares * (behind > 0)"),
    ("analyse.py", "the avoided and the kept fills are swapped", 'out[f"m_avoided_{k}"] = m7.ratio(m, gone)', 'out[f"m_avoided_{k}"] = m7.ratio(m, f.shares - gone)'),
    ("analyse.py", "the kept fills are weighed like the avoided ones", "* a / (1 - a))", "* (1 - a) / a)"),
    ("analyse.py", "the split uses the strict rules", 'pick = f["rules"] == "C"', 'pick = f["rules"] == "S"'),
    ("analyse.py", "the split counts fills and not shares", 'f["shares"][pick].astype(float))', "100.0)"),
    ("analyse.py", "the split takes orders posted against the signal", '    use &= t["i0"].astype(float) > 0\n', ""),
    ("analyse.py", "the split takes orders without a quote at the mark", '    use &= (t["exit_trading"] == "1") & (v["exit_bid"] > 0) & (v["exit_ask"] > v["exit_bid"])\n', ""),
    ("analyse.py", "the split scores sells as buys", 'sign = np.where(t["side"] == "B", 1, -1)', 'sign = np.where(t["side"] == "B", 1, 1)'),
    ("analyse.py", "the extra shares are all the nearer place's", "extra = near[mine] - back[mine]", "extra = near[mine]"),
    ("analyse.py", "places are compared with the front", "last = per[places].get(symbol, {})", "last = per[0].get(symbol, {})"),
    ("analyse.py", "a place that fills less goes unnoticed", "if (near < back).any():", "if False:"),
]  # fmt: skip


def caught(bug, itch_watch: Path) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in ("include", "src", "m6/ref", "m7", "m8", "tools/itchref"):
            shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "results"))
        p = root / "m8" / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))

        def run(*cmd):
            return subprocess.run([str(c) for c in cmd], cwd=root, capture_output=True, text=True, check=False)

        if file.endswith(".py"):
            r = run(sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m8/test_analysis.py")
            return r.returncode == 1, "a test failed" if r.returncode == 1 else r.stdout[-300:]
        made = run(
            "c++", "-std=c++20", "-O1", "-Iinclude", "-Im8", "m8/itch_place.cpp", "src/source.cpp", "-lz", "-o", "itch-place"
        )  # fmt: skip
        if made.returncode:
            return False, "does not compile: " + made.stderr[-300:]
        b = run(
            sys.executable, "-B", "m8/ref/placeref.py", "--itch-place", root / "itch-place", "--itch-watch", itch_watch,
            "--messages", 20000, "--seconds", 30,
        )  # fmt: skip
        return b.returncode != 0, "differs from the reference or M7" if b.returncode else "nothing noticed"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--itch-watch", type=Path, required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    bugs = [b for b in BUGS if a.only in b[0] + " " + b[1]]
    with ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(lambda b: caught(b, a.itch_watch.resolve()), bugs))
    for (file, name, *_), (ok, how) in zip(bugs, results, strict=True):
        print(f"{'caught' if ok else 'MISSED'}\t{file}\t{name}\t{how}")
    n = sum(ok for ok, _ in results)
    print(f"{n} of {len(bugs)} caught")
    return int(n != len(bugs))


if __name__ == "__main__":
    sys.exit(main())
