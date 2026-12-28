"""What m12/registered_run.py refuses, in a small repository of its own, and the whole way on a synthetic day."""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
URL = "https://osf.io/abcde"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run = load("m12_run", ROOT / "m12" / "registered_run.py")
NAMES = {**run.load("m6").FILES, **run.the.FILES}


class Repo:
    """A repository with a registered commit, the two manifests and thirteen made-up files."""

    breaks = False

    def __init__(self, d: Path, monkeypatch, capsys):
        self.d, self.at, self.data = d, d / "repo", d / "data"
        self.capsys, self.monkeypatch = capsys, monkeypatch
        for x in ("m6", "m11", "m12"):
            (self.at / x).mkdir(parents=True)
        self.data.mkdir()
        (self.at / "data").mkdir()
        for script in run.SCRIPTS:
            (self.at / script).write_bytes((ROOT / script).read_bytes())
        (self.at / "data" / "manifest.tsv").write_text("day\tfile\tbytes\tsha256\n")
        self.git("init", "-q")
        self.save("the plan")
        self.commit = self.head()
        self.git("tag", run.TAG)
        self.git("init", "-q", "--bare", d / "server")
        self.git("remote", "add", "origin", d / "server")
        for day in run.the.DAYS:
            (self.data / NAMES[day]).write_text(f"messages of {day}")
        self.manifests()
        self.save("the days")
        self.module, self.seen = load("m12_run_in_repo", self.at / "m12" / "registered_run.py"), []
        monkeypatch.setattr(self.module, "compute", self.compute)
        monkeypatch.setattr(self.module, "page", lambda code, out, runs: self.pages.append((out.name, runs)))
        self.pages = []

    def why(self, text="there is a reason") -> None:
        with (self.at / run.OUT / "again.txt").open("a") as f:
            f.write(text + "\n")

    def compute(self, code, work, files, runs, least_runs):
        self.seen.append((list(files), runs, least_runs, (code / "m12" / "registered_run.py").exists()))
        if self.breaks:
            self.module.stop("something failed")
        (work / "ticks").mkdir()
        for d in files:
            (work / "ticks" / f"ticks_{d}.tsv").write_text(d)
        (work / "results.tsv").write_text("numbers\n")
        (work / run.STRICT).write_text("numbers without M6\n")
        return work / "results.tsv", "MATCH\n"

    def manifests(self, drop=(), first=None, say="drop"):
        for part, days in (("m6", run.the.M6_DAYS), ("m11", list(run.the.FILES))):
            rows = [["day", "file", "bytes", "sha256", "spy_close", "verdict", "why"]]
            for d in first or days if part == "m6" else days:
                x = (self.data / NAMES[d]).read_bytes()
                verdict = say if d in drop else "keep"
                rows.append([d, NAMES[d], str(len(x)), hashlib.sha256(x).hexdigest(), "1", verdict, "rules"])
            text = f"# registered at {URL}\n" + "\n".join("\t".join(r) for r in rows) + "\n"
            (self.at / part / "manifest.tsv").write_text(text)

    def git(self, *a) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@t"]
        p = subprocess.run(["git", "-C", self.at, *who, *map(str, a)], capture_output=True, text=True, check=True)
        return p.stdout

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def save(self, text: str) -> None:
        self.git("add", "-A")
        self.git("commit", "--allow-empty", "-qm", text)

    def push(self, text: str) -> None:
        self.save(text)
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")

    def do(self, *args) -> str:
        where = ["--data", self.data, "--work", self.d / "work"]
        self.monkeypatch.setattr(sys, "argv", ["registered_run.py", *map(str, [args[0], *where, *args[1:]])])
        try:
            self.module.main()
        except SystemExit as e:
            return str(e)
        return self.capsys.readouterr().out

    def start(self, *more, commit=None, url=URL) -> str:
        return self.do("start", "--registered", url, "--commit", commit or self.commit, *more)


@pytest.fixture
def repo(tmp_path, monkeypatch, capsys):
    return Repo(tmp_path, monkeypatch, capsys)


def test_an_honest_run(repo):
    assert "run `start` first" in repo.do("run")
    assert "wrote" in repo.start()
    assert "commit and push" in repo.do("run")
    repo.save("started")
    assert "push the commit" in repo.do("run")
    repo.push("started")
    assert "MATCH" in repo.do("run")
    december = ",".join(d for d in run.the.DAYS if d.startswith("202512"))
    assert repo.seen == [
        (run.the.DAYS, f"20210713/20210813/{december}/20260515,20260518/20260612", 4, True),
    ]
    assert (repo.at / run.OUT / "ticks_20260612.tsv").exists() and (repo.at / run.OUT / run.STRICT).exists()
    assert "used once" in repo.do("run") and "used before" in repo.start()
    repo.save("results")
    repo.git("rm", "-rq", run.OUT)
    repo.save("nothing to see")
    assert "used before" in repo.start()  # the history remembers


