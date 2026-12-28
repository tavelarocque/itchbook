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
from types import SimpleNamespace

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


ALONE = [[0], [1], [2], [3], [4]]  # five days, each a run of its own


def days_of(**over) -> list[dict[str, float]]:
    """Five days on which every claim is clearly true, with some numbers replaced."""
    noise = [0.001, -0.001, 0.0005, -0.0005, 0.0]
    base = {"A_back": 0.0, "W_own": -0.013}
    out = []
    for i, e in enumerate(noise):
        day = {f"{rule}:{k}": v + e for rule in confirm.RULES for k, v in base.items()}
        out.append(day | {k.replace("__", ":"): v[i] for k, v in over.items()})
    return out


def said(days) -> dict[str, str]:
    return {r["claim"].key: r["verdict"] for r in confirm.verdicts(days, ALONE)}


def test_every_verdict_can_happen():
    assert said(days_of()) == dict.fromkeys(("A_back", "W_own"), "confirmed")
    # The lock rules point the other way.
    v = said(days_of(lock__W_own=[0.01, -0.01, 0.0, 0.002, -0.001]))
    assert v["W_own"] == "depends on the disputed fills"
    assert v["A_back"] == "confirmed"
    # The wrong side of the bound.
    assert said(days_of(checked__A_back=[-0.03] * 4 + [-0.028]))["A_back"] == "not shown"
    # Three runs with a number, under either rule: no test, and Holm still counts two.
    for rule in confirm.RULES:
        v = confirm.verdicts(days_of(**{f"{rule}__A_back": [0.0, 0.001, math.nan, math.nan, 0.0]}), ALONE)
        assert v[0]["verdict"] == "no test"
        assert min(r["holm"]["both"] for r in v) == pytest.approx(
            2 * min(max(r[rule]["p"] for rule in confirm.RULES) for r in v)
        )


def test_a_run_of_days_counts_once():
    c = next(c for c in confirm.CLAIMS if c.key == "W_own")
    x = [-0.013, -0.011, -0.030, -0.034, -0.038, -0.009, -0.014]
    runs = [[0], [1], [2, 3, 4], [5], [6]]
    means = [-0.013, -0.011, -0.034, -0.009, -0.014]
    v = confirm.verdicts([{f"{r}:{k.key}": n for r in confirm.RULES for k in confirm.CLAIMS} for n in x], runs)
    got = next(r for r in v if r["claim"] == c)["checked"]
    assert got["runs"] == pytest.approx(means)
    t = -np.mean(means) / (np.std(means, ddof=1) / math.sqrt(5))
    assert got["p"] == pytest.approx(confirm.upper_tail(t, 4))
    half = 2.7764 * np.std(means, ddof=1) / math.sqrt(5)
    assert (got["mean"], got["low"], got["high"]) == pytest.approx(
        (np.mean(means), np.mean(means) - half, np.mean(means) + half), rel=1e-4
    )
    # A day without a number leaves its run, and an empty run leaves the test.
    x[2], x[5] = math.nan, math.nan
    assert confirm.run_means(x, runs) == pytest.approx([-0.013, -0.011, -0.036, -0.014])


def test_the_rebates_follow_the_day():
    assert confirm.rebates_of("20210713") == confirm.rebates_of("20200130") == confirm.m7.REBATES["2019"]
    assert confirm.rebates_of("20251208") == confirm.m7.REBATES["2026"]


def test_holm_can_stop_a_claim_that_would_pass_alone():
    weak = [-0.002, -0.0125, -0.006, -0.002, -0.004]
    c = next(c for c in confirm.CLAIMS if c.key == "W_own")
    assert 0.025 < confirm.p_value(weak, c) < 0.05
    assert said(days_of(checked__W_own=weak))["W_own"] == "confirmed"  # the last of the two needs only 0.05
    both = said(days_of(checked__W_own=weak, checked__A_back=[-0.02 - x for x in weak]))
    assert both["W_own"] == both["A_back"] == "not shown"
    # The larger p of the two rules is what Holm sees.
    both = said(days_of(lock__W_own=weak, lock__A_back=[-0.02 - x for x in weak]))
    assert both["W_own"] == both["A_back"] == "depends on the disputed fills"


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


