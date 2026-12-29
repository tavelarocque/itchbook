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
from .m12.itchsim import MODELS, RULES, SEC, TICK

DOLLAR = 10_000
QUEUES = ("exact", *MODELS)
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


def last_mid(quotes: np.ndarray, ts: int) -> float:
    """The last mid price up to a moment, also if there is none just then because trading is halted. nan before the
    first one."""
    q = quotes[: np.searchsorted(quotes["ts"], np.uint64(ts), side="right")]
    ok = np.flatnonzero((q["trading"] == 1) & (q["bid"] > 0) & (q["ask"] > q["bid"]))
    return (float(q["bid"][ok[-1]]) + float(q["ask"][ok[-1]])) / 2 if len(ok) else float("nan")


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
        return self._table

    def mid(self, ts):
        """The mid price at the end of a moment, or of each of several, in 1/10,000 dollar. nan while there is none."""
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
        """Shares before this order, as far as this backtest knows: the real number, or the guess. None until the order
        has arrived, because until then it has no place."""
        return None if self.raw.status == 0 else super().ahead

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
        if queue in ("calibrated", "drawn") and (phi is None or np.shape(phi) != (20,)):
            raise ValueError(f"the queue {queue!r} needs phi, a curve of 20 numbers: see help(itchbook.Sim)")
        delay = whole(delay, "delay is a whole number of nanoseconds")
        if not 0 <= delay < 86_400 * SEC:
            raise ValueError(f"delay is in nanoseconds and lies between nothing and a day, not {delay}")
        self._idle = 0
        super().__init__(day, queue, rule, delay, phi)

    # ---- what a strategy does ------------------------------------------------------------
    def run(self, until: int, wake: int = 0) -> int:
        """Go on until something in `wake` changes (PRICE, SIZE, ORDERS, TRADING, joined by |), and no further than
        `until`, in nanoseconds after midnight. Returns what changed, 0 if nothing did."""
        if type(until) is not int:
            until = whole(until, "a time is a whole number of nanoseconds after midnight, such as 36_000 * SEC")
        # Nobody means 00:01, but seconds, milliseconds and microseconds of a day all end up before it.
        if until < 100 * SEC:
            raise ValueError(
                f"{until} is {until / SEC:g} seconds after midnight. Times are in nanoseconds: 36_000 * SEC"
            )
        now = self.state.now
        if until <= now:
            if until < now:
                raise ValueError(
                    f"it is {clock(now)} already, and time does not go back to {until}. "
                    "Times are in nanoseconds after midnight: 10:00 is 36_000 * SEC"
                )
            self._idle += 1
            if self._idle > IDLE:
                raise RuntimeError(
                    f"it is {clock(now)}, and run was asked {IDLE:,} times to go no further. A loop that waits for an "
                    "order needs an end as well: while order.live and sim.now < END"
                )
        else:
            self._idle = 0
        return self._step(self._x, until, wake)

    def buy(self, price: int, shares: int, take: bool = False) -> Order:
        """Send an order to buy. It arrives after the delay and joins the back of the queue at its price. If it would
        trade on arrival it is rejected, unless `take`: then it trades against what is displayed up to its price, and
        what is left of it is cancelled."""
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
            )
        if price >= DOLLAR and price % TICK and not self._finer_than_cents():
            raise ValueError(
                f"${price / DOLLAR:.4f} is not a whole number of cents, and {self.day.symbol} was quoted in nothing "
                "finer. An order there would have a price for itself. One cent is itchbook.TICK"
            )
        return Order(self, super()._send(side, price, shares, take).id)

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
        return self.cash + (held * last_mid(m12.Day.quotes(self.day), self.now) / DOLLAR if held else 0.0)

    # ---- afterwards --------------------------------------------------------------------------
    def fills(self) -> np.ndarray:
        """One row for each fill. Columns: ts, order (its id), price, shares, ahead (shares that were really still ahead
        of it), side (0 bought, 1 sold), why (a place in WHY)."""
        return signed(super().fills())

    def orders(self) -> np.ndarray:
        """One row for each order. The first columns: sent, arrives, ended (times), ahead and guess (shares before it
        when it ended), ahead0 (when it arrived). Then price, shares, left, side (0 to buy, 1 to sell), and status, a
        place in STATUS."""
        return signed(super().orders())

    def __reduce_ex__(self, protocol):
        raise TypeError("a backtest cannot be copied. Run a new Sim to the same moment instead")
