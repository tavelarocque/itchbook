"""From a file of NASDAQ TotalView-ITCH 5.0 to days a backtest can use."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import overload

from .m12.itchsim import Day

READER = Path(__file__).parent / "build" / "m12" / "itch-events"
# What NASDAQ puts into a symbol: capitals, never a slash or a comma. The name becomes a file name and part of a list,
# and on a Mac "T.ev" and "t.ev" would be one file.
NAME = re.compile(r"[A-Z0-9.+=\-^#$*@!%&~]{1,8}")


@overload
def read(path: str | os.PathLike, symbols: str, out: str | os.PathLike | None = None) -> Day: ...
@overload
def read(path: str | os.PathLike, symbols: Iterable[str], out: str | os.PathLike | None = None) -> dict[str, Day]: ...
def read(path, symbols, out=None):
    """The day of one stock, or of several, from a file of NASDAQ TotalView-ITCH 5.0 (.gz or unpacked).

        amd = read("12302019.NASDAQ_ITCH50.gz", "AMD")
        days = read("12302019.NASDAQ_ITCH50.gz", ["AMD", "INTC"])      # {"AMD": Day, "INTC": Day}

    The whole file is read once, however many stocks are asked for, so ask for all of them together. With `out`, a
    folder, the days are also kept there as AMD.ev, INTC.ev, and Day("folder/AMD.ev") opens one again at once.
    """
    one = isinstance(symbols, str)
    names = [symbols] if one else list(dict.fromkeys(symbols))
    if not names:
        raise ValueError("no stock was asked for")
    for s in names:
        if not isinstance(s, str) or not NAME.fullmatch(s) or s.strip(".") == "":
            raise ValueError(f"{s!r} is not the name of a stock: up to eight capitals, such as AMD")
    path = Path(path).absolute()
    if not path.is_file():
        raise FileNotFoundError(f"there is no file {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"{path} is empty")
    # Written beside where the days will stay, so that putting them there is a rename and never half a file.
    if out is not None:
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".itchbook-", dir=out) as tmp:
        ran = subprocess.run(
            [READER, "--symbols", ",".join(names), "--out", tmp, path], capture_output=True, text=True, errors="replace"
        )
        said = ran.stderr.strip()
        if ran.returncode == 2:
            raise ValueError(f"{path} is damaged, cut short, or not a file of NASDAQ TotalView-ITCH 5.0")
        if ran.returncode:
            raise OSError(f"{path} could not be read: {said or f'the reader stopped with {ran.returncode}'}")
        missing = [s for s in names if f"itch-events: {s} is not in the file" in said.splitlines()]
        if missing:
            raise LookupError(
                f"not in {path.name}: {', '.join(missing)}. The names are those of that day: "
                "Meta, for one, was FB until June 2022"
            )
        days = {s: Day(Path(tmp) / f"{s}.ev") for s in names}
        if out is not None:
            for s in names:
                os.replace(Path(tmp) / f"{s}.ev", out / f"{s}.ev")
    return days[names[0]] if one else days
