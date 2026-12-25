#!/usr/bin/env python3
"""The registered run of docs/src/m11_registration.md. It starts where M6's check stops.

    registered_run.py --registered https://osf.io/XXXXX
    registered_run.py --rehearse --work DIR      two old days, nothing is written to the repository

M6 fetches the days, checks them, cuts out the registered stocks and commits
m6/manifest.tsv. This script runs the two recorders on those cuts, computes the
five numbers, has the second version recompute them, and writes the results
once. It refuses when the code differs from the tag, when the manifest is not
committed or names other days, or when results exist.
"""

from __future__ import annotations

import argparse
import json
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
# Everything that decides a number.
FROZEN = [
    "docs/src/m11_registration.md", "include", "src", "cmake", "m7/CMakeLists.txt", "m7/itch_watch.cpp", "m7/watch.hpp",
    "m7/analyse.py", "m8/CMakeLists.txt", "m8/feed.hpp", "m8/ghost.hpp", "m8/itch_place.cpp", "m8/ref/placeref.py",
    "m9/CMakeLists.txt", "m9/cancels.hpp", "m9/itch_cancels.cpp", "m9/analyse.py", "m11/confirm.py",
    "m11/ref/confirmref.py",
]  # fmt: skip


def stop(why: str):
    raise SystemExit(f"stopped: {why}")


def call(*cmd, what: str) -> str:
    began = time.monotonic()
    p = subprocess.run([str(c) for c in cmd], cwd=ROOT, capture_output=True, text=True, check=False)
    if p.returncode:
        stop(f"{what} failed\n{p.stdout[-3000:]}{p.stderr[-3000:]}")
    print(f"  {what}: {time.monotonic() - began:.0f} s", flush=True)
    return p.stdout


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False)


def code_is_frozen() -> None:
    if git("rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}").returncode:
        stop(f"the tag {TAG} is not in this repository")
    changed = git("diff", "--name-only", TAG, "--", *FROZEN)
    new = git("ls-files", "--others", "--exclude-standard", "--", *FROZEN)
    if changed.returncode or changed.stdout or new.stdout:
        stop(f"the code is not the code of {TAG}:\n{changed.stdout}{new.stdout}{changed.stderr}")


def kept_days(manifest: Path, m6_work: Path) -> list[str]:
    """The days M6's check kept, with the cuts it made still the ones the manifest is about."""
    if not manifest.exists():
        stop(f"{manifest} is not there: run M6's fetch and check first")
    at = str(manifest.relative_to(ROOT))
    if git("ls-files", "--error-unmatch", at).returncode or git("diff", "--quiet", "HEAD", "--", at).returncode:
        stop(f"commit {at} first: the hashes come before the results")
    lines = [x.split("\t") for x in manifest.read_text().splitlines() if x and not x.startswith("#")]
    table = [dict(zip(lines[0], x, strict=True)) for x in lines[1:]]
    if [r["day"] for r in table] != DAYS:
        stop("the manifest does not hold the registered days")
    for r in table:
        if json.loads((m6_work / f"check_{r['day']}.json").read_text())["sha256"] != r["sha256"]:
            stop(f"{r['day']}: the check and the manifest differ")
    kept = [r["day"] for r in table if r["verdict"] == "keep"]
    if len(kept) < LEAST_DAYS:
        stop(f"{len(kept)} days are left. The registration allows no verdict with fewer than {LEAST_DAYS}")
    return kept


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--registered", help="address of the registration")
    ap.add_argument("--m6-work", type=Path, default=ROOT.parent / "itch-data" / "m6_test_days", help="M6's cuts")
    ap.add_argument("--work", type=Path, default=ROOT.parent / "itch-data" / "m11_test_days", help="large files")
    ap.add_argument("--build", type=Path, default=ROOT / "build")
    ap.add_argument("--rehearse", action="store_true")
    a = ap.parse_args()
    a.work, a.m6_work, a.build = a.work.resolve(), a.m6_work.resolve(), a.build.resolve()
    results = a.work / "results" if a.rehearse else ROOT / "m11" / "results" / "test_days"
    if (results / "results.tsv").exists():
        stop(f"{results / 'results.tsv'} exists: the days are used once")
    if a.rehearse:
        days, symbols, rebates = OLD_DAYS, SYMBOLS.replace("META", "FB"), "2019"
    else:
        if not re.fullmatch(r"https://osf\.io/[a-z0-9]{5}/?", a.registered or ""):
            stop("give --registered with the address of the registration, https://osf.io/XXXXX")
        code_is_frozen()
        days, symbols, rebates = kept_days(ROOT / "m6" / "manifest.tsv", a.m6_work), SYMBOLS, "2026"
    for m in ("m7", "m8", "m9"):
        if not (a.build / m / "CMakeCache.txt").exists():
            call("cmake", "-S", m, "-B", a.build / m, "-DCMAKE_BUILD_TYPE=Release", what=f"configuring {m}")
        call("cmake", "--build", a.build / m, what=f"building {m}")
    python = [sys.executable, "-B"]
    for d in days:
        cut = a.m6_work / f"slice_{d}.itch"
        if not cut.exists():
            stop(f"{cut} is not there")
        print(d, flush=True)
        # itch-place's orders at the back of the queue must equal itch-watch's byte for byte, on every day.
        for m, script, more in (
            ("m7", "m7/run_day.py", []),
            ("m8", "m8/run_day.py", ["--m7", a.work / "watch"]),
        ):
            to = a.work / {"m7": "watch", "m8": "places"}[m]
            args = ["--bin", a.build / m, "--file", cut, "--day", d, "--symbols", symbols, "--dir", to, *more]
            call(*python, script, *args, what=m)
        # Every quiet, light withdrawal, so that no result hangs on a draw.
        (a.work / "cancels").mkdir(parents=True, exist_ok=True)
        args = ["--one-in", 1, "--quiet-ms", 10, "--light-under", 4, "--symbols", symbols]
        call(a.build / "m9" / "itch-cancels", *args, "--out", a.work / "cancels" / d, cut, what="m9")
    these = ["--places", a.work / "places", "--cancels", a.work / "cancels", "--days", ",".join(days)]
    these += ["--rebates", rebates]
    fresh = a.work / "results.tsv"
    text = call(*python, "m11/confirm.py", *these, "--tsv", fresh, what="the five numbers")
    agree = call(*python, "m11/ref/confirmref.py", *these, "--against", fresh, what="the second version")
    results.mkdir(parents=True, exist_ok=True)
    note = "a rehearsal on days that were used before" if a.rehearse else f"registered at {a.registered}, code at {TAG}"
    (results / "about.txt").write_text(f"{note}\n{agree}")
    shutil.copy(fresh, results / "results.tsv")
    print(f"{note}\n{agree}{text}wrote {results}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
