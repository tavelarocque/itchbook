#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in M16's code, one at a time, and check that a test notices each.

M16_TRY=DIR/btcusd python m16/planted_bugs.py [--only WORD] [--jobs N]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (file, name, text to find exactly once, replacement)
BUGS = [
    ("line.py", "an order that comes to trade stands in line", "            elif self.reaches(side, price):\n", "            elif False:\n"),
    ("line.py", "an order at the other side's price does not reach it", "(price <= other if side else price >= other)", "(price < other if side else price > other)"),
    ("line.py", "what is left after trading never joins", "                yield self.join(k, side, price, amount)\n\n    def moment", "\n    def moment"),
    ("line.py", "what is left joins with the whole amount", "            mine[2] = stays\n", ""),
    ("line.py", "a trade is a withdrawal", 'yield self.take("trade", i, min(traded, mine[2]))', 'yield self.take("leave", i, min(traded, mine[2]))'),
    ("line.py", "a withdrawal is a trade", 'yield self.take("leave", i, withdrawn)', 'yield self.take("trade", i, withdrawn)'),
    ("line.py", "a part that trades takes the whole order", "min(traded, mine[2])", "mine[2]"),
    ("line.py", "the size there is counted with the order", 'return "join", self.ts, side, price, i, amount, there, best', 'return "join", self.ts, side, price, i, amount, there + amount, best'),
    ("line.py", "every price is the best one", "there, best = self.size[side].get(price, 0), price == self.best(side)", "there, best = self.size[side].get(price, 0), True"),
    ("line.py", "an order for dollars stays with nothing", "            if amount:\n                self.n[\"stand", "            if True:\n                self.n[\"stand"),
    ("line.py", "an order for dollars is an error", "if not for_dollars and (", "if ("),
    ("line.py", "nobody notices who was served", "next(iter(line)) == i", "True"),
    ("line.py", "another order in line spoils the hour", "sorted(ours.get(k, ())) != sorted(theirs.get(k, ()))", "ours.get(k) != theirs.get(k)"),
    ("line.py", "a wrong book is taken for right", "            if self.compare(book):\n", "            if self.compare(book) or True:\n"),
    ("line.py", "a lost message is not noticed", 'm["pre_event_id"] != chain', "False"),
    ("line.py", "a gap is not noticed", "                    yield from self.lose(self.ts)\n                    ahead, chain", "                    ahead, chain"),
    ("line.py", "a gap spoils only the hour in which it ends", "range((first if first else at) // HOUR, hour + 1)", "range(hour, hour + 1)"),
    ("line.py", "a gap spoils only the hour in which it began", "range((first if first else at) // HOUR, hour + 1)", "range((first if first else at) // HOUR, (first if first else at) // HOUR + 1)"),
    ("line.py", "the last hour counts", "        self.bad.update(range(self.ts // HOUR, self.ts // HOUR + 1))", "        pass"),
    ("line.py", "an hour without a book counts", "return {h for h in self.books if h not in self.bad}", "return {h for h in range(min(self.books) - 3, max(self.books) + 1) if h not in self.bad}"),
    ("line.py", "a file that broke off ends in silence", '            yield json.dumps({"gap": f"{file.name} breaks off"})', "            pass"),
    ("study.py", "an order next to itself", "                if k == i:\n                    continue\n", ""),
    ("study.py", "trades count as withdrawals", '                if what == "leave":\n', "                if True:\n"),
    ("study.py", "who stands behind counts as ahead", "before = self.rank[i] < self.rank[k]", "before = self.rank[i] > self.rank[k]"),
    ("study.py", "orders at any price are watched", "if best:  #", "if there:  #"),
    ("study.py", "those who come later are forgotten", "                    w[1] += amount\n", "                    w[1] += 0\n"),
    ("study.py", "the place is taken after the withdrawal", "                if what == \"leave\":\n                    b = self.hours[ts // HOUR][min(BINS * w[0] // w[1], BINS - 1)]", "                if what == \"leave\":\n                    b = self.hours[ts // HOUR][min(BINS * (w[0] - amount * before) // w[1], BINS - 1)]"),
    ("study.py", "withdrawals ahead do not move anybody up", "                w[0] -= amount * before\n", ""),
    ("study.py", "every withdrawal weighs the same", "b += (amount, amount * before, amount * w[0] / w[1], 1)", "b += (1, before, w[0] / w[1], 1)"),
    ("study.py", "orders that left are still watched", "            here.pop(i, None)\n", ""),
    ("study.py", "after a gap the old orders are watched on", '        if s[0] == "start":\n            self.reset()\n', '        if s[0] == "start":\n'),
    ("study.py", "the middle is somewhere else", "MIDDLE = slice(9, 11)", "MIDDLE = slice(10, 12)"),
    ("study.py", "an amount is rounded down", "return -(-amount // self.unit)", "return amount // self.unit"),
    ("study.py", "rounding is done step by step", "n = self.units(self.left[i]) - self.units(left)", "n = self.units(amount)"),
    ("study.py", "trades are withdrawals in the simulator", 'EXECUTE if what == "trade" else CANCEL', "CANCEL"),
    ("study.py", "withdrawals are trades in the simulator", 'EXECUTE if what == "trade" else CANCEL', "EXECUTE"),
    ("study.py", "sides are swapped in the simulator", "| side << 56", "| (1 - side) << 56"),
    ("study.py", "time is in microseconds", "(ts - self.midnight) * 1000 |", "(ts - self.midnight) |"),
    ("study.py", "the day starts with an empty book", "            orders = {i: [side, price, amount] for side, price, i, amount in s[2]}", "            orders = {}"),
    ("study.py", "a stretch starts at the wrong time", "todo = [Cut(lines, a * HOUR, b * HOUR)", "todo = [Cut(lines, a * HOUR + HOUR // 4, b * HOUR)"),
    ("study.py", "a stretch runs past its end", "if todo and todo[0].open and s[1] >= todo[0].end:", "if todo and todo[0].open and s[1] >= todo[0].end + 9 * HOUR:"),
    ("study.py", "the profit is taken at once", "day.mid(f[\"ts\"] + np.uint64(SEC))", "day.mid(f[\"ts\"])"),
    ("study.py", "a buyer earns when the price falls", 'np.where(f["side"] == 0, 1.0, -1.0)', 'np.where(f["side"] == 0, -1.0, 1.0)'),
    ("study.py", "the maker's orders are ten times as large", "DOLLARS, MOST = 100, 1_000", "DOLLARS, MOST = 1_000, 10_000"),
    ("study.py", "the maker never stops adding", "round(MOST * dollar)", "round(10 * MOST * dollar)"),
    ("study.py", "both runs know the real place", "Sim(day, queue=queue, delay=delay)", "Sim(day, delay=delay)"),
    ("study.py", "the delay is not used", "Sim(day, queue=queue, delay=delay)", "Sim(day, queue=queue)"),
    ("study.py", "the study can be looked at early", "if time.time() < over.timestamp():", "if time.time() < over.timestamp() - 86400:"),
    ("study.py", "a pair of the study can be tried", "if a.dir.name in PAIRS:", "if False:"),
    ("study.py", "one day is enough for claim 1", 'one = all(', "one = any("),
    ("study.py", "one day is enough for claim 2", 'two = all(', "two = any("),
    ("study.py", "a quarter counts as below a quarter", 'r["ahead"] < 0.25', 'r["ahead"] <= 0.25'),
    ("study.py", "no difference counts as too good", 'r["dm.1000000"] > 0', 'r["dm.1000000"] >= 0'),
    ("study.py", "a missing day does not matter", "or len(main) != len(DAYS)", ""),
    ("study.py", "too few hours are enough", "        if len(hours) < need:\n            continue\n", ""),
    ("study.py", "hours of another day count", "if first <= h < first + 24}", "if first - 24 <= h < first + 24}"),
    ("study.py", "the difference is the wrong way round", 'r[f"uniform.{delay}"] - r[f"exact.{delay}"]', 'r[f"exact.{delay}"] - r[f"uniform.{delay}"]'),
]  # fmt: skip