def test_what_an_average_leans_on():
    x = {"SPY": -0.9, "AAA": -0.03, "BBB": -0.01, "CCC": 0.01, "DDD": -0.02, "EEE": 0.0}
    per = {f"{rule}:{k}": x for rule in confirm.RULES for k in ("A_back", "W_own")}
    confirm.stand_beside(per)
    got = confirm.day_means(per)
    assert got["checked:A_back"] == pytest.approx(-0.95 / 6) and got["checked:W_own_middle"] == pytest.approx(-0.015)
    assert got["checked:W_own_companies"] == pytest.approx(-0.01)
    assert got["checked:W_own_part"] == pytest.approx(4 / 6)  # zero is not below zero
    assert got["checked:A_back_part"] == pytest.approx(3 / 6)  # and the bound is not above the bound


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
    # A cut between two values lies halfway in shares and in changes, not in their logarithms: 250 shares, 1 change.
    usual = [book(0, q, opposite=q) for q in (100, 100, 400, 400)]
    assert steps([*usual, book(0, 225, opposite=225, how=1)]) == 3
    assert steps([*usual, book(0, 251, opposite=251, how=1)]) == 2
    usual = [book(0, 100, busy=b) for b in (0, 0, 5, 5)]
    assert steps([*usual, book(0, 100, busy=1, how=1), book(0, 100, busy=2, how=1)]) == 4
    # Share of both queues: an exact fifth goes up.
    assert steps([book(0, 200, 800), book(0, 200, 801)]) == 2
    assert steps([book(0, 200, 800), book(0, 200, 799)]) == 1
    # Time since the last change.
    assert steps([book(0, 100, quiet=q) for q in (10**7 - 1, 10**7, 10**8 - 1, 10**8, 10**9)]) == 4


def test_ordinary_orders_pass_the_same_conditions(monkeypatch):
    raw = {
        #        light, one behind   exactly a quarter   last in its queue   a withdrawal is left alone
        "how": np.array([0, 0, 0, 1]),
        "size": np.array([99, 100, 99, 100]),
        "level": np.array([400, 400, 400, 400]),
        "ahead": np.array([300, 0, 301, 300]),
        "ts": np.zeros(4, int),
    }
    monkeypatch.setattr(confirm, "keep", lambda path: raw)
    before = {k: x.tolist() for k, x in raw.items()}
    no = confirm.NOT_USED
    t = confirm.chosen_alike(Path("x"), neighbours=False)
    assert t.pop("how").tolist() == [0, no, no, 1]
    assert {k: x.tolist() for k, x in t.items()} == {k: x for k, x in before.items() if k != "how"}
    assert raw["how"].tolist() == before["how"]  # the table that was read is used again
    # Neighbours of a light order, of a light one that stands last, and of one that is not light.
    raw = {
        "how": np.array([0, 4, 0, 4, 0, 4, 3]),
        "size": np.array([50, 300, 50, 80, 100, 80, 1]),
        "level": np.array([400] * 7),
        "ahead": np.array([100, 0, 350, 0, 0, 100, 7]),
        "ts": np.zeros(7, int),
    }
    assert confirm.chosen_alike(Path("x"), neighbours=True)["how"].tolist() == [no, 0, no, 0, no, no, 3]
    assert confirm.chosen_alike(Path("x"), neighbours=False)["how"].tolist() == [0, no, no, no, no, no, 3]
    raw["how"][0] = 1
    with pytest.raises(SystemExit, match="without its ordinary order"):
        confirm.chosen_alike(Path("x"), neighbours=True)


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
        rows = confirm.verdicts(days, ALONE)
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
            # Every ordinary order gets a neighbour in the next row, somewhere in the same queue.
            new_row, twice = {}, []
            for n, r in enumerate(rows):
                new_row[n] = len(twice)
                twice.append(r)
                if r[at["how"]] == "0":
                    size = random.randint(1, 200)
                    most = int(r[at["level"]]) - size
                    near = {"how": 4, "size": size, "ahead": random.choice([0, random.randint(0, most)])}
                    twice.append([str(near.get(k, x)) for k, x in zip(head, r, strict=True)])
            rows[:] = twice
            stock = [r[at["locate"]] for r in rows]
            ordinary = {n for n, r in enumerate(rows) if r[at["how"]] == "0"}
        with changed(one / f"{places.DAY}.fills.tsv.gz") as (head, rows):
            row, rules = head.index("row"), head.index("rules")
            for r in list(rows):
                r[row] = str(n := new_row[int(r[row])])
                if n in ordinary and random.random() < 0.7:  # the neighbour fills with it, or not
                    rows.append([str(n + 1) if j == row else x for j, x in enumerate(r)])
            gone = [
                r[rules] == "2" and (n % 3 == 0 or (i == 1 and stock[int(r[row])] == "2")) for n, r in enumerate(rows)
            ]
            rows[:] = [r for r, x in zip(rows, gone, strict=True) if not x]
        for f in one.iterdir():
            f.rename(d / "cancels" / f.name.replace(places.DAY, day))
    these = ["--places", d / "places", "--cancels", d / "cancels", "--days", ",".join(days[:2]) + "/" + days[2]]
    return [*these, "--least-stocks", "1", "--least-runs", "2"]


