"""Synthetic places with a known answer, and a second, plain version of what M8 adds to M7's analysis."""

from __future__ import annotations

import csv
import gzip
import importlib.util
import random
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


m8 = load("m8_analyse", HERE / "analyse.py")
made = load("m7_test_analysis", HERE.parent / "m7" / "test_analysis.py")  # M7's generators of synthetic tables
m7 = m8.m7
SEC = 10**9
DAY = "20200101"


def write(root: Path, places: list[tuple[list, list]], ahead: list[tuple]) -> None:
    for i, (orders, fills) in enumerate(places):
        (root / f"p{i}").mkdir()
        made.write(root / f"p{i}", DAY, orders, fills)
    with gzip.open(root / f"{DAY}.ahead.tsv.gz", "wt") as f:
        f.write("\t".join(["level0", *[f"p{i}" for i in range(len(places))]]) + "\n")
        f.writelines("\t".join(map(str, x)) + "\n" for x in ahead)


def planted(root: Path, seed: int, n: int = 4000) -> None:
    """The back fills half the time, half of it at a loss, and the signal turns before every fill.
    The front fills those shares too, one second earlier. It also fills 30% of the orders the back never
    reaches: those win three times out of four, and the signal turns before a loser only."""
    rng = random.Random(seed)
    front, back, ahead = ([], []), ([], []), []
    for loc in (1, 2):
        for k in range(n):
            t = (36_000 + 5 * k) * SEC
            for side in "BS":
                at = t + rng.randint(2 * SEC, 4 * SEC)
                reached = rng.random() < 0.5
                only_front = not reached and rng.random() < 0.3
                wins = rng.random() < (0.5 if reached else 0.75)
                up = (1 if side == "B" else -1) * (1 if wins else -1)
                o = made.order(rng, loc, side, t, up, i0=round(rng.uniform(0.01, 1), 3), ahead0=rng.randint(100, 900))
                if reached or (only_front and not wins):
                    o["turn_0"] = at - SEC - 5 * 10**6
                if rng.random() < 0.4:
                    o["low_8"] = at - SEC - 5 * 10**6
                row = len(ahead)
                for r in "SCL":
                    if reached:
                        back[1].append((row, r, at, 100, *made.quotes(up)))
                    if reached or only_front:
                        front[1].append((row, r, at - SEC, 100, *made.quotes(up)))
                front[0].append(o)
                back[0].append(o)
                ahead.append((o["ahead0"], 0, o["ahead0"]))
    write(root, [front, back], ahead)


def metrics(root: Path, places: int) -> dict[str, float]:
    return m8.day_metrics(root, DAY, places, m7.REBATES["2019"])


def test_the_planted_places(tmp_path):
    planted(tmp_path, 1)
    m = metrics(tmp_path, 1)
    k = "turn_0_checked_1ms"
    rebate = 0.175
    # At the back every fill has a warning, so the signal cannot separate anything.
    assert m[f"p1:G_{k}"] == pytest.approx(0, abs=1e-9)
    # At the front: losers 0.25 + 0.0375, all warned; winners 0.25 + 0.1125, of which 0.25 warned.
    assert m[f"p0:G_{k}"] == pytest.approx(1 - 0.25 / 0.3625, abs=0.02)
    assert m[f"p0-back:G_{k}"] == pytest.approx(1 - 0.25 / 0.3625, abs=0.02)
    # A win is +0.5 + 1 ticks from the fill price, a loss is +0.5 - 1.
    assert m[f"p0:m_avoided_{k}"] == pytest.approx(0.5 + rebate + (0.25 - 0.2875) / 0.5375, abs=0.03)
    assert m[f"p0:m_kept_{k}"] == pytest.approx(1.5 + rebate, abs=1e-9)
    assert m["p1:V_checked"] == pytest.approx(0.5 * (0.5 + rebate), abs=0.02)
    assert m["p0:V_checked"] == pytest.approx(0.5 * (0.5 + rebate) + 0.15 * (1 + rebate), abs=0.02)
    # The own queue shrank before 40% of all fills, at random. To avoid 0.5375 of 0.65 it needs the rest at random
    # too, so what it leaves is an average fill, and the signal leaves winners only.
    everything = 0.5 + rebate + (0.3625 - 0.2875) / 0.65
    assert m[f"p0:B_{k}"] == pytest.approx(1.5 + rebate - everything, abs=0.05)
    assert m[f"p0:V_kept_{k}"] == pytest.approx(0.1125 * (1.5 + rebate), abs=0.02)
    assert m["p0:extra"] == pytest.approx(0.15, abs=0.01)
    assert m["p0:m_extra"] == pytest.approx(1 + rebate, abs=0.04)
    assert m["p0:m_both"] == pytest.approx(0.5 + rebate, abs=0.03)
    assert m["p0:D_split"] == pytest.approx(m["p0-back:V_checked"], abs=1e-9)  # here all marks agree
    assert m["p0:ahead"] == 0
    assert m["p1:ahead"] == 1


def test_m7_numbers_are_m7s(tmp_path):
    planted(tmp_path, 2)
    m = metrics(tmp_path, 1)
    for place in (0, 1):
        want = m7.day_metrics(m7.read_day(tmp_path / f"p{place}", DAY, "imbalance", m7.REBATES["2019"]), DAY)
        shared = [k for k in want if not k.startswith("stocks_")]
        assert len(shared) > 100
        for k in shared:
            assert m[f"p{place}:{k}"] == pytest.approx(want[k], abs=1e-12), k