def test_an_attempt_that_broke_needs_a_reason(repo):
    repo.start()
    repo.push("started")
    repo.breaks = True
    assert "something failed" in repo.do("run")
    repo.breaks = False
    assert "1 attempts were made" in repo.do("run")
    (repo.at / run.OUT / "again.txt").write_text("the disk was full\n")
    assert "commit it" in repo.do("run")
    repo.save("why")
    assert "MATCH" in repo.do("run")


def test_start_refuses(repo):
    assert "address" in repo.start(url="https://example.com/abcde")
    assert "full hash" in repo.start(commit=repo.commit[:10]) and "full hash" in repo.start(commit="0" * 40)
    assert "the tag" in repo.start(commit=repo.head())
    late = repo.head()
    repo.git("tag", "-f", run.TAG, late)
    assert "has to come before m6/manifest.tsv" in repo.start(commit=late)
    repo.save("a plan made after the days")
    repo.git("tag", "-f", run.TAG, repo.head())
    assert "has to come before m6/manifest.tsv" in repo.start(commit=repo.head())


@pytest.mark.parametrize("script", run.SCRIPTS)
def test_the_scripts_are_registered_too(repo, script):
    (repo.at / script).write_text((repo.at / script).read_text() + "\n# changed\n")
    assert f"{script} is not the one" in repo.start()


def test_the_files_have_to_be_the_checked_ones(repo):
    for part in ("m6", "m11"):
        at = repo.at / part / "manifest.tsv"
        text = at.read_text()
        at.write_text(text + "# more\n")
        assert f"commit {part}/manifest.tsv first" in repo.start()
        at.write_text(text)
    file = repo.data / NAMES["20251217"]
    text = file.read_text()
    for wrong in (text[:-1] + "x", text + "x"):
        file.write_text(wrong)
        assert "S121725-v50.txt.gz is not the file that was checked" in repo.start()
    file.unlink()
    assert "S121725-v50.txt.gz is not the file" in repo.start()
    file.write_text(text)
    assert "wrote" in repo.start()
    repo.push("started")
    file.write_text(text[::-1])
    assert "S121725-v50.txt.gz is not the file" in repo.do("run")


def test_dropped_days(repo):
    def days(**k) -> str:
        repo.manifests(**k)
        repo.save("manifests")
        try:
            return ",".join(r["day"] for r in repo.module.kept_days(repo.data))
        except SystemExit as e:
            return str(e)

    every = run.the.DAYS
    assert days() == ",".join(every)
    assert days(drop=["20210713", "20251217"]) == ",".join(d for d in every if d not in ("20210713", "20251217"))
    assert "3 runs of days are left" in days(drop=["20210713", "20260612"])
    assert "neither keep nor drop" in days(drop=["20251217"], say="look")
    assert "registered days" in days(first=run.the.M6_DAYS[::-1])


def test_the_days_and_tools_cannot_change_after_the_start(repo, monkeypatch):
    repo.start()
    repo.push("started")
    monkeypatch.setattr(repo.module.the, "tools", lambda: {"python": "4"})
    assert "are not the ones" in repo.do("run")
    monkeypatch.undo()
    monkeypatch.setattr(repo.module, "compute", repo.compute)
    repo.manifests(drop=["20251217"])
    repo.push("another opinion")
    assert "are not the ones" in repo.do("run")
    repo.why("the file of 17 December was damaged")
    repo.push("why")
    assert "wrote" in repo.start("--repair", 1)
    record = json.loads((repo.at / run.OUT / "repair_1" / "started.json").read_text())
    assert record["dropped"] == ["20251217"] and "20251217" not in [r["day"] for r in record["days"]]


def new_code(repo) -> str:
    at = repo.at / "m12" / "registered_run.py"
    at.write_text(at.read_text() + "# fixed\n")
    repo.save("the repair")
    return repo.head()


def test_a_repair_stands_beside_the_first_results(repo):
    repo.start()
    repo.push("started")
    repo.do("run")
    repo.push("results")
    late = new_code(repo)
    assert "needs its reason" in repo.start("--repair", 1, commit=late)
    repo.why()
    assert "needs its reason" in repo.start("--repair", 1, commit=late)  # not committed
    repo.push("why")
    assert "wrote" in repo.start("--repair", 1, commit=late)
    repo.push("started again")
    said = repo.do("run", "--repair", 1)
    assert "MATCH" in said and f"NOT the registered code, which is {repo.commit}" in said
    assert (repo.at / run.OUT / "repair_1" / "results.tsv").exists() and (repo.at / run.OUT / "results.tsv").exists()
    assert (repo.at / run.OUT / "repair_1" / "agreement.txt").read_text().startswith("NOT the registered code")
    assert "NOT" not in (repo.at / run.OUT / "agreement.txt").read_text()
    assert [x for x, _ in repo.pages] == ["test_days", "repair_1"] and repo.pages[0][1].endswith("/20260612")


