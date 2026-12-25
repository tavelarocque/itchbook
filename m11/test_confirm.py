"""Verdicts with known answers, the steps of the book, both versions on synthetic days, and the runner's refusals."""

from __future__ import annotations

import contextlib
import gzip
import importlib.util
import json
import math
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


confirm = load("m11_confirm", HERE / "confirm.py")
ref = load("m11_ref", HERE / "ref" / "confirmref.py")
run = load("m11_run", HERE / "registered_run.py")
queue = load("m7_test_analysis", HERE.parent / "m7" / "test_analysis.py")  # M7's messy synthetic days
places = load("m10_test_analysis", HERE.parent / "m10" / "test_analysis.py")  # and M10's


@pytest.mark.parametrize(
    ("df", "t", "p"),
    [(1, 6.3138, 0.05), (3, 2.3534, 0.05), (3, 4.5407, 0.01), (4, 2.1318, 0.05), (4, 3.7469, 0.01), (7, 1.8946, 0.05)],
)
def test_the_t_distribution_matches_the_printed_tables(df, t, p):
    for tail in (confirm.upper_tail, ref.tail):
        assert tail(t, df) == pytest.approx(p, abs=2e-5)
        assert tail(-t, df) == pytest.approx(1 - p, abs=2e-5)
        assert tail(0.0, df) == pytest.approx(0.5, abs=1e-6)


def test_holm():
    assert confirm.holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])


def days_of(**over) -> list[dict[str, float]]:
    """Five days on which every claim is clearly true, with some numbers replaced."""
    noise = [0.001, -0.001, 0.0005, -0.0005, 0.0]
    base = {"A_back": 0.0, "A_front": 0.0, "W_own": -0.013, "W_follow": -0.008}
    out = []
    for i, e in enumerate(noise):
        day = {f"{rule}:{k}": v + e for rule in confirm.RULES for k, v in base.items()}
        out.append(day | {k.replace("__", ":"): v[i] for k, v in over.items()})
    return out


def said(days) -> dict[str, tuple[str, str]]:
    return {r["claim"].key: (r["verdict"], r["size"]) for r in confirm.verdicts(days)}


def test_every_verdict_can_happen():
    assert said(days_of()) == {
        "A_back": ("confirmed", ""), "A_front": ("confirmed", ""),
        "W_own": ("confirmed", "smaller than 0.02"), "W_follow": ("confirmed", ""),
    }  # fmt: skip
    # The lock rules point the other way.
    v = said(days_of(lock__W_own=[0.01, -0.01, 0.0, 0.002, -0.001]))
    assert v["W_own"][0] == "depends on the disputed fills"
    assert v["W_follow"][0] == "confirmed"
    # The wrong side of the bound, and a number as large as the size that matters.
    v = said(days_of(checked__A_front=[-0.03] * 4 + [-0.028], checked__W_own=[-0.03, -0.031, -0.029, -0.03, -0.028]))
    assert v["A_front"][0] == "not shown"
    assert v["W_own"] == ("confirmed", "may be 0.02 or more")
    # A day without a number, under either rule: no test, and Holm still counts four.
    for rule in confirm.RULES:
        v = confirm.verdicts(days_of(**{f"{rule}__A_back": [0.0, 0.001, math.nan, 0.0, 0.0]}))
        assert v[0]["verdict"] == "no test"
        assert min(r["holm"]["both"] for r in v) == pytest.approx(
            4 * min(max(r[rule]["p"] for rule in confirm.RULES) for r in v)
        )


def test_neighbouring_days_are_paid_for():
    x = [-0.013, -0.011, -0.016, -0.009, -0.014]
    c = next(c for c in confirm.CLAIMS if c.key == "W_own")
    t = -np.mean(x) / (1.5 * np.std(x, ddof=1) / math.sqrt(5))
    assert confirm.p_value(x, c) == pytest.approx(confirm.upper_tail(t, 4))
    mean, low, high = confirm.interval(x)
    assert (mean, high - mean) == pytest.approx((np.mean(x), 1.5 * 2.7764 * np.std(x, ddof=1) / math.sqrt(5)), rel=1e-4)
    assert mean - low == pytest.approx(high - mean)


