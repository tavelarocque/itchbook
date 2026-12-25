"""Synthetic places where owners know a planted amount, and a second, plain version of the numbers."""

from __future__ import annotations

import gzip
import importlib.util
import random
import sys
from pathlib import Path

import numpy as np
import pytest

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("m9_analyse", Path(__file__).resolve().parent / "analyse.py")
m9 = importlib.util.module_from_spec(spec)
sys.modules["m9_analyse"] = m9
spec.loader.exec_module(m9)

SEC = 10**9
DAY = "20200101"
HEAD = "locate side price ts how size level opposite ahead quiet busy end exit_bid exit_ask exit_trading".split()
FILLS = "row rules ts shares bid1 ask1 trading1 bid5 ask5 trading5".split()
RATES = m9.REBATES["2019"]


def write(d: Path, scenes: list[dict], fills: list[tuple]) -> None:
    for name, head, body in (("scenes", HEAD, [[s[h] for h in HEAD] for s in scenes]), ("fills", FILLS, fills)):
        with gzip.open(d / f"{DAY}.{name}.tsv.gz", "wt") as f:
            f.write("\t".join(head) + "\n")
            f.writelines("\t".join(map(str, x)) + "\n" for x in body)
    (d / f"{DAY}.names.tsv").write_text("locate\tsymbol\tcategory\n1\tAAA\tQ\n2\tBBB\tN\n")


def scene(rng, locate, ts, how, up=0, **kw):
    """A place at 10.00 bid or 10.01 ask, with the mid `up` ticks better for the order after five seconds."""
    side = rng.randint(0, 1)
    move = 100 * up * (1 if side == 0 else -1)
    return dict(
        locate=locate, side=side, price=100000 + 100 * side, ts=ts, how=how, size=100, level=1000, opposite=1000,
        ahead=0, quiet=SEC, busy=5, end=0, exit_bid=100000 + move, exit_ask=100100 + move, exit_trading=1,
    ) | kw  # fmt: skip


def twin(s: dict, **kw) -> dict:
    """The ghost on the other side at the same moment."""
    side = 1 - s["side"]
    return s | dict(side=side, price=100000 + 100 * side, how=2) | kw


def fill(row, s, at, shares, up, rules=(0, 1, 2), on=1):
    move = 100 * up * (1 if s["side"] == 0 else -1)
    return [(row, r, at, shares, 100000 + move, 100100 + move, on, 100000, 100100, 1) for r in rules]


def world(d: Path, seed: int, n: int, knowledge: float, lively: float = 0.0) -> None:
    """Places are worse when the queue is short, and owners withdraw mostly then. Only `knowledge` is news.

    A ghost fills with chance 0.5 in a short queue and 0.1 in a long one, plus `knowledge` after a withdrawal.
    Withdrawals come at lively moments, which add `lively` on both sides of the book.
    Every fill loses: the mid ends 1.5 ticks below the fill price."""
    rng = random.Random(seed)
    scenes, fills = [], []
    for k in range(n):
        for locate in (1, 2):
            how = int(k % 3 == 0)
            short = rng.random() < (0.8 if how else 0.3)
            ts = 36_000 * SEC + rng.randrange(3600 * SEC)
            s = scene(rng, locate, ts, how, level=200 if short else 3000, opposite=1000, busy=rng.randint(0, 30))
            if rng.random() < (0.5 if short else 0.1) + how * (knowledge + lively):
                fills += fill(len(scenes), s, ts + SEC, 100, -2)
            scenes.append(s)
            if how:
                short = rng.random() < 0.3
                s = twin(s, level=200 if short else 3000, busy=rng.randint(0, 30))
                if rng.random() < (0.5 if short else 0.1) + lively:
                    fills += fill(len(scenes), s, ts + SEC, 100, -2)
                scenes.append(s)
    write(d, scenes, fills)


@pytest.mark.parametrize("knowledge", [0.0, 0.2])
def test_only_what_the_book_does_not_show_is_left(tmp_path, knowledge):
    world(tmp_path, 1, 60_000, knowledge)
    m = m9.day_metrics(tmp_path, DAY, RATES)
    loss = -1.5 + 0.175
    assert m["W_all"] == pytest.approx(knowledge * loss, abs=0.02)
    assert m["W_quiet"] == m["W_all"]
    assert "W_prompt" not in m
    assert m["fill_all"] == pytest.approx(knowledge, abs=0.015)
    assert m["loss_all"] == pytest.approx(knowledge, abs=0.015)
    assert m["m_all"] == pytest.approx(0, abs=1e-9)
    # Without matching on the book: withdrawals fill 0.42 of the time, ordinary moments 0.22.
    assert m["W_loose"] == pytest.approx((0.2 + knowledge) * loss, abs=0.02)
    assert m["V_all"] == pytest.approx((0.42 + knowledge) * loss, abs=0.02)
    assert m["W_placebo"] == pytest.approx(0, abs=0.02)


