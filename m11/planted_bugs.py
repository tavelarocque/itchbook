#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in m11/confirm.py and m11/registered_run.py, one at a time, and check that a test notices each.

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
    ("confirm.py", "front and back are swapped", 'FRONT, BACK = "p0", "p4"', 'FRONT, BACK = "p4", "p0"'),
    ("confirm.py", "the bound of A is zero at the back", 'Claim("A_back", -SMALL, 1', 'Claim("A_back", 0.0, 1'),
    ("confirm.py", "the bound of A has the wrong sign", 'Claim("A_back", -SMALL, 1', 'Claim("A_back", SMALL, 1'),
    ("confirm.py", "the rebate is added again", 'got["W_x"] - rebate * got["fill_x"]', 'got["W_x"] + rebate * got["fill_x"]'),
    ("confirm.py", "every stock has the same rebate", 'rebates["nasdaq" if nasdaq[symbol] else "other"]', 'rebates["nasdaq"]'),
    ("confirm.py", "reported numbers are those of single days", "            means = run_means(x, runs)\n            middle", "            means = x\n            middle"),
    ("confirm.py", "reported numbers look like claims", '"", "", "not tested"', '"", "", "confirmed"'),
    ("confirm.py", "W is tested in the wrong direction", 'Claim("W_own", 0.0, -1', 'Claim("W_own", 0.0, 1'),
    ("confirm.py", "the follower's delay is forgotten", '("W_follow", 3, m9.MS)', '("W_follow", 3, 0)'),
    ("confirm.py", "the follower is the owner", '("W_follow", 3, m9.MS)', '("W_follow", 1, m9.MS)'),
    ("confirm.py", "the book before is used", "book_after=True", "book_after=False"),
    ("confirm.py", "heavy orders are counted", "& p.quiet & p.light &", "& p.quiet &"),
    ("confirm.py", "busy moments are counted", "& p.quiet & p.light &", "& p.light &"),
    ("confirm.py", "places with nobody behind are counted", ' & (p.book["ahead"] < 1)', ""),
    ("confirm.py", "the old steps are used", "m9.compare(p, cells(p), cases", "m9.compare(p, p.cell, cases"),
    ("confirm.py", "stock, side and half hour are forgotten", "        p.loose,\n", "        0 * p.loose,\n"),
    ("confirm.py", "place has the old steps", "np.searchsorted([0.25, 0.5, 0.75], ahead", "np.searchsorted([0.5], ahead"),
    ("confirm.py", "an exact quarter goes up", 'ahead, side="left")', 'ahead, side="right")'),
    ("confirm.py", "size has the old steps", "np.quantile(queue[usual], [0.25, 0.5, 0.75])", "np.quantile(queue[usual], [0.5])"),
    ("confirm.py", "withdrawals move the size steps", "np.quantile(queue[usual], ", "np.quantile(queue, "),
    ("confirm.py", "an exact fifth goes down", "/ 2 * 5 + 1e-9, 4)", "/ 2 * 5 - 1e-9, 4)"),
    ("confirm.py", "pace is forgotten", "np.searchsorted(np.quantile(pace[usual], m9.PACE), pace, side=\"left\")", "0 * p.loose"),
    ("confirm.py", "calm steps are open on the left", 'p.book["calm"], side="right")', 'p.book["calm"], side="left")'),
    ("confirm.py", "each rule has its own stocks", "for s in sorted(both)}", "for s in sorted(x)}"),
    ("confirm.py", "one stock is enough", "LEAST_STOCKS = 5", "LEAST_STOCKS = 1"),
    ("confirm.py", "tables are changed in place", "{k: x.copy() for k, x in keep(path).items()}", "keep(path)"),
    ("confirm.py", "ordinary orders are not chosen", "m9.table = partial(chosen_alike, neighbours=how == 3)", "m9.table = table"),
    ("confirm.py", "neighbours are compared with any order", "neighbours=how == 3)", "neighbours=False)"),
    ("confirm.py", "ordinary orders may be heavy", "ordinary[(light & (ahead + size < level))[ordinary]]", "ordinary[(ahead + size < level)[ordinary]]"),
    ("confirm.py", "ordinary orders may stand last", "ordinary[(light & (ahead + size < level))[ordinary]]", "ordinary[light[ordinary]]"),
    ("confirm.py", "neighbours of heavy orders are used", "near[light[near - 1]] if", "near if"),
    ("confirm.py", "light is asked of the neighbour", "near[light[near - 1]] if", "near[light[near]] if"),
    ("confirm.py", "the lock rules are the checked ones", "m9.read_day(cancels, day, rebates, rule,", 'm9.read_day(cancels, day, rebates, "checked",'),
    ("confirm.py", "the standard deviation divides by n", "spread = a.std(ddof=1)", "spread = a.std()"),
    ("confirm.py", "every day counts by itself", "    per = [[days[i] for i in run if math.isfinite(days[i])] for run in runs]", "    per = [[days[i]] for run in runs for i in run if math.isfinite(days[i])]"),
    ("confirm.py", "a run is its first day", "return [float(np.mean(x)) for x in per if x]", "return [float(x[0]) for x in per if x]"),
    ("confirm.py", "three runs are enough", "LEAST_RUNS = 4", "LEAST_RUNS = 3"),
    ("confirm.py", "one degree of freedom too many", "len(a) - 1)\n\n\ndef holm", "len(a))\n\n\ndef holm"),
    ("confirm.py", "both tails", "return (1 - inside) / 2", "return 1 - inside"),
    ("confirm.py", "odd degrees use the even formula", "if df % 2:", "if False:"),
    ("confirm.py", "Holm never relaxes", "(len(p) - i) * p[k]", "len(p) * p[k]"),
    ("confirm.py", "Holm forgets the smaller ones", "last = max(last, min(1.0, (len(p) - i) * p[k]))", "last = min(1.0, (len(p) - i) * p[k])"),
    ("confirm.py", "no correction at all", "(len(p) - i) * p[k]", "p[k]"),
    ("confirm.py", "a day without a number spoils its run", "for i in run if math.isfinite(days[i])]", "for i in run]"),
    ("confirm.py", "the lock rules cannot overturn", "holm([max(r[rule][\"p\"] for rule in RULES) for r in rows])", 'holm([r["checked"]["p"] for r in rows])'),
    ("confirm.py", "the lock rules may lack a day", 'if not all(r[rule]["whole"] for rule in RULES):', 'if not r["checked"]["whole"]:'),
    ("confirm.py", "size is cut in logarithms", 'np.rint(2 ** p.book["queue"])', 'p.book["queue"]'),
    ("confirm.py", "pace is cut in logarithms", 'np.rint(2 ** p.book["pace"] - 1)', 'p.book["pace"]'),
    ("confirm.py", "the 2019 rebates are always used", '"2019" if day < CUT else "2026"', '"2019"'),
    ("confirm.py", "2021 has the rebates of 2026", 'CUT = "20220601"', 'CUT = "20210101"'),
    ("confirm.py", "it shows the numbers first", "if not a.quiet:", "if True:"),
    ("registered_run.py", "any address will do", r'r"https://osf\.io/[a-z0-9]{5}/?"', 'r".*"'),
    ("registered_run.py", "results are overwritten", 'if (out / "results.tsv").exists() or ever_committed(f"{at}/results.tsv"):', "if False:"),
    ("registered_run.py", "deleted results are forgotten", ' or ever_committed(f"{at}/results.tsv")', ""),
    ("registered_run.py", "a second start is allowed", 'if ever_committed(f"{out}/started.json") or (ROOT / out).exists():', "if False:"),
    ("registered_run.py", "a deleted start is forgotten", 'ever_committed(f"{out}/started.json") or ', ""),
    ("registered_run.py", "the start need not be committed", 'if not committed(f"{at}/started.json"):', "if False:"),
    ("registered_run.py", "dropped days are used", '            if r["verdict"] == "keep":', "            if True:"),
    ("registered_run.py", "three runs of days are enough", "LEAST_RUNS = 4", "LEAST_RUNS = 3"),
    ("registered_run.py", "an uncommitted manifest is accepted", "        if not committed(at):", "        if False:"),
    ("registered_run.py", "git is asked what changed", "return p.returncode == 0 and (ROOT / at).exists() and p.stdout == (ROOT / at).read_bytes()", 'return p.returncode == 0 and not git("diff", "--name-only", "HEAD", "--", at).stdout'),
    ("registered_run.py", "the hashes are not compared", 'f["sha256"] != r["sha256"] or ', ""),
    ("registered_run.py", "the verdicts are not compared", ' or f["verdict"] not in ("look", r["verdict"])', ""),
    ("registered_run.py", "other days are accepted", 'if [r["day"] for r in table] != days:', "if False:"),
    ("registered_run.py", "the cut of the check is not compared", 'if r.get("cut", cut) != cut:', "if False:"),
    ("registered_run.py", "one day can count twice", 'if len({k["cut"] for k in kept}) < len(kept):', "if False:"),
    ("registered_run.py", "the days may change after the start", 'if kept_days(a) != record["days"] or ', "if "),
    ("registered_run.py", "the tools may change after the start", ' or tools() != record["tools"]', ""),
    ("registered_run.py", "the tag is not looked up", ".stdout.strip() != commit:", '.stdout.strip() == "":'),
    ("registered_run.py", "the plan may be as old as the days", " or commit == added[-1]", ""),
    ("registered_run.py", "only M6's manifest has to be younger", "for at in (M6_MANIFEST, MANIFEST) if before_the_days", "for at in (M6_MANIFEST,) if before_the_days"),
    ("registered_run.py", "only the new manifest has to be younger", "for at in (M6_MANIFEST, MANIFEST) if before_the_days", "for at in (MANIFEST,) if before_the_days"),
    ("registered_run.py", "META is read in 2021", 'SYMBOLS if day >= RENAMED else SYMBOLS.replace("META", "FB")', "SYMBOLS"),
    ("registered_run.py", "the days have no runs", 'return "/".join(",".join(x) for m in MONTHS', 'return ",".join(",".join(x) for m in MONTHS'),
    ("registered_run.py", "the half day is used", '    "20251208": "S120825', '    "20251128": "S112825-v50.txt.gz",\n    "20251208": "S120825'),
    ("registered_run.py", "another file is accepted", 'not in ("-", r["sha256"]):', 'not in ("-", known.get(r["file"], "-")):'),
    ("registered_run.py", "the days can be checked twice", "    if (ROOT / MANIFEST).exists():", "    if False:"),
    ("registered_run.py", "files are fetched before the registration", "    address(a.registered)\n    registered_code(a.commit, 0, before_the_days=False)", "    pass"),
    ("registered_run.py", "prices go to the wrong check", 'if x.split("=")[0] in a.files] for g in given)', "] for g in given)"),
    ("registered_run.py", "the plan may be younger than the days", ' or git("merge-base", "--is-ancestor", commit, added[-1]).returncode:', ":"),
    ("registered_run.py", "the script may differ", "if script and mine.stdout != Path(__file__).read_bytes():", "if False:"),
    ("registered_run.py", "broken attempts need no reason", "if before != said or", "if"),
    ("registered_run.py", "reasons can be given beforehand", "if before != said or", "if before > said or"),
    ("registered_run.py", "the record may change after the push", 'git("log", "-1", "--format=%H", "--", at)', 'git("log", "--reverse", "--diff-filter=A", "--format=%H", "--", at)'),
    ("registered_run.py", "the start need not be pushed", 'if not pushed(f"{at}/started.json"):', "if False:"),
    ("registered_run.py", "another registration is accepted", "if (ROOT / MANIFEST).exists() and f", "if False and f"),
    ("registered_run.py", "a hash can be replaced", 'os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"', 'os.environ.pop("GIT_NO_REPLACE_OBJECTS", None)'),
    ("registered_run.py", "the shell's flags are used", "# Flags and paths from the author's shell could change what is built.\n    env = {k: v for k, v in os.environ.items() if k in KEPT}", "env = {k: v for k, v in os.environ.items() if not k.startswith(\"PYTHON\")}"),
    ("registered_run.py", "a repair needs results even if there are none", ' and not could_not_end(record, days)', ""),
    ("registered_run.py", "the reason need not be committed", "for x in (log, reasons) if", "for x in (log,) if"),
    ("registered_run.py", "attempts need not be committed", "for x in (log, reasons) if", "for x in (reasons,) if"),
    ("registered_run.py", "a repair needs no first results", 'if not committed(f"{OUT}/results.tsv") and not could_not_end(record, days):', "if False:"),
    ("registered_run.py", "a repair needs no first start", "first = first_start(days) if a.repair else a.commit", "first = a.commit"),
    ("registered_run.py", "a repair needs no words", '    if not committed(f"{OUT}/again.txt"):', "    if False:"),
    ("registered_run.py", "changed days are no reason", ' or record["days"] != days', ""),
    ("registered_run.py", "changed tools are no reason", 'return record["tools"] != tools() or ', "return "),
    ("registered_run.py", "a record by hand can be run", 'if a.repair and first_record()["commit"] != record["registered_commit"]:', "if False:"),
    ("registered_run.py", "every second start is called unregistered", 'if record["commit"] == record["registered_commit"]:', "if False:"),
    ("registered_run.py", "a dropped day stops everybody", 'if r["verdict"] == "keep" and known.get(', "if known.get("),
    ("registered_run.py", "the first start may name another commit", '    registered_code(record["commit"], 0, script=False)\n', ""),
    ("registered_run.py", "the server is not asked", 'git("ls-remote", "--heads", "origin").stdout.splitlines()', 'git("for-each-ref", "refs/remotes", "--format=%(objectname)").stdout.splitlines()'),
    ("registered_run.py", "a manifest may name any file", 'if r["file"] != names[r["day"]]:', "if False:"),
    ("registered_run.py", "a disagreement is printed", 'f"{what} does not agree{', 'f"{p.stdout}{what} does not agree{'),
    ("registered_run.py", "nobody says that the code is not registered", "    if a.repair:\n        agree = ", "    if False:\n        agree = "),
    ("registered_run.py", "a rehearsal may use the new days", "if {c.stat().st_size for c in cuts.values()} & {c.stat().st_size for c in new if c.exists()}:", "if False:"),
    ("ref/cancelsref.py", "a difference is not counted", "            total += bad\n", ""),
    ("ref/cancelsref.py", "the quiet stock is not taken from the table", "            if name == quiet:\n                rows_of(", "            if False:\n                rows_of("),
    ("ref/cancelsref.py", "the fills keep their old rows", 'g.write(f"{new[int(i)]}\\t{rest}")', "g.write(line)"),
    ("ref/cancelsref.py", "a missing stock is not noticed", "if missing := set(symbols) - set(where):", "if missing := set():"),
    ("ref/cancelsref.py", "a stock without orders is taken", "[s for s in symbols if early[where[s]] >= ENOUGH]", "symbols"),
    ("confirm.py", "the middle stock is the average", 'np.median(x) if what == "middle" else np.mean(x)', "np.mean(x)"),
    ("confirm.py", "the funds are among the companies", ' if what != "companies" or s not in FUNDS}', "}"),
    ("confirm.py", "the bound itself is on the claimed side", "c.sign * (v - c.bound) > 0 for", "c.sign * (v - c.bound) >= 0 for"),
    ("confirm.py", "the part ignores the direction", "c.sign * (v - c.bound) > 0 for", "(v - c.bound) > 0 for"),
]  # fmt: skip


