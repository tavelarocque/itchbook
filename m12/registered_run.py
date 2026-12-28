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

`start --repair N --commit HASH` is for a bug found after the run. It uses other
code and writes beside the first results, never over them.

The parts that have nothing to do with M12 are M11's.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "m12-prereg-freeze-v1"
OUT = "m12/results/test_days"
SCRIPTS = ("m12/registered_run.py", "m11/registered_run.py")
OLD_FILES = {"20191230": "12302019.NASDAQ_ITCH50.gz", "20200130": "01302020.NASDAQ_ITCH50.gz"}
WORKERS = 4


def m11():
    spec = importlib.util.spec_from_file_location("m12_m11_run", ROOT / "m11" / "registered_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


the = m11()
stop, git, committed = the.stop, the.git, the.committed


def registered_code(commit: str, repair: int) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", commit or "") or git("cat-file", "-e", f"{commit}^{{commit}}").returncode:
        stop("give --commit with the full hash of the registered commit")
    if not repair:
        if git("rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}").stdout.strip() != commit:
            stop(f"the tag {TAG} is not at {commit}")
        for at in (the.M6_MANIFEST, the.MANIFEST):
            added = git("log", "--diff-filter=A", "--format=%H", "--", at).stdout.split()
            if not added or commit == added[-1] or git("merge-base", "--is-ancestor", commit, added[-1]).returncode:
                stop(f"the registered commit has to come before {at}")
    for at in SCRIPTS:
        there = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{at}"], capture_output=True, check=False)
        if there.stdout != (ROOT / at).read_bytes():
            stop(f"{at} is not the one in the registered commit")


def kept_days(data: Path) -> list[dict[str, str]]:
    """The days that M6's rules kept, after a look at every byte of their files."""
    kept = []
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
            if r["verdict"] == "drop":
                continue
            file = data / r["file"]
            if not file.exists() or file.stat().st_size != int(r["bytes"]) or the.sha256(file) != r["sha256"]:
                stop(f"{file} is not the file that was checked")
            kept.append({"day": r["day"], "file": r["file"], "sha256": r["sha256"]})
    kept.sort(key=lambda k: k["day"])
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
    if a.repair and not committed(f"{OUT}/results.tsv") and not committed(f"{OUT}/again.txt"):
        stop(f"a repair needs the first results in the repository, or in {OUT}/again.txt why there are none")
    registered_code(a.commit, a.repair)
    record = {"registered": a.registered, "commit": a.commit, "days": kept_days(a.data), "tools": the.tools()}
    (ROOT / out).mkdir(parents=True)
    (ROOT / out / "started.json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {out}/started.json. Commit it, push it, and then: registered_run.py run")
    return 0


def compute(code: Path, work: Path, files: dict[str, Path], runs: str, least_runs: int) -> tuple[Path, str]:
    """Pick, simulate, compute and compare. Shows nothing of the results."""
    build, python, call = work / "build" / "m12", [sys.executable, "-B"], the.call
    call("cmake", "-S", "m12", "-B", build, "-DCMAKE_BUILD_TYPE=Release", at=code, what="configuring")
    call("cmake", "--build", build, at=code, what="building")
    # The simulator looks for its library in build/m12 beside the code.
    (code / "build").mkdir()
    (code / "build" / "m12").symlink_to(build)
    ticks, parts, slow_runs = work / "ticks", [], []
    ticks.mkdir()
    for d, file in files.items():
        print(d, flush=True)
        (ticks / f"ticks_{d}.tsv").write_text(call(build / "itch-ticks", file, at=code, what="the spreads"))
        picked = call(*python, "m12/confirm_runs.py", "pick", ticks / f"ticks_{d}.tsv", at=code, what="the stocks")
        symbols = [s for s in picked.strip().split(",") if s]
        part, events = work / f"runs_{d}.tsv", work / "events" / d
        parts.append(part)
        if not symbols:
            stop(f"{d}: the rule finds no stock at all")
        call(build / "itch-events", "--symbols", ",".join(symbols), "--out", events, file, at=code, what="the events")
        if len(list(events.glob("*.ev"))) != len(symbols):
            stop(f"{d}: {len(symbols)} stocks and another number of files")
        call(*python, "m12/ref/ticksref.py", ticks / f"ticks_{d}.tsv", events, at=code, what="the spreads again")
        args = ["--events", work / "events", "--ticks", ticks, "--days", d, "--out", part, "--workers", WORKERS]
        call(*python, "m12/confirm_runs.py", "run", *args, at=code, what="the makers")
        # A few stocks of the day again, with the slow makers on the slow exchange and from the messages themselves.
        ref = (*python, "m12/ref/runsref.py", part, "--day", d)
        slow = [*ref, "--raw", file, "--slicer", build / "itch-slice", "--workers", WORKERS]
        slow_runs.append(d + "\t" + call(*slow, at=code, what="the makers of the sample again"))
        for x in events.glob("*.ev"):  # several gigabytes a day
            x.unlink()
    table, fresh = work / "runs.tsv", work / "results.tsv"
    texts = [p.read_text().split("\n", 1) for p in parts]
    if len({head for head, _ in texts}) != 1:
        stop("the days have different tables")
    table.write_text(texts[0][0] + "\n" + "".join(body for _, body in texts))
    these = [table, "--days", runs, "--least-runs", least_runs]
    call(*python, "m12/confirm.py", *these, "--tsv", fresh, "--quiet", at=code, what="the claims")
    again = ["--against", fresh, "--ticks", ticks]
    agree = call(*python, "m12/ref/confirmref.py", *these, *again, at=code, what="the second version")
    return fresh, agree + "".join(slow_runs)


def run(a: argparse.Namespace) -> int:
    at = f"{OUT}/repair_{a.repair}" if a.repair else OUT
    out = ROOT / at
    if (out / "results.tsv").exists() or the.ever_committed(f"{at}/results.tsv"):
        stop(f"{at}/results.tsv exists: the days are used once")
    if not (out / "started.json").exists():
        stop("run `start` first")
    if not committed(f"{at}/started.json"):
        stop(f"commit and push {at}/started.json first")
    if not the.pushed(f"{at}/started.json"):
        stop(f"push the commit with {at}/started.json first")
    record = json.loads((out / "started.json").read_text())
    registered_code(record["commit"], a.repair)
    if kept_days(a.data) != record["days"] or the.tools() != record["tools"]:
        stop("the days or the tools are not the ones that were written down at the start")
    work = a.work / (f"repair_{a.repair}" if a.repair else "run")
    here = work / f"attempt_{the.attempt(out)}"
    if here.exists():
        stop(f"{here} exists")
    the.take_out(record["commit"], here / "code")
    files = {r["day"]: a.data / r["file"] for r in record["days"]}
    fresh, agree = compute(here / "code", here, files, the.in_runs(list(files)), the.LEAST_RUNS)
    text = fresh.read_text()
    (out / "agreement.txt").write_text(agree)
    for d in files:
        (out / f"ticks_{d}.tsv").write_text((here / "ticks" / f"ticks_{d}.tsv").read_text())
    (out / "results.tsv").write_text(text)
    print(f"registered at {record['registered']}, code of {record['commit']}\n{agree}{text}wrote {at}")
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
