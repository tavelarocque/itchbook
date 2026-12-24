#!/usr/bin/env python3
"""Checks for m6/registered_run.py: no stage may start before its time, and the days can be used only once.

    runref.py

Works in a throwaway repository in which every program is a stand-in, so
nothing is simulated and no real file is read. The "server" is a folder.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
M6 = Path(__file__).resolve().parents[1]

CHECK = """import json, pathlib, sys
a = dict(zip(sys.argv[1::2], sys.argv[2::2]))
day, out, text = a["--day"], pathlib.Path(a["--dir"]), pathlib.Path(a["--file"]).read_text()
v = text.split()[0]
rules = {"gzip": ["drop" if v == "damaged" else "pass", ""], "halt": [{"damaged": "pass"}.get(v, v), ""]}
verdict = {"pass": "keep", "damaged": "drop"}.get(v, v)
size = pathlib.Path(a["--file"]).stat().st_size
f = {"day": day, "file": pathlib.Path(a["--file"]).name, "bytes": size, "sha256": day, "rules": rules}
(out / f"check_{day}.json").write_text(json.dumps(f | {"verdict": verdict}))
sys.exit({"keep": 0, "look": 3, "drop": 4}[verdict])
"""
LOG = """import pathlib, sys
with open(pathlib.Path(__file__).resolve().parents[LEVEL] / "calls.txt", "a") as f:
    f.write(" ".join(sys.argv[:1] + sys.argv[1:]) + "\\n")
