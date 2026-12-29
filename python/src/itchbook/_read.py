"""From a file of NASDAQ TotalView-ITCH 5.0 to days a backtest can use."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import warnings
from collections.abc import Iterable
from pathlib import Path
from typing import overload

from ._sim import Day

READER = Path(__file__).parent / "build" / "m12" / "itch-events"
# What NASDAQ puts into a symbol: capitals, never a slash or a comma. The name becomes a file name and part of a list,
# and on a Mac "T.ev" and "t.ev" would be one file.
NAME = re.compile(r"[A-Z0-9.+=\-^#$*@!%&~]{1,8}")


@overload
def read(
    path: str | os.PathLike, symbols: str, out: str | os.PathLike | None = None, overwrite: bool = False
) -> Day: ...
@overload
def read(
    path: str | os.PathLike, symbols: Iterable[str], out: str | os.PathLike | None = None, overwrite: bool = False
) -> dict[str, Day]: ...
def read(path, symbols, out=None, overwrite=False):
    """The day of one stock, or of several, from a file of NASDAQ TotalView-ITCH 5.0 (.gz or unpacked).

        amd = read("12302019.NASDAQ_ITCH50.gz", "AMD")
        days = read("12302019.NASDAQ_ITCH50.gz", ["AMD", "INTC"])      # {"AMD": Day, "INTC": Day}

    The whole file is read once, however many stocks are asked for, so ask for all of them together. With `out`, a
    folder, the days are also kept there as AMD.ev, INTC.ev, and Day("folder/AMD.ev") opens one again at once. Such a
    file does not know its date, so give each day a folder of its own. One that is there already is only replaced with
    `overwrite`.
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
    if not closed(path):
        warnings.warn(f"{path} does not end as a day ends. It is probably only the first part of one", stacklevel=2)
    if out is None:
        return _read(path, names, None, one)
    out = Path(out)
    there = [s for s in names if (out / f"{s}.ev").exists()]
    if there and not overwrite:
        raise FileExistsError(
            f"{out / there[0]}.ev is there already. If it is this day, open it with "
            f"Day({str(out / there[0]) + '.ev'!r}). "
            "If it is another one, give each day its own folder, or say overwrite=True"
        )
    new = not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    try:
        return _read(path, names, out, one)
    finally:
        if new and not any(out.iterdir()):
            out.rmdir()


def closed(path: Path) -> bool:
    """Whether an unpacked file ends with the message that ends a day, system event C. A packed file that was cut is
    noticed when it is unpacked."""
    with path.open("rb") as f:
        if f.read(2) == b"\x1f\x8b":
            return True
        f.seek(max(path.stat().st_size - 16, 0))
        tail = f.read().removesuffix(b"\0\0")  # some files close with an empty frame
    return len(tail) >= 14 and tail[-14:-11] == b"\x00\x0cS" and tail[-1:] == b"C"


def _read(path: Path, names: list[str], out: Path | None, one: bool):
    # Written beside where the days will stay, so that putting them there is a rename and never half a file.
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
        found = [s for s in names if s not in missing]
        days = {s: Day(Path(tmp) / f"{s}.ev") for s in found}
        if out is not None:
            for s in found:
                os.replace(Path(tmp) / f"{s}.ev", out / f"{s}.ev")
    if missing:
        raise LookupError(
            f"not in {path.name}: {', '.join(missing)}. The names are those of that day: "
            "Meta, for one, was FB until June 2022"
            + (f". The other {len(found)} are in {out}" if found and out is not None else "")
        )
    return days[names[0]] if one else days
