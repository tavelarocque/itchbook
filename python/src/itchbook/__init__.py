"""A backtester that knows its real place in the queue, on NASDAQ TotalView-ITCH 5.0."""

from pathlib import Path

from ._read import read
from ._sample import sample_day, sample_file
from ._sim import Day, Order, Sim
from .m12.itchsim import (
    MODELS,
    ORDERS,
    PRICE,
    RULES,
    SEC,
    SIZE,
    STATUS,
    TICK,
    TRADING,
    WHY,
)

__version__ = "0.1.0"
#: The compiled simulator, for programs that load it themselves (m12/api.cpp).
LIBRARY = next((Path(__file__).parent / "build" / "m12").glob("libitchsim.*"))
__all__ = [
    "LIBRARY",
    "MODELS",
    "ORDERS",
    "PRICE",
    "RULES",
    "SEC",
    "SIZE",
    "STATUS",
    "TICK",
    "TRADING",
    "WHY",
    "Day",
    "Order",
    "Sim",
    "read",
    "sample_day",
    "sample_file",
]
