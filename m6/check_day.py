#!/usr/bin/env python3
"""Apply the registered rules for keeping or dropping a test day, and cut out the registered stocks.

    check_day.py --bin build/release --file FILE --day 20191230 --spy-close 321.08 --symbols A,B --dir OUT

The rules are in section 3 of docs/src/m6_registration.md. No order is
simulated here. The published close of SPY is typed in, because the feed cannot
vouch for its own date. It must be the unadjusted close: many sites lower old
closes for later dividends, by more than half the tolerance within a year.

A file that fails gzip -t is judged no further. Otherwise each rule ends as
"pass", "drop" or "look". "look" means that the rule needs a person: an
unknown message type may only need a parser fix, and a circuit breaker message
late in the day does not halt trading. OUT/check_DAY.json holds the evidence,
and the size and SHA-256 for the manifest.

The registered stocks go to OUT/slice_DAY.itch with orders numbered afresh.
run_day.py gives the same orders from it as from the whole file, in a small
part of the memory (see m6/itch_slice.cpp).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CLOSE_TOLERANCE = 0.005  # of the published close
BOOK_ERRORS = 1e-5  # orphans and anomalies per message
OPEN, CLOSE = 34_200, 57_600  # seconds after midnight
SEC = 10**9


def judge(f: dict) -> dict[str, tuple[str, str]]:
    """The verdict of every rule from the facts of a day."""
    if not f["gzip_ok"]:
        return {"gzip": ("drop", "gzip -t fails: download it once more, and drop the day if it fails again")}
    out = {"gzip": ("pass", "gzip -t")}
    gap = abs(f["spy_last"] / f["spy_close"] - 1) if f["spy_last"] else None
    text = (
        "no SPY trade" if gap is None else f"last {f['spy_last']:.2f}, published {f['spy_close']:.2f}, {gap:.2%} apart"
    )
    out["year"] = ("pass" if gap is not None and gap <= CLOSE_TOLERANCE else "drop", text)
    whole = f["stream_whole"] and not f["truncated_tail_bytes"]
    odd = f["unknown_type"] + f["bad_length"]
    out["stream"] = (
        "drop" if not whole else "look" if odd else "pass",
        f"{'whole' if whole else 'truncated'}, {f['unknown_type']} unknown, {f['bad_length']} of wrong length",
    )
    rate = f["book_errors"] / max(f["messages"], 1)
    out["book"] = (
        "pass" if f["messages"] and rate <= BOOK_ERRORS else "drop",
        f"{f['book_errors']} orphans and anomalies in {f['messages']} messages",
    )
    hours = [[t for c, t in f["events"] if c == code] for code in "QM"]
    on_time = all(len(t) == 1 and abs(t[0] - want) < 1 for t, want in zip(hours, (OPEN, CLOSE), strict=True))
    out["hours"] = ("pass" if on_time else "drop", f"start {hours[0]}, end {hours[1]}, in seconds")
    n = f["breaker_messages"]
    out["halt"] = ("look" if n else "pass", f"{n} circuit breaker messages")
    return out


def last_trade(data: bytes, before: int = CLOSE) -> float | None:
    """The price of the last printed trade before a time, from a slice of one stock."""
    price: dict[bytes, int] = {}  # order -> price, in 1/10,000 dollars
    last, i = None, 0
    while i < len(data):
        n = int.from_bytes(data[i : i + 2], "big")
        m = data[i + 2 : i + 2 + n]
        i += 2 + n
        kind = m[:1]
        if int.from_bytes(m[5:11], "big") >= before * SEC and kind != b"S":
            break
        if kind in b"AF":
            price[m[11:19]] = int.from_bytes(m[32:36], "big")
        elif kind == b"U":
            price.pop(m[11:19], None)
            price[m[19:27]] = int.from_bytes(m[31:35], "big")
        elif kind == b"D":
            price.pop(m[11:19], None)
        elif kind == b"E":
            last = price.get(m[11:19], last)
        elif kind == b"C" and m[31:32] == b"Y":
            last = int.from_bytes(m[32:36], "big")
        elif kind == b"P":
            last = int.from_bytes(m[32:36], "big")
    return None if last is None else last / 10_000


def facts(a: argparse.Namespace) -> dict:
    a.dir.mkdir(parents=True, exist_ok=True)

    def run(*cmd, to=None):
        with open(to or "/dev/null", "wb") as out:
            p = subprocess.run([str(c) for c in cmd], stdout=out if to else subprocess.PIPE, stderr=subprocess.PIPE)
        return p.returncode, (p.stdout or b"").decode(), p.stderr.decode()

    def digest():
        h = hashlib.sha256()
        with open(a.file, "rb") as f:
            while block := f.read(1 << 22):
                h.update(block)
        return h.hexdigest()

    cut, spy = a.dir / f"slice_{a.day}.itch", a.dir / f"spy_{a.day}.itch"
    with ThreadPoolExecutor(3) as pool:
        jobs = [
            pool.submit(run, "gzip", "-t", a.file),
            pool.submit(run, a.bin / "itch-stats", a.file),
            pool.submit(run, a.bin / "itch-slice", "--renumber", "--symbols", a.symbols, a.file, to=cut),
            pool.submit(run, a.bin / "itch-slice", "--symbols", "SPY", a.file, to=spy),
            pool.submit(digest),
        ]
        gz, stats, sliced, spied, sha = (j.result() for j in jobs)
    size = {"day": a.day, "file": a.file.name, "bytes": a.file.stat().st_size, "sha256": sha, "gzip_ok": gz[0] == 0}
    if not size["gzip_ok"]:
        cut.unlink()
        spy.unlink()
        return size
    book = run(a.bin / "itch-book", "--every", "60", a.file)  # alone: it needs the most memory
    for name, r in (("itch-stats", stats), ("itch-slice", sliced), ("itch-slice", spied), ("itch-book", book)):
        if r[0] not in (0, 2):  # 2 is a stream that is not clean, which the rules judge
            raise SystemExit(f"{a.day}: {name} failed\n{r[2]}")

    rows = [line.split("\t") for line in stats[1].splitlines()]
    n = {r[0]: int(r[1]) for r in rows if len(r) == 2}
    counts = {r[1]: int(r[2]) for r in rows if r[0] == "count"}
    line = next((x for x in stats[2].splitlines() if x.strip().startswith("system events:")), "")
    events = [
        (c, int(h) * 3600 + int(m) * 60 + float(s)) for c, h, m, s in re.findall(r"(\S)@(\d+):(\d+):([\d.]+)", line)
    ]
    errors = re.search(r"orphans \d+, anomalies (\d+)", book[2])  # the anomalies include the orphans
    if errors is None:
        raise SystemExit(f"{a.day}: no error counts from itch-book")
    last = last_trade(spy.read_bytes())
    spy.unlink()
    return size | {
        "spy_last": last,
        "spy_close": a.spy_close,
        "messages": n["messages"],
        "stream_whole": "compressed input is truncated" not in stats[2] and any(c == "C" for c, _ in events),
        "truncated_tail_bytes": n["truncated_tail_bytes"],
        "unknown_type": n["unknown_type"],
        "bad_length": n["bad_length"],
        "book_errors": int(errors[1]),
        "events": events,
        "breaker_messages": counts.get("W", 0),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", type=Path, required=True)
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--day", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--spy-close", type=float, required=True)
    ap.add_argument("--dir", type=Path, required=True)
    a = ap.parse_args()
    f = facts(a)
    rules = judge(f)
    worst = {v for v, _ in rules.values()}
    f["rules"], f["verdict"] = rules, "drop" if "drop" in worst else "look" if "look" in worst else "keep"
    (a.dir / f"check_{a.day}.json").write_text(json.dumps(f, indent=1) + "\n")
    for name, (v, why) in rules.items():
        print(f"{name}\t{v}\t{why}")
    print(f"manifest\t{a.day}\t{f['file']}\t{f['bytes']}\t{f['sha256']}")
    print(f"{a.day}: {f['verdict']}")
    return {"keep": 0, "look": 3, "drop": 4}[f["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