def messy(root: Path, seed: int, n: int, second: int, places: int) -> None:
    """Nested partial fills, uneven stocks, rejected orders, wide and missing quotes, and a stock that is thin."""
    rng = random.Random(seed)
    tables, ahead = [([], []) for _ in range(places + 1)], []
    for loc in (1, 2):
        for k in range(n if loc == 1 else second):
            t = (36_000 + 5 * k) * SEC
            for side in "BS":
                o = made.order(
                    rng, loc, side, t, rng.choice([-2, -1, 0, 0, 1, 2]), i0=rng.choice([-0.5, 0.0, 0.2, 0.9]),
                    at_best=int(rng.random() < 0.95), exit_trading=int(rng.random() < 0.95), ahead0=rng.randint(1, 900),
                    end=rng.choice(["expired"] * 20 + ["rejected", "halted"]),
                )  # fmt: skip
                if rng.random() < 0.1:
                    o["dec_ask"] += 100
                if rng.random() < 0.1:
                    o["exit_ask"] += 100
                if rng.random() < 0.03:
                    o["exit_bid"] = 0
                if rng.random() < 0.7:
                    o["turn_0"] = t + rng.randint(10**6, 5 * SEC)
                row, have = len(ahead), sorted((rng.choice([0, 0, 30, 60, 100]) for _ in tables), reverse=True)
                at = sorted(t + rng.randint(10**6, 5 * SEC) for _ in tables)
                for (orders, fills), shares, when in zip(tables, have, at, strict=True):
                    orders.append(o)
                    if shares and o["end"] != "rejected":
                        q = made.quotes(rng.choice([-1, 0, 0, 1]), rng.randint(-2, 2), rng.choice([0, 0, 100]))
                        if rng.random() < 0.05:
                            q = (*q[:2], 0, *q[3:])
                        fills.append((row, "C", when, shares, *q))
                ahead.append((o["ahead0"], *[o["ahead0"] * g // places for g in range(places + 1)]))
    write(root, tables, ahead)


def plain(root: Path, places: int, min_orders: int) -> dict[str, float]:
    """V, V_kept, m_avoided and the split again, one order at a time."""

    def read(p):
        with gzip.open(p, "rt") as f:
            return list(csv.DictReader(f, delimiter="\t"))

    per: dict[str, dict[str, float]] = {}
    tables = [read(root / f"p{g}" / f"{DAY}.orders.tsv.gz") for g in range(places + 1)]
    fills = [read(root / f"p{g}" / f"{DAY}.fills.tsv.gz") for g in range(places + 1)]
    for loc, rebate in (("1", 0.15), ("2", 0.20)):
        good = [
            i
            for i, o in enumerate(tables[0])
            if o["locate"] == loc and int(o["dec_ask"]) - int(o["dec_bid"]) == 100 and o["end"] == "expired"
            and o["at_best"] == "1" and float(o["i0"]) > 0
        ]  # fmt: skip
        if len(good) < min_orders:
            continue
        total = []
        for g in range(places + 1):
            value = kept = 0.0
            away, gone = 0.0, 0
            shares = dict.fromkeys(good, 0)
            for q in fills[g]:
                i = int(q["row"])
                if i not in shares:
                    continue
                o, bid, ask, n = tables[g][i], int(q["bid1"]), int(q["ask1"]), int(q["shares"])
                shares[i] += n
                if q["trading1"] != "1" or bid <= 0 or ask <= bid:
                    continue
                m = (1 if o["side"] == "B" else -1) * ((bid + ask) / 2 - int(o["price"])) / 100 + rebate
                value += n * m
                if o["turn_0"] != "0" and int(q["ts"]) > int(o["turn_0"]) + 10**6:
                    away, gone = away + n * m, gone + n
                else:
                    kept += n * m
            posted = 100 * len(good)
            per.setdefault(f"p{g}:V_checked", {})[loc] = value / posted
            per.setdefault(f"p{g}:V_kept_turn_0_checked_1ms", {})[loc] = kept / posted
            per.setdefault(f"p{g}:m_avoided_turn_0_checked_1ms", {})[loc] = away / gone
            total.append(shares)
        for g in range(places):
            extra = worth = 0.0
            posted = 0
            for i in good:
                o = tables[g][i]
                bid, ask = int(o["exit_bid"]), int(o["exit_ask"])
                if o["exit_trading"] != "1" or bid <= 0 or ask <= bid:
                    continue
                posted += 100
                n = total[g][i] - total[places][i]
                extra += n
                worth += n * ((1 if o["side"] == "B" else -1) * ((bid + ask) / 2 - int(o["price"])) / 100 + rebate)
            per.setdefault(f"p{g}:D_split", {})[loc] = worth / posted
            per.setdefault(f"p{g}:extra", {})[loc] = extra / posted
            per.setdefault(f"p{g}:m_extra", {})[loc] = worth / extra
            per.setdefault(f"p{g}-back:V_checked", {})[loc] = (
                per[f"p{g}:V_checked"][loc] - per[f"p{places}:V_checked"][loc]
            )
    return {k: sum(x.values()) / len(x) for k, x in per.items()}


@pytest.mark.parametrize("second", [2000, 500])  # with 500 decisions the second stock has too few orders to count
def test_the_plain_version_agrees(tmp_path, second):
    messy(tmp_path, second, 3000, second, 3)
    got, want = metrics(tmp_path, 3), plain(tmp_path, 3, m7.MIN_ORDERS)
    assert len(want) == 4 * 3 + 3 * 4
    for k, x in want.items():
        assert got[k] == pytest.approx(x, abs=1e-9), k


def test_a_place_that_fills_less_than_the_back_is_an_error(tmp_path):
    planted(tmp_path, 3, n=600)
    (tmp_path / "p0").rename(tmp_path / "x")
    (tmp_path / "p1").rename(tmp_path / "p0")
    (tmp_path / "x").rename(tmp_path / "p1")
    with pytest.raises(SystemExit):
        m8.split(tmp_path, DAY, 1, m7.REBATES["2019"])
