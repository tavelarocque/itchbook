"""The tests over days with known answers, the runner's refusals, and both versions on synthetic days."""

from __future__ import annotations

import gzip
import importlib.util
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
    base = {"A_back": 0.0, "G_front": 0.09, "A_front": 0.0, "W_own": -0.013, "W_follow": -0.008}
    out = []
    for i, e in enumerate(noise):
        day = {f"{rule}:{k}": v + e for rule in confirm.RULES for k, v in base.items()}
        out.append(day | {k.replace("__", ":"): v[i] for k, v in over.items()})
    return out


def said(days) -> dict[str, tuple[str, str]]:
    return {r["claim"].key: (r["verdict"], r["size"]) for r in confirm.verdicts(days)}


def test_every_verdict_can_happen():
    v = said(days_of())
    assert v == {
        "A_back": ("confirmed", ""), "G_front": ("confirmed", ""), "A_front": ("confirmed", ""),
        "W_own": ("confirmed", "smaller than 0.02"), "W_follow": ("confirmed", ""),
    }  # fmt: skip
    # The lock rules point the other way.
    v = said(days_of(lock__W_own=[0.01, -0.01, 0.0, 0.002, -0.001]))
    assert v["W_own"][0] == "depends on the disputed fills"
    assert v["W_follow"][0] == "confirmed"
    # A large number of the wrong sign, and one that is as large as the size that matters.
    v = said(days_of(checked__G_front=[-0.09] * 4 + [-0.08], checked__W_own=[-0.03, -0.031, -0.029, -0.03, -0.028]))
    assert v["G_front"][0] == "not shown"
    assert v["W_own"] == ("confirmed", "may be 0.02 or more")
    # The own-queue rule is beaten by more than 0.02.
    assert said(days_of(checked__A_back=[-0.03, -0.028, -0.029, -0.031, -0.03]))["A_back"][0] == "not shown"
    # A day without a number: no test, and Holm still counts five.
    v = confirm.verdicts(days_of(checked__A_back=[0.0, 0.001, math.nan, 0.0, 0.0]))
    assert v[0]["verdict"] == "no test"
    alone = [r["checked"]["p"] for r in v]
    assert min(r["holm"] for r in v) == pytest.approx(5 * min(alone))


def test_holm_can_stop_a_claim_that_would_pass_alone():
    weak = [-0.002, -0.016, -0.008, -0.003, -0.005]  # p is between 0.01 and 0.05
    one = said(days_of(checked__W_own=weak))
    assert one["W_own"][0] == "confirmed"  # it is the last of the five, so it needs only 0.05
    both = said(days_of(checked__W_own=weak, checked__G_front=[-2 * x for x in weak]))
    assert both["W_own"][0] == both["G_front"][0] == "not shown"


