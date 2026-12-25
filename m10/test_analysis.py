"""Synthetic days where a withdrawal is news for its neighbours for a known time, and a plain version."""

from __future__ import annotations

import gzip
import importlib.util
import random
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


m10 = load("m10_analyse", HERE / "analyse.py")
made = load("m9_test_analysis", HERE.parent / "m9" / "test_analysis.py")  # M9's generators
SEC, MS, DAY, RATES = 10**9, 10**6, made.DAY, made.RATES
LOSS = -1.5 + 0.175


def near(s: dict, **kw) -> dict:
    """The neighbour of withdrawal s."""
    return s | dict(how=3) | kw


def world(d: Path, seed: int, n: int, early: float, late: float) -> None:
    """Every ghost fills with chance 0.2 after two seconds. The news adds `early` fills half a millisecond after a
    withdrawal and `late` ones after three seconds, for the owner's place and its neighbour. All fills lose."""
    rng = random.Random(seed)
    scenes, fills = [], []
    for k in range(n):
        for locate in (1, 2):
            ts = 36_000 * SEC + rng.randrange(3600 * SEC)
            # 100 of 1000 shares leave, so 900 are left; ordinary queues have 900 at once.
            s = made.scene(rng, locate, ts, int(k % 3 == 0), level=1000 if k % 3 == 0 else 900, opposite=900)
            group = [s] if s["how"] == 0 else [s, made.twin(s, level=900, opposite=1000), near(s)]
            for g in group:
                x = rng.random()
                at = MS // 2 if x < early else 3 * SEC if x < early + late else None
                if g["how"] in (1, 3) and at:
                    fills += made.fill(len(scenes), g, ts + at, 100, -2)
                elif rng.random() < 0.2:
                    fills += made.fill(len(scenes), g, ts + 2 * SEC, 100, -2)
                scenes.append(g)
    made.write(d, scenes, fills)


def test_news_that_comes_too_early_cannot_be_used(tmp_path):
    world(tmp_path, 1, 45_000, 0.15, 0.05)
    m = m10.day_metrics(tmp_path, DAY, RATES)
    # With the news: 0.15 early, 0.05 late, and 0.2 of the other 0.8 as always.
    for who in ("follow", "own"):
        for delay, x in (("0", 0.36), ("100us", 0.36), ("1ms", 0.21), ("1s", 0.21)):
            assert m[f"W_{who}_{delay}"] == pytest.approx((x - 0.2) * LOSS, abs=0.02), (who, delay)
        assert m[f"W0_{who}_1ms"] == m[f"W_{who}_0"]
    assert m["V_follow_1ms"] == pytest.approx(0.21 * LOSS, abs=0.02)
    assert m["W_placebo_1ms"] == pytest.approx(0, abs=0.02)
    assert m["stocks_follow_1ms"] == 2


def messy(d: Path, seed: int, n: int) -> None:
    rng = random.Random(seed)
    scenes, fills = [], []
    for _ in range(n):
        level = rng.choice([400, 500, 1000, 2000])
        how = int(rng.random() < 0.4)
        s = made.scene(
            rng, rng.choice([1, 2]), 36_000 * SEC + rng.randrange(1800 * SEC), how, level=level,
            size=rng.choice([50, 100, 200]), opposite=rng.choice([300, 1000]),
            ahead=rng.choice([0, level // 2 - 50, level // 2]), quiet=rng.choice([0, 10**7, SEC]),
            busy=rng.randint(0, 3),
        )  # fmt: skip
        group = [s]
        if how:
            group.append(made.twin(s, level=600))
            if rng.random() < 0.9:
                group.append(near(s, size=50, ahead=rng.choice([0, s["ahead"] + s["size"], level - 50])))
        for g in group:
            if rng.random() < 0.6:
                for at, part in ((rng.choice([1, 10**5, 10**5 + 1, MS, MS + 1, SEC]), 60), (2 * SEC, 40)):
                    fills += made.fill(
                        len(scenes), g, g["ts"] + at, part, rng.randint(-2, 2), (1, 2), int(rng.random() < 0.99)
                    )
            scenes.append(g)
    made.write(d, scenes, fills)


def plain(d: Path, delay: int) -> dict[str, float]:
    """W of the neighbours and of the owners' places at one delay, one place at a time."""

    def read(name):
        with gzip.open(d / f"{DAY}.{name}.tsv.gz", "rt") as f:
            head = f.readline().split()
            return [dict(zip(head, map(int, line.split()), strict=True)) for line in f]

    scenes, parts = read("scenes"), {}
    for f in read("fills"):
        if f["rules"] == 1:
            parts.setdefault(f["row"], []).append(f)
    owner = None
    for s in scenes:
        s["queue"], s["before"] = s["level"], s["ahead"]
        if s["how"] == 1:
            owner = s
            s["queue"] -= s["size"]
        if s["how"] == 3:
            s["queue"] -= owner["size"]
            s["before"] -= owner["size"] if owner["ahead"] < s["ahead"] else 0
        s["light"] = s["how"] in (1, 3) and owner["size"] / owner["level"] < 0.25
    per: dict[str, list[float]] = {}
    for locate, rebate in ((1, 0.15), (2, 0.20)):
        kept = []
        for i, s in enumerate(scenes):
            mine = parts.get(i, [])
            if s["locate"] != locate or any(not f["trading1"] for f in mine):
                continue
            up = 1 if s["side"] == 0 else -1
            s["value"] = sum(
                f["shares"] / 100 * (up * ((f["bid1"] + f["ask1"]) / 2 - s["price"]) / 100 + rebate)
                for f in mine
                if f["ts"] > s["ts"] + delay
            )
            kept.append(s)
        ordinary = [s for s in kept if s["how"] == 0]
        middle = float(np.median([s["level"] for s in ordinary]))
        fifths = np.quantile([s["busy"] for s in ordinary], [0.2, 0.4, 0.6, 0.8])

        def key(s, middle=middle, fifths=fifths):
            share = s["queue"] / (s["queue"] + s["opposite"])
            step = next(k for k in range(5) if share < (k + 1) / 5 - 1e-12 or k == 4)
            place = 0 if s["before"] == 0 else 1 if s["before"] / s["queue"] <= 0.5 else 2
            calm = sum(s["quiet"] >= x for x in (10**7, 10**8, 10**9))
            return (
                s["side"],
                s["ts"] // (1800 * SEC),
                step,
                place,
                s["queue"] > middle,
                sum(s["busy"] > x for x in fifths),
                calm,
            )

        cells: dict[tuple, list[float]] = {}
        for s in ordinary:
            cells.setdefault(key(s), []).append(s["value"])
        for who, how in (("own", 1), ("follow", 3)):
            gaps = [
                s["value"] - sum(there) / len(there)
                for s in kept
                if s["how"] == how and s["light"] and s["quiet"] >= 10**7 and len(there := cells.get(key(s), [])) >= 5
            ]
            per.setdefault(f"W_{who}", []).append(sum(gaps) / len(gaps))
    return {k: sum(v) / len(v) for k, v in per.items()}


def test_the_plain_version_agrees(tmp_path):
    messy(tmp_path, 4, 60_000)
    m = m10.day_metrics(tmp_path, DAY, RATES)
    for name in ("0", "100us", "1ms", "1s"):
        for k, x in plain(tmp_path, m10.DELAYS[name]).items():
            assert m[f"stocks{k[1:]}_{name}"] == 2
            assert m[f"{k}_{name}"] == pytest.approx(x, abs=1e-9), (k, name)