def test_holm_can_stop_a_claim_that_would_pass_alone():
    weak = [-0.002, -0.009, -0.006, -0.003, -0.005]
    c = next(c for c in confirm.CLAIMS if c.key == "W_own")
    assert 0.025 < confirm.p_value(weak, c) < 0.05
    assert said(days_of(checked__W_own=weak))["W_own"][0] == "confirmed"  # the last of the four needs only 0.05
    both = said(days_of(checked__W_own=weak, checked__A_back=[-0.02 - x for x in weak]))
    assert both["W_own"][0] == both["A_back"][0] == "not shown"
    # The larger p of the two rules is what Holm sees.
    both = said(days_of(lock__W_own=weak, lock__A_back=[-0.02 - x for x in weak]))
    assert both["W_own"][0] == both["A_back"][0] == "depends on the disputed fills"


def test_a_day_needs_five_stocks():
    per = {"checked:W_own": dict.fromkeys("ABCDE", 1.0), "lock:W_own": dict.fromkeys("ABCD", 1.0)}
    assert confirm.day_means(per) == {"checked:W_own": 1.0}


def book(ahead, queue, opposite=1000, busy=0, quiet=10**8, how=0):
    """One ghost, in the words of m9/analyse.py."""
    return ahead, queue, opposite, busy, quiet, how


def made(rows) -> confirm.m9.Places:
    ahead, queue, opposite, busy, quiet, how = (np.array(x) for x in zip(*rows, strict=True))
    n = len(rows)
    blank = np.zeros(n)
    return confirm.m9.Places(
        how=how, cell=blank.astype(int), loose=blank.astype(int), quiet=quiet >= 10**7, light=np.ones(n, bool),
        tiny=blank.astype(bool), front=ahead == 0, shares=blank, value=blank, late=blank, lost=blank, drift=blank,
        book={
            "ahead": ahead / np.maximum(queue, 1), "imbalance": (queue - opposite) / (queue + opposite),
            "queue": np.log2(np.maximum(queue, 1)), "pace": np.log2(1 + busy), "calm": np.log10(1 + quiet),
        },
    )  # fmt: skip


def test_the_steps_of_the_book():
    def steps(rows):
        return len(np.unique(confirm.cells(made(rows))))

    # Place: nobody ahead, up to a quarter, a half, three quarters, more. The edges belong to the lower step.
    for ahead, n in (((0, 1, 250), 2), ((250, 251, 500), 2), ((500, 501, 750, 751), 3), ((751, 999), 1)):
        assert steps([book(a, 1000) for a in ahead]) == n
    # Size: quarters of the ordinary moments. Withdrawals do not move them.
    sizes = [100, 200, 300, 400]
    usual = [book(0, q, opposite=q) for q in sizes for _ in range(25)]
    assert steps(usual) == 4
    assert steps(usual + [book(0, 10**6, opposite=10**6, how=1)] * 500) == 4
    # Share of both queues: an exact fifth goes up.
    assert steps([book(0, 200, 800), book(0, 200, 801)]) == 2
    assert steps([book(0, 200, 800), book(0, 200, 799)]) == 1
    # Time since the last change.
    assert steps([book(0, 100, quiet=q) for q in (10**7 - 1, 10**7, 10**8 - 1, 10**8, 10**9)]) == 4


def test_the_reference_uses_the_same_words():
    rng = np.random.default_rng(5)
    seen = set()
    for _ in range(200):
        spread = rng.choice([0.002, 0.01, 0.03])
        days = [
            {
                f"{r}:{c.key}": c.bound + c.sign * 0.012 + spread * rng.normal()
                for r in confirm.RULES
                for c in confirm.CLAIMS
            }
            for _ in range(5)
        ]
        rows = confirm.verdicts(days)
        p = {
            r: {k: ref.probability(np.array([d[f"{r}:{k}"] for d in days]), ref.BOUND[k], ref.UP[k]) for k in ref.BOUND}
            for r in confirm.RULES
        }
        want = ref.words(p["checked"], p["lock"], dict.fromkeys(ref.BOUND, True))
        assert {r["claim"].key: r["verdict"] for r in rows} == want
        seen |= set(want.values())
    assert seen == {"confirmed", "not shown", "depends on the disputed fills"}


