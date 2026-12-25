#!/usr/bin/env python3
"""The registered run of docs/src/m11_registration.md. It starts where M6's check stops.

    registered_run.py start --registered https://osf.io/XXXXX --commit FULL_HASH
    registered_run.py run
    registered_run.py rehearse --m6-work DIR --work DIR      two old days, nothing is written to the repository

`start` checks that the days, the code and the registration fit together and
writes down what will be used: the commit, the tools, and the hash of every file
that will be read. That record is committed and pushed before `run` will do
anything, so the time of the run is on somebody else's server.

`run` takes the code out of the registered commit into a new folder, builds it
there, and shows no number until the second version has found the same ones. Every
attempt is counted. After one that broke off, a line in again.txt has to say why
before the next.

`start --repair N --commit HASH` is for a bug found after the run. It uses other
code and writes beside the first results, never over them.

No program can stop somebody who deletes files or uses a second copy of the
repository. The pushed record is what makes that visible.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "m11-prereg-freeze-v1"
DAYS = ["20251216", "20251217", "20251218", "20260515", "20260518"]
OLD_DAYS = ["20191230", "20200130"]
SYMBOLS = "SPY,AMD,AAPL,MSFT,NVDA,META,QQQ,BABA,MU,TSLA,AMZN,T,QCOM,INTC,IWM,TQQQ,CRON,EBAY,VZ,SBUX"
LEAST_DAYS = 4
CLOCKS = {"places": 2137, "cancels": 137}  # ms after the round second and the round quarter of a second
OUT = "m11/results/test_days"
MANIFEST = "m6/manifest.tsv"


def stop(why: str):
    raise SystemExit(f"stopped: {why}")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 22):
            h.update(block)
    return h.hexdigest()


def committed(at: str) -> bool:
    """The file is in the last commit as it stands on disk, whatever git was told to overlook."""
    p = subprocess.run(["git", "-C", str(ROOT), "show", f"HEAD:{at}"], capture_output=True, check=False)
    return p.returncode == 0 and (ROOT / at).exists() and p.stdout == (ROOT / at).read_bytes()


def ever_committed(at: str) -> bool:
    return bool(git("log", "--all", "--format=%H", "--", at).stdout.strip())


# ---- what may be used -----------------------------------------------------------------
def registered_code(commit: str, repair: int) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", commit or "") or git("cat-file", "-e", f"{commit}^{{commit}}").returncode:
        stop("give --commit with the full hash of the registered commit")
    if not repair:
        if git("rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}").stdout.strip() != commit:
            stop(f"the tag {TAG} is not at {commit}")
        added = git("log", "--diff-filter=A", "--format=%H", "--", MANIFEST).stdout.split()
        if not added or commit == added[-1] or git("merge-base", "--is-ancestor", commit, added[-1]).returncode:
            stop("the registered commit has to come before the manifest of the days")
    mine = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:m11/registered_run.py"], capture_output=True, check=False
    )
    if mine.stdout != Path(__file__).read_bytes():
        stop("this script is not the one in the registered commit")


def kept_days(m6_work: Path) -> list[dict[str, str]]:
    """The days that M6's check kept, with the hash of the cut that will be read."""
    manifest = ROOT / MANIFEST
    if not manifest.exists():
        stop(f"{MANIFEST} is not there: run M6's fetch and check first")
    if not committed(MANIFEST):
        stop(f"commit {MANIFEST} first: the hashes come before the results")
    lines = [x.split("\t") for x in manifest.read_text().splitlines() if x and not x.startswith("#")]
    table = [dict(zip(lines[0], x, strict=True)) for x in lines[1:]]
    if [r["day"] for r in table] != DAYS:
        stop("the manifest does not hold the registered days")
    kept = []
    for r in table:
        f = json.loads((m6_work / f"check_{r['day']}.json").read_text())
        # M6's check says "look" when a person has to compare a closing price.
        if f["sha256"] != r["sha256"] or f["verdict"] not in ("look", r["verdict"]):
            stop(f"{r['day']}: the check and the manifest differ")
        if r["verdict"] == "keep":
            cut = m6_work / f"slice_{r['day']}.itch"
            if not cut.exists():
                stop(f"{cut} is not there")
            kept.append({"day": r["day"], "raw": r["sha256"], "cut": sha256(cut)})
    if len(kept) < LEAST_DAYS:
        stop(f"{len(kept)} days are left. The registration allows no verdict with fewer than {LEAST_DAYS}")
    if len({k["cut"] for k in kept}) < len(kept):
        stop("two days have the same cut")
    return kept


