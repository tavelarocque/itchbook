"""Synthetic days with a known answer, and a second, plain-Python version of every number."""

from __future__ import annotations

import csv
import gzip
import random
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse  # noqa: E402

SEC = 10**9
HEAD = (
    "locate side price shares decided dec_bid dec_ask exit_bid exit_ask exit_trading end ahead0 at_best i0 turn_0 "
    "turn_25 turn_50 turn_75 low_8 low_7 low_6 low_5 low_4 low_3 low_2 low_1 low_0 thin_since"
).split()
LOW = [f"low_{e}" for e in range(8, -1, -1)]


def write(d: Path, day: str, orders: list[dict], fills: list[tuple]) -> None:
    with gzip.open(d / f"{day}.orders.tsv.gz", "wt") as f:
        f.write("\t".join(HEAD) + "\n")
        f.writelines("\t".join(str(o[h]) for h in HEAD) + "\n" for o in orders)
    with gzip.open(d / f"{day}.fills.tsv.gz", "wt") as f:
        f.write("row\trules\tts\tshares\tbid1\task1\ttrading1\tbid5\task5\ttrading5\n")
        f.writelines("\t".join(map(str, x)) + "\n" for x in fills)
    (d / f"{day}.names.tsv").write_text("locate\tsymbol\tcategory\n1\tAAA\tQ\n2\tBBB\tN\n")


def order(rng, locate, side, decided, up, **kw):
    """Bid 10.00, ask 10.01; the mid ends `up` ticks higher."""
    o = dict(
        locate=locate, side=side, price=100000 if side == "B" else 100100, shares=100, decided=decided, dec_bid=100000,
        dec_ask=100100, exit_bid=100000 + 100 * up, exit_ask=100100 + 100 * up, exit_trading=1, end="expired",
        ahead0=500, at_best=1, i0=0.3, turn_0=0, turn_25=0, turn_50=0, turn_75=0, thin_since=0,
        **dict.fromkeys(LOW, 0),
    )  # fmt: skip
    return o | kw


def quotes(up1, up5=None, wide=0, on=1):
    """The quotes one and five seconds after a fill, with the mid moved by these many ticks from 10.005."""
    up5 = up1 if up5 is None else up5
    return (100000 + 100 * up1, 100100 + 100 * up1 + wide, on, 100000 + 100 * up5, 100100 + 100 * up5, 1)


def planted(d: Path, day: str, seed: int, skill: bool, n: int = 4000, lead: int = 5 * 10**6) -> None:
    """Half the fills lose a tick and half gain one. The signal turns before 60% of losers and 20% of winners.
    The order's own queue shrinks before 40% of both, so a rule that watches only that knows nothing."""
    rng = random.Random(seed)
    orders, fills = [], []
    for loc in (1, 2):
        for k in range(n):
            t = (36_000 + 5 * k) * SEC
            for side in "BS":
                wins = rng.random() < 0.5
                turns = rng.random() < ((0.2 if wins else 0.6) if skill else 0.4)
                # Fills come at random ages. The signal, if it turns, turns `lead` before the fill.
                at = t + rng.randint(SEC, 4 * SEC)
                up = (1 if side == "B" else -1) * (1 if wins else -1)
                o = order(rng, loc, side, t, up, i0=round(rng.uniform(0.01, 1), 3), ahead0=rng.randint(100, 900))
                if rng.random() < 0.4:
                    o["low_8"] = at - lead
                if turns:
                    o["turn_0"] = at - lead
                o["thin_since"] = at - (2 * 10**6 if turns else 0)
                for r in "SCL":
                    fills.append((len(orders), r, at, 100, *quotes(up)))
                orders.append(o)
    write(d, day, orders, fills)


def metrics(d: Path, day: str) -> dict[str, float]:
    return analyse.day_metrics(analyse.read_day(d, day, "imbalance", analyse.REBATES["2019"]), day)


