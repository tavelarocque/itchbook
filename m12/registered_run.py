#!/usr/bin/env python3
"""The registered run of docs/src/m12_registration.md, one step at a time.

    registered_run.py start --registered https://osf.io/XXXXX --commit FULL_HASH
    git add m12/results && git commit && git push
    registered_run.py run
    registered_run.py rehearse --work DIR        two old days, nothing is written to the repository

M6 and M11 fetch and check the thirteen files, and commit a manifest each with
their hashes. This script never downloads anything. It reads the whole files.

`start` checks that the registration, the code and the files fit together and
writes down what will be used: the commit, the tools and the hash of every file.
`run` wants that record committed and pushed, so the time of the run is on
somebody else's server. It takes the code out of the registered commit into a new
folder, builds it there, and shows no number until the second version has found
the same ones. Every attempt is counted, and after one that broke off a line in
again.txt has to say why before the next.

`start --repair N --commit HASH` is for a bug found after the run, or for a run
that could not end. It wants the record of the first start on the server, a line
in again.txt, and first results, an attempt that broke off, or tools or lists of
days that changed. It says what it is, and writes beside the first results, never
over them.

When a second version does not agree, only the name of the check and the number
of differences are shown. The differences themselves could give the results away
before the code is repaired. They go to a file, and its hash is shown.

No program can stop somebody who deletes files, moves the tag before the days
are committed, or uses a second copy of the repository. The records on the server
are what makes that visible.

The parts that have nothing to do with M12 are M11's.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "m12-prereg-freeze-v1"
OUT = "m12/results/test_days"
SCRIPTS = ("m12/registered_run.py", "m11/registered_run.py", "m6/registered_run.py", "data/manifest.tsv")
OLD_FILES = {"20191230": "12302019.NASDAQ_ITCH50.gz", "20200130": "01302020.NASDAQ_ITCH50.gz"}
WORKERS = 4
STRICT = "without_m6.tsv"  # both claims on the days that are not M6's, reported and not tested


def load(m: str):
    spec = importlib.util.spec_from_file_location(f"m12_{m}_run", ROOT / m / "registered_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


the = load("m11")
stop, git, committed = the.stop, the.git, the.committed


def registered_code(commit: str, repair: int, scripts: bool = True) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", commit or "") or git("cat-file", "-e", f"{commit}^{{commit}}").returncode:
        stop("give --commit with the full hash of the registered commit")
    if not repair:
        if git("rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}").stdout.strip() != commit:
            stop(f"the tag {TAG} is not at {commit}")
        for at in (the.M6_MANIFEST, the.MANIFEST):
            added = git("log", "--diff-filter=A", "--format=%H", "--", at).stdout.split()
            if not added or commit == added[-1] or git("merge-base", "--is-ancestor", commit, added[-1]).returncode:
                stop(f"the registered commit has to come before {at}")
    for at in SCRIPTS if scripts else ():
        there = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{at}"], capture_output=True, check=False)
        if there.stdout != (ROOT / at).read_bytes():
            stop(f"{at} is not the one in the registered commit")


def on_the_server(at: str) -> bool:
    """The last commit that touched the file is part of a branch of origin, and origin itself says so."""
    last = git("log", "-1", "--format=%H", "--", at).stdout.strip()
    heads = [x.split()[0] for x in git("ls-remote", "--heads", "origin").stdout.splitlines()]
    return bool(last) and any(git("merge-base", "--is-ancestor", last, h).returncode == 0 for h in heads)


def first_record() -> dict:
    """What the first start wrote down. There is no repair of something that was never begun."""
    at = f"{OUT}/started.json"
    if not committed(at) or not on_the_server(at):
        stop(f"a repair needs {at} of the first start, committed and pushed")
    record = json.loads((ROOT / at).read_text())
    if git("rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}").stdout.strip() != record["commit"]:
        stop(f"{at} does not name the commit of the tag {TAG}")
    registered_code(record["commit"], 0, scripts=False)
    return record


def could_not_end(record: dict) -> bool:
    """A repair without first results is for a run that broke off, or that cannot begin because something changed."""
    log = ROOT / OUT / "attempts.txt"
    if log.exists() and log.read_text().strip() and committed(f"{OUT}/attempts.txt"):
        return True
    return record["tools"] != the.tools() or record["days"] != listed()[0]


def first_start() -> str:
    """The registered commit, if there is a reason for a repair."""
    record = first_record()
    if not committed(f"{OUT}/again.txt"):
        stop(f"a repair needs its reason in {OUT}/again.txt, one line, committed")
    if not committed(f"{OUT}/results.tsv") and not could_not_end(record):
        stop(
            "a repair needs the first results in the repository. Without them it needs an attempt that broke off, or "
            "tools or lists of days that changed"
        )
    return record["commit"]


def changes(at: str) -> int:
    return len(git("log", "--format=%H", "--", at).stdout.split())


def listed() -> tuple[list[dict[str, str]], list[str], dict[str, int]]:
    """The days that M6's rules kept, those that they dropped, and the lengths, as the two manifests say."""
    kept, dropped, lengths, names = [], [], {}, {**load("m6").FILES, **the.FILES}
    old = {r["file"]: r["sha256"] for r in the.read_table(ROOT / "data" / "manifest.tsv")}
    for at, days in ((the.M6_MANIFEST, the.M6_DAYS), (the.MANIFEST, list(the.FILES))):
        if not (ROOT / at).exists():
            stop(f"{at} is not there: M6 and M11 fetch and check the files first")
        if not committed(at):
            stop(f"commit {at} first: the hashes come before the results")
        table = the.read_table(ROOT / at)
        if [r["day"] for r in table] != days:
            stop(f"{at} does not hold the registered days")
        for r in table:
            if r["verdict"] not in ("keep", "drop"):
                stop(f"{r['day']}: {at} says neither keep nor drop")
            if r["file"] != names[r["day"]]:
                stop(f"{r['day']}: {at} names another file than the plan")
            if r["verdict"] == "drop":
                dropped.append(r["day"])
                continue
            if old.get(r["file"], r["sha256"]) != r["sha256"]:
                stop(f"{r['day']}: {at} has another hash than in October 2026, so fetch the file again")
            kept.append({"day": r["day"], "file": r["file"], "sha256": r["sha256"]})
            lengths[r["day"]] = int(r["bytes"])
    return sorted(kept, key=lambda k: k["day"]), sorted(dropped), lengths


