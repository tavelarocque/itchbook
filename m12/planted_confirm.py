#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in the code of docs/src/m12_registration.md, one at a time, and check that a test notices each.

planted_confirm.py [--only WORD] [--jobs N]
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
PARTS = ("include", "src", "cmake", "data", "results", "m4", "m6", "m7", "m9", "m11", "m12", "tools")

# (file, name, text to find exactly once, replacement)
BUGS = [
    ("itch_ticks.cpp", "the clock starts at 9:30", "36'000U * kSecond", "34'200U * kSecond"),
    ("itch_ticks.cpp", "the clock runs to the close", "57'300U * kSecond", "57'600U * kSecond"),
    ("itch_ticks.cpp", "two cents are one", "kTick = 100;", "kTick = 200;"),
    ("itch_ticks.cpp", "halts count", "to > from && s.trading && s.bid > 0", "to > from && s.bid > 0"),
    ("itch_ticks.cpp", "a side without a price counts", "s.bid > 0 && s.ask > s.bid", "s.ask > s.bid"),
    ("itch_ticks.cpp", "the new quote counts for the time before it", "      count(s, t);\n      s.bid = bid;\n      s.ask = ask;", "      s.bid = bid;\n      s.ask = ask;\n      count(s, t);"),
    ("itch_ticks.cpp", "the last quote does not count", "      Ticks::count(s, kEnd);\n", ""),
    ("itch_ticks.cpp", "a change of the state does not end the time before it", "    count(s, m.timestamp());\n", ""),
    ("itch_ticks.cpp", "orders with an owner's name are lost", "void on(const itch::AddOrderMpid& m) { added(m); }", ""),
    ("itch_ticks.cpp", "shares of the whole day", "if (m.timestamp() >= kStart && m.timestamp() < kEnd) {", "{"),
    ("itch_ticks.cpp", "an execution is not looked at", "book.execute(m.stock_locate(), m.order_ref(), m.executed_shares());\n    look(m.stock_locate(), m.timestamp());\n  }\n  void on(const itch::OrderExecutedWithPrice", "book.execute(m.stock_locate(), m.order_ref(), m.executed_shares());\n  }\n  void on(const itch::OrderExecutedWithPrice"),
    ("itch_ticks.cpp", "only a halt is no trading", "m.trading_state() == 'T'", "m.trading_state() != 'H'"),
    ("itch_ticks.cpp", "a file without an end is read", "if (!h->ended) {", "if (false) {"),
    ("itch_ticks.cpp", "test symbols look real", "s.real = m.authenticity();", "s.real = 'P';"),
    ("itch_ticks.cpp", "every class is common stock", "s.kind = m.issue_classification();", "s.kind = 'C';"),
    ("itch_ticks.cpp", "damaged input is read", "if (!itch::parse_stream(*src, *h).clean()) {", "if (itch::parse_stream(*src, *h).clean() && false) {"),
    ("itch_ticks.cpp", "the kind of fund is lost", "    s.etp = m.etp_flag();\n", ""),
    ("itch_ticks.cpp", "every stock is on NASDAQ", "s.category = m.market_category();", "s.category = 'Q';"),
    ("itch_ticks.cpp", "the mid is the bid", "(static_cast<double>(s.bid) + s.ask) / 2;", "s.bid;"),
    ("confirm_runs.py", "funds are picked", 'r["etp"] == "N"', "True"),
    ("confirm_runs.py", "other exchanges are picked", 'LISTED = "QGSN"', 'LISTED = "QGSNP"'),
    ("confirm_runs.py", "exactly ninety percent is too little", '["one_tick"]) >= ONE_TICK', '["one_tick"]) > ONE_TICK'),
    ("confirm_runs.py", "exactly five dollars is too little", '["mid"]) >= PRICE', '["mid"]) > PRICE'),
    ("confirm_runs.py", "the volume does not matter", 'and int(r["shares"]) >= SHARES\n', "\n"),
    ("confirm_runs.py", "the time does not matter", 'and float(r["seconds"]) >= SECONDS\n', "\n"),
    ("maker.py", "orders take 20 milliseconds", "delay: int = 1_000_000", "delay: int = 20_000_000"),
    ("maker.py", "the position has another limit", "end: int = END, limit: int = LIMIT) -> dict", "end: int = END, limit: int = 10**8) -> dict"),
    ("confirm_runs.py", "the lock runs use the checked rules", "Sim(day, queue=queue, rule=rule,", 'Sim(day, queue=queue, rule="checked",'),
    ("confirm_runs.py", "the lock runs use the strict rule", "Sim(day, queue=queue, rule=rule,", 'Sim(day, queue=queue, rule="strict" if rule == "lock" else rule,'),
    ("confirm_runs.py", "the uniform guess is another one", "Sim(day, queue=queue, rule=rule,", 'Sim(day, queue="power2" if queue == "uniform" else queue, rule=rule,'),
    ("confirm_runs.py", "orders take 20 milliseconds", "delay=1_000_000)", "delay=20_000_000)"),
    ("confirm_runs.py", "the position has another limit", "limit=1_000)", "limit=10**8)"),
    ("confirm_runs.py", "the leaving maker stays", "maker.make(sim, how,", 'maker.make(sim, "stay" if how == "leave" else how,'),
    ("confirm_runs.py", "the later marks are the first one", "np.uint64(s * SEC)", "np.uint64(SEC)"),
    ("confirm_runs.py", "the later marks forget the side", 'np.where(f["side"] == 0, 1.0, -1.0)', 'np.ones(len(f))'),
    ("confirm_runs.py", "test symbols are picked", 'and r["authenticity"] == "P"\n', "\n"),
    ("confirm_runs.py", "units and notes are picked", 'and r["class"] in CLASSES\n', "\n"),
    ("confirm.py", "the bound of claim 2 is zero", 'Claim("leave_more", 0.02,', 'Claim("leave_more", 0.0,'),
    ("confirm.py", "the heap counts stocks alike", "pool[how] = m[0] / m[1] - m[2] / m[3]", "pool[how] = m[0] / m[1] - m[2] / m[1]"),
    ("confirm.py", "ten dollars is not left out", "if not 9.5 <=", "if 9.5 <="),
    ("report.py", "a new number is left out in silence", "    if more := leftover(r):\n", "    if False:\n"),
    ("report.py", "the verdict is worked out again", 'verdict = row["verdict"]', 'verdict = "confirmed" if float(row["p"]) < 0.05 else "not shown"'),
    ("report.py", "the makers are mixed up in ticks a day", 'more = "leaves" if leave > stay else "stays"', 'more = "stays" if leave > stay else "leaves"'),
    ("report.py", "the lock numbers are the checked ones", '        r = self.rows.get((name, rule))\n', '        r = self.rows.get((name, "checked"))\n'),
    ("report.py", "a rehearsal looks like the real thing", "    if seen:  # a rehearsal\n", "    if False:\n"),
    ("report.py", "every row is above the bounds", 'else "yes" if a > BOUND', 'else "yes" if a > 0 * BOUND'),
    ("ref/runsref.py", "the sample is not compared", "                        bad += 1\n", "                        bad += 0\n"),
    ("ref/makerref.py", "the last orders stay in the book", "            for o in work.values():\n", "            for o in ():\n"),
    ("maker.py", "the last orders stay in the book", "    for o in mine:\n        if o is not None:\n            o.cancel()\n", ""),
    ("ref/runsref.py", "with a tie anything goes", "        if not any(differs(theirs[k], v) for k, v in mine.items()):\n", "        if True:\n"),
    ("ref/runsref.py", "a level that is empty stays", "        if self.size[side][price] == 0:\n            del self.size[side][price]\n", ""),
    ("ref/runsref.py", "of two orders of ours the worse is served first", 'key=lambda o: -o.price if side == "B" else o.price', 'key=lambda o: o.price if side == "B" else -o.price'),
    ("ref/confirmref.py", "a mid from somewhere else is not noticed", "if any(float(r[\"mid\"]) != mid.get(s)", "if False and any(float(r[\"mid\"]) != mid.get(s)"),
    ("confirm.py", "the bound of claim 1 is zero", 'Claim("stay", 0.02,', 'Claim("stay", 0.0,'),
    ("confirm.py", "claim 2 looks the other way", 'Claim("leave_more", 0.02, 1,', 'Claim("leave_more", 0.02, -1,'),
    ("confirm.py", "stocks with few fills count", "LEAST_SHARES = 1_000", "LEAST_SHARES = 900"),
    ("confirm.py", "a day with few stocks counts", "LEAST_STOCKS = 30", "LEAST_STOCKS = 25"),
    ("confirm.py", "the lock runs need no fills", "for rule in RULES]\n    return all", 'for rule in RULES if rule == "checked"]\n    return all'),
    ("confirm.py", "the error has the wrong sign", 'stay = m("stay", "uniform", rule) - m("stay", "exact", rule)', 'stay = m("stay", "exact", rule) - m("stay", "uniform", rule)'),
    ("confirm.py", "claim 2 forgets the staying maker", 'leave_more": leave - stay,', 'leave_more": leave,'),
    ("confirm.py", "the lock numbers are the checked ones", 'stay = m("stay", "uniform", rule)', 'stay = m("stay", "uniform")'),
    ("confirm.py", "the end of the range is outside", "two[0] <= real <= two[1]", "two[0] <= real < two[0]"),
    ("confirm.py", "a day is its middle stock", "out[k] = sum(x) / len(x) if x else math.nan", "out[k] = sorted(x)[len(x) // 2] if x else math.nan"),
    ("confirm.py", "the median is the upper of two", "(x[(n - 1) // 2] + x[n // 2]) / 2", "x[n // 2]"),
    ("confirm.py", "the long queues are the short ones", "(order[:fifth], order[-fifth:])", "(order[-fifth:], order[:fifth])"),
    ("confirm.py", "the fifths are by the wrong number", 'key=lambda s: (per[s]["checked:ahead"], s)', 'key=lambda s: (per[s]["checked:stay"], s)'),
    ("confirm.py", "every day is a run", "test.verdicts(days, groups, a.least_runs)", "test.verdicts(days, [[i] for g in groups for i in g], a.least_runs)"),
    ("confirm.py", "a stock that is there twice is read", "            if run in stock:\n", "            if False:\n"),
    ("confirm.py", "a run that is missing is not noticed", "        if stock.keys() != plan:\n", "        if False:\n"),
    ("confirm.py", "a day that is missing is not noticed", "if gone := (set(names) - {d for d, _ in runs}) ^", "if gone := set() and"),
    ("ref/confirmref.py", "the second version does not count its differences", "            bad += 1\n            print(f\"{what}: {got}", "            print(f\"{what}: {got}"),
    ("ref/confirmref.py", "the second version forgets the lock rules", 'max(p[c, "checked"], p[c, "lock"])', 'p[c, "checked"]'),
    ("ref/confirmref.py", "the second version does not pick", "if want != set(tables[d]):", "if False:"),
    ("ref/ticksref.py", "the second look at the spreads sees nothing", "if abs(got - float(want)) > room:", "if False:"),
    ("registered_run.py", "any commit will do", "    registered_code(a.commit, a.repair)\n    record", "    record"),
    ("registered_run.py", "the tag does not matter", 'stdout.strip() != commit:\n', 'stdout.strip() == "":\n'),
    ("registered_run.py", "the manifests may be older than the plan", 'or git("merge-base", "--is-ancestor", commit, added[-1]).returncode', ""),
    ("registered_run.py", "only this script is looked at", 'SCRIPTS = ("m12/registered_run.py", "m11/registered_run.py", "m6/registered_run.py", "data/manifest.tsv")', 'SCRIPTS = ("m12/registered_run.py", "m6/registered_run.py", "data/manifest.tsv")'),
    ("registered_run.py", "the hash is not compared", ' or the.sha256(file) != k["sha256"]', ""),
    ("registered_run.py", "dropped days are used", '            if r["verdict"] == "drop":\n', "            if False:\n"),
    ("registered_run.py", "three runs are enough", "    if runs < the.LEAST_RUNS:", "    if runs < 3:"),
    ("registered_run.py", "a manifest may be uncommitted", "        if not committed(at):\n", "        if False:\n"),
    ("registered_run.py", "the days can be used twice", '    if the.ever_committed(f"{out}/started.json") or (ROOT / out).exists():', "    if False:"),
    ("registered_run.py", "nobody has to push", '    if not on_the_server(f"{at}/started.json"):', "    if False:"),
    ("registered_run.py", "the files are not looked at again", 'if kept_days(a.data) != record["days"] or', "if"),
    ("registered_run.py", "the tools may change", ' or the.tools() != record["tools"]', ""),
    ("registered_run.py", "a repair takes the place of the first results", 'at = f"{OUT}/repair_{a.repair}" if a.repair else OUT\n', "at = OUT\n"),
    ("registered_run.py", "nobody runs the sample", 'look_again(*slow, at=code, work=work, what="the makers of the sample again")', '""'),
    ("registered_run.py", "a repair needs no first start", "    first = first_start() if a.repair else a.commit\n", "    first = a.commit\n"),
    ("registered_run.py", "a repair needs no reason", ' and not could_not_end(record)', " and False"),
    ("registered_run.py", "the server is not asked", 'git("ls-remote", "--heads", "origin").stdout.splitlines()', 'git("for-each-ref", "refs/remotes", "--format=%(objectname)").stdout.splitlines()'),
    ("registered_run.py", "the differences are shown", 'f"{what} do not agree (', 'f"{p.stdout}{what} do not agree ('),
    ("registered_run.py", "a manifest may name any file", 'if r["file"] != names[r["day"]]:', "if False:"),
    ("registered_run.py", "the hashes of October do not matter", 'if old.get(r["file"], r["sha256"]) != r["sha256"]:', "if False:"),
    ("registered_run.py", "M6's days stay in the strict reading", "if d not in the.M6_DAYS]", "if d]"),
    ("registered_run.py", "a repair needs no words", '    if not committed(f"{OUT}/again.txt"):', "    if False:"),
    ("registered_run.py", "changed days are no reason", ' or record["days"] != listed()[0]', ""),
    ("registered_run.py", "changed tools are no reason", 'return record["tools"] != the.tools() or ', "return "),
    ("registered_run.py", "a record by hand can be run", 'if a.repair and first_record()["commit"] != record["registered_commit"]:', "if False:"),
    ("registered_run.py", "every second start is called unregistered", 'if record["commit"] == record["registered_commit"]:', "if False:"),
    ("registered_run.py", "nobody makes the page", '    page(here / "code", out, the.in_runs(list(files)))\n', ""),
    ("report.py", "a second start is not named", '    if record["commit"] == record["registered_commit"]:\n        return "**A second', '    if record["commit"] == record["registered_commit"]:\n        return "" and "**A second'),
    ("registered_run.py", "nobody says that the code is not registered", "    if a.repair:\n        agree = ", "    if False:\n        agree = "),
    ("report.py", "a repair looks like the registered run", 'if not record.get("repair"):', "if True:"),
    ("report.py", "a low average is called typical", "    if mean <= BOUND[k]:\n", "    if False:\n"),
    ("report.py", "the middle stock is always fine", "    if middle > BOUND[k]:\n", "    if True:\n"),
    ("registered_run.py", "the events stay", "            x.unlink()\n", "            pass\n"),
    ("registered_run.py", "the second version is not asked", 'agree += look_again(*ref, at=code, work=work, what=f"the numbers of {name} again")', 'agree += ""'),
    ("registered_run.py", "a rehearsal takes any file", "        if the.sha256(f) != known[f.name]:", "        if False:"),
]  # fmt: skip