def run(where: Path) -> tuple[int, str]:
    env = dict(
        os.environ,
        PYTHONDONTWRITEBYTECODE="1",
        ITCHSIM=os.environ.get("ITCHSIM", str(next((ROOT / "build" / "m12").glob("libitchsim.*")))),
    )
    p = subprocess.run([sys.executable, "-B", "-m", "pytest", "-x", "-q", "--tb=no", "-p", "no:cacheprovider", "m16/test_m16.py"],
                       cwd=where, env=env, capture_output=True, text=True, timeout=1200)  # fmt: skip
    return p.returncode, p.stdout


def plant(bug: tuple[str, str, str, str] | None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="m16-bug-") as tmp:
        for d in ("m16", "m12"):
            shutil.copytree(ROOT / d, Path(tmp) / d, ignore=shutil.ignore_patterns("__pycache__", "results", "ref"))
        if bug:
            file = Path(tmp) / "m16" / bug[0]
            text = file.read_text()
            if text.count(bug[2]) != 1:
                return "BROKEN", f"found {text.count(bug[2])} times"
            file.write_text(text.replace(bug[2], bug[3]))
        code, out = run(Path(tmp))
        failed = [x for x in out.splitlines() if x.startswith(("FAILED", "ERROR"))]
        # 1 = a test failed. Anything else would be a bug that does not even run.
        return ("missed" if code == 0 else "found" if code == 1 else "BROKEN"), (failed or [out[-200:]])[0][:110]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="")
    p.add_argument("--jobs", type=int, default=3)
    a = p.parse_args()
    state, why = plant(None)
    if state != "missed":
        sys.exit(f"the tests fail without a bug: {why}")
    bugs = [b for b in BUGS if a.only in b[1]]
    with ThreadPoolExecutor(a.jobs) as pool:
        got = list(pool.map(plant, bugs))
    for (file, name, *_), (state, why) in zip(bugs, got, strict=True):
        print(f"{state:7} {file:9} {name}: {why}")
    n = sum(state == "found" for state, _ in got)
    print(f"{n} of {len(bugs)} found")
    sys.exit(n != len(bugs))


if __name__ == "__main__":
    main()