def kept_days(data: Path) -> list[dict[str, str]]:
    """The days that are used, after a look at every byte of their files."""
    kept, _, lengths = listed()
    for k in kept:
        file = data / k["file"]
        if not file.exists() or file.stat().st_size != lengths[k["day"]] or the.sha256(file) != k["sha256"]:
            stop(f"{file} is not the file that was checked")
    runs = len(the.in_runs([k["day"] for k in kept]).split("/"))
    if runs < the.LEAST_RUNS:
        stop(f"{runs} runs of days are left. The registration allows no verdict with fewer than {the.LEAST_RUNS}")
    if len({k["sha256"] for k in kept}) < len(kept):
        stop("two days have the same file")
    return kept


def start(a: argparse.Namespace) -> int:
    the.address(a.registered)
    out = f"{OUT}/repair_{a.repair}" if a.repair else OUT
    if the.ever_committed(f"{out}/started.json") or (ROOT / out).exists():
        stop(f"{out} was used before: the days are used once")
    first = first_start() if a.repair else a.commit
    registered_code(a.commit, a.repair)
    record = {"registered": a.registered, "commit": a.commit, "registered_commit": first, "repair": a.repair}
    record |= {"days": kept_days(a.data), "dropped": listed()[1], "tools": the.tools()}
    record["commits_of_the_manifests"] = {at: changes(at) for at in (the.M6_MANIFEST, the.MANIFEST)}
    (ROOT / out).mkdir(parents=True)
    (ROOT / out / "started.json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {out}/started.json. Commit it, push it, and then: registered_run.py run")
    return 0


