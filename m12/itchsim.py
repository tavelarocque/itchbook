"""A backtester that knows its place in the queue.

    day = Day("events/20191230/AMD.ev")
    sim = Sim(day, delay=1_000_000)              # one millisecond from looking to arriving
    sim.run(until=36_000 * SEC)                  # 10:00
    bid = sim.buy(sim.bid, 100)                  # joins the best bid
    sim.run(until=36_005 * SEC, wake=ORDERS)     # until something happens to an order, or five seconds
    bid.status, bid.ahead, sim.position, sim.fills()

`run` stops at the end of the first moment in which something in `wake` changed
(PRICE, SIZE, ORDERS, TRADING), or at `until`. What the strategy sees is the book
at the end of that moment. What it sends arrives `delay` nanoseconds later.

queue="exact" uses the real place in the queue. Any name in MODELS replaces it by
that model's guess from sizes and prints, as a backtest on price-level data must.

Build the library first: cmake -S m12 -B build/m12 -G Ninja && cmake --build build/m12
"""

from __future__ import annotations

import ctypes as ct
import os
import sys
from pathlib import Path

import numpy as np

SEC = 10**9
TICK = 100  # ITCH prices are in 1/10000 dollar
PRICE, SIZE, ORDERS, TRADING = 1, 2, 4, 8
MODELS = ("pessimistic", "optimistic", "uniform", "power2", "power3", "log", "front3", "calibrated", "drawn")
RULES = ("strict", "checked", "lock")
STATUS = ("sent", "resting", "filled", "cancelled", "rejected", "halted")
WHY = ("print", "through", "hidden", "swept", "locked", "took")
LIVE = 2  # a status below this may still trade

EVENT = np.dtype([("when", "<u8"), ("id", "<u4"), ("next", "<u4"), ("price", "<u4"), ("shares", "<u4")])
FILL = np.dtype([("ts", "<u8"), ("order", "<u4"), ("price", "<u4"), ("shares", "<u4"), ("ahead", "<u4"),
                 ("side", "u1"), ("why", "u1"), ("zero", "<u2"), ("none", "<u4")])  # fmt: skip
QUOTE = np.dtype([("ts", "<u8"), ("bid", "<u4"), ("ask", "<u4"), ("trading", "<u4"), ("zero", "<u4")])
ORDER = np.dtype([("sent", "<u8"), ("arrives", "<u8"), ("ended", "<u8"), ("ahead", "<i8"), ("guess", "<f8"),
                  ("ahead0", "<i8"), ("behind", "<u4"), ("price", "<u4"), ("shares", "<u4"), ("left", "<u4"),
                  ("side", "u1"), ("take", "u1"), ("status", "u1"), ("cancelling", "u1"), ("paused", "u1"),
                  ("zero", "V3"), ("draws", "<u4"), ("none", "<u4")])  # fmt: skip


class _State(ct.Structure):
    _fields_ = [
        ("now", ct.c_uint64),
        ("bid_size", ct.c_int64),
        ("ask_size", ct.c_int64),
        ("position", ct.c_int64),
        ("cash", ct.c_int64),
        ("bid", ct.c_uint32),
        ("ask", ct.c_uint32),
        ("trading", ct.c_uint32),
        ("orders", ct.c_uint32),
        ("fills", ct.c_uint32),
        ("resting", ct.c_uint32),
    ]


class _Order(ct.Structure):
    _fields_ = [
        ("sent", ct.c_uint64),
        ("arrives", ct.c_uint64),
        ("ended", ct.c_uint64),
        ("ahead", ct.c_int64),
        ("guess", ct.c_double),
        ("ahead0", ct.c_int64),
        ("behind", ct.c_uint32),
        ("price", ct.c_uint32),
        ("shares", ct.c_uint32),
        ("left", ct.c_uint32),
        ("side", ct.c_uint8),
        ("take", ct.c_uint8),
        ("status", ct.c_uint8),
        ("cancelling", ct.c_uint8),
        ("paused", ct.c_uint8),
        ("draws", ct.c_uint32),
    ]