def caught(bug) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in PARTS:
            if (ROOT / part).exists():
                skip = shutil.ignore_patterns("__pycache__", "phase*", "*.csv", "*.gz")
                shutil.copytree(ROOT / part, root / part, ignore=skip)
        p = root / "m12" / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))
        lib = root / ("x.dylib" if sys.platform == "darwin" else "x.so")
        env = os.environ | {"ITCHSIM": str(lib)}

        def run(*cmd):
            args = {"cwd": root, "capture_output": True, "text": True, "env": env, "timeout": 900}
            return subprocess.run([str(c) for c in cmd], check=False, **args)

        cc, books = ("c++", "-std=c++20", "-O1", "-Iinclude", "-Im12"), ("src/fast_book.cpp", "src/reference_book.cpp")
        for made in (run(*cc, "-shared", "-fPIC", "m12/api.cpp", "-o", lib),
                     run(*cc, "m12/itch_events.cpp", "src/source.cpp", "-lz", "-o", "itch-events"),
                     run(*cc, "m12/itch_ticks.cpp", "src/source.cpp", *books, "-lz", "-o", "itch-ticks"),
                     run(*cc, "m6/itch_slice.cpp", "src/source.cpp", "-lz", "-o", "itch-slice"),
                     run("git", "init", "-q"), run("git", "add", "-A")):  # fmt: skip
            if made.returncode:
                return False, "does not compile: " + made.stderr[-300:]
        tests = ["m12/test_registered_run.py"] if file == "registered_run.py" else ["m12/test_confirm.py"]
        r = run(sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests)
        last = [x for x in r.stdout.splitlines() if x.startswith("FAILED") or "passed" in x][:1]
        return r.returncode == 1, "".join(last)[:150] or r.stderr[-200:]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", nargs="*", default=[""])
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    bugs = [b for b in BUGS if any(x in b[0] + " " + b[1] for x in a.only)]
    for file, line in (("confirm.py", "LEAST_RUNS = 4\n"), ("registered_run.py", "WORKERS = 4\n")):
        noticed, how = caught((file, "", line, line))
        if noticed or "passed" not in how:
            print(f"the checks fail without a bug, so they say nothing: {how}")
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