def test_the_reference_uses_the_same_words():
    rng = np.random.default_rng(5)
    seen = set()
    for _ in range(200):
        spread = rng.choice([0.002, 0.01, 0.03])
        days = [
            {
                f"{r}:{c.key}": c.bound + c.sign * 0.01 + spread * rng.normal()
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


def synthetic(d: Path, days: list[str]) -> list[str]:
    for i, day in enumerate(days):
        for k, place in enumerate(("p0", "p4")):
            (d / "places" / place).mkdir(parents=True, exist_ok=True)
            queue.messy(d / "places" / place, day, 10 * i + k, 6000)
        one = d / "one"
        one.mkdir(exist_ok=True)
        places.messy(one, 30 + i, 60_000)
        (d / "cancels").mkdir(exist_ok=True)
        # M10's days fill alike under both rules. Here a third of the lock fills are missing.
        with gzip.open(one / f"{places.DAY}.fills.tsv.gz", "rt") as f:
            head, *rows = f.readlines()
        rows = [x for i, x in enumerate(rows) if x.split("\t")[1] != "2" or i % 3]
        with gzip.open(one / f"{places.DAY}.fills.tsv.gz", "wt") as f:
            f.writelines([head, *rows])
        for f in one.iterdir():
            f.rename(d / "cancels" / f.name.replace(places.DAY, day))
    return ["--places", d / "places", "--cancels", d / "cancels", "--days", ",".join(days), "--rebates", "2026"]


def test_both_versions_agree_on_messy_days(tmp_path):
    random.seed(1)
    these = synthetic(tmp_path, ["20200101", "20200102"])
    out = tmp_path / "results.tsv"

    def python(script, *args):
        cmd = [sys.executable, "-B", HERE / script, *these, *args]
        return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)

    first = python("confirm.py", "--tsv", out)
    assert first.returncode == 0, first.stderr
    lines = [x.split("\t") for x in out.read_text().splitlines()]
    assert len(lines) == 11
    assert all(x not in ("nan", "") for row in lines[1:] for x in row[2:6])
    second = python("ref/confirmref.py", "--against", out)
    assert second.returncode == 0, second.stdout + second.stderr
    # And it notices a number that is off by a thousandth of a tick.
    lines[7][9] = f"{float(lines[7][9]) + 0.001:.6f}"
    out.write_text("\n".join("\t".join(x) for x in lines) + "\n")
    assert python("ref/confirmref.py", "--against", out).returncode == 1


def test_the_runner_refuses(tmp_path, monkeypatch, capsys):
    def refused(*args) -> str:
        monkeypatch.setattr(sys, "argv", ["registered_run.py", *map(str, args)])
        with pytest.raises(SystemExit) as e:
            run.main()
        return str(e.value)

    where = ["--work", tmp_path / "w", "--m6-work", tmp_path / "m6"]
    assert "address of the registration" in refused(*where)
    assert "address of the registration" in refused(*where, "--registered", "https://example.com/abcde")
    monkeypatch.setattr(run, "TAG", "no-such-tag")
    assert "is not in this repository" in refused(*where, "--registered", "https://osf.io/abcde")
    monkeypatch.setattr(run, "code_is_frozen", lambda: None)
    if not (run.ROOT / "m6" / "manifest.tsv").exists():
        assert "run M6's fetch and check first" in refused(*where, "--registered", "https://osf.io/abcde")
    done = tmp_path / "w" / "results"
    done.mkdir(parents=True)
    (done / "results.tsv").write_text("")
    assert "used once" in refused(*where, "--rehearse")


def test_the_runner_uses_only_the_days_that_were_kept(tmp_path, monkeypatch):
    def manifest(verdicts, days=run.DAYS, sha="aa"):
        rows = [["day", "sha256", "verdict"], *([d, "aa", v] for d, v in zip(days, verdicts, strict=True))]
        (tmp_path / "manifest.tsv").write_text("# registered\n" + "\n".join("\t".join(r) for r in rows) + "\n")
        for d in run.DAYS:
            (tmp_path / f"check_{d}.json").write_text(f'{{"sha256": "{sha}"}}')
        return run.kept_days(tmp_path / "manifest.tsv", tmp_path)

    monkeypatch.setattr(run, "ROOT", tmp_path)
    ok = subprocess.CompletedProcess([], 0, "", "")
    monkeypatch.setattr(run, "git", lambda *a: ok)
    assert manifest(["keep"] * 5) == run.DAYS
    assert manifest(["keep", "drop", "keep", "keep", "keep"]) == [run.DAYS[i] for i in (0, 2, 3, 4)]
    for args in ((["keep"] * 3 + ["drop"] * 2,), (["keep"] * 5, run.DAYS[::-1]), (["keep"] * 5, run.DAYS, "bb")):
        with pytest.raises(SystemExit):
            manifest(*args)
    monkeypatch.setattr(run, "git", lambda *a: subprocess.CompletedProcess([], 1, "", ""))
    with pytest.raises(SystemExit, match="commit"):
        manifest(["keep"] * 5)