@contextlib.contextmanager
def changed(path: Path):
    """The head and the rows of a table, written back as they are left."""
    with gzip.open(path, "rt") as f:
        head, *rows = [x.rstrip("\n").split("\t") for x in f]
    yield head, rows
    with gzip.open(path, "wt") as f:
        f.writelines("\t".join(x) + "\n" for x in [head, *rows])


def synthetic(d: Path, days: list[str]) -> list[str]:
    for i, day in enumerate(days):
        for k, place in enumerate(("p0", "p4")):
            (d / "places" / place).mkdir(parents=True, exist_ok=True)
            queue.messy(d / "places" / place, day, 10 * i + k, 6000)
        one = d / "one"
        one.mkdir(exist_ok=True)
        places.messy(one, 30 + i, 60_000)
        (d / "cancels").mkdir(exist_ok=True)
        # M10's days fill alike under both rules, and always have somebody behind. Here a third of the lock fills
        # are missing, and on the second day all of BBB's. A third of the orders stood last.
        with changed(one / f"{places.DAY}.scenes.tsv.gz") as (head, rows):
            at = {k: j for j, k in enumerate(head)}
            for n, r in enumerate(rows):
                if n % 3 == 0 and r[at["how"]] in "01":  # an ordinary order that stands last has itself behind it
                    r[at["ahead"]] = str(int(r[at["level"]]) - int(r[at["size"]]))
            stock = [r[at["locate"]] for r in rows]
        with changed(one / f"{places.DAY}.fills.tsv.gz") as (head, rows):
            row, rules = head.index("row"), head.index("rules")
            gone = [
                r[rules] == "2" and (n % 3 == 0 or (i == 1 and stock[int(r[row])] == "2")) for n, r in enumerate(rows)
            ]
            rows[:] = [r for r, x in zip(rows, gone, strict=True) if not x]
        for f in one.iterdir():
            f.rename(d / "cancels" / f.name.replace(places.DAY, day))
    these = ["--places", d / "places", "--cancels", d / "cancels", "--days", ",".join(days), "--rebates", "2026"]
    return [*these, "--least-stocks", "1"]


def test_both_versions_agree_on_messy_days(tmp_path):
    random.seed(1)
    these = synthetic(tmp_path, ["20200101", "20200102"])
    out = tmp_path / "results.tsv"

    def python(script, *args):
        cmd = [sys.executable, "-B", HERE / script, *these, *args]
        return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)

    first = python("confirm.py", "--tsv", out, "--quiet")
    assert first.returncode == 0, first.stderr
    assert first.stdout == ""
    lines = [x.split("\t") for x in out.read_text().splitlines()]
    assert len(lines) == 9
    assert all(x not in ("nan", "") for row in lines[1:] for x in row[2:6])
    assert {row[-1] for row in lines[5:]} == {"2/1"}  # BBB has no lock fills on the second day
    second = python("ref/confirmref.py", "--against", out)
    assert second.returncode == 0, second.stdout + second.stderr
    # And it notices a number that is off by a thousandth of a tick, and another count of stocks.
    for column, wrong in ((9, f"{float(lines[7][9]) + 0.001:.6f}"), (11, "1/2")):
        bad = [list(x) for x in lines]
        bad[7][column] = wrong
        out.write_text("\n".join("\t".join(x) for x in bad) + "\n")
        assert python("ref/confirmref.py", "--against", out).returncode == 1


def test_the_random_markets_are_made_by_m6s_generator():
    markets = load("m11_markets", HERE / "random_markets.py")
    slow = load("m6_synth", markets.SYNTH)
    fast = markets.market("young")["stream"](15_000, 5, seconds=2000)
    assert fast == slow.stream(15_000, 5, seconds=2000)
    others = {name: markets.market(name)["stream"](15_000, 5, seconds=2000) for name in markets.MARKETS}
    assert len(set(others.values())) == len(markets.MARKETS)


