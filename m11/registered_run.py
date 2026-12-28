#!/usr/bin/env python3
"""The registered run of docs/src/m11_registration.md, one step at a time.

    registered_run.py fetch --registered https://osf.io/XXXXX --commit FULL_HASH
    registered_run.py check --spy-close 20210713=... (one for each of the eight days)
    git add m11/manifest.tsv && git commit
    registered_run.py start --registered https://osf.io/XXXXX --commit FULL_HASH
    git add m11/results && git commit && git push
    registered_run.py run
    registered_run.py rehearse --cuts DIR --work DIR      two old days, nothing is written to the repository

Five of the thirteen days are M6's, and M6 fetches and checks them. `fetch` and
`check` do the same for the other eight, with M6's own code.

`start` checks that the days, the code and the registration fit together and
writes down what will be used: the commit, the tools, and the hash of every file
that will be read. That record is committed and pushed before `run` will do
anything, so the time of the run is on somebody else's server.

`run` takes the code out of the registered commit into a new folder, builds it
there, and shows no number until the second version has found the same ones. Every
attempt is counted. After one that broke off, a line in again.txt has to say why
before the next.

`start --repair N --commit HASH` is for a bug found after the run, or for a run
that could not end. It wants the record of the first start on the server, a line
in again.txt, and first results, an attempt that broke off, or tools or lists of
days that changed. It says what it is, and writes beside the first results, never
over them.

When a second version does not agree, only the name of the check and the number
of differences are shown. The differences themselves could give the results away
before the code is repaired. They go to a file, and its hash is shown.

No program can stop somebody who deletes files or uses a second copy of the
repository. The pushed record is what makes that visible.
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "m11-prereg-freeze-v1"
M6_FILES = {
    "20251216": "S121625-v50.txt.gz",
    "20251217": "S121725-v50.txt.gz",
    "20251218": "S121825-v50.txt.gz",
    "20260515": "itch50_05_15.gz",
    "20260518": "itch50_05_18.gz",
}
M6_DAYS = list(M6_FILES)
FILES = {
    "20210713": "S071321-v50.txt.gz",
    "20210813": "S081321-v50.txt.gz",
    "20251208": "S120825-v50.txt.gz",
    "20251209": "S120925-v50.txt.gz",
    "20251210": "S121025-v50.txt.gz",
    "20251211": "S121125-v50.txt.gz",
    "20251212": "S121225-v50.txt.gz",
    "20260612": "S061226-v50.txt.gz",
}
DAYS = sorted([*M6_DAYS, *FILES])
MONTHS = ["202107", "202108", "202512", "202605", "202606"]  # each month's days are one run
OLD_DAYS = ["20191230", "20200130"]
RENAMED = "20220609"  # until then META was FB, and in 2021 another fund was called META
SYMBOLS = "SPY,AMD,AAPL,MSFT,NVDA,META,QQQ,BABA,MU,TSLA,AMZN,T,QCOM,INTC,IWM,TQQQ,CRON,EBAY,VZ,SBUX"
LEAST_RUNS = 4
WORKERS = 4
KEPT = ("PATH", "HOME", "TMPDIR", "CXX", "DEVELOPER_DIR", "SDKROOT")  # of the author's shell
CLOCKS = {"places": 2137, "cancels": 137}  # ms after the round second and the round quarter of a second
OUT = "m11/results/test_days"
M6_MANIFEST, MANIFEST = "m6/manifest.tsv", "m11/manifest.tsv"


def symbols_of(day: str) -> str:
    return SYMBOLS if day >= RENAMED else SYMBOLS.replace("META", "FB")


def in_runs(days: list[str]) -> str:
    """A/B,C/D, as confirm.py wants them."""
    return "/".join(",".join(x) for m in MONTHS if (x := [d for d in days if d.startswith(m)]))


def stop(why: str):
    raise SystemExit(f"stopped: {why}")


os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"  # a hash means what it was made from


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
def registered_code(commit: str, repair: int, before_the_days: bool = True, script: bool = True) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", commit or "") or git("cat-file", "-e", f"{commit}^{{commit}}").returncode:
        stop("give --commit with the full hash of the registered commit")
    if not repair:
        if git("rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}").stdout.strip() != commit:
            stop(f"the tag {TAG} is not at {commit}")
        for at in (M6_MANIFEST, MANIFEST) if before_the_days else ():
            added = git("log", "--diff-filter=A", "--format=%H", "--", at).stdout.split()
            if not added or commit == added[-1] or git("merge-base", "--is-ancestor", commit, added[-1]).returncode:
                stop(f"the registered commit has to come before {at}")
    mine = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:m11/registered_run.py"], capture_output=True, check=False
    )
    if script and mine.stdout != Path(__file__).read_bytes():
        stop("this script is not the one in the registered commit")


def pushed(at: str) -> bool:
    """The last commit that touched the file is part of a branch of origin, and origin itself says so."""
    last = git("log", "-1", "--format=%H", "--", at).stdout.strip()
    heads = [x.split()[0] for x in git("ls-remote", "--heads", "origin").stdout.splitlines()]
    return bool(last) and any(git("merge-base", "--is-ancestor", last, h).returncode == 0 for h in heads)


def first_record() -> dict:
    """What the first start wrote down. There is no repair of something that was never begun."""
    at = f"{OUT}/started.json"
    if not committed(at) or not pushed(at):
        stop(f"a repair needs {at} of the first start, committed and pushed")
    record = json.loads((ROOT / at).read_text())
    registered_code(record["commit"], 0, script=False)
    return record


def could_not_end(record: dict, days: list[dict[str, str]]) -> bool:
    """A repair without first results is for a run that broke off, or that cannot begin because something changed."""
    log = ROOT / OUT / "attempts.txt"
    if log.exists() and log.read_text().strip() and committed(f"{OUT}/attempts.txt"):
        return True
    return record["tools"] != tools() or record["days"] != days


def first_start(days: list[dict[str, str]]) -> str:
    """The registered commit, if there is a reason for a repair."""
    record = first_record()
    if not committed(f"{OUT}/again.txt"):
        stop(f"a repair needs its reason in {OUT}/again.txt, one line, committed")
    if not committed(f"{OUT}/results.tsv") and not could_not_end(record, days):
        stop(
            "a repair needs the first results in the repository. Without them it needs an attempt that broke off, or "
            "tools or lists of days that changed"
        )
    return record["commit"]


def second_start(record: dict) -> str:
    if record["commit"] == record["registered_commit"]:
        return f"A second start with the registered code. {OUT}/again.txt says why"
    return f"NOT the registered code, which is {record['registered_commit']}. {OUT}/again.txt says why"


def address(url: str | None) -> str:
    if not re.fullmatch(r"https://osf\.io/[a-z0-9]{5}/?", url or ""):
        stop("give --registered with the address of the registration, https://osf.io/XXXXX")
    return url


def read_table(path: Path) -> list[dict[str, str]]:
    lines = [x.split("\t") for x in path.read_text().splitlines() if x and not x.startswith("#")]
    return [dict(zip(lines[0], x, strict=True)) for x in lines[1:]]


def kept_days(a: argparse.Namespace) -> list[dict[str, str]]:
    """The days that M6's rules kept, with the hash of the cut that will be read."""
    kept, names = [], {**M6_FILES, **FILES}
    for at, days, folder in ((M6_MANIFEST, M6_DAYS, a.m6_work), (MANIFEST, list(FILES), a.cuts)):
        if not (ROOT / at).exists():
            stop(f"{at} is not there: fetch and check come first")
        if not committed(at):
            stop(f"commit {at} first: the hashes come before the results")
        table = read_table(ROOT / at)
        if [r["day"] for r in table] != days:
            stop(f"{at} does not hold the registered days")
        for r in table:
            if r["file"] != names[r["day"]]:
                stop(f"{r['day']}: {at} names another file than the plan")
            f = json.loads((folder / f"check_{r['day']}.json").read_text())
            # M6's check says "look" when a person has to decide.
            if f["sha256"] != r["sha256"] or f["verdict"] not in ("look", r["verdict"]):
                stop(f"{r['day']}: the check and the manifest differ")
            if r["verdict"] == "keep":
                file = folder / f"slice_{r['day']}.itch"
                if not file.exists():
                    stop(f"{file} is not there")
                cut = sha256(file)
                if r.get("cut", cut) != cut:  # M6's manifest does not have it
                    stop(f"{r['day']}: this is not the cut that was checked")
                kept.append({"day": r["day"], "raw": r["sha256"], "cut": cut, "at": str(file)})
    kept.sort(key=lambda k: k["day"])
    runs = len(in_runs([k["day"] for k in kept]).split("/"))
    if runs < LEAST_RUNS:
        stop(f"{runs} runs of days are left. The registration allows no verdict with fewer than {LEAST_RUNS}")
    if len({k["cut"] for k in kept}) < len(kept):
        stop("two days have the same cut")
    return kept


