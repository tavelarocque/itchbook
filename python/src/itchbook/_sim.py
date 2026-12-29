"""The simulator of M12 with questions asked first.

m12/itchsim.py is frozen, and it was written for the person who wrote it. It takes a time in seconds, a price in
dollars or half a cent without a word, and the backtest is then wrong in silence. The classes here refuse such things,
give tables with signed numbers and hand everything else on. Every fill is decided by the frozen code.
"""

from __future__ import annotations

from operator import index
from types import SimpleNamespace

import numpy as np

from .m12 import itchsim as m12
from .m12.itchsim import MODELS, RULES, SEC, STATUS, TICK

DOLLAR = 10_000
QUEUES = ("exact", *MODELS)
DAY = 86_400 * SEC
NOT_SINCE_MIDNIGHT = (
    "times are in nanoseconds after midnight in New York, and 10:00 is 36_000 * SEC. "
    "They are not in seconds, and not since 1970 as in pandas"
)
IDLE = 1_000  # so many calls in a row that ask for the moment that it already is, and a loop is stuck


def whole(x, what: str) -> int:
    try:
        return index(x)
    except TypeError:
        raise TypeError(f"{what}, not {x!r}") from None


def clock(ts: int) -> str:
    s, ns = divmod(int(ts), SEC)
    return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}" + (f".{ns:09}".rstrip("0") if ns else "")


def signed(table: np.ndarray) -> np.ndarray:
    """The same table without its unused fields, whole numbers as int64. NASDAQ's numbers are unsigned, and in unsigned
    numbers 100 - 200 is 4,294,967,196."""
    names = [n for n in table.dtype.names if n not in ("zero", "none")]
    kinds = ["<f8" if table.dtype[n].kind == "f" else "<i8" for n in names]
    out = np.empty(len(table), dtype=list(zip(names, kinds, strict=True)))
    for n in names:
        out[n] = table[n]
    return out


def last_mid(day: m12.Day, ts: int) -> float:
    """The last mid price up to a moment, also if there is none just then because trading is halted. nan before the
    first one. Worked out once for a day, because a strategy may ask at every change of price."""
    if getattr(day, "_mids", None) is None:
        q = m12.Day.quotes(day)
        ok = (q["trading"] == 1) & (q["bid"] > 0) & (q["ask"] > q["bid"])
        last = np.maximum.accumulate(np.where(ok, np.arange(len(q)), -1))
        mids = (q["bid"][last].astype(float) + q["ask"][last]) / 2
        day._mids = q["ts"], np.where(last < 0, np.nan, mids)
    times, mids = day._mids
    at = np.searchsorted(times, np.uint64(ts), side="right") - 1
    return float(mids[at]) if at >= 0 else float("nan")


class Day(m12.Day):
    """One stock's day. It comes from read(file, "AMD") or sample_day(), or from a file that read(..., out=) kept."""

    def __init__(self, path):
        super().__init__(path)
        self._table = None

    def quotes(self) -> np.ndarray:
        """The best bid and ask (0 if there is none) after every moment that changed one of them or the trading state.
        Columns: ts, bid, ask, trading."""
        if self._table is None:
            self._table = signed(super().quotes())
            self._table.flags.writeable = False  # everybody gets the same table
        return self._table

    def mid(self, ts):
        """The mid price in 1/10,000 dollar after everything that happened at a time, or at each of several. nan while
        there is none. If a trade filled you at ts, mid(ts) has seen that trade and mid(ts - 1) has not."""
        asked = np.asarray(ts)
        if ((asked < 0) | (asked > DAY) | ((asked > 0) & (asked < 100 * SEC))).any():
            raise ValueError(NOT_SINCE_MIDNIGHT)
        out = m12.Day.mid(SimpleNamespace(quotes=super().quotes), ts)
        return out if np.ndim(out) else float(out)

    def __repr__(self) -> str:
        return f"<Day {self.symbol}: {len(self.events):,} events>"


