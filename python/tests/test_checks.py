"""What a beginner gets wrong is refused with a sentence, and what is right goes through unchanged."""

from __future__ import annotations

import copy
import pickle

import itchbook as ib
import numpy as np
import pytest
from itchbook import __main__ as demo
from itchbook._sim import clock
from itchbook.m12 import itchsim as m12

TEN = 36_000 * ib.SEC


@pytest.fixture(scope="module")
def day() -> ib.Day:
    return ib.sample_day()


@pytest.fixture
def sim(day) -> ib.Sim:
    s = ib.Sim(day)
    s.run(TEN)
    return s


@pytest.mark.parametrize("queue", ["exact", "uniform", "drawn"])
@pytest.mark.parametrize("rule", ib.RULES)
def test_the_checks_change_nothing(day, queue, rule):
    phi = np.linspace(0.9, 0.1, 20) if queue == "drawn" else None
    ours, frozen = (c(day, queue=queue, rule=rule, phi=phi) for c in (ib.Sim, m12.Sim))
    for s in (ours, frozen):
        demo.maker(s)
    for a, b in ((ours.fills(), frozen.fills()), (ours.orders(), frozen.orders())):
        assert len(a) == len(b) > 500
        assert set(b.dtype.names) - set(a.dtype.names) == {"zero", "none"}
        for name in a.dtype.names:
            assert (a[name] == b[name]).all(), name


def test_the_tables_can_be_calculated_with(sim, day):
    """NASDAQ's numbers are unsigned. Left so, a position of 147 shares came out as four trillion."""
    demo.maker(sim)
    f = sim.fills()
    assert np.where(f["side"] == 0, f["shares"], -f["shares"]).sum() == sim.position
    cash = np.where(f["side"] == 0, -1, 1) * f["price"] * f["shares"]
    assert cash.sum() / 10_000 == sim.cash
    q = day.quotes()
    q = q[(q["bid"] > 0) & (q["ask"] > 0)]
    assert (q["bid"] - q["ask"]).max() == -ib.TICK and np.diff(q["bid"]).min() < 0
    for table in (f, sim.orders(), q):
        assert {table.dtype[n].str for n in table.dtype.names} <= {"<i8", "<f8"}
    assert q.dtype.names == ("ts", "bid", "ask", "trading")


@pytest.mark.parametrize("until", [36_000, 36_000_000, 36_000_000_000])
def test_a_time_in_another_unit(day, sim, until):
    for s in (sim, ib.Sim(day)):  # also when the backtest has not begun
        with pytest.raises(ValueError, match="They are not in seconds"):
            s.run(until)


def test_time_does_not_go_back(sim):
    sim.run(TEN)  # the same moment again is fine
    with pytest.raises(ValueError, match="it is 10:00:00 already"):
        sim.run(TEN - 1)
    with pytest.raises(TypeError, match="whole number of nanoseconds"):
        sim.run(36_001.5 * ib.SEC)


@pytest.mark.parametrize(
    ("price", "error", "says"),
    [
        (20.04, TypeError, "200800 for"),
        (20, ValueError, r"20 means \$0.0020"),
        (2004, ValueError, r"2004 means \$0.2004"),
        (2_004_000_0, ValueError, "Prices are in"),
        (200_450, ValueError, "whole number of cents"),
        (200_401, ValueError, "whole number of cents"),
        (0, ValueError, "is no price"),
        (-200_400, ValueError, "is no price"),
        (2**32 + 200_400, ValueError, "is no price"),
        ("200400", TypeError, "200800 for"),
    ],
)
def test_prices(sim, price, error, says):
    for send in (sim.buy, sim.sell):
        with pytest.raises(error, match=says):
            send(price, 100)
    assert len(sim.orders()) == 0  # nothing was sent


def test_half_cents_where_the_stock_has_them(day, monkeypatch):
    quotes = day.quotes().copy()
    quotes["ask"][500] += 50
    monkeypatch.setattr(day, "_table", quotes)
    sim = ib.Sim(day)
    sim.run(TEN)
    assert sim.buy(sim.bid - 50, 100).price == sim.bid - 50


@pytest.mark.parametrize("shares", [0, -100, 100.0, 1_000_000, 2**32 + 100])
def test_shares(sim, shares):
    with pytest.raises((TypeError, ValueError), match="1 to 999,999 shares|whole number of shares"):
        sim.buy(sim.bid, shares)


def test_taking_trades_at_once_and_not_taking_is_refused(sim):
    taker, crossing = sim.buy(sim.ask, 100, take=True), sim.sell(sim.bid, 100)
    sim.run(sim.now + sim.delay)
    assert (taker.status, crossing.status, sim.position) == ("filled", "rejected", 100)
    assert sim.cash == -100 * int(sim.fills()["price"][0]) / 10_000