def _library():
    root = Path(__file__).resolve().parents[1]
    name = "libitchsim" + (".dylib" if sys.platform == "darwin" else ".so")
    path = Path(os.environ.get("ITCHSIM", root / "build" / "m12" / name))
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: build m12 first, or set ITCHSIM")
    lib = ct.CDLL(str(path))
    p, u32, u64 = ct.c_void_p, ct.c_uint32, ct.c_uint64
    for f, result, *args in (
        ("sim_check", ct.c_int, p, u64, u32),
        ("sim_new", p, p, u64, u32, ct.c_int, ct.c_int, u64, p),
        ("sim_free", None, p),
        ("sim_step", u32, p, u64, u32),
        ("sim_send", u32, p, ct.c_uint, u32, u32, ct.c_int),
        ("sim_cancel", None, p, u32),
        ("sim_pause", None, p, u32, ct.c_int),
        ("sim_state", ct.POINTER(_State), p),
        ("sim_orders", ct.POINTER(_Order), p),
        ("sim_fills", p, p),
        ("sim_flow", p, p),
        ("sim_depth", u64, p, ct.c_uint, u64, p, p),
        ("sim_size_at", ct.c_int64, p, ct.c_uint, u32),
        ("sim_quotes", u64, p, u64, u32, p),
    ):
        fn = getattr(lib, f)
        fn.restype, fn.argtypes = result, args
    return lib


_LIB = None


def lib():
    global _LIB
    if _LIB is None:
        _LIB = _library()
    return _LIB


class Day:
    """One stock's day, as itch-events wrote it."""

    def __init__(self, path):
        path = Path(path)
        with path.open("rb") as f:
            head = f.read(32)
        if len(head) != 32 or head[:8] != b"ITCHEV1\0":
            raise ValueError(f"{path} is not an events file")
        self.symbol = head[8:16].rstrip(b"\0").decode()
        self.orders = int.from_bytes(head[16:20], "little")
        self.category = chr(head[20])
        n = int.from_bytes(head[24:32], "little")
        if path.stat().st_size != 32 + 24 * n:
            raise ValueError(f"{path} is cut short")
        self.events = np.fromfile(path, EVENT, offset=32)
        self._quotes = None
        if lib().sim_check(self.events.ctypes.data, n, self.orders):
            raise ValueError(f"{path} is damaged")

    def quotes(self) -> np.ndarray:
        """Best bid and ask and the trading state, after every moment that changed one of them."""
        if self._quotes is None:
            args = (self.events.ctypes.data, len(self.events), self.orders)
            out = np.zeros(lib().sim_quotes(*args, None), QUOTE)
            lib().sim_quotes(*args, out.ctypes.data)
            self._quotes = out
        return self._quotes

    def mid(self, ts) -> np.ndarray:
        """The mid price at the end of each moment in ts, in 1/10000 dollar; nan while there is none."""
        q = self.quotes()
        at = np.searchsorted(q["ts"], np.asarray(ts, dtype=np.uint64), side="right") - 1
        r = q[np.maximum(at, 0)]
        ok = (at >= 0) & (r["trading"] == 1) & (r["bid"] > 0) & (r["ask"] > r["bid"])
        return np.where(ok, (r["bid"].astype(float) + r["ask"]) / 2, np.nan)


class Order:
    """One of our orders. Its fields are read from the exchange each time."""

    __slots__ = ("id", "_sim")

    def __init__(self, sim, id):
        self._sim, self.id = sim, id

    @property
    def raw(self) -> _Order:
        return self._sim._orders[self.id]

    @property
    def status(self) -> str:
        return STATUS[self.raw.status]

    @property
    def live(self) -> bool:
        return self.raw.status < LIVE

    @property
    def price(self) -> int:
        return self.raw.price

    @property
    def left(self) -> int:
        return self.raw.left

    @property
    def ahead(self) -> float:
        """Shares before this order, as far as this backtest knows: exact, or the model's guess."""
        return self.raw.ahead if self._sim.queue == "exact" else self.raw.guess

    def cancel(self) -> None:
        self._sim.cancel(self)