def test_the_random_markets_are_made_by_m6s_generator():
    markets = load("m11_markets", HERE / "random_markets.py")
    slow = load("m6_synth", markets.SYNTH)
    fast = markets.market("young")["stream"](15_000, 5, seconds=2000)
    assert fast == slow.stream(15_000, 5, seconds=2000)
    others = {name: markets.market(name)["stream"](15_000, 5, seconds=2000) for name in markets.MARKETS}
    assert len(set(others.values())) == len(markets.MARKETS)


def test_the_queue_market_is_what_it_says():
    """The price moves when a queue is used up, trades take the front of the best queue, and nobody looks ahead."""
    q = load("m11_queue_market", HERE / "queue_market.py")
    q.END = q.START + 2000
    for kind, (_, _, moves) in q.KINDS.items():
        book, taken, used_up, last, same, ages = ({}, {}), 0, 0, None, [], []
        rows = q.one_stock(kind, random.Random(3))
        assert [m[0] for m in rows] == sorted(m[0] for m in rows)
        gone = None
        for ts, what, n, side, shares, price in rows:
            best = [(max, min)[s](book[s]) if book[s] else None for s in (0, 1)]
            if gone and what == "A" and gone[0] == ts:
                taken += side == 1 - gone[1] and price == gone[2]
            elif gone and gone[0] != ts:
                gone = None
            if what == "A":
                assert best[1 - side] is None or (price < best[1] if side == 0 else price > best[0])
                book[side].setdefault(price, []).append([n, shares, ts])
                continue
            queue = book[side][price]
            x = next(x for x in queue if x[0] == n)
            if what == "E":
                assert price == best[side] and x is queue[0]
                if last and last[0] != ts:
                    same.append(last[1] == side)
                last = (ts, side)
                x[1] -= shares
                assert x[1] >= 0
            else:
                ages.append(ts - x[2])
            if what == "D" or not x[1]:
                queue.remove(x)
            if not queue:
                del book[side][price]
                if price == best[side]:
                    used_up, gone = used_up + 1, (ts, side, price)
        assert taken / used_up == pytest.approx(moves, abs=0.08), kind
        assert (np.mean(same) > 0.9) == (kind == "runs"), kind
        assert (np.median(ages) < 1.0) == (kind == "deep_young"), kind