# ---- the runner, in a small repository of its own ----------------------------------------------
class Repo:
    """A repository with a registered commit, M6's manifest and five made-up cuts."""

    def __init__(self, d: Path, monkeypatch, capsys):
        self.d, self.capsys, self.monkeypatch = d, capsys, monkeypatch
        (d / "repo" / "m11").mkdir(parents=True)
        (d / "repo" / "m6").mkdir()
        self.script = d / "repo" / "m11" / "registered_run.py"
        self.script.write_bytes((HERE / "registered_run.py").read_bytes())
        self.git("init", "-q")
        self.save("the plan")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.git("tag", run.TAG)
        self.m6 = d / "m6"
        self.m6.mkdir()
        for day in run.DAYS:
            (self.m6 / f"slice_{day}.itch").write_text(day)
        self.manifest()
        self.save("the days")
        self.module = load("m11_run_in_repo", self.script)
        self.seen = []
        monkeypatch.setattr(self.module, "compute", self.compute)

    def compute(self, code, work, cuts, symbols, rebates):
        self.seen.append((list(cuts), symbols, rebates, (code / "m11" / "registered_run.py").exists()))
        if self.breaks:
            self.module.stop("something failed")
        (work / "results.tsv").write_text("numbers\n")
        return work / "results.tsv", "MATCH\n"

    breaks = False

    def manifest(self, verdicts=("keep",) * 5, days=run.DAYS, check=None):
        rows = [["day", "sha256", "verdict"], *([d, "aa", v] for d, v in zip(days, verdicts, strict=True))]
        (self.d / "repo" / "m6" / "manifest.tsv").write_text("# x\n" + "\n".join("\t".join(r) for r in rows) + "\n")
        for d, v in zip(run.DAYS, verdicts, strict=True):
            (self.m6 / f"check_{d}.json").write_text(json.dumps({"sha256": "aa", "verdict": v} | (check or {})))

    def git(self, *a) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@t"]
        p = subprocess.run(["git", "-C", self.d / "repo", *who, *a], capture_output=True, text=True, check=True)
        return p.stdout

    def save(self, text: str) -> None:
        self.git("add", "-A")
        self.git("commit", "--allow-empty", "-qm", text)

    def do(self, *args) -> str:
        where = ["--m6-work", self.m6, "--work", self.d / "work"]
        self.monkeypatch.setattr(sys, "argv", ["registered_run.py", *map(str, [*args, *where])])
        try:
            self.module.main()
        except SystemExit as e:
            return str(e)
        return self.capsys.readouterr().out

    def start(self, *more) -> str:
        return self.do("start", "--registered", "https://osf.io/abcde", "--commit", self.commit, *more)


@pytest.fixture
def repo(tmp_path, monkeypatch, capsys):
    return Repo(tmp_path, monkeypatch, capsys)


def test_an_honest_run(repo):
    assert "stopped" not in repo.start()
    assert "commit and push" in repo.do("run")
    repo.save("started")
    assert "MATCH" in repo.do("run")
    assert repo.seen == [(run.DAYS, run.SYMBOLS, "2026", True)]
    assert "used once" in repo.do("run")
    assert "used before" in repo.start()
    # Committed and then deleted: the history remembers.
    repo.save("results")
    repo.git("rm", "-rq", run.OUT)
    repo.save("nothing to see")
    assert "used before" in repo.start()
    repo.git("checkout", "-q", "HEAD~2", "--", f"{run.OUT}/started.json")
    repo.save("again")
    assert "used once" in repo.do("run")


def test_an_attempt_that_broke_needs_a_reason(repo):
    repo.start()
    repo.save("started")
    repo.breaks = True
    assert "something failed" in repo.do("run")
    repo.breaks = False
    assert "1 attempts were made" in repo.do("run")
    why = repo.d / "repo" / run.OUT / "again.txt"
    why.write_text("the disk was full\n")
    assert "commit it" in repo.do("run")
    repo.save("why")
    assert "MATCH" in repo.do("run")
    assert len((why.parent / "attempts.txt").read_text().splitlines()) == 2