# ---- the eight days that are not M6's ---------------------------------------------------
def m6_stage(a: argparse.Namespace):
    """M6's own fetch and check, which refuse when M6's code is not the frozen code."""
    spec = importlib.util.spec_from_file_location("m6_registered_run", ROOT / "m6" / "registered_run.py")
    m6 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m6)
    a.data, a.build, a.server = a.data.resolve(), (ROOT / "build").resolve(), m6.SERVER
    return m6


def fetch(a: argparse.Namespace) -> int:
    address(a.registered)
    registered_code(a.commit, 0, before_the_days=False)
    a.files, a.work = FILES, a.cuts
    m6_stage(a).fetch(a)
    return 0


def check(a: argparse.Namespace) -> int:
    if (ROOT / MANIFEST).exists():
        stop(f"{MANIFEST} exists already, so the days have been checked")
    m6, rows, given = m6_stage(a), [], (a.spy_close, a.decide)
    for symbols in sorted({symbols_of(d) for d in FILES}):  # the old names first
        a.files = {d: f for d, f in FILES.items() if symbols_of(d) == symbols}
        a.symbols, a.work = symbols, a.cuts
        a.spy_close, a.decide = ([x for x in g if x.split("=")[0] in a.files] for g in given)
        a.manifest = a.cuts / f"manifest_{min(a.files)}.tsv"
        if not a.manifest.exists():
            m6.check(a)
        rows += read_table(a.manifest)
    # The hashes of the days that were downloaded in October 2026 are in the repository.
    known = {r["file"]: r["sha256"] for r in read_table(ROOT / "data" / "manifest.tsv")}
    for r in rows:
        if r["verdict"] == "keep" and known.get(r["file"], "-") not in ("-", r["sha256"]):
            stop(f"{r['file']} is not the file that was downloaded in October 2026")
        r["cut"] = sha256(a.cuts / f"slice_{r['day']}.itch") if r["verdict"] == "keep" else "-"
    rows.sort(key=lambda r: r["day"])
    text = f"# registered at {(a.cuts / 'registered.txt').read_text().strip()}\n"
    text += "\n".join("\t".join(x) for x in [list(rows[0]), *(list(r.values()) for r in rows)]) + "\n"
    (ROOT / MANIFEST).write_text(text)
    print(f"wrote {MANIFEST}. Commit it, and then: registered_run.py start")
    return 0