# ---- the runner, in a small repository of its own ----------------------------------------------
class Repo:
    """A repository with a registered commit, two manifests and thirteen made-up cuts."""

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
        self.git("init", "-q", "--bare", d / "server")
        self.git("remote", "add", "origin", d / "server")
        self.m6, self.m11 = d / "m6", d / "m11"
        self.m6.mkdir()
        self.m11.mkdir()
        for day in run.DAYS:
            (self.where(day) / f"slice_{day}.itch").write_text(day)
        self.manifest()
        self.save("the days")
        self.module = load("m11_run_in_repo", self.script)
        self.seen = []
        monkeypatch.setattr(self.module, "compute", self.compute)

    def where(self, day: str) -> Path:
        return self.m11 if day in run.FILES else self.m6

    def compute(self, code, work, cuts, runs, least_runs):
        self.seen.append((list(cuts), runs, least_runs, (code / "m11" / "registered_run.py").exists()))
        if self.breaks:
            self.module.stop("something failed")
        (work / "results.tsv").write_text("numbers\n")
        return work / "results.tsv", "MATCH\n"

    breaks = False

    def manifest(self, drop=(), days=None, check=None, files=None):
        for part, its in (("m6", run.M6_DAYS), ("m11", list(run.FILES))):
            verdict = {d: "drop" if d in drop else "keep" for d in its}
            shown = days if days and part == "m6" else its
            names = {**run.M6_FILES, **run.FILES} | (files or {})
            rows = [["day", "file", "sha256", "verdict"], *([d, names.get(d, "x"), "aa", verdict[d]] for d in shown)]
            text = "# registered at https://osf.io/abcde\n" + "\n".join("\t".join(r) for r in rows) + "\n"
            (self.d / "repo" / part / "manifest.tsv").write_text(text)
            for d in its:
                f = {"sha256": "aa", "verdict": verdict[d]} | (check or {})
                (self.where(d) / f"check_{d}.json").write_text(json.dumps(f))

    def git(self, *a) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@t"]
        p = subprocess.run(["git", "-C", self.d / "repo", *who, *a], capture_output=True, text=True, check=True)
        return p.stdout

    def save(self, text: str) -> None:
        self.git("add", "-A")
        self.git("commit", "--allow-empty", "-qm", text)

    def push(self, text: str) -> None:
        self.save(text)
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")

    def do(self, *args) -> str:
        where = ["--m6-work", self.m6, "--cuts", self.m11, "--work", self.d / "work"]
        self.monkeypatch.setattr(sys, "argv", ["registered_run.py", *map(str, [args[0], *where, *args[1:]])])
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
    assert "push the commit" in repo.do("run")
    repo.push("started")
    assert "MATCH" in repo.do("run")
    runs = (
        "20210713/20210813/20251208,20251209,20251210,20251211,20251212,20251216,20251217,20251218/20260515,20260518/"
    )
    assert repo.seen == [(run.DAYS, runs + "20260612", 4, True)]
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
    why = repo.d / "repo" / run.OUT / "again.txt"
    why.write_text("just in case\n")
    repo.push("a reason before there is one")
    assert "0 attempts were made" in repo.do("run")
    why.unlink()
    repo.push("started")
    repo.breaks = True
    assert "something failed" in repo.do("run")
    repo.breaks = False
    assert "1 attempts were made" in repo.do("run")
    assert "1 attempts were made" in repo.do("run", "--work", repo.d / "another")
    why.write_text("the disk was full\n")
    assert "commit it" in repo.do("run")
    log = why.parent / "attempts.txt"
    repo.git("add", log)
    repo.git("commit", "-qm", "only the attempts")
    assert "commit it with attempts.txt" in repo.do("run")
    repo.git("rm", "-q", "--cached", log)
    repo.git("add", why)
    repo.git("commit", "-qm", "only the reason")
    assert "commit it with attempts.txt" in repo.do("run")
    repo.save("both")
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
    other = "https://osf.io/edcba"
    assert "another registration" in repo.do("start", "--registered", other, "--commit", repo.commit)
    repo.save("later")
    for commit in (head, repo.git("rev-parse", "HEAD").strip()):  # the plan would be as old as the days, or younger
        repo.git("tag", "-f", run.TAG, commit)
        assert "has to come before m6/manifest.tsv" in repo.do("start", "--registered", url, "--commit", commit)


@pytest.mark.parametrize(("early", "late"), [("m6", "m11"), ("m11", "m6")])
def test_both_manifests_have_to_be_younger(repo, early, late):
    kept = {part: (repo.d / "repo" / part / "manifest.tsv").read_text() for part in (early, late)}
    repo.git("reset", "-q", "--hard", repo.commit)
    for part in (early, late):
        (repo.d / "repo" / part).mkdir(exist_ok=True)
        (repo.d / "repo" / part / "manifest.tsv").write_text(kept[part])
        repo.save(part)
        if part == early:
            repo.commit = repo.git("rev-parse", "HEAD").strip()
            repo.git("tag", "-f", run.TAG)
    assert f"has to come before {early}/manifest.tsv" in repo.start()


def test_the_script_itself_is_registered(repo):
    repo.script.write_text(repo.script.read_text() + "\n# changed\n")
    assert "this script is not" in repo.start()


def test_days(repo):
    a = SimpleNamespace(m6_work=repo.m6, cuts=repo.m11)

    def with_manifest(*x, **k) -> str:
        repo.manifest(*x, **k)
        repo.save("manifest")
        try:
            return ",".join(r["day"] for r in repo.module.kept_days(a))
        except SystemExit as e:
            return str(e)

    def left(*gone) -> str:
        return ",".join(d for d in run.DAYS if d not in gone)

    for part, day in (("m6", "20260518"), ("m11", "20260612")):
        repo.manifest([day])
        at = f"{part}/manifest.tsv"
        repo.git("checkout", "-q", "--", *({"m6/manifest.tsv", "m11/manifest.tsv"} - {at}))
        with pytest.raises(SystemExit, match=f"commit {at}"):
            repo.module.kept_days(a)
        repo.git("update-index", "--assume-unchanged", at)
        with pytest.raises(SystemExit, match=f"commit {at}"):
            repo.module.kept_days(a)
        repo.git("update-index", "--no-assume-unchanged", at)
    assert with_manifest() == left()
    assert with_manifest(["20251217"]) == left("20251217")
    assert with_manifest(["20210713"]) == left("20210713")
    assert "3 runs of days are left" in with_manifest(["20210713", "20260612"])
    assert "registered days" in with_manifest(days=run.M6_DAYS[::-1])
    assert "differ" in with_manifest(check={"sha256": "bb"})
    assert "differ" in with_manifest(["20260518"], check={"verdict": "keep"})
    assert with_manifest(["20260518"], check={"verdict": "look"}) == left("20260518")
    (repo.m11 / "slice_20251209.itch").write_text("20251217")
    assert "same cut" in with_manifest()


