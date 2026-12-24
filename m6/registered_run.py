#!/usr/bin/env python3
"""The registered run, one stage at a time, in the order of section 10 of docs/src/m6_registration.md.

    registered_run.py fetch --registered https://osf.io/XXXXX
    registered_run.py check --spy-close 20251216=... (one for each day)
    git add m6/manifest.tsv && git commit
    registered_run.py run

Each stage refuses to start when the one before it is not finished. "run" also
refuses when the code differs from the frozen tag, when the manifest is not
committed, or when results already exist, because the days are used once.

A rule that ends as "look" is decided by a person, before any order is
simulated: check --decide 20251216=keep:"why" (or drop). The reason goes into
the manifest.

--rehearse does the same with two old days that are already on disk. It writes
only to the work folder, and its report says that it is a rehearsal.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "m6-prereg-freeze-v3"
SERVER = "https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/"
FILES = {
    "20251216": "S121625-v50.txt.gz",
    "20251217": "S121725-v50.txt.gz",
    "20251218": "S121825-v50.txt.gz",
    "20260515": "itch50_05_15.gz",
    "20260518": "itch50_05_18.gz",
}
OLD_FILES = {"20191230": "12302019.NASDAQ_ITCH50.gz", "20200130": "01302020.NASDAQ_ITCH50.gz"}
SYMBOLS = "SPY,AMD,AAPL,MSFT,NVDA,META,QQQ,BABA,MU,TSLA,AMZN,T,QCOM,INTC,IWM,TQQQ,CRON,EBAY,VZ,SBUX"
# Everything that decides a number. The report and this script only arrange numbers.
FROZEN = [
    "docs/src/m6_registration.md", "include", "src", "CMakeLists.txt", "results/m5_ridge_meta.json",
    "tools/itch_lob.cpp", "tools/itch_stats.cpp", "tools/itch_book.cpp", "m6/itch_passive.cpp", "m6/itch_slice.cpp",
    "m6/ridge_intercepts.json", "m6/forecast.py", "m6/analyse.py", "m6/check_day.py", "m6/run_day.py",
    "m6/ref/analyseref.py",
]  # fmt: skip
PROGRAMS = ["itch-stats", "itch-book", "itch-slice", "itch-passive", "itch-lob"]
LEAST_DAYS = 4  # fewer than this and the registration allows no verdict


def stop(why: str):
    raise SystemExit(f"stopped: {why}")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False)


def code_is_frozen() -> None:
    if git("rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}").returncode:
        stop(f"the tag {TAG} is not in this repository")
    changed = git("diff", "--name-only", TAG, "--", *FROZEN)
    new = git("ls-files", "--others", "--exclude-standard", "--", "include", "src")
    if changed.returncode or changed.stdout or new.stdout:
        stop(f"the code is not the code of {TAG}:\n{changed.stdout}{new.stdout}{changed.stderr}")


def build(folder: Path) -> None:
    p = subprocess.run(["cmake", "--build", folder, "-j", "4", "--target", *PROGRAMS], capture_output=True, text=True)
    if p.returncode:
        stop(f"the build failed\n{p.stdout[-2000:]}{p.stderr[-2000:]}")


def pairs(items: list[str], days, what: str) -> dict[str, str]:
    out = {}
    for x in items:
        day, eq, value = x.partition("=")
        if not eq or not value or day not in days or day in out:
            stop(f"{what} {x}: expected one DAY=VALUE for a day of this run")
        out[day] = value
    return out


# ---- the stages ---------------------------------------------------------------
def fetch(a) -> None:
    if not re.fullmatch(r"https://osf\.io/[a-z0-9]{5}/?", a.registered or ""):
        stop("give --registered with the address of the registration, https://osf.io/XXXXX. It comes before the data")
    code_is_frozen()
    a.data.mkdir(parents=True, exist_ok=True)
    a.work.mkdir(parents=True, exist_ok=True)
    (a.work / "registered.txt").write_text(a.registered.rstrip("/") + "\n")
    for name in a.files.values():
        head = subprocess.run(["curl", "-sfIL", a.server + name], capture_output=True, text=True, check=False)
        sizes = re.findall(r"(?im)^content-length:\s*(\d+)", head.stdout)
        if head.returncode or not sizes:
            stop(f"{name}: the server does not give its size")
        size, to = int(sizes[-1]), a.data / name
        have = to.stat().st_size if to.exists() else 0
        if have > size:
            stop(f"{to} is larger than the file on the server: move it away")
        if have < size:
            free = shutil.disk_usage(a.data).free
            if free < size - have + 10**10:
                stop(f"{name} needs {(size - have) / 1e9:.1f} GB and {free / 1e9:.1f} GB are free")
            print(f"{name}: {(size - have) / 1e9:.1f} GB to go", flush=True)
            subprocess.run(["curl", "-fL", "--retry", "5", "-C", "-", "-o", to, a.server + name], check=False)
        if not to.exists() or to.stat().st_size != size:
            stop(f"{name} is not complete. Run fetch again, and it goes on from there")
        print(f"{name}: {size} bytes")
    print("next: check, with the published and unadjusted close of SPY for every day")


def check(a) -> None:
    source = a.work / "registered.txt"
    if not source.exists():
        stop("run fetch first")
    if a.manifest.exists():
        stop(f"{a.manifest} exists already, so the days have been checked")
    code_is_frozen()
    closes = pairs(a.spy_close, a.files, "--spy-close")
    decided = pairs(a.decide, a.files, "--decide")
    if missing := [d for d in a.files if d not in closes]:
        stop(f"no --spy-close for {', '.join(missing)}")
    for d, x in decided.items():
        if not re.fullmatch(r"(keep|drop):.*\S.*", x):
            stop(f"--decide {d}: say keep or drop, a colon, and the reason")
    build(a.build)
    rows, open_days = [], []
    for d, name in a.files.items():
        cmd = [sys.executable, ROOT / "m6" / "check_day.py", "--bin", a.build, "--file", a.data / name, "--day", d]
        cmd += ["--symbols", a.symbols, "--spy-close", closes[d], "--dir", a.work]
        p = subprocess.run([str(c) for c in cmd], text=True, stdout=subprocess.PIPE, check=False)
        print(p.stdout, flush=True)
        if p.returncode not in (0, 3, 4):
            stop(f"{d}: check_day.py failed")
        f = json.loads((a.work / f"check_{d}.json").read_text())
        verdict, why = f["verdict"], "the registered rules"
        if f["rules"]["gzip"][0] == "drop" and not decided.get(d, "").startswith("drop:"):
            stop(f"{name} is damaged. Move it away and fetch it again. If the second copy is damaged too, use --decide")
        if verdict == "look" or f["rules"]["gzip"][0] == "drop":
            if d in decided:
                verdict, _, why = decided[d].partition(":")
            else:
                open_days.append(d)
        elif d in decided:
            stop(f"{d}: the rules say {verdict}, so there is nothing to decide")
        rows.append([d, name, str(f["bytes"]), f["sha256"], closes[d], verdict, " ".join(why.split())])
    if open_days:
        stop(f"a person must decide about {', '.join(open_days)}: see the lines above, then use --decide")
    text = f"# registered at {source.read_text().strip()}, code at {TAG}\n"
    text += "\n".join("\t".join(r) for r in [["day", "file", "bytes", "sha256", "spy_close", "verdict", "why"], *rows])
    a.manifest.write_text(text + "\n")
    print(f"wrote {a.manifest}\nnext: commit it, then run")


def run(a) -> None:
    if not a.manifest.exists():
        stop("run check first")
    for name in ("numpy", "matplotlib"):
        if importlib.util.find_spec(name) is None:
            stop(f"this Python has no {name}: use .venv/bin/python")
    code_is_frozen()
    if not a.rehearse:
        at = str(a.manifest.relative_to(ROOT))
        if git("ls-files", "--error-unmatch", at).returncode or git("diff", "--quiet", "HEAD", "--", at).returncode:
            stop(f"commit {at} first: the hashes come before the results")
    output = a.results / "results.tsv"
    if output.exists():
        stop(f"{output} exists: the days are used once")
    lines = [x.split("\t") for x in a.manifest.read_text().splitlines() if not x.startswith("#")]
    table = [dict(zip(lines[0], x, strict=True)) for x in lines[1:]]
    if [r["day"] for r in table] != list(a.files):
        stop("the manifest does not hold the days of this run")
    for r in table:
        f = json.loads((a.work / f"check_{r['day']}.json").read_text())
        if f["sha256"] != r["sha256"] or (f["verdict"] != "look" and f["verdict"] != r["verdict"]):
            stop(f"{r['day']}: the check and the manifest differ")
    kept = [r["day"] for r in table if r["verdict"] == "keep"]
    if len(kept) < (1 if a.rehearse else LEAST_DAYS):
        stop(f"{len(kept)} days are left. The registration allows no verdict with fewer than {LEAST_DAYS}")
    build(a.build)

    def python(script: str, *args) -> str:
        p = subprocess.run([sys.executable, str(ROOT / "m6" / script), *map(str, args)], capture_output=True, text=True)
        if p.returncode:
            stop(f"{script} failed\n{p.stdout[-3000:]}{p.stderr[-3000:]}")
        return p.stdout

    for d in kept:
        cut = a.work / f"slice_{d}.itch"
        print(
            python("run_day.py", "--bin", a.build, "--file", cut, "--day", d, "--symbols", a.symbols, "--dir", a.work)
        )
    these = ["--dir", a.work, "--days", ",".join(kept), "--rebates", a.rebates]
    agree = python("ref/analyseref.py", *these)  # before the results are shown, so a bug is found without them
    text = python("analyse.py", *these)
    a.results.mkdir(parents=True, exist_ok=True)
    for d in a.files:
        shutil.copy(a.work / f"check_{d}.json", a.results)
    output.write_text(text)
    label = ["--exploratory", "a rehearsal on days that were used before"] if a.rehearse else []
    python("report.py", "--results", output, "--out", a.results / "report.md", "--checks", a.results, *label)
    print(f"{agree}\nwrote {output} and report.md next to it\nnext: commit the whole folder unedited")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["fetch", "check", "run"])
    ap.add_argument("--registered", help="address of the registration")
    ap.add_argument("--spy-close", action="append", default=[], metavar="DAY=PRICE")
    ap.add_argument("--decide", action="append", default=[], metavar="DAY=keep:WHY")
    ap.add_argument("--data", type=Path, default=ROOT.parent / "itch-data")
    ap.add_argument("--work", type=Path, help="large files that are not committed")
    ap.add_argument("--build", type=Path, default=ROOT / "build")
    ap.add_argument("--server", default=SERVER, help=argparse.SUPPRESS)
    ap.add_argument("--rehearse", action="store_true")
    a = ap.parse_args()
    a.work = (a.work or a.data / ("m6_rehearsal" if a.rehearse else "m6_test_days")).resolve()
    a.build = a.build.resolve()
    a.files = OLD_FILES if a.rehearse else FILES
    a.symbols = SYMBOLS.replace("META", "FB") if a.rehearse else SYMBOLS
    a.rebates = "2019" if a.rehearse else "2026"
    a.manifest = a.work / "manifest.tsv" if a.rehearse else ROOT / "m6" / "manifest.tsv"
    a.results = a.work / "results" if a.rehearse else ROOT / "m6" / "results" / "test_days"
    {"fetch": fetch, "check": check, "run": run}[a.stage](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