# ---- what will be used, written down --------------------------------------------------------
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
    address(a.registered)
    out = f"{OUT}/repair_{a.repair}" if a.repair else OUT
    if ever_committed(f"{out}/started.json") or (ROOT / out).exists():
        stop(f"{out} was used before: the days are used once")
    days = kept_days(a)
    first = first_start(days) if a.repair else a.commit
    registered_code(a.commit, a.repair)
    if (ROOT / MANIFEST).exists() and f"# registered at {a.registered}" not in (ROOT / MANIFEST).read_text():
        stop(f"{MANIFEST} names another registration")
    record = {"registered": a.registered, "commit": a.commit, "registered_commit": first, "repair": a.repair}
    record |= {"days": days, "dropped": sorted(set(DAYS) - {k["day"] for k in days}), "tools": tools()}
    (ROOT / out).mkdir(parents=True)
    (ROOT / out / "started.json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {out}/started.json. Commit it, push it, and then: registered_run.py run")
    return 0


# ---- the run ------------------------------------------------------------------------------
def call(*cmd, at: Path, what: str) -> str:
    began = time.monotonic()
    # Flags and paths from the author's shell could change what is built.
    env = {k: v for k, v in os.environ.items() if k in KEPT}
    p = subprocess.run([str(c) for c in cmd], cwd=at, env=env, capture_output=True, text=True, check=False)
    if p.returncode:
        stop(f"{what} failed\n{p.stdout[-3000:]}{p.stderr[-3000:]}")
    print(f"  {what}: {time.monotonic() - began:.0f} s", flush=True)
    return p.stdout