def tools() -> dict[str, str]:
    import numpy
    import pandas

    c = subprocess.run([os.environ.get("CXX", "c++"), "--version"], capture_output=True, text=True, check=False)
    return {
        "python": sys.version.split()[0],
        "numpy": numpy.__version__,
        "pandas": pandas.__version__,
        "compiler": c.stdout.split("\n")[0],
    }


def start(a: argparse.Namespace) -> int:
    if not re.fullmatch(r"https://osf\.io/[a-z0-9]{5}/?", a.registered or ""):
        stop("give --registered with the address of the registration, https://osf.io/XXXXX")
    out = f"{OUT}/repair_{a.repair}" if a.repair else OUT
    if ever_committed(f"{out}/started.json") or (ROOT / out).exists():
        stop(f"{out} was used before: the days are used once")
    if a.repair and not committed(f"{OUT}/results.tsv"):
        stop("a repair needs the first results in the repository")
    registered_code(a.commit, a.repair)
    record = {"registered": a.registered, "commit": a.commit, "days": kept_days(a.m6_work), "tools": tools()}
    (ROOT / out).mkdir(parents=True)
    (ROOT / out / "started.json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {out}/started.json. Commit it, push it, and then: registered_run.py run")
    return 0


# ---- the run ------------------------------------------------------------------------------
def call(*cmd, at: Path, what: str) -> str:
    began = time.monotonic()
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    p = subprocess.run([str(c) for c in cmd], cwd=at, env=env, capture_output=True, text=True, check=False)
    if p.returncode:
        stop(f"{what} failed\n{p.stdout[-3000:]}{p.stderr[-3000:]}")
    print(f"  {what}: {time.monotonic() - began:.0f} s", flush=True)
    return p.stdout


def take_out(commit: str, code: Path) -> None:
    """The registered files alone, in a new folder: nothing that lies around in the repository can be used."""
    code.mkdir(parents=True)
    a = subprocess.Popen(["git", "-C", str(ROOT), "archive", commit], stdout=subprocess.PIPE)
    if subprocess.run(["tar", "-x", "-C", str(code)], stdin=a.stdout, check=False).returncode or a.wait():
        stop("the registered code could not be taken out of the repository")


def compute(code: Path, work: Path, cuts: dict[str, Path], symbols: str, rebates: str) -> tuple[Path, str]:
    """Record, compute and compare. Shows nothing of the results."""
    for m in ("m7", "m8", "m9"):
        call("cmake", "-S", m, "-B", work / "build" / m, "-DCMAKE_BUILD_TYPE=Release", at=code, what=f"configuring {m}")
        call("cmake", "--build", work / "build" / m, at=code, what=f"building {m}")
    python, build = [sys.executable, "-B"], work / "build"
    for d, cut in cuts.items():
        print(d, flush=True)
        # itch-watch has no other clock. So the two recorders are compared on the round one, byte for byte.
        same = ["--file", cut, "--day", d, "--symbols", symbols]
        call(*python, "m7/run_day.py", "--bin", build / "m7", *same, "--dir", work / "watch", at=code, what="m7")
        args = ["--bin", build / "m8", *same, "--dir", work / "round", "--m7", work / "watch"]
        call(*python, "m8/run_day.py", *args, at=code, what="m8, against m7")
        for folder in ("places", "cancels"):
            (work / folder).mkdir(exist_ok=True)
        args = ["--symbols", symbols, "--offset-ms", CLOCKS["places"], "--out", work / "places", "--day", d, cut]
        call(build / "m8" / "itch-place", *args, at=code, what="m8")
        args = ["--one-in", 1, "--quiet-ms", 10, "--light-under", 4, "--symbols", symbols]
        args += ["--offset-ms", CLOCKS["cancels"], "--out", work / "cancels" / d, cut]
        call(build / "m9" / "itch-cancels", *args, at=code, what="m9")
    these = ["--places", work / "places", "--cancels", work / "cancels", "--days", ",".join(cuts)]
    these += ["--rebates", rebates]
    fresh = work / "results.tsv"
    call(*python, "m11/confirm.py", *these, "--tsv", fresh, "--quiet", at=code, what="the four numbers")
    agree = call(*python, "m11/ref/confirmref.py", *these, "--against", fresh, at=code, what="the second version")
    return fresh, agree


