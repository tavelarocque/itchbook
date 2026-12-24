#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in M7's code, one at a time, and check that a test notices each.

planted_bugs.py --itch-passive build/release/itch-passive [--only WORD]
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
    ("watch.hpp", "the signal is read between messages of one nanosecond", "    if (ts <= now_) {\n      return;\n    }", "    if (ts <= now_) {\n      for (Sym& s : syms_) {\n        if (s.touched) {\n          look(s, now_);\n        }\n      }\n      return;\n    }"),
    ("watch.hpp", "the trigger gets the time of the next message", "        look(s, now_);", "        look(s, ts);"),
    ("watch.hpp", "the signal is seen from the wrong side", "return (a - b) / (a + b);", "return (b - a) / (a + b);"),
    ("watch.hpp", "a better price does not freeze the signal", "      return;  // a better price stands on its side", "      ;"),
    ("watch.hpp", "an empty level leaves the signal alone", "    double i = -1;\n", "    double i = 0;\n"),
    ("watch.hpp", "the trigger is the last crossing, not the first", "if (w.rec.turned[k] == 0 && i < kThreshold[k])", "if (i < kThreshold[k])"),
    ("watch.hpp", "a tie counts as below the threshold", "i < kThreshold[k])", "i <= kThreshold[k])"),
    ("watch.hpp", "the signal is not read on joining", "        judge(s, t, w);  // the signal may be against it already\n", ""),
    ("watch.hpp", "the signal at the decision is used", "          w.rec.i0 = imbalance(own->shares, opp ? opp->shares : 0);", "          w.rec.i0 = imbalance(own->shares + 1, opp ? opp->shares : 0);"),
    ("watch.hpp", "the thin queue is timed from its first thin moment", "        w.thin = 0;\n", ""),
    ("watch.hpp", "exactly half counts as thin", "2 * w.level >= ", "2 * w.level > "),
    ("watch.hpp", "a fill keeps the thin time running", "if (r == kChecked && !w.thin_done)", "if (r == kChecked)"),
    ("watch.hpp", "a sweep fills under the strict rules", "fill(ts, *s, w, {kChecked}, w.rec.shares);", "fill(ts, *s, w, {kStrict, kChecked}, w.rec.shares);"),
    ("watch.hpp", "a level emptied by cancels is a sweep", "        (trade ? w.traded : w.withdrawn) = true;\n", "        (trade ? w.traded : w.withdrawn) = true;\n        if (w.level == 0) {\n          w.rec.parts.push_back({kChecked, 1, 1, {}});\n        }\n"),
    ("watch.hpp", "cancels from behind move the order up", "w.ahead -= x.seq < w.seq ? v : 0;", "w.ahead -= v;"),
    ("watch.hpp", "a same-price replace keeps its place", "index_.insert(new_ref, store({seq_++, p, n, x.side}));", "index_.insert(new_ref, store({p == x.price ? x.seq : seq_++, p, n, x.side}));"),
    ("watch.hpp", "a locking order fills under the checked rules", "fill(ts, s, w, {kLock}, n);", "fill(ts, s, w, {kChecked, kLock}, n);"),
    ("watch.hpp", "the order joins at the decision", "due_.push({joins, Do::join, t});", "due_.push({t, Do::join, t});"),
    ("watch.hpp", "the order rests too long", "due_.push({t + o_.life_ns, Do::leave, t});", "due_.push({t + o_.life_ns + 1'000'000, Do::leave, t});"),
    ("watch.hpp", "a halt does not end the order", "            w.resting = false;\n", ""),
    ("watch.hpp", "only the first part of a fill is kept", "const Shares got = std::min(n, w.rec.shares - w.filled[r]);", "const Shares got = w.filled[r] > 0 ? 0 : std::min(n, w.rec.shares);"),
    ("watch.hpp", "new orders count as having been there", "f.price == x.price && x.seq < f.seq", "f.price == x.price"),
    ("watch.hpp", "partial cancels count as leaving", "        if (v == real_[i].shares) {\n          withdrawn(ts, *s, real_[i]);\n        }", "        withdrawn(ts, *s, real_[i]);"),
    ("watch.hpp", "a trade counts as a cancel", "++r.executed[k];", "++r.cancelled[k];"),
    ("watch.hpp", "a same-price replace counts as leaving", "        if (p != x.price || n == 0) {\n", "        if (true) {\n"),
    ("watch.hpp", "reactions are counted for every order", "return w.rec.at_best && w.rec.i0 > 0 && ", "return w.rec.at_best && "),
    ("watch.hpp", "the quote after a fill is read too early", "due_.push({ts + kAfter[k], Do::mark", "due_.push({ts + kAfter[k] - 1'000'000, Do::mark"),
    ("watch.hpp", "both quotes after a fill are the first one", "w.rec.parts[d.part].after[d.k] = bbo(s);", "w.rec.parts[d.part].after[d.k] = d.k == 0 ? bbo(s) : w.rec.parts[d.part].after[0];"),
    ("watch.hpp", "the level is compared with its size now and not at the start", "8 * w.level < kEighths[k] * static_cast<std::int64_t>(w.rec.ahead0)", "8 * w.level < kEighths[k] * (w.ahead + 1)"),
    ("watch.hpp", "a trade that turns the signal is called a cancel", "w.traded ? kTrade : w.withdrawn ? kCancel : kOther", "w.withdrawn ? kCancel : w.traded ? kTrade : kOther"),
    ("watch.hpp", "the cause of a turn is never forgotten", "      w.traded = w.withdrawn = false;\n", ""),
    ("watch.hpp", "calm moments include turned orders", "counted(w) && w.rec.turned[0] == 0 && own", "counted(w) && own"),
    ("watch.hpp", "ages start at the decision", "(t - w.joined_at) / kSec", "(t - w.rec.decided) / (kSec - 200'000'000)"),
    ("analyse.py", "the cancel works before its trigger", "hit = behind > ns\n", "hit = behind > -ns\n"),
    ("analyse.py", "the delay is ignored", "hit = behind > ns\n", "hit = behind > 0\n"),
    ("analyse.py", "a fill at the moment the cancel works is avoided", "hit = behind > ns\n", "hit = behind >= ns\n"),
    ("analyse.py", "an order whose signal never turned is cancelled", "np.where(start == NEVER, -1, f.when", "np.where(start == NEVER, NEVER, f.when"),
    ("analyse.py", "the control knows no delay", "- o.decided[f.order[mine]] - delay, side", "- o.decided[f.order[mine]], side"),
    ("analyse.py", "the control breaks ties the other way", 'side="left"', 'side="right"'),
    ("analyse.py", "the control leaves out signals that never turned", '/ len(ages)', '/ max((ages != NEVER).sum(), 1)'),
    ("analyse.py", "the control mixes the two sides", "g = o.decided // GROUP * 2 + o.buy", "g = o.decided // GROUP * 2"),
    ("analyse.py", "the control mixes the whole day", "g = o.decided // GROUP * 2 + o.buy", "g = o.buy * 1"),
    ("analyse.py", "the control ignores how orders began", "alike, plain = group(o, True), group(o, False)", "alike, plain = group(o, False), group(o, False)"),
    ("analyse.py", "thirds are made from the queue and not the signal", "np.lexsort((o.decided[i], o.i0[i]))", "np.lexsort((o.decided[i], o.ahead0[i]))"),
    ("analyse.py", "the control uses only filled orders", "ages = np.sort(age[groups == g])", "ages = np.sort(age[np.intersect1d(np.flatnonzero(groups == g), f.order)])"),
    ("analyse.py", "the own-queue rule knows no delay", "hit = x > delay", "hit = x > 0"),
    ("analyse.py", "the own-queue rule always uses the loosest fraction", "for x in reversed(lates):", "for x in lates[:1]:"),
    ("analyse.py", "the own-queue rule avoids any number of fills", "float(np.interp(shares, *steps(size, value))) / shares", "value[-2] / max(size[-2], 1)"),
    ("analyse.py", "sells are scored as buys", "sign = np.where(buy[who], 1, -1)", "sign = np.where(buy[who], 1, 1)"),
    ("analyse.py", "the mark is compared with the wrong price", '((bid + ask) / 2 - o["price"][who])', '((bid + ask) / 2 - (o["dec_bid"][who] + o["dec_ask"][who]) / 2)'),
    ("analyse.py", "the marks after one and five seconds are swapped", '"fill1": [g[c][pick] for c in ("bid1", "ask1", "trading1")]', '"fill1": [g[c][pick] for c in ("bid5", "ask5", "trading5")]'),
    ("analyse.py", "a quote during a halt is used", "(on == 1) & (bid > 0)", "(bid > 0)"),
    ("analyse.py", "a fill at the money counts as a loss", 'lost = f.gross["fill1"] < 0', 'lost = f.gross["fill1"] <= 0.5'),
    ("analyse.py", "orders posted against the signal get in", "            use &= i0 > 0\n", ""),
    ("analyse.py", "wide spreads get in", '(v["dec_ask"] - v["dec_bid"] == TICK)', '(v["dec_ask"] > v["dec_bid"])'),
    ("analyse.py", "halted and rejected orders get in", ' & (t["end"] == "expired")', ""),
    ("analyse.py", "orders away from the best price get in", '        use &= v["at_best"] == 1\n', ""),
    ("analyse.py", "rebates of the listings are swapped", '"nasdaq" if category in', '"nasdaq" if category not in'),
    ("analyse.py", "leaving costs nothing", "/ TICK + rebate - REMOVE_FEE", "/ TICK + rebate"),
    ("analyse.py", "leaving happens at the good side", "np.where(buy[who], bid, ask)", "np.where(buy[who], ask, bid)"),
    ("analyse.py", "the kept fills include the avoided ones", "= ratio(f.net, n - a)", "= ratio(f.net, n)"),
    ("analyse.py", "what is left is compared with what was avoided", "ratio(m, w - x) - ratio(m, w)", "ratio(m, w - x) - ratio(m, x)"),
    ("analyse.py", "fills count once whatever their size", 'g["shares"][pick][ok].astype(float)', "np.ones(ok.sum())"),
    ("analyse.py", "the thin time is measured from the decision", "f.when - o.thin[f.order]", "f.when - o.decided[f.order]"),
    ("analyse.py", "calm moments are not matched on age", 'turns[a] * c["calm", a][k] / c["calm", a]["orders"] for a in ages if turns[a]', 'c["calm", a][k] for a in ages if turns[a]'),
    ("analyse.py", "withdrawals and trades are swapped", 'per.setdefault(f"react_after_{k}", [])', 'per.setdefault(f"react_after_{k.replace(\'cancelled\', \'x\').replace(\'executed\', \'cancelled\').replace(\'x\', \'executed\')}", [])'),
    ("ridge.py", "a zero forecast counts as a change of side", "== -side", "!= side"),
    ("ridge.py", "the change is dated one step early", "int(ahead.argmax()) + 1 if", "int(ahead.argmax()) if"),
]  # fmt: skip