class Sim:
    def __init__(self, day: Day, queue: str = "exact", rule: str = "checked", delay: int = 1_000_000, phi=None):
        self.day, self.queue, self.rule, self.delay = day, queue, rule, delay
        self._phi = None if phi is None else np.ascontiguousarray(phi, dtype=float)
        if queue in ("calibrated", "drawn") and (phi is None or len(phi) != 20):
            raise ValueError("this model needs its 20 numbers (results/m4_cancels.tsv or m12/results/moves.tsv)")
        self._lib = lib()
        self._x = self._lib.sim_new(
            day.events.ctypes.data, len(day.events), day.orders, -1 if queue == "exact" else MODELS.index(queue),
            RULES.index(rule), delay, None if self._phi is None else self._phi.ctypes.data)  # fmt: skip
        if not self._x:
            raise MemoryError("no room for the exchange")
        self.state = self._lib.sim_state(self._x).contents
        self._step = self._lib.sim_step
        self._orders = None

    def __del__(self):
        if getattr(self, "_x", None):
            self._lib.sim_free(self._x)
            self._x = None

    # ---- what a strategy does ----------------------------------------------------------
    def run(self, until: int, wake: int = 0) -> int:
        return self._step(self._x, until, wake)

    def buy(self, price: int, shares: int, take: bool = False) -> Order:
        return self._send(0, price, shares, take)

    def sell(self, price: int, shares: int, take: bool = False) -> Order:
        return self._send(1, price, shares, take)

    def _send(self, side, price, shares, take):
        if shares <= 0 or price <= 0:
            raise ValueError("an order needs shares and a price")
        k = self._lib.sim_send(self._x, side, price, shares, take)
        self._orders = self._lib.sim_orders(self._x)  # the array may have moved
        return Order(self, k)

    def cancel(self, order: Order) -> None:
        self._lib.sim_cancel(self._x, order.id)

    def pause(self, order: Order, on: bool = True) -> None:
        """A what-if that no exchange offers: keep the place in the queue and trade with nobody until resumed."""
        self._lib.sim_pause(self._x, order.id, on)

    # ---- what it sees --------------------------------------------------------------------
    now = property(lambda self: self.state.now)
    bid = property(lambda self: self.state.bid)
    ask = property(lambda self: self.state.ask)
    bid_size = property(lambda self: self.state.bid_size)
    ask_size = property(lambda self: self.state.ask_size)
    trading = property(lambda self: bool(self.state.trading))
    position = property(lambda self: self.state.position)

    @property
    def cash(self) -> float:
        """Dollars received minus dollars paid, before fees and rebates."""
        return self.state.cash / 10_000

    def depth(self, side: str, n: int = 10) -> list[tuple[int, int]]:
        """The first n prices of one side ("B" or "S") with their displayed shares."""
        price, shares = np.zeros(n, np.uint32), np.zeros(n, np.int64)
        k = self._lib.sim_depth(self._x, "BS".index(side), n, price.ctypes.data, shares.ctypes.data)
        return [(int(p), int(s)) for p, s in zip(price[:k], shares[:k], strict=True)]

    def size_at(self, side: str, price: int) -> int:
        return self._lib.sim_size_at(self._x, "BS".index(side), price)

    # ---- afterwards -------------------------------------------------------------------------
    def _table(self, pointer, n, kind) -> np.ndarray:
        if n == 0:
            return np.zeros(0, kind)
        return np.frombuffer(ct.string_at(pointer, n * kind.itemsize), kind).copy()

    def fills(self) -> np.ndarray:
        return self._table(self._lib.sim_fills(self._x), self.state.fills, FILL)

    def flow(self) -> np.ndarray:
        """Shares that left the queues of our orders without a print, as price-level data shows them, and how many of
        all that left really moved our order up. By the share of the queue ahead of the order, in 20 bins."""
        return self._table(self._lib.sim_flow(self._x), 40, np.dtype("<f8")).reshape(2, 20)

    def orders(self) -> np.ndarray:
        return self._table(self._lib.sim_orders(self._x), self.state.orders, ORDER)