def test_a_lively_moment_is_not_knowledge(tmp_path):
    world(tmp_path, 2, 60_000, 0.1, lively=0.15)
    m = m9.day_metrics(tmp_path, DAY, RATES)
    loss = -1.5 + 0.175
    # Every withdrawal is quiet; the light ones, of 100 shares in a queue of 3000, are those with a long queue.
    assert m["W_quiet_light"] == pytest.approx(0.25 * loss, abs=0.02)
    assert m["W_across"] == pytest.approx(0.15 * loss, abs=0.02)
    assert m["W_side"] == pytest.approx(0.1 * loss, abs=0.03)
    assert m["fill_side"] == pytest.approx(0.1, abs=0.02)


def messy(d: Path, seed: int, n: int) -> None:
    rng = random.Random(seed)
    scenes, fills = [], []
    for _ in range(n):
        locate = rng.choice([1, 1, 2])
        ts = 36_000 * SEC + rng.randrange(3600 * SEC)
        level = rng.choice([100, 300, 500, 1000, 2000])
        s = scene(
            rng, locate, ts, int(rng.random() < 0.4), rng.randint(-2, 2), level=level,
            size=rng.choice([10, 49, 50, 51, 100, 125, 250]), opposite=rng.choice([100, 300, 1000, 2000]),
            ahead=rng.choice([0, level // 2, level // 2 + 1, level - 50]),
            quiet=rng.choice([0, 10**7 - 1, 10**7, 10**8 - 1, 10**8, SEC - 1, SEC]),
            busy=rng.randint(0, 9), end=int(rng.random() < 0.02) * 2,
            exit_trading=int(rng.random() < 0.97),
        )  # fmt: skip
        if rng.random() < 0.6:
            at = ts + rng.randint(1, 5 * SEC)
            rules = rng.choice([(0, 1, 2), (1, 2), (2,)])
            fills += fill(len(scenes), s, at, 60, rng.randint(-2, 2), rules, int(rng.random() < 0.98))
            if rng.random() < 0.5:
                fills += fill(len(scenes), s, at + 5, 40, rng.randint(-2, 2), rules)
        scenes.append(s)
        if s["how"]:
            level = rng.choice([100, 300, 1000])
            s = twin(s, level=level, size=rng.choice([10, 50, 100]), ahead=rng.choice([0, level // 2]), end=0)
            if rng.random() < 0.6:
                fills += fill(len(scenes), s, ts + 7, 80, rng.randint(-2, 2))
            scenes.append(s)
    write(d, scenes, fills)


def plain(d: Path, rule: int) -> dict[str, float]:
    """One place at a time, with dictionaries."""

    def read(name):
        with gzip.open(d / f"{DAY}.{name}.tsv.gz", "rt") as f:
            head = f.readline().split()
            return [dict(zip(head, map(int, line.split()), strict=True)) for line in f]

    scenes = read("scenes")
    for before, s in zip([None, *scenes], scenes, strict=False):
        s["part"] = (before if s["how"] == 2 else s)["size"] / (before if s["how"] == 2 else s)["level"]
    parts: dict[int, list] = {}
    for f in read("fills"):
        if f["rules"] == rule:
            parts.setdefault(f["row"], []).append(f)
    per: dict[str, list[float]] = {}
    for locate, rebate in ((1, 0.15), (2, 0.20)):
        kept = []
        for i, s in enumerate(scenes):
            mine = parts.get(i, [])
            if s["locate"] != locate or s["end"] or any(not f["trading1"] for f in mine):
                continue
            up = 1 if s["side"] == 0 else -1
            s["shares"] = sum(f["shares"] for f in mine) / 100
            s["value"] = s["lost"] = 0.0
            for f in mine:
                gross = up * ((f["bid1"] + f["ask1"]) / 2 - s["price"]) / 100
                s["value"] += f["shares"] / 100 * (gross + rebate)
                s["lost"] += f["shares"] / 100 * (gross < 0)
            s["move"] = (
                up * ((s["exit_bid"] + s["exit_ask"]) / 2 - s["price"]) / 100 - 0.5 if s["exit_trading"] else None
            )
            kept.append(s)
        ordinary = [s for s in kept if s["how"] == 0]
        middle = float(np.median([s["level"] for s in ordinary]))
        fifths = np.quantile([s["busy"] for s in ordinary], [0.2, 0.4, 0.6, 0.8])

        def key(s, loose, middle=middle, fifths=fifths):
            where = (s["side"], s["ts"] // (1800 * SEC))
            if loose:
                return where
            share = s["level"] / (s["level"] + s["opposite"])
            step = next(k for k in range(5) if share < (k + 1) / 5 - 1e-12 or k == 4)
            place = 0 if s["ahead"] == 0 else 1 if s["ahead"] / s["level"] <= 0.5 else 2
            calm = sum(s["quiet"] >= x for x in (10**7, 10**8, 10**9))
            busy = sum(s["busy"] > x for x in fifths)
            return (*where, step, place, s["level"] > middle, busy, calm)

        for name, takes, loose in (
            ("all", lambda s: True, False),
            ("loose", lambda s: True, True),
            ("quiet", lambda s: s["quiet"] >= 10**7, False),
            ("prompt", lambda s: s["quiet"] < 10**7, False),
            ("light", lambda s: s["part"] < 0.25, False),
            ("quiet_tiny", lambda s: s["part"] < 0.1 and s["quiet"] >= 10**7, False),
            ("quiet_medium", lambda s: 0.1 <= s["part"] < 0.25 and s["quiet"] >= 10**7, False),
            ("across", lambda s: s["part"] < 0.25 and s["quiet"] >= 10**7, False),
            ("front", lambda s: s["ahead"] == 0 and s["part"] < 0.25, False),
        ):
            cases = [s for s in kept if s["how"] == (2 if name == "across" else 1) and takes(s)]
            for what, pick in (
                ("W", lambda s: s["value"]), ("fill", lambda s: s["shares"]), ("loss", lambda s: s["lost"]),
                ("drift", lambda s: s["move"]), ("gap_ahead", lambda s: s["ahead"] / s["level"]),
            ):  # fmt: skip
                cells: dict[tuple, list[float]] = {}
                for s in ordinary:
                    if pick(s) is not None:
                        cells.setdefault(key(s, loose), []).append(pick(s))
                gaps = []
                for s in cases:
                    there = cells.get(key(s, loose), [])
                    if pick(s) is not None and len(there) >= 5:
                        gaps.append(pick(s) - sum(there) / len(there))
                per.setdefault(f"{what}_{name}", []).append(sum(gaps) / len(gaps))
    return {k: sum(v) / len(v) for k, v in per.items()}


@pytest.mark.parametrize("rule", ["checked", "lock"])
def test_the_plain_version_agrees(tmp_path, rule):
    messy(tmp_path, 5, 70_000)
    got, want = m9.day_metrics(tmp_path, DAY, RATES), plain(tmp_path, {"checked": 1, "lock": 2}[rule])
    assert len(want) == 45
    assert {
        got[f"stocks_{k}"]
        for k in ("all", "loose", "quiet", "prompt", "light", "quiet_tiny", "quiet_medium", "across", "front")
    } == {2}
    for k, x in want.items():
        assert got[k if rule == "checked" else f"{k}_lock"] == pytest.approx(x, abs=1e-9), k


def test_the_parts_add_up(tmp_path):
    messy(tmp_path, 6, 70_000)
    for p in m9.read_day(tmp_path, DAY, RATES).values():
        m = m9.compare(p, p.cell, p.how == 1, p.how == 0, "x")
        use, w = m9.matched(p.cell, p.how == 1, p.how == 0)
        assert w.sum() == pytest.approx(use.sum())
        assert m["V_x"] == pytest.approx(m["filled_x"] * m["mean_m_x"])
        ordinary_fill, ordinary_m = m["filled_x"] - m["fill_x"], m["mean_m_x"] - m["m_x"]
        assert m["W_x"] == pytest.approx(m["filled_x"] * m["mean_m_x"] - ordinary_fill * ordinary_m)
        late = p.late[use].mean() - (w * p.late).sum() / use.sum()
        assert np.isfinite(late) or np.isnan(p.late).any()


def test_sizes_are_compared_in_the_same_stocks(tmp_path):
    """In BBB every order is tiny, so only AAA can say what the size of an order does."""
    rng = random.Random(8)
    scenes, fills = [], []
    for k in range(60_000):
        locate, how = 1 + k % 2, int(k % 6 < 2)
        size = 50 if locate == 2 else rng.choice([50, 150, 500])
        s = scene(rng, locate, 36_000 * SEC + rng.randrange(3600 * SEC), how, size=size, level=1000)
        chance = 0.2 + how * (0.5 if locate == 2 else {50: 0.1, 150: 0.2, 500: 0.3}[size])
        if rng.random() < chance:
            fills += fill(len(scenes), s, s["ts"] + SEC, 100, -2)
        scenes.append(s)
    write(tmp_path, scenes, fills)
    m = m9.day_metrics(tmp_path, DAY, RATES)
    assert m["stocks_same_tiny"] == 1
    assert m["stocks_quiet_tiny"] == 2
    for size, x in (("tiny", 0.1), ("medium", 0.2), ("heavy", 0.3)):
        assert m[f"fill_same_{size}"] == pytest.approx(x, abs=0.025)
        assert m[f"W_same_{size}"] == pytest.approx(-1.35 * x, abs=0.035)
    assert m["fill_quiet_tiny"] == pytest.approx(0.3, abs=0.025)


def test_a_kind_with_few_withdrawals_is_left_out(tmp_path):
    world(tmp_path, 3, 1200, 0.0)  # 400 withdrawals a stock
    m = m9.day_metrics(tmp_path, DAY, RATES)
    assert m["withdrawals"] == 400
    assert not [k for k in m if k.startswith("W_all")]