def test_start_refuses(repo):
    url = "https://osf.io/abcde"
    assert "address" in repo.do("start", "--commit", repo.commit)
    assert "address" in repo.do("start", "--commit", repo.commit, "--registered", "https://example.com/abcde")
    assert "full hash" in repo.do("start", "--registered", url, "--commit", repo.commit[:10])
    assert "full hash" in repo.do("start", "--registered", url, "--commit", "0" * 40)
    head = repo.git("rev-parse", "HEAD").strip()
    assert "the tag" in repo.do("start", "--registered", url, "--commit", head)
    repo.save("later")
    for commit in (head, repo.git("rev-parse", "HEAD").strip()):  # the plan would be as old as the days, or younger
        repo.git("tag", "-f", run.TAG, commit)
        assert "before the manifest" in repo.do("start", "--registered", url, "--commit", commit)


def test_the_script_itself_is_registered(repo):
    repo.script.write_text(repo.script.read_text() + "\n# changed\n")
    assert "this script is not" in repo.start()


def test_days(repo):
    def with_manifest(*a, **k) -> str:
        repo.manifest(*a, **k)
        repo.save("manifest")
        try:
            return ",".join(r["day"] for r in repo.module.kept_days(repo.m6))
        except SystemExit as e:
            return str(e)

    keep = ["keep"] * 5
    repo.manifest(["keep"] * 4 + ["drop"])
    with pytest.raises(SystemExit, match="commit"):
        repo.module.kept_days(repo.m6)
    repo.git("update-index", "--assume-unchanged", "m6/manifest.tsv")
    with pytest.raises(SystemExit, match="commit"):
        repo.module.kept_days(repo.m6)
    repo.git("update-index", "--no-assume-unchanged", "m6/manifest.tsv")
    assert with_manifest(["keep", "drop", "keep", "keep", "keep"]) == ",".join(run.DAYS[:1] + run.DAYS[2:])
    assert "3 days are left" in with_manifest(["keep"] * 3 + ["drop"] * 2)
    assert "registered days" in with_manifest(keep, run.DAYS[::-1])
    assert "differ" in with_manifest(keep, check={"sha256": "bb"})
    assert "differ" in with_manifest(["keep"] * 4 + ["drop"], check={"verdict": "keep"})
    assert with_manifest(["keep"] * 4 + ["drop"], check={"verdict": "look"}) == ",".join(run.DAYS[:4])
    (repo.m6 / f"slice_{run.DAYS[1]}.itch").write_text(run.DAYS[0])
    assert "same cut" in with_manifest(keep, check={"verdict": "keep"})


def test_the_days_and_tools_cannot_change_after_the_start(repo, monkeypatch):
    repo.start()
    repo.save("started")
    cut = repo.m6 / f"slice_{run.DAYS[0]}.itch"
    cut.write_text("another day")
    assert "written down at the start" in repo.do("run")
    cut.write_text(run.DAYS[0])
    monkeypatch.setattr(repo.module, "tools", lambda: {"python": "4"})
    assert "written down at the start" in repo.do("run")
    assert repo.seen == []


def test_a_repair_stands_beside_the_first_results(repo):
    assert "needs the first results" in repo.start("--repair", 1)
    repo.start()
    repo.save("started")
    repo.do("run")
    repo.save("results")
    (repo.d / "repo" / "fix.txt").write_text("x")
    repo.save("a fix")
    repo.commit = repo.git("rev-parse", "HEAD").strip()
    assert "stopped" not in repo.start("--repair", 1)
    repo.save("started again")
    assert "MATCH" in repo.do("run", "--repair", 1)
    out = repo.d / "repo" / run.OUT
    assert (out / "results.tsv").exists()
    assert (out / "repair_1" / "results.tsv").exists()


def test_a_rehearsal_stays_away_from_the_new_days(repo):
    assert "does not go near" in repo.do("rehearse") or "No such file" in repo.do("rehearse")
    for f in repo.m6.glob("check_*"):
        f.unlink()
    new = repo.d / "itch-data" / "m6_test_days"
    new.mkdir(parents=True)
    for d in run.OLD_DAYS:
        (repo.m6 / f"slice_{d}.itch").write_text("a new day under an old name")
    (new / f"slice_{run.DAYS[2]}.itch").write_text("a new day under an old name")
    assert "as long as" in repo.do("rehearse")
    (new / f"slice_{run.DAYS[2]}.itch").unlink()
    assert "MATCH" in repo.do("rehearse", "--work", repo.d / "elsewhere")
    assert not (repo.d / "repo" / run.OUT).exists()