def test_names_and_runs_of_the_days():
    assert "FB" in run.symbols_of("20210813").split(",")
    assert "META" not in run.symbols_of("20210813").split(",")
    assert "META" in run.symbols_of("20251208").split(",")
    assert run.in_runs(["20210713", "20251212", "20251216", "20260612"]) == "20210713/20251212,20251216/20260612"
    # The half day after Thanksgiving is not among them, and the names are those of the list in the repository.
    listed = {r["file"] for r in run.read_table(HERE.parent / "data" / "manifest.tsv")}
    assert listed >= set(run.FILES.values())
    assert "S112825-v50.txt.gz" not in run.FILES.values()
    assert all(f[1:7] == d[4:6] + d[6:] + d[2:4] for d, f in run.FILES.items())


def test_the_eight_days_are_checked_by_m6s_code(repo, monkeypatch):
    (repo.d / "repo" / "m11" / "manifest.tsv").unlink()
    (repo.m11 / "registered.txt").write_text("https://osf.io/abcde\n")
    (repo.d / "repo" / "data").mkdir()
    known = repo.d / "repo" / "data" / "manifest.tsv"
    known.write_text("day\tfile\tsha256\n07132021\tS071321-v50.txt.gz\thash of S071321-v50.txt.gz\nx\ty\t-\n")
    asked = []

    class M6:
        SERVER = "server"

        def check(self, a):
            asked.append((list(a.files), a.symbols, a.spy_close, a.decide))
            rows = [[d, f, f"hash of {f}", "keep"] for d, f in a.files.items()]
            a.manifest.write_text("\n".join("\t".join(x) for x in [["day", "file", "sha256", "verdict"], *rows]))

        def fetch(self, a):
            asked.append((a.files, a.work, a.registered))

    def stage(a):
        return M6()

    monkeypatch.setattr(repo.module, "m6_stage", stage)
    closes = [x for d in run.FILES for x in ("--spy-close", f"{d}=1")]
    assert "wrote m11/manifest.tsv" in repo.do("check", *closes, "--decide", "20260612=keep:why")
    old, new = asked
    assert old[0] == ["20210713", "20210813"] and "FB" in old[1] and old[2] == ["20210713=1", "20210813=1"]
    assert len(new[0]) == 6 and "META" in new[1] and new[3] == ["20260612=keep:why"] and old[3] == []
    table = run.read_table(repo.d / "repo" / "m11" / "manifest.tsv")
    assert [r["day"] for r in table] == list(run.FILES)
    # The cut that was checked is the one that is read.
    for r in table:
        (repo.m11 / f"check_{r['day']}.json").write_text(json.dumps({k: r[k] for k in ("sha256", "verdict")}))
    repo.save("checked")
    a = SimpleNamespace(m6_work=repo.m6, cuts=repo.m11)
    assert len(repo.module.kept_days(a)) == 13
    (repo.m11 / "slice_20251209.itch").write_text("something else")
    with pytest.raises(SystemExit, match="20251209: this is not the cut"):
        repo.module.kept_days(a)
    assert "have been checked" in repo.do("check", *closes)
    (repo.d / "repo" / "m11" / "manifest.tsv").unlink()
    known.write_text("day\tfile\tsha256\n07132021\tS071321-v50.txt.gz\tanother\n")
    assert "not the file that was downloaded" in repo.do("check", *closes)
    for f in repo.m11.glob("manifest_*.tsv"):  # the same file, and M6's rules drop its day
        f.write_text(f.read_text().replace("hash of S071321-v50.txt.gz\tkeep", "hash of S071321-v50.txt.gz\tdrop"))
    assert "wrote m11/manifest.tsv" in repo.do("check", *closes)
    # And nothing is fetched before the registration.
    asked.clear()
    assert "address" in repo.do("fetch", "--commit", repo.commit)
    assert "the tag" in repo.do(
        "fetch", "--registered", "https://osf.io/abcde", "--commit", repo.git("rev-parse", "HEAD").strip()
    )
    assert asked == []
    repo.do("fetch", "--registered", "https://osf.io/abcde", "--commit", repo.commit)
    assert asked == [(run.FILES, repo.m11, "https://osf.io/abcde")]