class Order(m12.Order):
    """One of our orders.

    status  "sent", "resting", "filled", "cancelled", "rejected" or "halted"
    live    whether it may still trade, which it also may while a cancel is on its way
    left    shares not yet filled
    """

    __slots__ = ()

    @property
    def ahead(self) -> float | None:
        """Shares before this order, as far as this backtest knows: the real number, or the guess. None if it has no
        place: before it has arrived, if it was rejected, and if it only takes."""
        o = self.raw
        return None if o.take or STATUS[o.status] in ("sent", "rejected") else super().ahead

    def __repr__(self) -> str:
        o = self.raw
        place = f", {self.ahead:,.0f} ahead" if self.status == "resting" else ""
        price = f"{o.price / DOLLAR:.{4 if o.price % TICK else 2}f}"
        return f"<Order {self.id}: {('buy', 'sell')[o.side]} {o.shares:,} at {price}, {self.status}{place}>"


def _fixed(name: str, doc: str) -> property:
    def get(self):
        return self.__dict__["_" + name]

    def set_(self, value):
        if "_" + name in self.__dict__:
            raise AttributeError(f"{name} is fixed when a backtest begins: Sim(day, {name}=...)")
        self.__dict__["_" + name] = value

    return property(get, set_, doc=doc)


class Sim(m12.Sim):
    """One backtest on one day.

    queue  "exact" for the real place in the queue, or one of MODELS for a guess
    rule   when an order counts as filled: "checked", "strict" or "lock"
    delay  nanoseconds from what the strategy sees to the arrival of what it sends, one millisecond if left out
    phi    20 numbers, only for the queues "calibrated" and "drawn": the share of cancelled shares that were ahead of an
           order, for orders in the first twentieth of the queue, in the second, and so on
    """

    queue = _fixed("queue", "the real place, or whose guess")
    rule = _fixed("rule", "when an order counts as filled")
    delay = _fixed("delay", "nanoseconds from looking to arriving")

    def __init__(self, day: Day, queue: str = "exact", rule: str = "checked", delay: int = 1_000_000, phi=None):
        if not isinstance(day, m12.Day):
            raise TypeError(f'a backtest needs a day, from read(file, "AMD") or sample_day(), not {day!r}')
        if queue not in QUEUES:
            raise ValueError(f"there is no queue {queue!r}, only {', '.join(QUEUES)}")
        if rule not in RULES:
            raise ValueError(f"there is no rule {rule!r}, only {', '.join(RULES)}")
        if queue in ("calibrated", "drawn"):
            curve = np.asarray(phi if phi is not None else [], dtype=float)
            if curve.shape != (20,) or not ((curve >= 0) & (curve <= 1)).all():
                raise ValueError(f"the queue {queue!r} needs phi, 20 numbers from 0 to 1: see help(itchbook.Sim)")
        elif phi is not None:
            raise ValueError(f'phi is for the queues "calibrated" and "drawn", and {queue!r} does not use it')
        delay = whole(delay, "delay is a whole number of nanoseconds")
        if not 0 <= delay < DAY:
            raise ValueError(f"delay is in nanoseconds and lies between nothing and a day, not {delay}")
        self._idle = 0
        super().__init__(day, queue, rule, delay, phi)

    # ---- what a strategy does ------------------------------------------------------------
    def run(self, until: int, wake: int = 0) -> int:
        """Go on until something in `wake` changes (PRICE, SIZE, ORDERS, TRADING, joined by |), and no further than
        `until`, in nanoseconds after midnight. Returns everything that changed on the way, asked for or not: whether it
        was one of our orders says run(...) & ORDERS."""
        if type(until) is not int:
            until = whole(until, "a time is a whole number of nanoseconds after midnight, such as 36_000 * SEC")
        # Nobody means 00:01, but seconds, milliseconds and microseconds of a day all end up before it.
        if not 100 * SEC <= until <= DAY:
            raise ValueError(f"{until} is no time of the day: {NOT_SINCE_MIDNIGHT}")
        now = self.state.now
        if until <= now:
            if until < now:
                raise ValueError(f"it is {clock(now)} already, and time does not go back to {clock(until)}")
            self._idle += 1
            if self._idle > IDLE:
                raise RuntimeError(
                    f"it is {clock(now)}, and run was asked {IDLE:,} times in a row to go no further. A loop that "
                    "waits for an order needs an end as well: while order.live and sim.now < END"
                )
        else:
            self._idle = 0
        return self._step(self._x, until, wake)

    def buy(self, price: int, shares: int, take: bool = False) -> Order:
        """Send an order to buy. It arrives after the delay and joins the back of the queue at its price. If it would
        trade on arrival it is rejected, unless `take`: then it trades against what is displayed up to its price, and
        what is left of it is cancelled. An order at any price is one that takes up to some cents more than the ask."""
        return self._send(0, price, shares, take)

    def sell(self, price: int, shares: int, take: bool = False) -> Order:
        """Send an order to sell, see buy."""
        return self._send(1, price, shares, take)

    def _send(self, side, price, shares, take):
        price = whole(price, "a price is a whole number of 1/10,000 dollar, such as 200800 for $20.08")
        shares = whole(shares, "an order is for a whole number of shares")
        if not 0 < shares < 1_000_000:
            raise ValueError(f"an order is for 1 to 999,999 shares, not {shares:,}")
        if not 0 < price < 2**32:
            raise ValueError(f"{price} is no price")
        bid, ask = self.state.bid, self.state.ask
        if (bid and price * 10 < bid) or (ask and price > ask * 10):
            raise ValueError(
                f"{price} means ${price / DOLLAR:,.4f}, and the market is at {bid / DOLLAR:.2f} to {ask / DOLLAR:.2f}. "
                "Prices are in 1/10,000 dollar: 200800 for $20.08"
                + (". To take at any price, name one some cents beyond the best: sim.ask + 10 * TICK" if take else "")
            )
        if price >= DOLLAR and price % TICK and not self._finer_than_cents():
            raise ValueError(
                f"${price / DOLLAR:.4f} is not a whole number of cents, and {self.day.symbol} was quoted in nothing "
                "finer. An order there would have a price for itself. One cent is itchbook.TICK"
            )
        self._idle = 0
        return Order(self, super()._send(side, price, shares, bool(take)).id)

    def cancel(self, order: Order) -> None:
        """Take an order back, the same as order.cancel(). That needs the delay too, and until then it can trade."""
        if order._sim is not self:
            raise ValueError("this order belongs to another backtest")
        self._idle = 0
        super().cancel(order)

    def _finer_than_cents(self) -> bool:
        q = self.day.quotes()
        return any(((q[x] >= DOLLAR) & (q[x] % TICK > 0)).any() for x in ("bid", "ask"))

    # ---- what it sees ----------------------------------------------------------------------
    def depth(self, side: str, n: int = 10) -> list[tuple[int, int]]:
        """The first n prices of one side, "B" for bids or "S" for offers, with the shares displayed there."""
        return super().depth(self._side(side), n)

    def size_at(self, side: str, price: int) -> int:
        """The shares displayed at one price of one side, "B" or "S"."""
        return super().size_at(self._side(side), price)

    @staticmethod
    def _side(side: str) -> str:
        if side not in ("B", "S"):
            raise ValueError(f'a side is "B" for bids or "S" for offers, not {side!r}')
        return side

    def worth(self) -> float:
        """Dollars made so far, before fees and rebates: the cash, and what is held at the last mid price."""
        held = self.position
        return self.cash + (held * last_mid(self.day, self.now) / DOLLAR if held else 0.0)

    # ---- afterwards --------------------------------------------------------------------------
    def fills(self) -> np.ndarray:
        """One row for each fill. Columns: ts, order (its id, which is also its row in orders()), price, shares, ahead
        (shares that were really still ahead of it), side (0 bought, 1 sold), why (a place in WHY)."""
        return signed(super().fills())

    def orders(self) -> np.ndarray:
        """One row for each order. Its id is its row, from 0. Columns: sent, arrives, ended (times, 0 while it is live),
        ahead0 (shares before it when it arrived), ahead and guess (the same now or at the end, really and by
        the guess), price, shares, left, side (0 to buy, 1 to sell), status (a place in STATUS), and some that only the
        simulator needs."""
        return signed(super().orders())

    def __reduce_ex__(self, protocol):
        raise TypeError("a backtest cannot be copied. Run a new Sim to the same moment instead")
