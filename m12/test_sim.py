"""Small days written by hand, where every fill can be worked out on paper, and the numbers of the study."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse  # noqa: E402
import maker  # noqa: E402
from itchsim import EVENT, ORDERS, PRICE, SEC, SIZE, TRADING, Day, Sim  # noqa: E402

KIND = {"add": 0, "execute": 1, "off_price": 2, "cancel": 3, "replace": 4, "hidden": 5, "state": 6}
T0 = 36_000 * SEC


def write(tmp_path, events, name="day.ev", category="Q", start=T0) -> Day:
    """events: (seconds after the start, kind, side, id, next, price, shares); prices in ticks around 100 dollars."""
    rows = [(0, "state", "B", 0, 0, 0, 1), *events]
    ev = np.zeros(len(rows), EVENT)
    for k, (t, kind, side, i, nxt, price, shares) in enumerate(rows):
        when = start + int(round(t * SEC))
        ev[k] = (when | KIND[kind] << 48 | "BS".index(side) << 56, i, nxt, price * 100, shares)
    n = sum(e[1] in ("add", "replace") for e in rows)
    head = b"ITCHEV1\0" + b"TEST\0\0\0\0" + n.to_bytes(4, "little") + category.encode() + b"\0\0\0"
    path = tmp_path / name
    path.write_bytes(head + len(ev).to_bytes(8, "little") + ev.tobytes())
    return Day(path)


# Bid 10000 with 300 and 200 shares, ask 10001 with 400.
BOOK = [
    (0, "add", "B", 0, 0, 10_000, 300),
    (0, "add", "B", 1, 0, 10_000, 200),
    (0, "add", "S", 2, 0, 10_001, 400),
]


def test_waits_its_turn(tmp_path):
    day = write(
        tmp_path,
        [
            *BOOK,
            (2, "add", "B", 3, 0, 10_000, 100),  # behind us
            (3, "execute", "B", 0, 0, 0, 300),
            (4, "execute", "B", 1, 0, 0, 150),
            (5, "cancel", "B", 1, 0, 0, 50),  # now we are first
            (6, "execute", "B", 3, 0, 0, 60),
        ],
    )
    sim = Sim(day, rule="strict")
    sim.run(T0 + SEC)
    o = sim.buy(sim.bid, 100)
    sim.run(T0 + 2 * SEC)
    assert (o.status, o.ahead, sim.position) == ("resting", 500, 0)
    sim.run(T0 + 5 * SEC)
    assert (o.ahead, sim.position) == (0, 0)
    sim.run(T0 + 7 * SEC)
    assert (o.left, sim.position, sim.cash) == (40, 60, -60 * 100.0)
    assert sim.fills()["ts"].tolist() == [T0 + 6 * SEC]


def test_arrives_after_the_delay(tmp_path):
    late = (1.0005, "add", "B", 3, 0, 10_000, 700)  # half a millisecond after we decide
    sim = Sim(write(tmp_path, [*BOOK, late]), delay=1_000_000)
    sim.run(T0 + SEC)
    o = sim.buy(sim.bid, 100)
    assert sim.run(T0 + 2 * SEC, wake=ORDERS) & ORDERS
    assert (sim.now, o.ahead) == (T0 + SEC + 1_000_000, 1200)
    # An order and a message in the same nanosecond: the message was first.
    sim = Sim(write(tmp_path, [*BOOK, late]), delay=500_000)
    sim.run(T0 + SEC)
    o = sim.buy(sim.bid, 100)
    sim.run(T0 + 2 * SEC)
    assert o.ahead == 1200


def test_the_three_rules(tmp_path):
    events = [*BOOK, (2, "cancel", "B", 0, 0, 0, 300), (3, "execute", "B", 1, 0, 0, 200)]
    events += [(4, "add", "S", 3, 0, 10_000, 30)]
    got = {}
    for rule in ("strict", "checked", "lock"):
        sim = Sim(write(tmp_path, events), rule=rule)
        sim.run(T0 + SEC)
        sim.buy(sim.bid, 100)
        sim.run(T0 + 5 * SEC)
        got[rule] = sim.position
    assert got == {"strict": 0, "checked": 100, "lock": 30}


def test_one_trade_is_shared(tmp_path):
    events = [*BOOK, (2, "add", "B", 3, 0, 10_000, 500), (3, "cancel", "B", 0, 0, 0, 300)]
    events += [(3, "cancel", "B", 1, 0, 0, 200), (4, "execute", "B", 3, 0, 0, 150)]
    sim = Sim(write(tmp_path, events), rule="strict")
    sim.run(T0 + SEC)
    first, second = sim.buy(sim.bid, 100), sim.buy(sim.bid, 100)
    sim.run(T0 + 5 * SEC)
    assert (first.left, second.left) == (0, 50)


def test_the_better_price_is_served_first(tmp_path):
    book = [(0, "add", "B", 0, 0, 10_000, 100), (0, "add", "S", 1, 0, 10_005, 400)]
    sim = Sim(write(tmp_path, [*book, (3, "execute", "B", 0, 0, 0, 50)]), rule="strict")
    sim.run(T0 + SEC)
    low, high = sim.buy(1_000_100, 30), sim.buy(1_000_200, 100)
    sim.run(T0 + 4 * SEC)
    assert (high.left, low.left) == (50, 30)
    f = sim.fills()
    assert f["price"].tolist() == [1_000_200]


def test_a_guess_decides_the_fill(tmp_path):
    # 500 ahead, 500 behind, and then all 500 behind us are withdrawn, one by one.
    events = [*BOOK] + [(2, "add", "B", 3 + k, 0, 10_000, 100) for k in range(6)]
    events += [(3 + k / 10, "cancel", "B", 3 + k, 0, 0, 100) for k in range(5)]
    events += [(4, "execute", "B", 0, 0, 0, 300), (5, "execute", "B", 1, 0, 0, 100)]
    ahead, held, early = {}, {}, {}
    for q in ("exact", "pessimistic", "optimistic", "uniform"):
        sim = Sim(write(tmp_path, events), queue=q, rule="strict")
        sim.run(T0 + SEC)
        o = sim.buy(sim.bid, 100)
        sim.run(T0 + 4 * SEC - 1)
        ahead[q] = o.ahead
        sim.run(T0 + 6 * SEC)
        held[q], early[q] = sim.position, sim.fills()["ahead"].tolist()
    left = 500.0
    for k in range(5):
        left -= 100 * left / (1100 - 100 * k)
    assert ahead == {"exact": 500, "pessimistic": 500, "optimistic": 0, "uniform": pytest.approx(left)}
    assert held == {"exact": 0, "pessimistic": 0, "optimistic": 100, "uniform": 100}
    assert early["optimistic"] == [200] and left - 300 < 100


def test_takes_what_is_shown(tmp_path):
    sim = Sim(write(tmp_path, [*BOOK, (0, "add", "S", 3, 0, 10_003, 100)]), delay=0)
    sim.run(T0 + SEC)
    o = sim.buy(1_000_300, 700, take=True)
    late = sim.buy(1_000_100, 100)  # would trade at once, and only `take` may do that
    sim.run(T0 + SEC, wake=0)
    assert (o.status, o.left, sim.position) == ("cancelled", 200, 500)
    assert sim.cash == -(400 * 100.01 + 100 * 100.03)
    assert late.status == "rejected"


def test_a_halt_ends_orders(tmp_path):
    sim = Sim(write(tmp_path, [*BOOK, (2, "state", "B", 0, 0, 0, 0), (3, "execute", "B", 0, 0, 0, 300)]))
    sim.run(T0 + SEC)
    o = sim.buy(sim.bid, 100)
    assert sim.run(T0 + 9 * SEC, wake=TRADING) & TRADING
    late = sim.buy(1_000_000, 100)
    sim.run(T0 + 9 * SEC)
    assert (o.status, late.status, sim.position) == ("halted", "rejected", 0)


def test_wakes_for_what_was_asked(tmp_path):
    day = write(tmp_path, [*BOOK, (2, "add", "B", 3, 0, 9_999, 5), (3, "add", "S", 4, 0, 10_001, 5),
                           (4, "cancel", "S", 2, 0, 0, 400), (5, "cancel", "S", 4, 0, 0, 5)])  # fmt: skip
    sim = Sim(day)
    sim.run(T0 + SEC)
    assert sim.run(T0 + 9 * SEC, wake=SIZE) == SIZE and sim.now == T0 + 3 * SEC  # not for the order below the best
    assert sim.run(T0 + 9 * SEC, wake=PRICE) & PRICE and (sim.now, sim.ask) == (T0 + 5 * SEC, 0)
    assert sim.run(T0 + 9 * SEC, wake=PRICE) == 0 and sim.now == T0 + 9 * SEC


def test_damaged_files_are_refused(tmp_path):
    write(tmp_path, BOOK)
    whole = (tmp_path / "day.ev").read_bytes()
    bad = tmp_path / "bad.ev"
    for data in (whole[:-1], b"X" + whole[1:], whole + b"\0" * 24, whole[:10]):
        bad.write_bytes(data)
        with pytest.raises(ValueError):
            Day(bad)
    for event in [(1, "cancel", "B", 0, 0, 0, 301), (1, "execute", "S", 0, 0, 0, 1), (1, "cancel", "B", 7, 0, 0, 1),
                  (-1, "add", "B", 3, 0, 9_000, 1), (1, "add", "B", 5, 0, 9_000, 1)]:  # fmt: skip
        with pytest.raises(ValueError):
            write(tmp_path, [*BOOK, event])


def test_mid(tmp_path):
    day = write(tmp_path, [*BOOK, (2, "cancel", "S", 2, 0, 0, 400), (3, "add", "S", 3, 0, 10_004, 1)])
    got = day.mid([T0 - 1, T0, T0 + 2 * SEC - 1, T0 + 2 * SEC, T0 + 3 * SEC])
    assert np.isnan(got).tolist() == [True, False, False, True, False]
    assert got[[1, 2, 4]].tolist() == [1_000_050, 1_000_050, 1_000_200]


# ---- the maker and its numbers ---------------------------------------------------------------


def test_maker_on_paper(tmp_path):
    events = [*BOOK, (0, "add", "S", 3, 0, 10_002, 900), (0, "add", "B", 4, 0, 9_999, 900)]
    # Both best queues trade away: the bid at 5 s and the ask at 20 s.
    events += [(5, "execute", "B", 0, 0, 0, 300), (5, "execute", "B", 1, 0, 0, 200)]
    events += [(20, "execute", "S", 2, 0, 0, 400), (30, "add", "B", 5, 0, 10_000, 50)]
    day = write(tmp_path, events)
    r = maker.one(day, "stay", start=T0 + SEC, end=T0 + 40 * SEC)
    # Bought at 10000 when the level was swept; a second later the bid is 9999 and the ask 10001: the mid is 10000.
    # Sold at 10001, a second later the mid is (9999 + 10002) / 2 = 10000.5.
    assert r["shares"] == 200 and r["swept"] == 200
    assert r["m"] == pytest.approx((0.0 + 0.5) / 2 + 0.15)
    assert r["dollars"] == pytest.approx(100 * 0.01 + 200 * 0.0015)


def test_maker_stops_at_its_limit(tmp_path):
    events = [(0, "add", "S", 0, 0, 10_001, 10_000), (0, "add", "B", 1, 0, 9_999, 10_000)]
    for k in range(40):  # every second a small bid level comes and trades away
        events += [(2 * k + 1, "add", "B", 2 + k, 0, 10_000, 100), (2 * k + 2, "execute", "B", 2 + k, 0, 0, 100)]
    day = write(tmp_path, events)
    end = T0 + 82 * SEC
    assert maker.one(day, "stay", start=T0, end=end)["position"] == maker.LIMIT
    assert maker.one(day, "stay", start=T0, end=end, limit=10**9)["position"] == 4000


def test_leaves_on_the_signal(tmp_path):
    # Bid 500 against an ask of 400, and then the ask grows to 2,000: imbalance is -0.6.
    events = [*BOOK, (3, "add", "S", 3, 0, 10_001, 1_600), (5, "execute", "B", 0, 0, 0, 300)]
    events += [(5, "execute", "B", 1, 0, 0, 200)]
    day = write(tmp_path, events)
    stay = maker.one(day, "stay", start=T0 + SEC, end=T0 + 9 * SEC)
    leave = maker.one(day, "leave", start=T0 + SEC, end=T0 + 9 * SEC)
    assert stay["position"] == 100
    assert (leave["position"], leave["shares"]) == (0, 0)


def test_numbers_of_a_day(tmp_path):
    cells = {  # (stock, maker, queue) -> (shares, profit per share)
        ("T", "stay", "exact"): (2000, -0.3), ("T", "stay", "uniform"): (2500, -0.2),
        ("T", "leave", "exact"): (1000, -0.1), ("T", "leave", "uniform"): (1500, -0.1),
        ("VZ", "stay", "exact"): (4000, 0.1), ("VZ", "stay", "uniform"): (3000, 0.2),
        ("VZ", "leave", "exact"): (2000, 0.3), ("VZ", "leave", "uniform"): (2000, 0.0),
        ("MU", "stay", "exact"): (9000, 5.0), ("MU", "stay", "uniform"): (9000, 5.0),
        ("MU", "leave", "exact"): (999, 5.0), ("MU", "leave", "uniform"): (9000, 5.0),  # too few: MU is out
    }  # fmt: skip
    names = "day symbol maker queue rule limit orders shares m ticks swept early queue_ dollars".split()
    lines = ["\t".join(names).replace("queue_", "mean_ahead")]
    for (s, k, q), (n, m) in cells.items():
        lines.append("\t".join(map(str, ["d", s, k, q, "checked", 1000, 9, n, m, n * m, n / 4, n / 10, 5, 1])))
    path = tmp_path / "runs.tsv"
    path.write_text("\n".join(lines) + "\n")
    got = analyse.numbers(analyse.read(path), "d", ["T", "VZ", "MU"], "checked", True)
    assert got["stocks..all"] == 2
    assert got["dF.stay.uniform"] == pytest.approx((0.25 - 0.25) / 2)
    assert got["dm.stay.uniform"] == pytest.approx(0.1)
    assert got["dm.leave.uniform"] == pytest.approx(-0.15)
    assert got["dT.stay.uniform"] == pytest.approx(((-500 + 600) + (600 - 400)) / 2)
    assert got["gain_m.leaving.exact"] == pytest.approx(0.2)
    assert got["gain_m.leaving.uniform"] == pytest.approx((0.1 - 0.2) / 2)
    assert got["gain_F.leaving.exact"] == pytest.approx(-0.5)
    assert got["gain_T.leaving.exact"] == pytest.approx(((-100 + 600) + (600 - 400)) / 2)
    assert (got["swept.stay.exact"], got["early.stay.exact"]) == pytest.approx((0.25, 0.1))


def test_the_day_is_the_unit():
    mean, low, high = analyse.interval([1.0, 2.0, 3.0])
    assert mean == 2 and high - mean == pytest.approx(4.303 / math.sqrt(3)) and mean - low == pytest.approx(high - mean)
    assert math.isnan(analyse.interval([1.0])[1])


def test_a_pause_keeps_the_place(tmp_path):
    events = [*BOOK, (2, "add", "B", 3, 0, 10_000, 500), (3, "execute", "B", 0, 0, 0, 300)]
    events += [(4, "execute", "B", 1, 0, 0, 200), (5, "execute", "B", 3, 0, 0, 100), (7, "execute", "B", 3, 0, 0, 100)]
    sim = Sim(write(tmp_path, events))
    sim.run(T0 + SEC)
    o = sim.buy(sim.bid, 100)
    sim.pause(o)
    sim.run(T0 + 6 * SEC)
    assert (o.ahead, o.left, sim.position) == (0, 100, 0)
    sim.pause(o, False)
    sim.run(T0 + 8 * SEC)
    assert (o.status, sim.position) == ("filled", 100)


def test_the_paused_maker(tmp_path):
    # The ask grows, imbalance turns against the bid, half the queue trades, and the ask shrinks again.
    events = [*BOOK, (2, "add", "B", 3, 0, 10_000, 500), (3, "add", "S", 4, 0, 10_001, 9_000)]
    events += [(4, "execute", "B", 0, 0, 0, 300), (4, "execute", "B", 1, 0, 0, 200)]
    events += [(5, "cancel", "S", 4, 0, 0, 9_000), (6, "add", "B", 5, 0, 10_000, 50), (7, "execute", "B", 3, 0, 0, 100)]
    day = write(tmp_path, events)
    held = {k: maker.one(day, k, start=T0 + SEC, end=T0 + 9 * SEC)["position"] for k in maker.MAKERS}
    # "leave" has joined again behind the 500 shares, "pause" stands where it stood, and "stay" never moved.
    assert held == {"stay": 100, "leave": 0, "pause": 100}


def test_groups_by_length_of_queue(tmp_path, capsys, monkeypatch):
    head = "day symbol maker queue rule limit orders shares m ticks swept early mean_ahead dollars".split()

    def runs(path, days):
        lines = ["\t".join(head)]
        for d in days:
            for i in range(10):  # stock S0 has the shortest queue, and the uniform guess is wrong by i hundredths
                for k in ("stay", "leave", "pause"):
                    for q in ("exact", "pessimistic", "calibrated", "uniform"):
                        m = -0.2 + (i / 100 if q == "uniform" else 0) - (0.05 if k == "leave" else 0)
                        cells = [d, f"S{i}", k, q, "checked", 1000, 9, 5000, m, 5000 * m, 0, 0, 100 * (i + 1), 1]
                        lines.append("\t".join(map(str, cells)))
        path.write_text("\n".join(lines) + "\n")
        return str(path)

    import wide

    args = [runs(tmp_path / "a.tsv", ("d1", "d2")), runs(tmp_path / "b.tsv", ("e1", "e2", "e3"))]
    monkeypatch.setattr(sys, "argv", ["wide.py", *args])
    assert wide.main() == 0
    got = [line.split("\t") for line in capsys.readouterr().out.splitlines()]
    value = {(r[0], r[3]): float(r[4]) for r in got[1:]}
    assert [value[str(g), "dm.stay.uniform"] for g in range(1, 6)] == pytest.approx([0.005, 0.025, 0.045, 0.065, 0.085])
    assert value["all", "gain_m.place"] == pytest.approx(-0.05)
    assert value["all", "rank correlation of the length and dm.stay.uniform"] == pytest.approx(1)
    assert wide.correlation([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1)
    assert len(wide.pick()) == 160 and "AMZN" not in wide.pick()


def test_the_drawn_place(tmp_path):
    """200 orders at the same place see one withdrawal of 100 out of 500 behind-or-ahead: a coin with a known chance."""
    events = [*BOOK, (2, "add", "B", 3, 0, 10_000, 500), (3, "cancel", "B", 3, 0, 0, 100)]
    sim = Sim(write(tmp_path, events), queue="drawn", phi=[0.3] * 20)
    sim.run(T0 + SEC)
    ours = [sim.buy(sim.bid, 1) for _ in range(2_000)]
    sim.run(T0 + 4 * SEC)
    left = [o.ahead for o in ours]
    assert set(left) == {400.0, 500.0}
    assert left.count(400.0) / 2_000 == pytest.approx(0.3, abs=0.04)
    seen, moved = sim.flow()
    assert seen.sum() == 2_000 * 100 and moved.sum() == 0  # really it stood behind all of them


def test_flow_counts_what_nobody_sees(tmp_path):
    events = [*BOOK, (2, "replace", "B", 0, 3, 10_000, 300), (3, "cancel", "B", 1, 0, 0, 50)]
    sim = Sim(write(tmp_path, events))
    sim.run(T0 + SEC)
    o = sim.buy(sim.bid, 100)
    sim.run(T0 + 4 * SEC)
    seen, moved = sim.flow()
    assert o.ahead == 150
    assert seen.nonzero()[0].tolist() == [8] and seen[8] == 50  # 200 of 500 were ahead by then
    assert moved[19] == 300 and moved[8] == 50
