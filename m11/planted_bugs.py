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
    ("confirm.py", "the bound of A has the wrong sign", 'Claim("A_front", -SMALL, 1', 'Claim("A_front", SMALL, 1'),
    ("confirm.py", "W is tested in the wrong direction", 'Claim("W_own", 0.0, -1', 'Claim("W_own", 0.0, 1'),
    ("confirm.py", "the follower is tested against zero", 'Claim("W_follow", -SMALL, 1', 'Claim("W_follow", 0.0, -1'),
    ("confirm.py", "the follower's delay is forgotten", '("W_follow", 3, m9.MS)', '("W_follow", 3, 0)'),
    ("confirm.py", "the follower is the owner", '("W_follow", 3, m9.MS)', '("W_follow", 1, m9.MS)'),
    ("confirm.py", "the book before is used", "book_after=True", "book_after=False"),
    ("confirm.py", "heavy orders are counted", "& p.quiet & p.light", "& p.quiet"),
    ("confirm.py", "busy moments are counted", "& p.quiet & p.light", "& p.light"),
    ("confirm.py", "G is the sum", 'got[f"H_{k}"] - got[f"F_{k}"]', 'got[f"H_{k}"] + got[f"F_{k}"]'),
    ("confirm.py", "tables are changed in place", "{k: x.copy() for k, x in keep(path).items()}", "keep(path)"),
    ("confirm.py", "the lock rules are the checked ones", "m9.read_day(cancels, day, rebates, rule,", 'm9.read_day(cancels, day, rebates, "checked",'),
    ("confirm.py", "the standard deviation divides by n", "spread = a.std(ddof=1)", "spread = a.std()"),
    ("confirm.py", "one degree of freedom too many", "len(a) - 1)\n\n\ndef holm", "len(a))\n\n\ndef holm"),
    ("confirm.py", "both tails", "return (1 - inside) / 2", "return 1 - inside"),
    ("confirm.py", "odd degrees use the even formula", "if df % 2:", "if False:"),
    ("confirm.py", "Holm never relaxes", "(len(p) - i) * p[k]", "len(p) * p[k]"),
    ("confirm.py", "Holm forgets the smaller ones", "last = max(last, min(1.0, (len(p) - i) * p[k]))", "last = min(1.0, (len(p) - i) * p[k])"),
    ("confirm.py", "no correction at all", "(len(p) - i) * p[k]", "p[k]"),
    ("confirm.py", "a missing day is skipped", "whole = len(x) > 1 and all(map(math.isfinite, x))", "x = [v for v in x if math.isfinite(v)]; whole = len(x) > 1"),
    ("confirm.py", "the lock rules cannot overturn", 'if r["lock"]["p"] <= ALPHA', 'if r["lock"]["p"] <= 1'),
    ("confirm.py", "the size is judged against zero", 'Claim("", -SMALL, 1, "")', 'Claim("", 0.0, -1, "")'),
    ("confirm.py", "the 2019 rebates are always used", "m7.REBATES[a.rebates]", 'm7.REBATES["2019"]'),
    ("registered_run.py", "any address will do", r'r"https://osf\.io/[a-z0-9]{5}/?"', 'r".*"'),
    ("registered_run.py", "results are overwritten", 'if (results / "results.tsv").exists():', "if False:"),
    ("registered_run.py", "dropped days are used", 'for r in table if r["verdict"] == "keep"', "for r in table"),
    ("registered_run.py", "three days are enough", "LEAST_DAYS = 4", "LEAST_DAYS = 3"),
    ("registered_run.py", "an uncommitted manifest is accepted", 'stop(f"commit {at} first: the hashes come before the results")', "pass"),
    ("registered_run.py", "the hashes are not compared", '["sha256"] != r["sha256"]', '["sha256"] == ""'),
    ("registered_run.py", "other days are accepted", "!= DAYS:", "== []:"),
    ("registered_run.py", "the tag is not looked up", 'stop(f"the tag {TAG} is not in this repository")', "pass"),
]  # fmt: skip


def caught(bug) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in ("m7", "m9", "m10", "m11"):
            shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "results"))
        subprocess.run(["git", "init", "-q", root], check=True)
        p = root / "m11" / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))
        cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m11/test_confirm.py"]
        r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=False)
        return r.returncode == 1, "a test failed" if r.returncode == 1 else r.stdout[-300:]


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