def look_again(*cmd, at: Path, work: Path, what: str) -> str:
    """Run a second version. If it does not agree, say that and how often, and not where."""
    began = time.monotonic()
    env = {k: v for k, v in os.environ.items() if k in KEPT}
    p = subprocess.run([str(c) for c in cmd], cwd=at, env=env, capture_output=True, text=True, check=False)
    if p.returncode:
        file = work / f"{what.replace(' ', '_').replace(',', '')}.txt"
        file.write_text(p.stdout + p.stderr)
        n = re.findall(r"(\d+) differences", p.stdout)
        stop(
            f"{what} does not agree{f' ({n[-1]} differences)' if n else ''}. What it says could give the results away, "
            f"so it is in {file} and not here. SHA-256 {sha256(file)}"
        )
    print(f"  {what}: {time.monotonic() - began:.0f} s", flush=True)
    return p.stdout


def take_out(commit: str, code: Path) -> None:
    """The registered files alone, in a new folder: nothing that lies around in the repository can be used."""
    code.mkdir(parents=True)
    a = subprocess.Popen(["git", "-C", str(ROOT), "archive", commit], stdout=subprocess.PIPE)
    if subprocess.run(["tar", "-x", "-C", str(code)], stdin=a.stdout, check=False).returncode or a.wait():
        stop("the registered code could not be taken out of the repository")


def compute(code: Path, work: Path, cuts: dict[str, Path], runs: str, least_runs: int) -> tuple[Path, str]:
    """Record, compute and compare. Shows nothing of the results."""
    for m in ("m7", "m8", "m9"):
        call("cmake", "-S", m, "-B", work / "build" / m, "-DCMAKE_BUILD_TYPE=Release", at=code, what=f"configuring {m}")
        call("cmake", "--build", work / "build" / m, at=code, what=f"building {m}")
    python, build = [sys.executable, "-B"], work / "build"
    for d, cut in cuts.items():
        print(d, flush=True)
        symbols = symbols_of(d)
        # itch-watch has no other clock. So the two recorders are compared on the round one, byte for byte.
        same = ["--file", cut, "--day", d, "--symbols", symbols]
        call(*python, "m7/run_day.py", "--bin", build / "m7", *same, "--dir", work / "watch", at=code, what="m7")
        args = ["--bin", build / "m8", *same, "--dir", work / "round", "--m7", work / "watch"]
        look_again(*python, "m8/run_day.py", *args, at=code, work=work, what="m8, against m7")
        for folder in ("places", "cancels"):
            (work / folder).mkdir(exist_ok=True)
        args = ["--symbols", symbols, "--offset-ms", CLOCKS["places"], "--out", work / "places", "--day", d, cut]
        call(build / "m8" / "itch-place", *args, at=code, what="m8")
        args = ["--one-in", 1, "--quiet-ms", 10, "--light-under", 4, "--pairs", 1, "--symbols", symbols]
        args += ["--offset-ms", CLOCKS["cancels"], "--out", work / "cancels" / d, cut]
        call(build / "m9" / "itch-cancels", *args, at=code, what="m9")

    # The slow version of itch-cancels, on two real stocks of every day. It takes minutes, so the days share the cores.
    def on_real_stocks(d: str) -> str:
        these = ["--itch-cancels", build / "m9" / "itch-cancels", "--day", d, "--file", cuts[d]]
        these += ["--symbols", symbols_of(d), "--table", work / "cancels" / d]
        return look_again(*python, "m11/ref/cancelsref.py", *these, at=code, work=work, what=f"m9 again, {d}")

    with ThreadPoolExecutor(WORKERS) as pool:
        seen = "".join(pool.map(on_real_stocks, cuts))
    these = ["--places", work / "places", "--cancels", work / "cancels", "--days", runs]
    these += ["--least-runs", least_runs]
    fresh = work / "results.tsv"
    call(*python, "m11/confirm.py", *these, "--tsv", fresh, "--quiet", at=code, what="the four numbers")
    ref = (*python, "m11/ref/confirmref.py", *these, "--against", fresh)
    agree = look_again(*ref, at=code, work=work, what="the second version")
    return fresh, agree + seen


def attempt(out: Path) -> int:
    """Every attempt leaves a line beside its results. The next one needs a reason, in again.txt, committed."""
    log = out / "attempts.txt"
    before = len(log.read_text().splitlines()) if log.exists() else 0
    reasons = out / "again.txt"
    said = len([x for x in reasons.read_text().splitlines() if x.strip()]) if reasons.exists() else 0
    if before != said or not all(committed(str(x.relative_to(ROOT))) for x in (log, reasons) if x.exists()):
        stop(
            f"{before} attempts were made: say in {reasons.relative_to(ROOT)}, one line each, why, "
            "and commit it with attempts.txt"
        )
    with log.open("a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S\n"))
    return before + 1