def look_again(*cmd, at: Path, work: Path, what: str) -> str:
    """Run a second version. If it does not agree, say that and how often, and not where."""
    began = time.monotonic()
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "CXX", "DEVELOPER_DIR", "SDKROOT")}
    p = subprocess.run([str(c) for c in cmd], cwd=at, env=env, capture_output=True, text=True, check=False)
    if p.returncode:
        file = work / f"{what.replace(' ', '_')}.txt"
        file.write_text(p.stdout + p.stderr)
        n = re.findall(r"(\d+) differences", p.stdout)
        stop(
            f"{what} do not agree ({n[-1] if n else 'an unknown number of'} differences). They could give the results "
            f"away, so they are in {file} and not here. SHA-256 {hashlib.sha256(file.read_bytes()).hexdigest()}"
        )
    print(f"  {what}: {time.monotonic() - began:.0f} s", flush=True)
    return p.stdout


def without_m6(runs: str) -> str:
    """The strict reading of M6's plan leaves its five days to M6 alone."""
    left = [[d for d in g.split(",") if d not in the.M6_DAYS] for g in runs.split("/")]
    return "/".join(",".join(g) for g in left if g)


def compute(code: Path, work: Path, files: dict[str, Path], runs: str, least_runs: int) -> tuple[Path, str]:
    """Pick, simulate, compute and compare. Shows nothing of the results."""
    build, python, call = work / "build" / "m12", [sys.executable, "-B"], the.call
    call("cmake", "-S", "m12", "-B", build, "-DCMAKE_BUILD_TYPE=Release", at=code, what="configuring")
    call("cmake", "--build", build, at=code, what="building")
    # The simulator looks for its library in build/m12 beside the code.
    (code / "build").mkdir()
    (code / "build" / "m12").symlink_to(build)
    ticks, parts, slow_runs, empty = work / "ticks", [], [], []
    ticks.mkdir()
    for d, file in files.items():
        print(d, flush=True)
        (ticks / f"ticks_{d}.tsv").write_text(call(build / "itch-ticks", file, at=code, what="the spreads"))
        picked = call(*python, "m12/confirm_runs.py", "pick", ticks / f"ticks_{d}.tsv", at=code, what="the stocks")
        symbols = [s for s in picked.strip().split(",") if s]
        if not symbols:
            print("  the rule finds no stock, so this day has no number")
            empty.append(d)
            continue
        part, events = work / f"runs_{d}.tsv", work / "events" / d
        parts.append(part)
        call(build / "itch-events", "--symbols", ",".join(symbols), "--out", events, file, at=code, what="the events")
        if len(list(events.glob("*.ev"))) != len(symbols):
            stop(f"{d}: {len(symbols)} stocks and another number of files")
        again = (*python, "m12/ref/ticksref.py", ticks / f"ticks_{d}.tsv", events)
        look_again(*again, at=code, work=work, what="the spreads again")
        args = ["--events", work / "events", "--ticks", ticks, "--days", d, "--out", part, "--workers", WORKERS]
        call(*python, "m12/confirm_runs.py", "run", *args, at=code, what="the makers")
        # A few stocks of the day again, with the slow makers on the slow exchange and from the messages themselves.
        ref = (*python, "m12/ref/runsref.py", part, "--day", d)
        slow = [*ref, "--raw", file, "--slicer", build / "itch-slice", "--workers", WORKERS]
        slow_runs.append(d + "\t" + look_again(*slow, at=code, work=work, what="the makers of the sample again"))
        for x in events.glob("*.ev"):  # several gigabytes a day
            x.unlink()
    table, fresh = work / "runs.tsv", work / "results.tsv"
    texts = [p.read_text().split("\n", 1) for p in parts]
    if not texts:
        stop("the rule finds no stock on any day")
    if len({head for head, _ in texts}) != 1:
        stop("the days have different tables")
    table.write_text(texts[0][0] + "\n" + "".join(body for _, body in texts))
    agree = ""
    for days, to, name in ((runs, fresh, "the claims"), (without_m6(runs), work / STRICT, "the claims without M6")):
        if not days:
            continue
        these = [table, "--days", days, "--least-runs", least_runs]
        none = ",".join(d for d in empty if d in re.split("[,/]", days))
        call(*python, "m12/confirm.py", *these, "--empty", none, "--tsv", to, "--quiet", at=code, what=name)
        ref = (*python, "m12/ref/confirmref.py", *these, "--against", to, "--ticks", ticks)
        agree += look_again(*ref, at=code, work=work, what=f"the numbers of {name} again")
    return fresh, agree + "".join(slow_runs)