def test_a_planted_signal_is_found(tmp_path):
    planted(tmp_path, "20200101", 1, skill=True)
    m = metrics(tmp_path, "20200101")
    # Avoided by the signal: 0.6 losers to 0.2 winners, so the mid moves -0.5 on average. Blind, or by a rule that
    # watches only its own queue, all fills alike: 0.
    for delay in ("0", "10us", "100us", "1ms"):
        for mark in analyse.MARKS:
            assert m[f"S_{mark}_turn_0_checked_{delay}"] == pytest.approx(-0.5, abs=0.04)
            assert m[f"A_{mark}_turn_0_checked_{delay}"] == pytest.approx(-0.5, abs=0.04)
        assert m[f"S_loose_turn_0_checked_{delay}"] == pytest.approx(-0.5, abs=0.04)
        assert m[f"H_turn_0_checked_{delay}"] == pytest.approx(0.6, abs=0.02)
        assert m[f"F_turn_0_checked_{delay}"] == pytest.approx(0.2, abs=0.02)
        # What is left: 0.4 losers to 0.8 winners.
        assert m[f"K_fill1_turn_0_checked_{delay}"] == pytest.approx(1 / 3, abs=0.03)
        assert m[f"K_blind_fill1_turn_0_checked_{delay}"] == pytest.approx(0, abs=0.03)
    assert m["m_all_fill1_checked"] == pytest.approx(0.5 + 0.175, abs=0.02)
    assert abs(m["S_fill1_noise_checked_1ms"]) < 0.05
    assert m["thin_longer_1ms"] == pytest.approx(0.6, abs=0.02)
    assert m["thin_longer_10ms"] == 0


def test_a_signal_that_only_repeats_the_own_queue_beats_blind_but_not_the_own_queue_rule(tmp_path):
    """The objection the second control answers: a thinning queue predicts the loss, and the signal is that queue."""
    rng = random.Random(9)
    orders, fills = [], []
    for loc in (1, 2):
        for k in range(4000):
            t = (36_000 + 5 * k) * SEC
            for side in "BS":
                at = t + rng.randint(SEC, 4 * SEC)
                thin = rng.random()  # how early the queue thinned; the earlier, the likelier a loss
                up = (1 if side == "B" else -1) * (-1 if rng.random() < 0.2 + 0.6 * thin else 1)
                o = order(rng, loc, side, t, up, i0=round(rng.uniform(0.01, 1), 3), ahead0=rng.randint(100, 900))
                for e in range(9):
                    if thin > (8 - e) / 9:
                        o[f"low_{e}"] = at - 5 * 10**6
                if thin > 0.5:
                    o["turn_0"] = at - 5 * 10**6
                fills += [(len(orders), r, at, 100, *quotes(up)) for r in "SCL"]
                orders.append(o)
    write(tmp_path, "20200101", orders, fills)
    m = metrics(tmp_path, "20200101")
    # P(loss | thin > 1/2) = 0.65 against 0.5 overall: the mean move is -0.3 against 0.
    assert m["S_fill1_turn_0_checked_1ms"] == pytest.approx(-0.3, abs=0.04)
    assert abs(m["A_fill1_turn_0_checked_1ms"]) < 0.04


def test_a_delay_longer_than_the_warning_avoids_nothing(tmp_path):
    planted(tmp_path, "20200101", 1, skill=True)
    day = analyse.read_day(tmp_path, "20200101", "imbalance", analyse.REBATES["2019"])
    assert analyse.late(day["AAA"].fills["checked"], day["AAA"].turned["turn_0"]).max() == 5 * 10**6
    m = metrics(tmp_path, "20200101")
    assert "S_fill1_turn_0_checked_10ms" not in m  # there is nothing to average
    assert m["H_turn_0_checked_10ms"] == m["F_turn_0_checked_10ms"] == 0


def test_a_signal_without_skill_gives_nothing(tmp_path):
    got = []
    for seed in range(6):
        planted(tmp_path, "20200101", seed, skill=False)
        got.append(metrics(tmp_path, "20200101")["S_fill1_turn_0_checked_1ms"])
    assert abs(sum(got) / 6) < 0.02