def caught(bug, itch_passive: Path) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        shutil.copytree(
            ROOT,
            root,
            ignore=shutil.ignore_patterns("build*", "data", "results", ".git", "docs", "__pycache__", ".venv", "bench"),
        )
        shutil.copytree(
            ROOT / "results", root / "results", ignore=shutil.ignore_patterns("*.npy", "*.gz"), dirs_exist_ok=True
        )
        p = root / "m7" / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))

        def run(*cmd):
            return subprocess.run([str(c) for c in cmd], cwd=root, capture_output=True, text=True, check=False)

        if file.endswith(".py"):
            r = run(sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m7/test_analysis.py")
            return r.returncode == 1, "a test failed" if r.returncode == 1 else r.stdout[-300:]
        made = run(
            "c++",
            "-std=c++20",
            "-O1",
            "-Iinclude",
            "-Im7",
            "m7/itch_watch.cpp",
            "src/source.cpp",
            "src/fast_book.cpp",
            "-lz",
            "-o",
            "itch-watch",
        )
        if made.returncode:
            return False, "does not compile: " + made.stderr[-300:]
        a = run(
            sys.executable,
            "-B",
            "m7/ref/against_m6.py",
            "--itch-watch",
            root / "itch-watch",
            "--itch-passive",
            itch_passive,
            "--messages",
            30000,
        )
        if a.returncode:
            return True, "differs from M6"
        b = run(
            sys.executable,
            "-B",
            "m7/ref/watchref.py",
            "--itch-watch",
            root / "itch-watch",
            "--messages",
            20000,
            "--seconds",
            20,
        )
        return b.returncode != 0, "differs from the reference" if b.returncode else "nothing noticed"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--itch-passive", type=Path, required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    bugs = [b for b in BUGS if a.only in b[0] + " " + b[1]]
    with ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(lambda b: caught(b, a.itch_passive.resolve()), bugs))
    for (file, name, *_), (ok, how) in zip(bugs, results, strict=True):
        print(f"{'caught' if ok else 'MISSED'}\t{file}\t{name}\t{how}")
    n = sum(ok for ok, _ in results)
    print(f"{n} of {len(bugs)} caught")
    return int(n != len(bugs))


if __name__ == "__main__":
    sys.exit(main())