def test_a_repair_is_no_way_around_the_registration(repo):
    """An outside review ran code that was never registered as a repair of a run that was never begun."""
    late = new_code(repo)
    out = repo.at / run.OUT
    out.mkdir(parents=True)
    (out / "again.txt").write_text("there is a reason\n")
    repo.push("a reason")
    assert "committed and pushed" in repo.start("--repair", 1, commit=late)
    (out / "again.txt").unlink()
    out.rmdir()
    repo.git("checkout", "-q", repo.commit, "--", "m12/registered_run.py")
    repo.push("back")
    assert "wrote" in repo.start()
    (out / "again.txt").write_text("there is a reason\n")
    repo.save("started, and not pushed")
    late = new_code(repo)
    assert "committed and pushed" in repo.start("--repair", 1, commit=late)
    repo.push("started")
    assert "needs the first results" in repo.start("--repair", 1, commit=late)  # nothing broke off, nothing changed
    record = out / "started.json"
    text = record.read_text()
    record.write_text(text.replace(repo.commit, late))
    repo.push("another commit in the record")
    assert "does not name the commit of the tag" in repo.start("--repair", 1, commit=late)
    record.write_text(text)
    (out / "attempts.txt").write_text("2027-01-01 10:00:00\n")
    repo.push("an attempt")
    assert "wrote" in repo.start("--repair", 1, commit=late)


def test_a_record_written_by_hand_starts_no_repair(repo):
    late = new_code(repo)
    at = repo.at / run.OUT / "repair_1" / "started.json"
    at.parent.mkdir(parents=True)
    record = {"registered": URL, "commit": late, "registered_commit": late, "repair": 1}
    record |= {"days": repo.module.kept_days(repo.data), "dropped": [], "tools": repo.module.the.tools()}
    at.write_text(json.dumps(record))
    repo.push("a record by hand")
    assert "started.json of the first start" in repo.do("run", "--repair", 1)
    first = repo.at / run.OUT / "started.json"
    first.write_text(json.dumps(record | {"commit": repo.commit, "registered_commit": repo.commit, "repair": 0}))
    repo.push("and a first start")
    assert "another registered commit" in repo.do("run", "--repair", 1)
    assert repo.seen == []


def test_a_repair_after_the_tools_changed(repo, monkeypatch):
    repo.start()
    repo.push("started")
    monkeypatch.setattr(repo.module.the, "tools", lambda: {"python": "4"})
    assert "are not the ones" in repo.do("run")
    late = new_code(repo)
    assert "needs its reason" in repo.start("--repair", 1, commit=late)
    repo.git("checkout", "-q", repo.commit, "--", "m12/registered_run.py")
    repo.why("the system was updated")
    repo.save("why, and the registered code again")
    assert "wrote" in repo.start("--repair", 1)  # the likely case: other tools, and the same code
    repo.push("started again")
    said = repo.do("run", "--repair", 1)
    assert "A second start with the registered code" in said and "NOT" not in said


def test_the_server_itself_is_asked(repo):
    repo.start()
    repo.save("started")
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")  # this copy believes that it was pushed
    assert "push the commit" in repo.do("run")


def test_the_manifests_name_the_files_of_the_plan(repo):
    at = repo.at / "m11" / "manifest.tsv"
    text = at.read_text()
    at.write_text(text.replace(NAMES["20210713"], "another.gz"))
    repo.save("another file")
    assert "names another file than the plan" in repo.start()
    at.write_text(text)
    repo.save("the right file")
    assert "wrote" in repo.start()
    record = json.loads((repo.at / run.OUT / "started.json").read_text())
    assert record["commits_of_the_manifests"] == {"m6/manifest.tsv": 1, "m11/manifest.tsv": 3}


def test_the_hashes_of_october(repo):
    (repo.at / "data" / "manifest.tsv").write_text(f"day\tfile\tbytes\tsha256\nx\t{NAMES['20210713']}\t1\t{'a' * 64}\n")
    repo.save("a hash of October")
    with pytest.raises(SystemExit) as e:
        repo.module.listed()
    assert "20210713: m11/manifest.tsv has another hash than in October" in str(e.value)
    repo.manifests(drop=["20210713"])  # a day that is dropped stops nobody
    repo.save("dropped")
    assert repo.module.listed()[1] == ["20210713"]