def run(a: argparse.Namespace) -> int:
    at = f"{OUT}/repair_{a.repair}" if a.repair else OUT
    out = ROOT / at
    if (out / "results.tsv").exists() or ever_committed(f"{at}/results.tsv"):
        stop(f"{at}/results.tsv exists: the days are used once")
    if not (out / "started.json").exists():
        stop("run `start` first")
    if not committed(f"{at}/started.json"):
        stop(f"commit and push {at}/started.json first")
    if not pushed(f"{at}/started.json"):
        stop(f"push the commit with {at}/started.json first")
    record = json.loads((out / "started.json").read_text())
    registered_code(record["commit"], a.repair)
    if a.repair and first_record()["commit"] != record["registered_commit"]:
        stop(f"{at}/started.json names another registered commit than the first start")
    if kept_days(a) != record["days"] or tools() != record["tools"]:
        stop(
            "the days or the tools are not the ones that were written down at the start. If it has to stay so, say why "
            f"in {OUT}/again.txt, commit it, and use start --repair"
        )
    work = a.work / (f"repair_{a.repair}" if a.repair else "run")
    here = work / f"attempt_{attempt(out)}"
    if here.exists():
        stop(f"{here} exists")
    take_out(record["commit"], here / "code")
    cuts = {r["day"]: Path(r["at"]) for r in record["days"]}
    fresh, agree = compute(here / "code", here, cuts, in_runs(list(cuts)), LEAST_RUNS)
    text = fresh.read_text()
    if a.repair:
        agree = f"{second_start(record)}\n{agree}"
    (out / "agreement.txt").write_text(agree)
    (out / "results.tsv").write_text(text)
    print(f"registered at {record['registered']}, code of {record['commit']}\n{agree}{text}wrote {at}")
    return 0


def rehearse(a: argparse.Namespace) -> int:
    cuts = {d: a.cuts / f"slice_{d}.itch" for d in OLD_DAYS}
    if any((a.cuts / f"check_{d}.json").exists() for d in DAYS):
        stop("a rehearsal does not go near the folder of the new days")
    data = ROOT.parent / "itch-data"
    new = [data / x / f"slice_{d}.itch" for x in ("m6_test_days", "m11_cuts") for d in DAYS]
    if {c.stat().st_size for c in cuts.values()} & {c.stat().st_size for c in new if c.exists()}:
        stop("one of these files is as long as one of the new days")
    if a.work.exists():
        stop(f"{a.work} exists")
    head = git("rev-parse", "HEAD").stdout.strip()
    if git("status", "--porcelain", "--untracked-files=no").stdout:
        stop("a rehearsal uses the last commit, and there are changes after it")
    take_out(head, a.work / "code")
    fresh, agree = compute(a.work / "code", a.work, cuts, "/".join(OLD_DAYS), len(OLD_DAYS))
    print(f"a rehearsal on days that were used before, code of {head}\n{agree}{fresh.read_text()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["fetch", "check", "start", "run", "rehearse"])
    ap.add_argument("--registered", help="address of the registration")
    ap.add_argument("--commit", help="full hash of the registered commit, or of the repaired code")
    ap.add_argument("--repair", type=int, default=0, metavar="N")
    data = ROOT.parent / "itch-data"
    ap.add_argument("--spy-close", action="append", default=[], metavar="DAY=PRICE", help="published and unadjusted")
    ap.add_argument("--decide", action="append", default=[], metavar="DAY=keep:WHY")
    ap.add_argument("--data", type=Path, default=data, help="where the eight files go")
    ap.add_argument("--m6-work", type=Path, default=data / "m6_test_days", help="M6's five cuts")
    ap.add_argument("--cuts", type=Path, default=data / "m11_cuts", help="the other eight")
    ap.add_argument("--work", type=Path, default=data / "m11_test_days", help="large files")
    a = ap.parse_args()
    a.work, a.m6_work, a.cuts = a.work.resolve(), a.m6_work.resolve(), a.cuts.resolve()
    return {"fetch": fetch, "check": check, "start": start, "run": run, "rehearse": rehearse}[a.step](a)


if __name__ == "__main__":
    sys.exit(main())