def second_start(record: dict) -> str:
    if record["commit"] == record["registered_commit"]:
        return f"A second start with the registered code. {OUT}/again.txt says why"
    return f"NOT the registered code, which is {record['registered_commit']}. {OUT}/again.txt says why"


def page(code: Path, out: Path, runs: str) -> None:
    """The page with the results, made by the code that was taken out of the commit."""
    these = [out / "results.tsv", "--days", runs, "--ticks", out, "--out", out / "report.md"]
    these += ["--strict", out / STRICT] if (out / STRICT).exists() else []
    the.call(sys.executable, "-B", "m12/report.py", *these, at=code, what="the page")


def run(a: argparse.Namespace) -> int:
    at = f"{OUT}/repair_{a.repair}" if a.repair else OUT
    out = ROOT / at
    if (out / "results.tsv").exists() or the.ever_committed(f"{at}/results.tsv"):
        stop(f"{at}/results.tsv exists: the days are used once")
    if not (out / "started.json").exists():
        stop("run `start` first")
    if not committed(f"{at}/started.json"):
        stop(f"commit and push {at}/started.json first")
    if not on_the_server(f"{at}/started.json"):
        stop(f"push the commit with {at}/started.json first. If it was pushed, git fetch gets what others added")
    record = json.loads((out / "started.json").read_text())
    registered_code(record["commit"], a.repair)
    if a.repair and first_record()["commit"] != record["registered_commit"]:
        stop(f"{at}/started.json names another registered commit than the first start")
    if kept_days(a.data) != record["days"] or the.tools() != record["tools"]:
        stop(
            "the days or the tools are not the ones that were written down at the start. If it has to stay so, say why "
            f"in {OUT}/again.txt, commit it, and use start --repair"
        )
    work = a.work / (f"repair_{a.repair}" if a.repair else "run")
    here = work / f"attempt_{the.attempt(out)}"
    if here.exists():
        stop(f"{here} exists")
    the.take_out(record["commit"], here / "code")
    files = {r["day"]: a.data / r["file"] for r in record["days"]}
    fresh, agree = compute(here / "code", here, files, the.in_runs(list(files)), the.LEAST_RUNS)
    text = fresh.read_text()
    if a.repair:
        agree = f"{second_start(record)}\n{agree}"
    (out / "agreement.txt").write_text(agree)
    for d in files:
        (out / f"ticks_{d}.tsv").write_text((here / "ticks" / f"ticks_{d}.tsv").read_text())
    strict = here / STRICT
    if strict.exists():
        (out / STRICT).write_text(strict.read_text())
    (out / "results.tsv").write_text(text)
    print(f"registered at {record['registered']}, code of {record['commit']}\n{agree}{text}wrote {at}")
    page(here / "code", out, the.in_runs(list(files)))
    return 0


def rehearse(a: argparse.Namespace) -> int:
    if a.work.exists():
        stop(f"{a.work} exists")
    head = git("rev-parse", "HEAD").stdout.strip()
    if git("status", "--porcelain", "--untracked-files=no").stdout:
        stop("a rehearsal uses the last commit, and there are changes after it")
    known = {r["file"]: r["sha256"] for r in the.read_table(ROOT / "data" / "manifest.tsv")}
    files = {d: a.data / f for d, f in OLD_FILES.items()}
    for f in files.values():
        if the.sha256(f) != known[f.name]:
            stop(f"{f} is not the old day it is named after")
    the.take_out(head, a.work / "code")
    fresh, agree = compute(a.work / "code", a.work, files, "/".join(files), len(files))
    print(f"a rehearsal on days that were used before, code of {head}\n{agree}{fresh.read_text()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["start", "run", "rehearse"])
    ap.add_argument("--registered", help="address of the registration")
    ap.add_argument("--commit", help="full hash of the registered commit, or of the repaired code")
    ap.add_argument("--repair", type=int, default=0, metavar="N")
    data = ROOT.parent / "itch-data"
    ap.add_argument("--data", type=Path, default=data, help="where M6 and M11 put the files")
    ap.add_argument("--work", type=Path, default=data / "m12_test_days", help="large files")
    a = ap.parse_args()
    a.data, a.work = a.data.resolve(), a.work.resolve()
    return {"start": start, "run": run, "rehearse": rehearse}[a.step](a)


if __name__ == "__main__":
    sys.exit(main())