def caught(bug) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in ("m6", "m7", "m8", "m9", "m10", "m11", "tools/itchref", "include", "src"):
            shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "results"))
        (root / "data").mkdir()
        shutil.copy(ROOT / "data" / "manifest.tsv", root / "data")
        subprocess.run(["git", "init", "-q", root], check=True)
        p = root / "m11" / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))
        cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m11/test_confirm.py"]
        r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=False)
        first = next((x for x in r.stdout.splitlines() if x.startswith("FAILED")), r.stdout[-300:])
        return r.returncode == 1, first[:120]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    bugs = [b for b in BUGS if a.only in b[0] + " " + b[1]]
    healthy, how = caught(("confirm.py", "none", "ALPHA = 0.05", "ALPHA = 0.05"))
    if healthy or how.count("passed") != 1:
        print("the tests fail without a bug, so they say nothing", how)
        return 1
    with ThreadPoolExecutor(a.jobs) as pool:
        n = 0
        for (file, name, *_), (ok, how) in zip(bugs, pool.map(caught, bugs), strict=True):
            print(f"{'caught' if ok else 'MISSED'}\t{file}\t{name}\t{how}", flush=True)
            n += ok
    print(f"{n} of {len(bugs)} caught")
    return int(n != len(bugs))


if __name__ == "__main__":
    sys.exit(main())