def plain(d: Path, day: str) -> dict[str, float]:
    """Every main number again, one order at a time, with the blind control as a double loop."""
    with gzip.open(d / f"{day}.orders.tsv.gz", "rt") as f:
        orders = list(csv.DictReader(f, delimiter="\t"))
    parts: dict[tuple[int, str], list] = {}
    with gzip.open(d / f"{day}.fills.tsv.gz", "rt") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            parts.setdefault((int(r["row"]), r["rules"]), []).append(r)
    per: dict[str, list[float]] = {}
    for loc, rebate in (("1", 0.15), ("2", 0.20)):
        mine = []
        for i, o in enumerate(orders):
            one_tick = int(o["dec_ask"]) - int(o["dec_bid"]) == 100
            if o["locate"] == loc and one_tick and o["end"] == "expired" and o["at_best"] == "1" and float(o["i0"]) > 0:
                mine.append((i, o))
        # Groups of orders that began alike: side and half hour, then thirds by imbalance, then halves by queue.
        halves: dict[tuple, list] = {}
        for _, o in mine:
            halves.setdefault((o["side"], int(o["decided"]) // (1800 * SEC)), []).append(o)
        cell = {}
        for key, members in halves.items():
            members = sorted(members, key=lambda o: (float(o["i0"]), int(o["decided"])))
            thirds = [[o for j, o in enumerate(members) if j * 3 // len(members) == k] for k in range(3)]
            for k, third in enumerate(thirds):
                third = sorted(third, key=lambda o: (int(o["ahead0"]), int(o["decided"])))
                for j, o in enumerate(third):
                    cell[o["side"], o["decided"]] = (key, k, j * 2 // len(third))
        ages: dict[tuple, list] = {}
        for _, o in mine:
            age = int(o["turn_0"]) - int(o["decided"]) if o["turn_0"] != "0" else None
            ages.setdefault(cell[o["side"], o["decided"]], []).append(age)
        posted = sum(int(o["shares"]) for _, o in mine)

        def score(sign, price, bid, ask, on):
            bid, ask = int(bid), int(ask)
            return sign * ((bid + ask) / 2 - price) / 100 if on == "1" and 0 < bid < ask else None

        for rule, code in (("checked", "C"), ("lock", "L")):
            rows = []  # one per partial fill: order, time, shares, score at each mark, net
            for i, o in mine:
                sign, price = (1 if o["side"] == "B" else -1), int(o["price"])
                for q in parts.get((i, code), []):
                    marks = {
                        "fill1": score(sign, price, q["bid1"], q["ask1"], q["trading1"]),
                        "fill5": score(sign, price, q["bid5"], q["ask5"], q["trading5"]),
                        "post5": score(sign, price, o["exit_bid"], o["exit_ask"], o["exit_trading"]),
                    }
                    if marks["fill1"] is not None:
                        out = int(q["bid1"]) - price if sign > 0 else price - int(q["ask1"])
                        rows.append((o, int(q["ts"]), int(q["shares"]), marks, out / 100 + rebate - 0.30))
            for name, delay in analyse.DELAYS.items():
                hits, chances = [], []
                for o, ts, *_ in rows:
                    hits.append(o["turn_0"] != "0" and ts > int(o["turn_0"]) + delay)
                    a = ages[cell[o["side"], o["decided"]]]
                    chances.append(sum(x is not None and int(o["decided"]) + x + delay < ts for x in a) / len(a))
                losers = [r[3]["fill1"] < 0 for r in rows]
                got = {}
                for letter, which in (("H", True), ("F", False)):
                    total = sum(r[2] for r, x in zip(rows, losers, strict=True) if x is which)
                    got[letter] = (
                        sum(r[2] for r, x, h in zip(rows, losers, hits, strict=True) if x is which and h) / total
                    )
                kept = [(r[2], r[4]) for r, h in zip(rows, hits, strict=True) if not h]
                got["net_kept"] = sum(n * x for n, x in kept) / sum(n for n, _ in kept)
                got["net_per_posted"] = sum(n * x for n, x in kept) / posted
                for mark in analyse.MARKS:
                    use = [(r, h, p) for r, h, p in zip(rows, hits, chances, strict=True) if r[3][mark] is not None]

                    def average(weights, use=use, mark=mark, rebate=rebate):
                        return sum(w * (r[3][mark] + rebate) for w, (r, _, _) in zip(weights, use, strict=True)) / sum(
                            weights
                        )

                    everything = [r[2] for r, _, _ in use]
                    signal = [r[2] * h for r, h, _ in use]
                    got[f"S_{mark}"] = average(signal) - average([r[2] * p for r, _, p in use])
                    got[f"K_{mark}"] = average([r[2] * (not h) for r, h, _ in use]) - average(everything)
                    # The own-queue rule at the same number of shares: mix the two fractions on either side of it.
                    want, points = sum(signal), [(0, 0.0)]
                    for low in reversed(LOW):
                        w = [r[2] * (r[0][low] != "0" and r[1] > int(r[0][low]) + delay) for r, _, _ in use]
                        points.append((sum(w), sum(w) and average(w) * sum(w)))
                    points.append((sum(everything), average(everything) * sum(everything)))
                    for (n0, v0), (n1, v1) in zip(points, points[1:], strict=False):
                        if n0 < want <= n1:
                            own = v0 + (v1 - v0) * (want - n0) / (n1 - n0)
                            break
                    got[f"A_{mark}"] = average(signal) - own / want
                for k, x in got.items():
                    per.setdefault(f"{k}_turn_0_{rule}_{name}", []).append(x)
    return {k: sum(v) / len(v) for k, v in per.items()}


def messy(d: Path, day: str, seed: int, n: int) -> None:
    """Every awkward case at once: rejected orders, wide spreads, partial fills, fills before the signal, ties."""
    rng = random.Random(seed)
    orders, fills = [], []
    for loc in (1, 2):
        for k in range(n):
            t = (36_000 + 5 * k) * SEC
            for side in "BS":
                o = order(
                    rng, loc, side, t, rng.choice([-2, -1, 0, 0, 1, 2]), i0=rng.choice([-0.5, 0.0, 0.2, 0.9]),
                    at_best=int(rng.random() < 0.95), exit_trading=int(rng.random() < 0.98), ahead0=rng.randint(1, 900),
                    end=rng.choice(["expired"] * 20 + ["rejected", "halted"]),
                    thin_since=0,
                )  # fmt: skip
                shrink = t + rng.randint(10**6, 4 * SEC)
                for e in range(8, rng.randint(-2, 8), -1):
                    o[f"low_{e}"] = shrink
                    shrink += rng.choice([0, 10**4, 10**6, SEC // 4])
                if rng.random() < 0.1:
                    o["dec_ask"] += 100
                if rng.random() < 0.1:
                    o["exit_ask"] += 100
                if rng.random() < 0.7:
                    o["turn_0"] = t + rng.randint(10**6, 5 * SEC)
                if o["end"] != "rejected" and rng.random() < 0.6:
                    first = t + rng.randint(10**6, 5 * SEC)
                    if o["turn_0"] and rng.random() < 0.6:
                        gap = rng.choice([0, 1, 10_000, 10_001, 10**6, 10**6 + 1, 3 * 10**7, 2 * 10**8, SEC])
                        first = min(o["turn_0"] + gap, t + 5 * SEC)
                    o["thin_since"] = first
                    for r in "SCL":
                        if rng.random() < 0.9:
                            for ts, size in ((first, 60), (min(first + rng.choice([0, 5 * 10**7]), t + 5 * SEC), 40)):
                                if size == 60 or rng.random() < 0.5:
                                    q = quotes(rng.choice([-1, 0, 0, 1]), rng.randint(-2, 2), rng.choice([0, 0, 100]))
                                    if rng.random() < 0.03:
                                        q = (*q[:2], 0, *q[3:])
                                    if rng.random() < 0.03:
                                        q = (*q[:3], 0, *q[4:])
                                    fills.append((len(orders), r, ts, size, *q))
                orders.append(o)
    write(d, day, orders, fills)


def test_the_plain_version_agrees(tmp_path):
    messy(tmp_path, "20200102", 7, 1500)
    got, want = metrics(tmp_path, "20200102"), plain(tmp_path, "20200102")
    assert len(want) == 2 * 6 * 13
    for k, x in want.items():
        assert got[k] == pytest.approx(x, abs=1e-9), k


def test_the_exact_control_is_the_average_shuffle(tmp_path):
    messy(tmp_path, "20200103", 8, 1200)
    o = analyse.read_day(tmp_path, "20200103", "imbalance", analyse.REBATES["2019"])["AAA"]
    f = o.fills["checked"]
    cells = analyse.group(o, True)
    p = analyse.blind(o, cells, o.turned["turn_0"], f, 10**6)
    rng, total = random.Random(5), 0.0
    members: dict[int, list[int]] = {}
    for i, c in enumerate(cells.tolist()):
        members.setdefault(c, []).append(i)
    age = [
        x - t if x != analyse.NEVER else None
        for x, t in zip(o.turned["turn_0"].tolist(), o.decided.tolist(), strict=True)
    ]
    for _ in range(300):
        mixed = [None] * len(age)
        for who in members.values():
            ages = [age[i] for i in who]
            rng.shuffle(ages)
            for i, x in zip(who, ages, strict=True):
                mixed[i] = x
        for w, t, k in zip(f.order.tolist(), f.when.tolist(), f.shares.tolist(), strict=True):
            x = mixed[w]
            total += k * (x is not None and o.decided[w] + x + 10**6 < t)
    assert total / 300 == pytest.approx(float((f.shares * p).sum()), rel=0.01)


def test_real_orders_are_compared_at_the_same_age(tmp_path):
    """Withdrawals are twice as likely after a turn at every age, and rarer at higher ages."""
    windows = [f"{h}_{w}" for h in ("cancelled", "executed") for w in analyse.WINDOWS]
    lines = ["\t".join(["symbol", "why", "age", "moments", "empty", "orders", *windows])]
    for symbol in ("AAA", "BBB"):
        for age in range(5):
            for why, there, share in (
                ("trade", 1000 * (age + 1), 0.2),
                ("cancel", 500, 0.2),
                ("other", 0, 0),
                ("calm", 10**4, 0.1),
            ):
                gone = int(there * share / (age + 1))
                lines.append("\t".join(map(str, [symbol, why, age, there, 0, there, *[gone] * 5, *[gone // 2] * 5])))
    (tmp_path / "20200101.react.tsv").write_text("\n".join(lines) + "\n")
    r = analyse.reactions(tmp_path, "20200101")
    assert r["react_after_cancelled_1000us"] == pytest.approx(2 * r["react_calm_cancelled_1000us"], abs=1e-3)
    assert r["react_after_executed_10us"] == pytest.approx(2 * r["react_calm_executed_10us"], abs=1e-3)
    assert r["react_trade_cancelled_10us"] == pytest.approx(5 * 200 / 15000)
    assert "react_other_cancelled_10us" not in r


def test_the_ridge_signal_uses_the_favoured_side_only(tmp_path):
    """Same planted fills, but the signal now comes from the forecast, and only for one side of each decision."""
    planted(tmp_path, "20200101", 3, skill=True, n=8000)
    day = "20200101"
    with gzip.open(tmp_path / f"{day}.orders.tsv.gz", "rt") as f:
        orders = list(csv.DictReader(f, delimiter="\t"))
    rng = random.Random(4)
    chosen = {}
    with gzip.open(tmp_path / f"{day}.ridge.tsv.gz", "wt") as f:
        f.write("symbol\tdecided\tside\tturned\n")
        for o in orders:
            k = (o["locate"], o["decided"])
            if chosen.setdefault(k, rng.choice("BS")) == o["side"]:
                f.write(f"{'AAA' if o['locate'] == '1' else 'BBB'}\t{o['decided']}\t{o['side']}\t{o['turn_0']}\n")
    stocks = analyse.read_day(tmp_path, day, "ridge", analyse.REBATES["2019"])
    assert len(stocks["AAA"].decided) == 8000  # half of the 16,000 orders
    m = analyse.day_metrics(stocks, day)
    assert m["S_fill1_ridge_checked_1ms"] == pytest.approx(-0.5, abs=0.05)
    assert "S_fill1_turn_0_checked_1ms" not in m


def test_when_the_forecast_changes_sides():
    import numpy as np
    import ridge

    f = np.array([0.2, 0.1, 0.0, -0.1, 0.3, 0.4, 0.5, 0.5])
    # A zero favours nobody, so the buy at row 0 turns at the first forecast below zero.
    assert ridge.flips(f, np.array([0]), 4) == [("B", 3)]
    assert ridge.flips(f, np.array([0]), 2) == [("B", 0)]  # it changes, but after the order's life
    assert ridge.flips(f, np.array([2]), 4) == [("", 0)]
    assert ridge.flips(f, np.array([3]), 4) == [("S", 1)]
    assert ridge.flips(f, np.array([4]), 3) == [("B", 0)]


def test_the_interval_over_days():
    # Mean 2, standard deviation 1, three days: 2 +- 4.3027 / sqrt(3).
    assert analyse.interval([1.0, 2.0, 3.0]) == pytest.approx((2.0, -0.4842, 4.4842), abs=1e-3)