def test_a_hash_means_what_it_was_made_from(repo):
    code = repo.git("show", f"{repo.commit}:m11/registered_run.py")
    (repo.d / "repo" / "m11" / "confirm.py").write_text("other rules")
    repo.save("other rules")
    repo.git("replace", repo.commit, "HEAD")
    assert "confirm.py" not in repo.module.git("ls-tree", "-r", "--name-only", repo.commit).stdout
    assert repo.module.git("show", f"{repo.commit}:m11/registered_run.py").stdout == code


def test_the_shell_cannot_change_the_build(repo, monkeypatch):
    monkeypatch.setenv("CXXFLAGS", "-O0")
    monkeypatch.setenv("PYTHONPATH", "/elsewhere")
    monkeypatch.setenv("CXX", "c++")
    seen = repo.module.call("env", at=repo.d, what="env")
    assert "CXX=c++" in seen
    assert "CXXFLAGS" not in seen and "PYTHONPATH" not in seen


def test_the_days_and_tools_cannot_change_after_the_start(repo, monkeypatch):
    repo.start()
    repo.push("started")
    cut = repo.m11 / f"slice_{run.DAYS[0]}.itch"
    cut.write_text("another day")
    assert "written down at the start" in repo.do("run")
    # Its new hash can be written into the record, but not without a push that others can see.
    record = repo.d / "repo" / run.OUT / "started.json"
    new = json.loads(record.read_text())
    new["days"][0]["cut"] = run.sha256(cut)
    before = record.read_text()
    record.write_text(json.dumps(new, indent=1) + "\n")
    repo.save("a small change")
    assert "push the commit" in repo.do("run")
    record.write_text(before)
    repo.push("as it was")
    cut.write_text(run.DAYS[0])
    monkeypatch.setattr(repo.module, "tools", lambda: {"python": "4"})
    assert "written down at the start" in repo.do("run")
    assert repo.seen == []


def test_a_repair_stands_beside_the_first_results(repo):
    assert "of the first start" in repo.start("--repair", 1)
    first = repo.commit
    repo.start()
    repo.push("started")
    assert "needs its reason" in repo.start("--repair", 1)
    repo.do("run")
    (repo.d / "repo" / run.OUT / "again.txt").write_text("the sign was wrong\n")
    repo.save("results, and why")
    (repo.d / "repo" / "fix.txt").write_text("x")
    repo.save("a fix")
    repo.commit = repo.git("rev-parse", "HEAD").strip()
    assert "stopped" not in repo.start("--repair", 1)
    repo.push("started again")
    said = repo.do("run", "--repair", 1)
    assert "MATCH" in said and f"NOT the registered code, which is {first}" in said
    out = repo.d / "repo" / run.OUT
    assert (out / "results.tsv").exists() and "NOT" not in (out / "agreement.txt").read_text()
    assert (out / "repair_1" / "agreement.txt").read_text().startswith("NOT the registered code")
    assert (out / "repair_1" / "results.tsv").exists()


def test_a_repair_when_the_first_run_never_ended(repo):
    repo.start()
    repo.push("started")
    repo.breaks = True
    repo.do("run")
    assert "needs its reason" in repo.start("--repair", 1)
    (repo.d / "repo" / run.OUT / "again.txt").write_text("the two versions disagreed\n")
    repo.save("why")
    assert "stopped" not in repo.start("--repair", 1)
    repo.push("started again")
    repo.breaks = False
    said = repo.do("run", "--repair", 1)
    assert "MATCH" in said and "A second start with the registered code" in said and "NOT" not in said


def test_a_record_written_by_hand_starts_no_repair(repo):
    out, url = repo.d / "repo" / run.OUT, "https://osf.io/abcde"
    (out / "repair_1").mkdir(parents=True)
    late = repo.git("rev-parse", "HEAD").strip()
    days = repo.module.kept_days(SimpleNamespace(m6_work=repo.m6, cuts=repo.m11))
    record = {"registered": url, "commit": late, "registered_commit": late, "repair": 1, "days": days}
    record |= {"tools": repo.module.tools()}
    (out / "repair_1" / "started.json").write_text(json.dumps(record))
    repo.push("a record by hand")
    assert "of the first start" in repo.do("run", "--repair", 1)
    (out / "started.json").write_text(json.dumps(record | {"commit": repo.commit, "registered_commit": repo.commit}))
    repo.push("and a first start")
    assert "another registered commit" in repo.do("run", "--repair", 1)
    assert repo.seen == []