@pytest.mark.parametrize("delay", [0, 1, 5_000_000])
def test_an_order_arrives_after_the_delay(day, delay):
    sim = ib.Sim(day, delay=delay)
    sim.run(TEN)
    order = sim.buy(sim.bid, 100)
    if delay:
        sim.run(TEN + delay - 1)
        assert order.status == "sent"
    sim.run(TEN + delay)
    assert order.status == "resting" and sim.orders()[0]["arrives"] == TEN + delay


def test_numbers_from_numpy_are_fine(sim):
    order = sim.buy(np.uint32(sim.bid), np.int64(100))
    sim.run(np.int64(sim.now + sim.delay))
    assert order.status == "resting"


def test_an_order_has_no_place_before_it_arrives(sim):
    order = sim.buy(sim.bid, 100)
    assert order.status == "sent" and order.ahead is None and "sent>" in repr(order)
    shown = sim.bid_size
    sim.run(sim.now + sim.delay)
    assert order.status == "resting" and order.ahead == shown == 1449
    assert repr(order) == "<Order 0: buy 100 at 20.04, resting, 1,449 ahead>"


def test_words_that_do_not_exist(day, sim):
    with pytest.raises(ValueError, match="only exact, pessimistic"):
        ib.Sim(day, queue="real")
    with pytest.raises(ValueError, match="only strict, checked, lock"):
        ib.Sim(day, rule="loose")
    for side in ("bid", "", "BS", 0):
        with pytest.raises(ValueError, match='"B" for bids'):
            sim.depth(side)
        with pytest.raises(ValueError, match='"B" for bids'):
            sim.size_at(side, sim.bid)


@pytest.mark.parametrize("delay", [-1, 1e6, 86_400 * ib.SEC])
def test_delays(day, delay):
    with pytest.raises((TypeError, ValueError), match="nanoseconds"):
        ib.Sim(day, delay=delay)


def test_a_backtest_needs_a_day():
    with pytest.raises(TypeError, match="needs a day"):
        ib.Sim("AMD.ev")


