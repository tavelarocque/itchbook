#!/usr/bin/env python3
"""The recorder behind claim 2, checked on real stocks of the day before anybody sees a result.

    cancelsref.py --itch-cancels BIN --day 20200130 --file CUT --symbols SPY,AMD,... --table PREFIX

confirmref.py works out every number again, but from the tables that itch-cancels
wrote. If those are wrong, both versions agree on wrong numbers. So the slow
version of itch-cancels (m9/ref/cancelref.py) looks at the raw messages here.

It is far too slow for twenty stocks. Of those with at least 100 orders in the
first five minutes it takes two. The one with the fewest messages is compared with
the rows of the registered table for the whole day. The first of the others by the
SHA-256 of day and name is looked at for those five minutes, and for that the same
recorder runs again on the shorter file.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "m9" / "ref"))
import cancelref  # noqa: E402

SEC, MS = 10**9, 10**6
LIFE, SPACING, SHARES, QUIET, LIGHT, OFFSET = 5 * SEC, SEC // 4, 100, 10 * MS, 4, 137 * MS
START, END = 36_000, 57_300  # seconds
ENOUGH = 100  # orders in the first minutes
KINDS = ("ordinary", "withdrawals", "across", "neighbours", "ordinary neighbours")


def messages(path: Path):
    with path.open("rb") as f:
        while head := f.read(2):
            body = f.read(int.from_bytes(head, "big"))
            yield head + body, body


def look(path: Path, symbols: list[str]) -> tuple[dict[str, int], Counter]:
    """The number of each stock in the file, and how many messages it has."""
    where, many = {}, Counter()
    for _, m in messages(path):
        locate = int.from_bytes(m[1:3], "big")
        many[locate] += 1
        if m[:1] == b"R" and (name := m[11:19].decode().strip()) in symbols:
            where[name] = locate
    if missing := set(symbols) - set(where):
        raise SystemExit(f"not in the file: {', '.join(sorted(missing))}")
    return where, many


def cut(path: Path, locate: int, until: int, to: Path) -> None:
    with to.open("wb") as f:
        for whole, m in messages(path):
            if int.from_bytes(m[1:3], "big") in (0, locate) and int.from_bytes(m[5:11], "big") < until:
                f.write(whole)


def busy(table: str, until: int) -> Counter:
    """How many orders the registered table has for each stock before a moment."""
    out: Counter = Counter()
    with gzip.open(f"{table}.scenes.tsv.gz", "rt") as f:
        head = next(f).rstrip("\n").split("\t")
        at, ts = head.index("locate"), head.index("ts")
        for line in f:
            r = line.split("\t")
            out[int(r[at])] += int(r[ts]) < until
    return out


def rows_of(table: str, locate: int, to: str) -> None:
    """The rows of one stock, counted from zero again."""
    new = {}
    with gzip.open(f"{table}.scenes.tsv.gz", "rt") as f, gzip.open(f"{to}.scenes.tsv.gz", "wt") as g:
        g.write(head := next(f))
        at = head.rstrip("\n").split("\t").index("locate")
        for i, line in enumerate(f):
            if line.split("\t")[at] == str(locate):
                new[i] = len(new)
                g.write(line)
    with gzip.open(f"{table}.fills.tsv.gz", "rt") as f, gzip.open(f"{to}.fills.tsv.gz", "wt") as g:
        g.write(head := next(f))
        if not head.startswith("row\t"):
            raise SystemExit("the fills do not begin with their row")
        for line in f:
            i, rest = line.split("\t", 1)
            if int(i) in new:
                g.write(f"{new[int(i)]}\t{rest}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--itch-cancels", "--day", "--symbols", "--table"):
        ap.add_argument(name, required=True)
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--minutes", type=int, default=5)
    ap.add_argument("--end", type=int, default=END, help="last second of the table, only for tests")
    a = ap.parse_args()
    symbols = a.symbols.split(",")
    where, many = look(a.file, symbols)
    short = min(START + 60 * a.minutes, a.end)
    early = busy(a.table, short * SEC)
    used = [s for s in symbols if early[where[s]] >= ENOUGH]
    if len(used) < 2:
        raise SystemExit("fewer than two stocks have orders in the first minutes")
    quiet = min(used, key=lambda s: (many[where[s]], s))
    other = min(set(used) - {quiet}, key=lambda s: hashlib.sha256(f"{a.day} {s}".encode()).hexdigest())
    total = 0
    with tempfile.TemporaryDirectory() as d:
        for name, end in ((quiet, a.end), (other, short)):
            file, table = Path(d) / f"{name}.itch", f"{d}/{name}"
            cut(a.file, where[name], (end + 10) * SEC, file)
            if name == quiet:
                rows_of(a.table, where[name], table)
            else:
                cmd = ["--one-in", 1, "--quiet-ms", QUIET // MS, "--light-under", LIGHT, "--pairs", 1]
                cmd += ["--offset-ms", OFFSET // MS, "--symbols", name, "--end", end, "--out", table, file]
                subprocess.run([a.itch_cancels, *map(str, cmd)], check=True, capture_output=True)
            bad, seen, _ = cancelref.check(
                table, file, [name], LIFE, SPACING, 1, SHARES, end * SEC, QUIET, LIGHT, OFFSET, 1
            )
            bad += not seen[
                "withdrawals" if name == quiet else "ordinary"
            ]  # an empty table would agree with an empty one
            what = "the whole day" if name == quiet else f"the first {(end - START) / 60:.0f} minutes"
            print(f"{a.day} {name}, {what}: {sum(seen[k] for k in KINDS)} orders, {bad} differences")
            total += bad
    print("MATCH" if not total else "DIFFERENT")
    return int(total > 0)


if __name__ == "__main__":
    sys.exit(main())