def test_a_day_may_be_dropped_after_the_start(repo):
    repo.start()
    repo.push("started")
    repo.manifest(drop=["20251217"])
    repo.push("a damaged file")
    assert "written down at the start" in repo.do("run")
    (repo.d / "repo" / run.OUT / "again.txt").write_text("the file was damaged\n")
    repo.push("why")
    assert "stopped" not in repo.start("--repair", 1)
    record = json.loads((repo.d / "repo" / run.OUT / "repair_1" / "started.json").read_text())
    assert record["dropped"] == ["20251217"] and len(record["days"]) == 12


def test_a_repair_is_no_way_around_the_registration(repo, monkeypatch):
    """An outside review ran code that was never registered as a repair of a run that was never begun."""
    out = repo.d / "repo" / run.OUT
    out.mkdir(parents=True)
    (out / "again.txt").write_text("there is a reason\n")
    repo.push("a reason and nothing else")
    assert "of the first start" in repo.start("--repair", 1)
    (out / "again.txt").unlink()
    out.rmdir()
    repo.save("nothing")
    repo.start()
    repo.save("started")
    assert "of the first start" in repo.start("--repair", 1)  # committed and not pushed
    repo.push("started")
    (out / "again.txt").write_text("there is a reason\n")
    repo.push("a reason, and no attempt")
    assert "needs the first results" in repo.start("--repair", 1)
    record = json.loads((out / "started.json").read_text())
    (out / "started.json").write_text(json.dumps(record | {"commit": repo.git("rev-parse", "HEAD").strip()}))
    repo.push("another first commit")
    assert "the tag" in repo.start("--repair", 1)
    (out / "started.json").write_text(json.dumps(record))
    repo.push("as it was")
    monkeypatch.setattr(repo.module, "tools", lambda: {"python": "4"})
    assert "stopped" not in repo.start("--repair", 1)


def test_the_server_is_asked(repo):
    repo.start()
    repo.push("started")
    repo.git("fetch", "-q", "origin")
    repo.git("--git-dir", repo.d / "server", "update-ref", "-d", "refs/heads/main")
    assert "push the commit" in repo.do("run")


def test_the_files_are_those_of_the_plan(repo):
    repo.manifest(files={"20251208": "S112825-v50.txt.gz"})
    repo.save("another file")
    assert "20251208: m11/manifest.tsv names another file" in repo.start()


def test_a_disagreement_shows_no_result(tmp_path):
    code = "print('W 0.0161, second version 0.0162')\nprint('2 differences')\nraise SystemExit(1)"
    with pytest.raises(SystemExit) as e:
        run.look_again(sys.executable, "-c", code, at=tmp_path, work=tmp_path, what="the second version")
    file = tmp_path / "the_second_version.txt"
    assert "(2 differences)" in str(e.value) and "0.016" not in str(e.value) and run.sha256(file) in str(e.value)
    assert "0.0161" in file.read_text()


def test_a_rehearsal_stays_away_from_the_new_days(repo):
    assert "does not go near" in repo.do("rehearse")
    for f in repo.m11.glob("check_*"):
        f.unlink()
    new = repo.d / "itch-data" / "m11_cuts"
    new.mkdir(parents=True)
    for d in run.OLD_DAYS:
        (repo.m11 / f"slice_{d}.itch").write_text("a new day under an old name")
    (new / f"slice_{run.DAYS[2]}.itch").write_text("a new day under an old name")
    assert "as long as" in repo.do("rehearse")
    (new / f"slice_{run.DAYS[2]}.itch").unlink()
    assert "MATCH" in repo.do("rehearse", "--work", repo.d / "elsewhere")
    assert not (repo.d / "repo" / run.OUT).exists()


# ---- last, because it is slow -------------------------------------------------------------------
def test_both_versions_agree_on_messy_days(tmp_path):
    random.seed(1)
    these = synthetic(tmp_path, ["20200101", "20200102", "20260101"])
    out = tmp_path / "results.tsv"

    def python(script, *args):
        cmd = [sys.executable, "-B", HERE / script, *these, *args]
        return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)

    first = python("confirm.py", "--tsv", out, "--quiet")
    assert first.returncode == 0, first.stderr
    assert first.stdout == ""
    lines = [x.split("\t") for x in out.read_text().splitlines()]
    assert [row[0] for row in lines[1::2]] == confirm.NUMBERS
    assert all(x not in ("nan", "") for n, row in enumerate(lines[1:]) for x in row[2 : 6 if n < 4 else 5])
    assert {row[7] for row in lines[5:]} == {"not tested"}
    # BBB has no lock fills on day two.
    assert {row[-1] for row in lines[3:] if not row[0].startswith("A_")} == {"2/1/2"}
    second = python("ref/confirmref.py", "--against", out)
    assert second.returncode == 0, second.stdout + second.stderr
    # And it notices a number that is off by a thousandth of a tick, in a claim or in what is only reported, another
    # verdict, another count of stocks, and a row that is not there.
    spots = [(3, 2), (4, 4), (4, 5), (3, 6), (3, 8), (20, 10)]
    off = [(row, k, f"{float(lines[row][k]) + 0.001:.6f}") for row, k in spots]
    for row, column, wrong in [*off, (3, 7, "no such words"), (3, 11, "1/2/2"), (20, 0, "")]:
        bad = [list(x) for x in lines]
        bad[row][column] = wrong
        out.write_text("\n".join("\t".join(x) for x in bad) + "\n")
        assert python("ref/confirmref.py", "--against", out).returncode == 1