"""
DAYS = ["20251216", "20251217", "20251218", "20260515", "20260518"]
OSF = "https://osf.io/abcde"


class Place:
    """A repository with the tag, stand-in programs, and a folder that acts as the server."""

    def __init__(self, t: Path, contents=("pass",) * 5) -> None:
        self.root, self.server, self.data = t / "repo", t / "server", t / "data"
        for d in ("m6/ref", "include", "src", "docs/src", "results", "tools", "build"):
            (self.root / d).mkdir(parents=True)
        self.server.mkdir()
        (self.root / "m6" / "registered_run.py").write_text((M6 / "registered_run.py").read_text())
        (self.root / "m6" / "check_day.py").write_text(CHECK)
        for name in ("run_day.py", "analyse.py", "report.py", "ref/analyseref.py"):
            end = "print('NUMBERS')\n" if name == "analyse.py" else ""
            level = "2" if "/" in name else "1"
            (self.root / "m6" / name).write_text(LOG.replace("LEVEL", level) + end)
        for name in ("numpy.py", "matplotlib.py"):
            (self.root / "m6" / name).write_text("")
        (self.root / "include" / "a.hpp").write_text("// a\n")
        # cmake is not needed: the stand-in build folder has a Makefile-like answer for it.
        (t / "bin").mkdir()
        fake = t / "bin" / "cmake"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        self.path = str(t / "bin")
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"], ["tag", "m6-prereg-freeze-v2"]):
            self.git(*args)
        names = ["S121625-v50.txt.gz", "S121725-v50.txt.gz", "S121825-v50.txt.gz", "itch50_05_15.gz", "itch50_05_18.gz"]
        for n, c in zip(names, contents, strict=True):
            (self.server / n).write_text(c + " " + "x" * 5000)
        self.names = names

    def git(self, *args) -> None:
        who = ["-c", "user.name=x", "-c", "user.email=x@x", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        subprocess.run(["git", "-C", str(self.root), *who, *args], check=True, capture_output=True)

    def __call__(self, stage: str, *args) -> str:
        """What the stage says when it stops, or "" when it does not."""
        cmd = [sys.executable, self.root / "m6" / "registered_run.py", stage, "--data", self.data]
        cmd += ["--server", self.server.as_uri() + "/", *args]
        env = {"PATH": f"{self.path}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}
        p = subprocess.run(list(map(str, cmd)), capture_output=True, text=True, env=env, check=False)
        if p.returncode and "stopped: " not in p.stderr:
            return "CRASH " + p.stderr[-600:]
        return p.stderr.strip() if p.returncode else ""

    def checked(self, *more, leave=()) -> str:
        return self("check", *(x for d in DAYS if d not in leave for x in ("--spy-close", f"{d}=1")), *more)

    def calls(self) -> list[str]:
        f = self.root / "calls.txt"
        return [Path(x.split()[0]).name for x in f.read_text().splitlines()] if f.exists() else []


def expect(ok: list, name: str, said: str, want: str) -> None:
    if (want not in said or said.startswith("CRASH")) if want else said:
        print(f"  {name}: expected {want or 'no stop'!r}, got {said or 'no stop'!r}")
        ok[0] = False


def in_order() -> bool:
    ok = [True]
    with tempfile.TemporaryDirectory() as t:
        p = Place(Path(t).resolve())
        expect(ok, "check before fetch", p.checked(), "run fetch first")
        expect(ok, "run before check", p("run"), "run check first")
        expect(ok, "fetch without a registration", p("fetch"), "It comes before the data")
        expect(ok, "a wrong address", p("fetch", "--registered", "https://osf.io/"), "It comes before the data")
        if p.data.exists():
            print("  something was fetched too early")
            ok[0] = False
        # Half a file is already there, as after a lost connection.
        p.data.mkdir()
        (p.data / p.names[0]).write_text((p.server / p.names[0]).read_text()[:700])
        expect(ok, "fetch", p("fetch", "--registered", OSF), "")
        if any((p.data / n).read_text() != (p.server / n).read_text() for n in p.names):
            print("  a fetched file differs")
            ok[0] = False
        expect(ok, "a close is missing", p.checked(leave=DAYS[:1]), "no --spy-close for 20251216")
        expect(ok, "a decision with no question", p.checked("--decide", f"{DAYS[0]}=drop:no"), "nothing to decide")
        expect(ok, "check", p.checked(), "")
        expect(ok, "check again", p.checked(), "exists already")
        expect(ok, "run before the commit", p("run"), "commit m6/manifest.tsv first")
        p.git("add", "m6/manifest.tsv")
        expect(ok, "run before the commit, staged", p("run"), "commit m6/manifest.tsv first")
        p.git("commit", "-qm", "manifest")
        header = p.root / "include" / "a.hpp"
        header.write_text("// b\n")
        expect(ok, "changed code", p("run"), "include/a.hpp")
        p.git("commit", "-qam", "changed")
        expect(ok, "changed code, committed", p("run"), "include/a.hpp")
        header.write_text("// a\n")
        p.git("commit", "-qam", "back")
        (p.root / "include" / "b.hpp").write_text("")
        expect(ok, "a new header", p("run"), "include/b.hpp")
        (p.root / "include" / "b.hpp").unlink()
        if p.calls():
            print(f"  ran too early: {p.calls()}")
            ok[0] = False
        expect(ok, "run", p("run"), "")
        if p.calls() != ["run_day.py"] * 5 + ["analyseref.py", "analyse.py", "report.py"]:
            print(f"  the calls: {p.calls()}")
            ok[0] = False
        results = p.root / "m6" / "results" / "test_days"
        if (results / "results.tsv").read_text() != "NUMBERS\n" or len(list(results.glob("check_*.json"))) != 5:
            print("  the results folder")
            ok[0] = False
        log = (p.root / "calls.txt").read_text()
        if log.count("--rebates 2026") != 2 or "--exploratory" in log or ",META," not in log or ",FB," in log:
            print(f"  the arguments:\n{log}")
            ok[0] = False
        expect(ok, "run again", p("run"), "used once")
    return ok[0]


def decisions() -> bool:
    ok = [True]
    with tempfile.TemporaryDirectory() as t:
        p = Place(Path(t).resolve(), ("pass", "look", "pass", "drop", "pass"))
        expect(ok, "fetch", p("fetch", "--registered", OSF), "")
        expect(ok, "an open question", p.checked(), "a person must decide about 20251217")
        expect(ok, "no reason", p.checked("--decide", "20251217=keep:"), "and the reason")
        expect(ok, "decided", p.checked("--decide", "20251217=keep:a late halt"), "")
        text = (p.root / "m6" / "manifest.tsv").read_text()
        if "\tkeep\ta late halt\n" not in text or OSF not in text or "m6-prereg-freeze-v2" not in text:
            print(f"  the manifest:\n{text}")
            ok[0] = False
        p.git("add", ".")
        p.git("commit", "-qm", "manifest")
        expect(ok, "four days", p("run"), "")
        if p.calls().count("run_day.py") != 4 or "20260515" in (p.root / "calls.txt").read_text().split("report.py")[0]:
            print("  the dropped day was used")
            ok[0] = False
    with tempfile.TemporaryDirectory() as t:
        p = Place(Path(t).resolve(), ("damaged", "drop", "pass", "pass", "pass"))
        expect(ok, "fetch", p("fetch", "--registered", OSF), "")
        expect(ok, "a damaged file", p.checked(), "fetch it again")
        expect(ok, "damaged twice", p.checked("--decide", "20251216=drop:damaged twice"), "")
        p.git("add", ".")
        p.git("commit", "-qm", "manifest")
        expect(ok, "three days", p("run"), "no verdict with fewer than 4")
        check = p.data / "m6_test_days" / "check_20251218.json"
        check.write_text(json.dumps(json.loads(check.read_text()) | {"sha256": "other"}))
        expect(ok, "another file was checked", p("run"), "the check and the manifest differ")
        if p.calls():
            print(f"  ran with too few days: {p.calls()}")
            ok[0] = False
    return ok[0]


def main() -> int:
    failed = 0
    for name, check in (("stages in order", in_order), ("decisions", decisions)):
        ok = check()
        failed += not ok
        print(f"{name}: {'MATCH' if ok else 'FAIL'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