def test_a_disagreement_shows_no_result(tmp_path):
    code = "print('stay checked mean: 0.036, second version 0.035')\nprint('9 numbers, 4 differences')\n"
    code += "raise SystemExit(1)"
    with pytest.raises(SystemExit) as e:
        run.look_again(sys.executable, "-c", code, at=tmp_path, work=tmp_path, what="the numbers")
    said = str(e.value)
    assert "4 differences" in said and "0.036" not in said and "0.035" not in said
    kept = (tmp_path / "the_numbers.txt").read_bytes()
    assert b"0.036" in kept and hashlib.sha256(kept).hexdigest() in said


def test_a_rehearsal_wants_the_old_days(repo):
    (repo.at / "data" / "manifest.tsv").write_text(
        "day\tfile\tbytes\tsha256\n" + "".join(f"{d}\t{f}\t1\t{'a' * 64}\n" for d, f in run.OLD_FILES.items())
    )
    repo.save("old days")
    for f in run.OLD_FILES.values():
        (repo.data / f).write_text("something else")
    assert "is not the old day" in repo.do("rehearse")
    (repo.at / "m12" / "registered_run.py").write_text("# changed\n")
    assert "uses the last commit" in repo.do("rehearse")


def test_the_whole_way(tmp_path, capsys):
    """compute itself on two synthetic days: the build, the stocks, the makers, the claims and the second version."""
    sys.path.insert(0, str(ROOT / "m6" / "ref"))
    import synth

    code, files = tmp_path / "code", {}
    code.mkdir()
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True, check=True).stdout
    for x in tracked.splitlines():
        if x.startswith(("include/", "src/", "cmake/", "m6/", "m7/", "m9/", "m11/", "m12/", "m4", "results/m4")):
            (code / x).parent.mkdir(parents=True, exist_ok=True)
            (code / x).write_bytes((ROOT / x).read_bytes())
    # The synthetic days are short, so the rule for the stocks has to let them through.
    rule = code / "m12" / "confirm_runs.py"
    text = rule.read_text()
    old = "ONE_TICK, PRICE, SHARES, SECONDS = 0.90, 5.0, 100_000, 20_000"
    assert old in text
    rule.write_text(text.replace(old, "ONE_TICK, PRICE, SHARES, SECONDS = 0.0, 0.0, 1, 1"))
    ref = code / "m12" / "ref" / "confirmref.py"
    text = ref.read_text()
    for a, b in ((">= 100_000", ">= 1"), ("Fraction(9, 10)", "0"), (">= 20_000", ">= 1"), (">= 5 ", ">= 0 ")):
        assert a in text
        text = text.replace(a, b)
    ref.write_text(text)
    for k, d in enumerate(("20191230", "20200130", "20251217")):
        files[d] = tmp_path / f"{d}.gz"
        data = bytearray(synth.stream(20_000, seed=40 + k, seconds=400))
        if d == "20251217":  # no flag that says whether something is a fund, so the rule finds nothing
            i = 0
            while i < len(data):
                if data[i + 2 : i + 3] == b"R":
                    data[i + 2 + 33] = ord(" ")
                i += 2 + int.from_bytes(data[i : i + 2], "big")
        files[d].write_bytes(gzip.compress(data))
    fresh, agree = run.compute(code, tmp_path / "work", files, "/".join(files), 2)
    assert agree.endswith("MATCH\n") and agree.count("MATCH\n") == 4 and "no test" in fresh.read_text()
    assert agree.count(": 42 runs, ") == 2  # three stocks on each day once more on the slow exchange
    said = capsys.readouterr().out
    assert "finds no stock, so this day has no number" in said and "the numbers of the claims again" in said
    head, first = (x.split("\t") for x in fresh.read_text().splitlines()[:2])
    assert first[head.index("20251217")] == "nan" and first[-1].endswith("/0")
    strict = (tmp_path / "work" / run.STRICT).read_text().split("\n")[0]
    assert "20200130" in strict and "20251217" not in strict  # one of M6's days
    assert not list((tmp_path / "work").rglob("*.ev"))  # they would fill the disk
    out = tmp_path / "out"
    out.mkdir()
    for f in (fresh, tmp_path / "work" / run.STRICT, *(tmp_path / "work" / "ticks").glob("*.tsv")):
        (out / f.name).write_bytes(f.read_bytes())
    run.page(code, out, "/".join(files))
    assert "## Without M6's five days" in (out / "report.md").read_text() and (out / "report.png").exists()