def attempt(out: Path, work: Path) -> None:
    """Every attempt leaves a line. The next one needs a reason, in again.txt, in the repository."""
    log = work / "attempts.txt"
    before = len(log.read_text().splitlines()) if log.exists() else 0
    reasons = out / "again.txt"
    said = len([x for x in reasons.read_text().splitlines() if x.strip()]) if reasons.exists() else 0
    if before > said or (said and not committed(str(reasons.relative_to(ROOT)))):
        stop(f"{before} attempts were made: say in {reasons.relative_to(ROOT)}, one line each, why, and commit it")
    work.mkdir(parents=True, exist_ok=True)
    with log.open("a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S\n"))


def run(a: argparse.Namespace) -> int:
    at = f"{OUT}/repair_{a.repair}" if a.repair else OUT
    out = ROOT / at
    if (out / "results.tsv").exists() or ever_committed(f"{at}/results.tsv"):
        stop(f"{at}/results.tsv exists: the days are used once")
    if not (out / "started.json").exists():
        stop("run `start` first")
    if not committed(f"{at}/started.json"):
        stop(f"commit and push {at}/started.json first")
    record = json.loads((out / "started.json").read_text())
    registered_code(record["commit"], a.repair)
    if kept_days(a.m6_work) != record["days"] or tools() != record["tools"]:
        stop("the days or the tools are not the ones that were written down at the start")
    work = a.work / (f"repair_{a.repair}" if a.repair else "run")
    attempt(out, work)
    here = work / f"attempt_{len((work / 'attempts.txt').read_text().splitlines())}"
    take_out(record["commit"], here / "code")
    cuts = {r["day"]: a.m6_work / f"slice_{r['day']}.itch" for r in record["days"]}
    fresh, agree = compute(here / "code", here, cuts, SYMBOLS, "2026")
    text = fresh.read_text()
    shutil.copy(work / "attempts.txt", out / "attempts.txt")
    (out / "agreement.txt").write_text(agree)
    (out / "results.tsv").write_text(text)
    print(f"registered at {record['registered']}, code of {record['commit']}\n{agree}{text}wrote {at}")
    return 0


def rehearse(a: argparse.Namespace) -> int:
    cuts = {d: a.m6_work / f"slice_{d}.itch" for d in OLD_DAYS}
    if any((a.m6_work / f"check_{d}.json").exists() for d in DAYS):
        stop("a rehearsal does not go near the folder of the new days")
    new = [ROOT.parent / "itch-data" / "m6_test_days" / f"slice_{d}.itch" for d in DAYS]
    if {c.stat().st_size for c in cuts.values()} & {c.stat().st_size for c in new if c.exists()}:
        stop("one of these files is as long as one of the new days")
    if a.work.exists():
        stop(f"{a.work} exists")
    head = git("rev-parse", "HEAD").stdout.strip()
    if git("status", "--porcelain", "--untracked-files=no").stdout:
        stop("a rehearsal uses the last commit, and there are changes after it")
    take_out(head, a.work / "code")
    fresh, agree = compute(a.work / "code", a.work, cuts, SYMBOLS.replace("META", "FB"), "2019")
    print(f"a rehearsal on days that were used before, code of {head}\n{agree}{fresh.read_text()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["start", "run", "rehearse"])
    ap.add_argument("--registered", help="address of the registration")
    ap.add_argument("--commit", help="full hash of the registered commit, or of the repaired code")
    ap.add_argument("--repair", type=int, default=0, metavar="N")
    data = ROOT.parent / "itch-data"
    ap.add_argument("--m6-work", type=Path, default=data / "m6_test_days", help="M6's cuts")
    ap.add_argument("--work", type=Path, default=data / "m11_test_days", help="large files")
    a = ap.parse_args()
    a.work, a.m6_work = a.work.resolve(), a.m6_work.resolve()
    return {"start": start, "run": run, "rehearse": rehearse}[a.step](a)


if __name__ == "__main__":
    sys.exit(main())
