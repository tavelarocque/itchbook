#!/usr/bin/env python3
# ruff: noqa: E501
"""Wrong lines in the package, one at a time, and the tests have to notice every one.

    python python/tests/planted_bugs.py [WORKERS [WORDS]]        with a Python in which itchbook and pytest are installed. WORDS picks bugs

Each bug goes into a copy of the installed package, so nothing is built again and nothing in the repository changes.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import itchbook

HERE = Path(__file__).resolve().parent
PACKAGE = Path(itchbook.__file__).parent

BUGS = [
    # file, what is wrong, the line, the wrong line
    ("_read.py", "names are read twice", "list(dict.fromkeys(symbols))", "list(symbols) + list(symbols)[:0]"),
    ("_read.py", "an empty list is fine", "if not names:", "if False:"),
    ("_read.py", "small letters are names", "[A-Z0-9.+", "[A-Za-z0-9.+"),
    ("_read.py", "a comma is part of a name", "[A-Z0-9.+", "[A-Z0-9,.+"),
    ("_read.py", "a slash is part of a name", "[A-Z0-9.+", "[A-Z0-9/.+"),
    ("_read.py", "names may be long", "{1,8}", "{1,80}"),
    ("_read.py", "the beginning of a name is enough", "NAME.fullmatch(s)", "NAME.match(s)"),
    ("_read.py", "dots alone are a name", ' or s.strip(".") == ""', ""),
    ("_read.py", "a folder is a file", "path.is_file()", "path.exists()"),
    ("_read.py", "an empty file is read", "if path.stat().st_size == 0:", "if False:"),
    ("_read.py", "a damaged file is no error", "if ran.returncode == 2:", "if False:"),
    ("_read.py", "a missing stock is no error", "    if missing:\n", "    if False:\n"),
    ("_read.py", "only the first missing stock is named", "', '.join(missing)", "missing[0]"),
    ("_read.py", "nothing is kept", "os.replace(Path(tmp) / f\"{s}.ev\", out / f\"{s}.ev\")", "pass"),
    ("_read.py", "something is left behind", "    if missing:\n", "    (out or Path(tempfile.gettempdir())).joinpath('x').touch()\n    if missing:\n"),
    ("_read.py", "a day is replaced without a word", "if there and not overwrite:", "if False:"),
    ("_read.py", "a day is never replaced", "if there and not overwrite:", "if there:"),
    ("_read.py", "a folder made for nothing stays", "if new and not any(out.iterdir()):", "if False:"),
    ("_read.py", "half a day is a day", "if not closed(path):", "if False:"),
    ("_read.py", "the empty frame at the end is not known", '.removesuffix(b"\\0\\0")', ""),
    ("_read.py", "any last message closes a day", ' and tail[-1:] == b"C"', ""),
    ("_read.py", "packed files are looked at too", 'if f.read(2) == b"\\x1f\\x8b":', "if False:"),
    ("_read.py", "the days found are lost", "for s in found:\n", "for s in found if not missing else []:\n"),
    ("_read.py", "a reader that fails is no error", "if ran.returncode:", "if False:"),
    ("_read.py", "one name gives a dict", "return days[names[0]] if one else days", "return days"),
    ("_read.py", "several names give one day", "return days[names[0]] if one else days", "return days[names[0]]"),
    ("_sample.py", "cancellations fall evenly", "range(5)", "range(1)"),
    ("_sample.py", "another day than in the README", "NEWS = 400", "NEWS = 401"),
    ("_sample.py", "the seed is ignored", "Random(seed)", "Random(1)"),
    ("_sample.py", "offers go below bids", "(-1 if side else 1)", "(1 if side else -1)"),
    ("_sample.py", "the day is another stock's", 'SYMBOL = "MADEUP"', 'SYMBOL = "MADEUQ"'),
    ("_sim.py", "seconds are times", "if not 100 * SEC <= until <= DAY:", "if not until <= DAY:"),
    ("_sim.py", "milliseconds are times", "100 * SEC <= until", "36_000_000 <= until"),
    ("_sim.py", "microseconds are times", "100 * SEC <= until", "36_000_000_000 <= until"),
    ("_sim.py", "time goes back", "            if until < now:", "            if False:"),
    ("_sim.py", "the same moment again is refused", "            if until < now:", "            if until <= now:"),
    ("_sim.py", "run forgets what wakes it", "return self._step(self._x, until, wake)", "return self._step(self._x, until, 0)"),
    ("_sim.py", "dollars are prices below", "bid and price * 10 < bid", "False"),
    ("_sim.py", "far too high is a price", "ask and price > ask * 10", "False"),
    ("_sim.py", "half cents are prices", "price % TICK and not", "price % 50 and not"),
    ("_sim.py", "a hundredth of a cent is a price", "if price >= DOLLAR and", "if False and"),
    ("_sim.py", "half cents never are", " and not self._finer_than_cents()", ""),
    ("_sim.py", "only bids show half cents", 'for x in ("bid", "ask")', 'for x in ("bid",)'),
    ("_sim.py", "a price may wrap around", "0 < price < 2**32", "0 < price"),
    ("_sim.py", "nothing is a price", "0 < price < 2**32", "price < 2**32"),
    ("_sim.py", "a million shares", "0 < shares < 1_000_000", "0 < shares <= 1_000_000"),
    ("_sim.py", "no shares", "0 < shares < 1_000_000", "0 <= shares < 1_000_000"),
    ("_sim.py", "sells become buys", "super()._send(side, price", "super()._send(0, price"),
    ("_sim.py", "take is forgotten", "price, shares, bool(take)).id", "price, shares, False).id"),
    ("_sim.py", "a place before arrival", "return None if o.take or STATUS[o.status] in (\"sent\", \"rejected\") else super().ahead", "return super().ahead"),
    ("_sim.py", "any queue", "if queue not in QUEUES:", "if False:"),
    ("_sim.py", "any rule", "if rule not in RULES:", "if False:"),
    ("_sim.py", "the rule is not handed on", "super().__init__(day, queue, rule,", 'super().__init__(day, queue, "checked",'),
    ("_sim.py", "the delay is not handed on", "rule, delay, phi)", "rule, 1_000_000, phi)"),
    ("_sim.py", "a delay below nothing", "0 <= delay <", "-2 <= delay <"),
    ("_sim.py", "a delay of a day", "delay < DAY", "delay <= DAY"),
    ("_sim.py", "anything is a day", "if not isinstance(day, m12.Day):", "if False:"),
    ("_sim.py", "any side", 'if side not in ("B", "S"):', "if False:"),
    ("_sim.py", "the other side", "super().size_at(self._side(side), price)", 'super().size_at("S" if self._side(side) == "B" else "B", price)'),
    ("_sim.py", "always ten prices", "super().depth(self._side(side), n)", "super().depth(self._side(side), 10)"),
    ('_sim.py', 'any time after the day', 'until <= DAY:', 'until < 2**64:'),
    ('_sim.py', 'quotes lose their last row', 'signed(super().quotes())', 'signed(super().quotes()[:-1])'),
    ('_sim.py', 'quotes lose their first row', 'signed(super().quotes())', 'signed(super().quotes()[1:])'),
    ('_sim.py', 'quotes are late by a nanosecond', '        return self._table\n', "        t = self._table.copy()\n        t['ts'] += 1\n        return t\n"),
    ('_sim.py', 'quotes leave out halts', '            self._table.flags.writeable = False', "            self._table = self._table[self._table['trading'] == 1]\n            self._table.flags.writeable = False"),
    ('_sim.py', 'quotes can be written into', 'self._table.flags.writeable = False', 'pass'),
    ('_sim.py', 'the mid of the nanosecond before', 'quotes=super().quotes), ts)', 'quotes=super().quotes), np.asarray(ts) - 1)'),
    ('_sim.py', 'a mid at any time', 'if ((asked < 0) | (asked > DAY) | ((asked > 0) & (asked < 100 * SEC))).any():', 'if False:'),
    ('_sim.py', 'a locked book has a mid', '(q["ask"] > q["bid"])', '(q["ask"] >= q["bid"])'),
    ('_sim.py', 'worth has not seen this moment', 'np.uint64(ts), side="right"', 'np.uint64(ts), side="left"'),
    ('_sim.py', 'worth is worked out each time', 'if getattr(day, "_mids", None) is None:', 'if True:'),
    ('_sim.py', 'half the price is refused', 'bid and price * 10 < bid', 'bid and price * 2 < bid'),
    ('_sim.py', 'twice the price is refused', 'ask and price > ask * 10', 'ask and price > ask * 2'),
    ('_sim.py', 'the day ends at 16:00', '        now = self.state.now\n', '        now = self.state.now\n        until = min(until, 57_600 * SEC)\n'),
    ('_sim.py', 'little patience', 'IDLE = 1_000', 'IDLE = 20'),
    ('_sim.py', 'orders are no sign of life', '        self._idle = 0\n        return Order(', '        return Order('),
    ('_sim.py', 'cancels are no sign of life', '        self._idle = 0\n        super().cancel(', '        super().cancel('),
    ('_sim.py', 'run says nothing', 'return self._step(self._x, until, wake)', 'return self._step(self._x, until, wake) * 0'),
    ('_sim.py', 'run says only what was asked', 'return self._step(self._x, until, wake)', 'return self._step(self._x, until, wake) & wake'),
    ('_sim.py', 'the curve is another one', 'rule, delay, phi)', 'rule, delay, None if phi is None else np.full(20, 0.5))'),
    ('_sim.py', 'a curve is dropped', 'elif phi is not None:', 'elif False:'),
    ('_sim.py', 'the order of another backtest', 'if order._sim is not self:', 'if False:'),
    ('_sim.py', 'a guess is a whole number', 'else super().ahead', 'else int(super().ahead)'),
    ('_sim.py', 'a clock without fractions', 'if ns else ""', 'if False else ""'),
    ('_sim.py', 'whole cents below a dollar', 'if price >= DOLLAR and price % TICK', 'if price % TICK'),
    ("__main__.py", "the guess stands beside itself", 'Sim(day), Sim(day, queue="uniform")', 'Sim(day, queue="uniform"), Sim(day, queue="uniform")'),
    ("__main__.py", "a late minute is used", "if start < real.now:", "if False:"),
    ("__main__.py", "the shares ahead of another moment", "next(a for t, a, _ in seen if t == early)", "seen[-1][1]"),
    ("__main__.py", "fills in their turn count as early", 'fills["ahead"] > 0', 'fills["ahead"] >= 0'),
    ("__main__.py", "the position is worth nothing", "sim.worth()", "sim.cash"),
    ("__main__.py", "every row has the real place", "sim = Sim(day, queue=queue)", "sim = Sim(day)"),
    ("__main__.py", "the wrong sign", "{sim.worth()", "{-sim.worth()"),
    ("_sim.py", "tables stay unsigned", 'else "<i8" for n', 'else table.dtype[n] for n'),
    ("_sim.py", "a guess loses its fraction", '"<f8" if table.dtype[n].kind == "f" else "<i8"', '"<i8"'),
    ("_sim.py", "unused bytes are shown", 'if n not in ("zero", "none")', 'if n != "none"'),
    ("_sim.py", "a loop may wait for ever", "if self._idle > IDLE:", "if False:"),
    ("_sim.py", "patience never comes back", "        else:\n            self._idle = 0", "        else:\n            pass"),
    ("_sim.py", "what is fixed can change", 'if "_" + name in self.__dict__:', "if False:"),
    ("_sim.py", "a curve may be missing", "if curve.shape != (20,) or not ((curve >= 0) & (curve <= 1)).all():", "if False:"),
    ("_sim.py", "a backtest is copied", "def __reduce_ex__(", "def reduce_ex("),
    ("_sim.py", "a short position is worth as much as a long one", "self.cash + (held *", "self.cash + (abs(held) *"),
    ("_sim.py", "the first mid instead of the last", "mids[at]", "mids[0]"),
    ("_sim.py", "mids of a halt", 'ok = (q["trading"] == 1) & ', "ok = "),
    ("_sim.py", "mids from the future", 'np.searchsorted(times, np.uint64(ts), side="right") - 1', "len(times) - 1"),
    ("__main__.py", "a mistake ends well", "            return 1\n", "            return 0\n"),
    ("__main__.py", "the seed is not used", "sample_day(a.seed)", "sample_day()"),
    ("__main__.py", "the made-up day is not called so", "A made-up day of a made-up stock", "A day of a stock"),
]  # fmt: skip


def caught(bug) -> bool:
    name, _, line, wrong = bug
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp) / "itchbook"
        shutil.copytree(PACKAGE, package, ignore=shutil.ignore_patterns("__pycache__"))
        text = (package / name).read_text()
        if line and text.count(line) != 1:
            raise SystemExit(f"{name}: {line!r} occurs {text.count(line)} times; update this script")
        (package / name).write_text(text.replace(line, wrong) if line else text)
        try:
            run = subprocess.run(
                [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", HERE],
                env={**os.environ, "PYTHONPATH": tmp}, cwd=tmp, capture_output=True, text=True, timeout=120,
            )  # fmt: skip
        except subprocess.TimeoutExpired:  # a test that never ends is noticed too
            return True
        if run.returncode > 1:  # below 0 Python itself crashed, and one bug does that
            raise SystemExit(run.stdout + run.stderr)
        return run.returncode != 0


def main() -> int:
    if caught(("__init__.py", "nothing", "", "")):
        print("the tests fail without a bug")
        return 1
    bugs = [b for b in BUGS if len(sys.argv) < 3 or sys.argv[2] in b[1]]
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 3) as pool:
        found = list(pool.map(caught, bugs))
    for bug, ok in zip(bugs, found, strict=True):
        if not ok:
            print(f"MISSED  {bug[0]}: {bug[1]}")
    print(f"{sum(found)} of {len(bugs)} caught")
    return 0 if all(found) else 1


if __name__ == "__main__":
    sys.exit(main())