def test_the_recorder_of_claim_2_on_the_stocks_of_the_day(tmp_path):
    """Two stocks go through the slow version. One wrong field, one lost fill or one lost row has to stop the run."""
    root, tool = HERE.parent, tmp_path / "itch-cancels"
    source = [root / "m9" / "itch_cancels.cpp", root / "src" / "source.cpp"]
    where = [f"-I{root / x}" for x in ("include", "m8", "m9")]
    subprocess.run(["c++", "-std=c++20", "-O1", *where, *source, "-lz", "-o", tool], check=True)
    sys.path.insert(0, str(root / "m6" / "ref"))
    import synth

    day, end = tmp_path / "day.itch", 36_045
    raw = synth.stream(60_000, 7, seconds=60)
    first = 2 + int.from_bytes(raw[:2], "big")
    size = 2 + int.from_bytes(raw[first : first + 2], "big")
    idle = bytearray(raw[first : first + size])  # AAA's line in the list of stocks, for one that never trades
    idle[3:5], idle[13:21] = (9).to_bytes(2, "big"), b"IDLE    "
    day.write_bytes(raw[:first] + bytes(idle) + raw[first:])
    names, table = ",".join([*synth.SYMBOLS, "IDLE"]), tmp_path / "20300101"
    args = ["--one-in", 1, "--quiet-ms", 10, "--light-under", 4, "--pairs", 1, "--offset-ms", 137, "--symbols", names]
    subprocess.run([tool, *map(str, args), "--end", str(end), "--out", table, day], check=True, capture_output=True)

    def second(*more) -> tuple[int, str]:
        cmd = [HERE / "ref" / "cancelsref.py", "--itch-cancels", tool, "--day", "20300101", "--file", day]
        cmd += ["--symbols", names, "--table", table, "--end", end, *more]
        r = subprocess.run([sys.executable, "-B", *map(str, cmd)], capture_output=True, text=True, check=False)
        return r.returncode, r.stdout + r.stderr

    code, said = second()
    assert code == 0 and said.endswith("MATCH\n") and said.count(", 0 differences") == 2, said
    quiet = said.split()[1].rstrip(",")
    assert "the whole day" in said and "the first" in said and "IDLE" not in said
    assert "not in the file: ZZZ" in second("--symbols", f"{names},ZZZ")[1]

    locate = str(synth.SYMBOLS.index(quiet) + 1)
    kept = {x: gzip.open(f"{table}.{x}.tsv.gz", "rt").read().splitlines() for x in ("scenes", "fills")}
    mine = [i for i, r in enumerate(kept["scenes"][1:]) if r.split("\t")[0] == locate]
    filled = [k for k, r in enumerate(kept["fills"][1:], 1) if int(r.split("\t")[0]) in set(mine)]
    assert len(mine) > 50 and len(filled) > 10
    column = kept["scenes"][0].split("\t").index("ahead")

    def damaged(kind: str) -> None:
        lines = {k: list(v) for k, v in kept.items()}
        if kind == "field":
            r = lines["scenes"][mine[9] + 1].split("\t")
            r[column] = str(int(r[column]) + 100)
            lines["scenes"][mine[9] + 1] = "\t".join(r)
        if kind == "fill":
            del lines["fills"][filled[3]]
        if kind == "row":
            lines["scenes"] = lines["scenes"][: mine[-1] + 1]
        for k, v in lines.items():
            with gzip.open(f"{table}.{k}.tsv.gz", "wt") as f:
                f.write("\n".join(v) + "\n")

    for kind in ("field", "fill", "row"):
        damaged(kind)
        code, said = second()
        assert code == 1 and said.endswith("DIFFERENT\n"), kind
    damaged("nothing")
    assert second()[0] == 0