def test_a_loop_that_waits_for_nothing_ends(sim):
    order = sim.buy(sim.bid - 5 * ib.TICK, 100)
    with pytest.raises(RuntimeError, match="needs an end as well"):
        while order.live:
            sim.run(TEN + 60 * ib.SEC, wake=ib.ORDERS)
    for k in range(5_000):  # and one that moves does not
        sim.run(TEN + (61 + k // 100) * ib.SEC)


@pytest.mark.parametrize(("what", "value"), [("queue", "uniform"), ("rule", "lock"), ("delay", 5)])
def test_what_is_fixed_at_the_beginning(sim, what, value):
    before = getattr(sim, what)
    with pytest.raises(AttributeError, match="is fixed when a backtest begins"):
        setattr(sim, what, value)
    assert getattr(sim, what) == before


@pytest.mark.parametrize("phi", [None, [0.5] * 19, 0.5, [50.0] * 20, [float("nan")] * 20, [-0.1] * 20])
def test_a_curve_is_needed(day, phi):
    for queue in ("calibrated", "drawn"):
        with pytest.raises(ValueError, match="needs phi, 20 numbers from 0 to 1"):
            ib.Sim(day, queue=queue, phi=phi)


def test_a_backtest_is_not_copied(sim):
    for how in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match="cannot be copied"):
            how(sim)


def test_what_it_is_worth(sim, day):
    assert sim.worth() == 0
    sim.buy(sim.ask, 300, take=True)
    sim.run(sim.now + sim.delay)
    assert sim.position == 300
    assert sim.worth() == pytest.approx(sim.cash + 300 * day.mid(sim.now) / 10_000)
    assert sim.worth() == pytest.approx(-1.5)  # half a cent a share: the ask was paid, the mid is what it is worth


@pytest.fixture(scope="module")
def halted(tmp_path_factory) -> ib.Day:
    """The sample day with trading halted from 10:01 to 10:05, written into the file as NASDAQ writes it."""
    path = ib.sample_file(tmp_path_factory.mktemp("halt") / "day.itch")
    data, out, at = path.read_bytes(), bytearray(), 0
    news = [(TEN + 60 * ib.SEC, b"H"), (TEN + 300 * ib.SEC, b"T")]
    while at < len(data):
        n = 2 + int.from_bytes(data[at : at + 2], "big")
        if news and int.from_bytes(data[at + 7 : at + 13], "big") > news[0][0]:
            ts, state = news.pop(0)
            m = b"H" + (1).to_bytes(2, "big") + bytes(2) + ts.to_bytes(6, "big") + b"MADEUP  " + state + b"     "
            out += len(m).to_bytes(2, "big") + m
        out += data[at : at + n]
        at += n
    path.write_bytes(out)
    return ib.read(path, "MADEUP")


def test_a_halt(halted):
    q, frozen = halted.quotes(), m12.Day.quotes(halted)
    assert len(q) == len(frozen) and (q["trading"] == frozen["trading"]).all()
    assert {0, 1} == set(q["trading"][q["ts"] >= TEN])
    sim = ib.Sim(halted)
    sim.run(TEN)
    sim.buy(sim.ask, 100, take=True)
    resting = sim.buy(sim.bid - 5 * ib.TICK, 100)
    sim.run(TEN + 60 * ib.SEC - 1)
    before = halted.mid(sim.now)
    sim.run(TEN + 200 * ib.SEC)
    assert not sim.trading and resting.status == "halted" and np.isnan(halted.mid(sim.now))
    assert sim.worth() == pytest.approx(sim.cash + 100 * before / 10_000)  # the last mid there was
    sim.run(TEN + 400 * ib.SEC)
    assert sim.trading and sim.worth() == pytest.approx(sim.cash + 100 * halted.mid(sim.now) / 10_000)


def test_a_locked_book_has_no_mid(day, monkeypatch):
    raw = m12.Day.quotes(day).copy()
    at = np.searchsorted(raw["ts"], TEN + 60 * ib.SEC)
    raw["ask"][at:] = raw["bid"][at:]
    monkeypatch.setattr(day, "_quotes", raw)
    monkeypatch.setattr(day, "_mids", None)
    sim = ib.Sim(day)
    sim.run(TEN)
    sim.buy(sim.ask, 100, take=True)
    sim.run(TEN + 600 * ib.SEC)
    assert np.isnan(day.mid(sim.now))
    want = (int(raw["bid"][at - 1]) + int(raw["ask"][at - 1])) / 2
    assert sim.worth() == pytest.approx(sim.cash + 100 * want / 10_000)


def test_mids(day):
    many = day.mid([TEN, TEN + ib.SEC])
    assert many.shape == (2,) and day.mid(TEN) == many[0] and isinstance(day.mid(TEN), float)


def test_the_rest_of_what_takes_is_cancelled(sim):
    shown = sim.ask_size
    order = sim.buy(sim.ask, shown + 500, take=True)
    sim.run(sim.now + sim.delay)
    assert (order.status, sim.position, order.left) == ("cancelled", shown, 500)


def test_the_lock_rule_replaces_the_swept_level(day):
    why = {}
    for rule in ib.RULES:
        s = ib.Sim(day, rule=rule)
        demo.maker(s)
        why[rule] = {ib.WHY[k] for k in s.fills()["why"]}
    assert "swept" in why["checked"] and "swept" not in why["strict"] | why["lock"]


def test_a_curve_that_nobody_uses(day):
    with pytest.raises(ValueError, match="'uniform' does not use it"):
        ib.Sim(day, queue="uniform", phi=[0.5] * 20)


def test_times_since_1970(day, sim):
    """What pandas gives for 10:00 on 30 December 2019 in New York. After the end of the day, so all of it ran."""
    pandas = 1_577_718_000_000_000_000
    for until in (pandas, 2**63, 2**64 + TEN, ib.SEC * 86_400 + 1):
        with pytest.raises(ValueError, match="not since 1970"):
            sim.run(until)
    assert sim.now == TEN
    for ts in (pandas, -1, 36_000, [TEN, pandas], np.array([TEN, 36_000])):
        with pytest.raises(ValueError, match="not since 1970"):
            day.mid(ts)
    sim.run(ib.SEC * 86_400)  # midnight is still a time


def test_the_quotes_are_what_a_strategy_sees(day):
    """Row by row against the frozen class, and against the book at every one of those moments."""
    q, frozen = day.quotes(), m12.Day.quotes(day)
    assert len(q) == len(frozen) > 2_000
    for name in q.dtype.names:
        assert (q[name] == frozen[name]).all(), name
    sim = ib.Sim(day)
    for row in q:
        sim.run(int(row["ts"]))
        assert (sim.bid, sim.ask, sim.trading) == (row["bid"], row["ask"], bool(row["trading"]))
    with pytest.raises(ValueError, match="read-only"):
        q["bid"][0] = 1


def test_a_mid_has_seen_what_happened_at_its_time(day):
    q = day.quotes()
    good = (q["trading"] == 1) & (q["bid"] > 0) & (q["ask"] > q["bid"])
    mids = (q["bid"] + q["ask"]) / 2
    at = [k for k in range(500, 1_500, 7) if good[k - 1 : k + 1].all() and q["ts"][k] - q["ts"][k - 1] > 1]
    assert len(at) > 100
    for k in at:
        ts = int(q["ts"][k])
        assert (day.mid(ts - 1), day.mid(ts), day.mid(ts + 1)) == (mids[k - 1], mids[k], mids[k])
    # The same through worth(), which has its own way to it.
    sim = ib.Sim(day)
    sim.run(int(q["ts"][at[0]]) - 2)
    sim.buy(sim.ask, 100, take=True)
    sim.run(int(q["ts"][at[0]]) - 2 + sim.delay)
    held = sim.position
    assert held > 0
    for k in at[5:]:
        for ts in (int(q["ts"][k]) - 1, int(q["ts"][k])):
            if ts >= sim.now:
                sim.run(ts)
                assert sim.worth() == pytest.approx(sim.cash + held * day.mid(ts) / 10_000)


def test_run_returns_what_the_frozen_class_returns(day):
    ours, frozen = ib.Sim(day), m12.Sim(day)
    seen = set()
    for k in range(3_000):
        until = TEN + k * ib.SEC // 7
        for wake in (0, ib.PRICE, ib.ORDERS):
            a, b = ours.run(until, wake), frozen.run(until, wake)
            assert a == b and ours.now == frozen.now
            seen.add(a)
        if k % 100 == 0:
            ours.buy(ours.bid, 100), frozen.buy(frozen.bid, 100)
    assert len(seen) > 3
    for s in (ours, frozen):
        s.run(70_000 * ib.SEC)  # after 16:00
    assert ours.now == frozen.now


def test_what_is_far_from_the_market_and_still_an_order(sim):
    for price in (sim.bid // 2 // 100 * 100, sim.bid // 5 // 100 * 100):
        order = sim.buy(price, 100)
        assert order.price == price
    assert sim.sell(sim.ask * 5, 100).price == sim.ask * 5


def test_below_a_dollar_prices_are_finer(tmp_path, monkeypatch):
    """The sample day once more, at 20 cents instead of 20 dollars, so that a tick is 1/10,000 dollar."""
    monkeypatch.setattr("itchbook._sample.TICK", 1)
    cheap = ib.sample_day()
    sim = ib.Sim(cheap)
    sim.run(TEN)
    assert sim.bid == 2004
    order = sim.buy(2003, 100)
    sim.run(sim.now + sim.delay)
    assert order.status == "resting" and "at 0.2003" in repr(order)


def test_taking_at_any_price(sim):
    with pytest.raises(ValueError, match=r"sim.ask \+ 10 \* TICK"):
        sim.buy(1_999_999_900, 100, take=True)
    order = sim.buy(sim.ask + 10 * ib.TICK, 100, take=np.bool_(True))
    assert order.ahead is None
    sim.run(sim.now + sim.delay)
    assert order.status == "filled" and order.ahead is None  # it was never in a queue
    refused = sim.buy(sim.ask, 100)
    sim.run(sim.now + sim.delay)
    assert refused.status == "rejected" and refused.ahead is None


def test_many_orders_at_one_time_are_no_stuck_loop(day):
    sim = ib.Sim(day, delay=0)
    sim.run(TEN)
    for _ in range(1_500):
        sim.buy(sim.ask, 1, take=True)
        sim.run(sim.now)
    assert sim.position == 1_500
    orders = [sim.buy(sim.bid, 1) for _ in range(1_500)]
    for order in orders:
        order.cancel()
        sim.run(sim.now)


def test_the_order_of_another_backtest(day, sim):
    other = ib.Sim(day)
    other.run(TEN)
    mine, theirs = sim.buy(sim.bid, 100), other.buy(other.bid, 100)
    with pytest.raises(ValueError, match="belongs to another"):
        sim.cancel(theirs)
    sim.run(sim.now + 2 * sim.delay)
    assert mine.status == "resting"
    sim.cancel(mine)
    sim.run(sim.now + sim.delay)
    assert mine.status == "cancelled"


def test_an_equity_curve_costs_little(day):
    """worth() once went through all quotes since the start of the day. On QQQ that made a day 350 times slower."""
    sim = ib.Sim(day)
    sim.run(TEN)
    sim.buy(sim.ask, 100, take=True)
    sim.run(sim.now + sim.delay)
    sim.worth()
    reads = []

    class Quotes(np.ndarray):
        def __getitem__(self, what):
            reads.append(what)
            return super().__getitem__(what)

    day._quotes = day._quotes.view(Quotes)
    try:
        for _ in range(100):
            sim.worth()
    finally:
        day._quotes = np.asarray(day._quotes)
    assert reads == []


def test_clocks():
    assert [clock(TEN), clock(TEN + 1_500_000)] == ["10:00:00", "10:00:00.0015"]


def test_a_day_says_what_it_is(day):
    assert repr(day) == "<Day MADEUP: 195,539 events>"
