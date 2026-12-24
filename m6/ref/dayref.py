#!/usr/bin/env python3
"""Checks for m6/check_day.py and the renumbered slice, on synthetic days that are damaged in known ways.

dayref.py                         the rules, and the last trade of SPY, in Python only
dayref.py --build build/release   the same, and the programs on whole damaged files
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

M6 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(M6), str(M6 / "ref")]
import check_day  # noqa: E402

import synth  # noqa: E402
from crosscheck_book import alpha, frame, hdr  # noqa: E402

synth.SYMBOLS = ["AAA", "SPY", "OTHER"]
SEC = 10**9


def messages(day: bytes):
    i = 0
    while i < len(day):
        n = int.from_bytes(day[i : i + 2], "big")
        yield day[i + 2 : i + 2 + n]
        i += 2 + n


def rebuild(day: bytes, change) -> bytes:
    """The day with change(message) -> message, None to leave it out, or a list to put in its place."""
    out = bytearray()
    for m in messages(day):
        new = change(m)
        for x in [new] if isinstance(new, bytes) else new or []:
            out += frame(x)
    return bytes(out)


def last_by_hand(day: bytes, stock: str) -> float:
    """A second way to the last trade: every trade with its price, then the last one before 16:00."""
    kept = list(messages(day))
    where = next(m[1:3] for m in kept if m[:1] == b"R" and m[11:19] == alpha(stock, 8))
    at = {}
    for m in kept:
        if m[:1] in b"AF":
            at[m[11:19]] = m[32:36]
        elif m[:1] == b"U":
            at[m[19:27]] = m[31:35]
    trades = [at[m[11:19]] if m[:1] == b"E" else m[32:36] for m in kept if m[1:3] == where and m[:1] in b"ECP"]
    return int.from_bytes(trades[-1], "big") / 10_000


def rules() -> bool:
    good = {
        "gzip_ok": True, "spy_last": 100.4, "spy_close": 100.0, "messages": 1_000_000, "stream_whole": True,
        "truncated_tail_bytes": 0, "unknown_type": 0, "bad_length": 0, "book_errors": 10,
        "events": [("O", 11_000.0), ("Q", 34_200.0001), ("M", 57_600.0002), ("C", 72_000.0)], "breaker_messages": 0,
    }  # fmt: skip
    ev = good["events"]
    cases = [
        ({}, None, "pass"),
        ({"gzip_ok": False}, "gzip", "drop"),
        ({"spy_last": 100.6}, "year", "drop"),
        ({"spy_last": 99.4}, "year", "drop"),
        ({"spy_last": 99.6}, None, "pass"),
        ({"spy_last": None}, "year", "drop"),
        ({"stream_whole": False}, "stream", "drop"),
        ({"truncated_tail_bytes": 3}, "stream", "drop"),
        ({"unknown_type": 1}, "stream", "look"),
        ({"bad_length": 1}, "stream", "look"),
        ({"unknown_type": 1, "stream_whole": False}, "stream", "drop"),
        ({"book_errors": 11}, "book", "drop"),
        ({"messages": 0, "book_errors": 0}, "book", "drop"),
        ({"events": [ev[0], ev[2], ev[3]]}, "hours", "drop"),
        ({"events": [ev[0], ev[1], ("M", 46_800.0), ev[3]]}, "hours", "drop"),  # an early close at 13:00
        ({"events": [ev[0], ("Q", 34_260.0), ev[2], ev[3]]}, "hours", "drop"),
        ({"breaker_messages": 1}, "halt", "look"),
    ]
    ok = True
    for change, rule, want in cases:
        got = {k: v for k, (v, _) in check_day.judge(good | change).items() if v != "pass"}
        if got != ({rule: want} if rule else {}):
            print(f"  rules: {change} gave {got}")
            ok = False
    return ok


def last_trades() -> bool:
    ok = True
    for seed in range(6):
        day = synth.stream(6000, seed)
        spy = rebuild(day, lambda m: m if m[1:3] == b"\0\2" else None)
        if check_day.last_trade(spy) != last_by_hand(day, "SPY"):
            print(f"  last trade: seed {seed}")
            ok = False
    # A trade at 16:00 is too late, and a trade that is not printed does not count.
    a = hdr("A", 2, 100 * SEC) + (7).to_bytes(8, "big") + b"B" + bytes([0, 0, 1, 0]) + alpha("SPY", 8)
    a += (500_000).to_bytes(4, "big")
    e = hdr("E", 2, 200 * SEC) + (7).to_bytes(8, "big") + (1).to_bytes(4, "big") + bytes(8)

    def c(second, printed):
        m = hdr("C", 2, second * SEC) + (7).to_bytes(8, "big") + (1).to_bytes(4, "big") + bytes(8)
        return m + printed + (600_000).to_bytes(4, "big")

    day = b"".join(map(frame, [a, e, c(300, b"N"), c(57_600, b"Y")]))
    return ok and check_day.last_trade(day) == 50.0


def programs(build: Path) -> bool:
    ok = True
    day = synth.stream(20_000, 1)
    close = last_by_hand(day, "SPY")
    n = sum(1 for _ in messages(day))
    whole = gzip.compress(day, 1)
    bad_crc = whole[:-8] + bytes([whole[-8] ^ 1]) + whole[-7:]
    stray = frame(hdr("D", 1, 40_000 * SEC) + (10**6).to_bytes(8, "big"))
    add = next(m for m in messages(day) if m[:1] == b"A")
    breaker = frame(hdr("W", 0, 40_000 * SEC) + b"1")
    tail = day.rindex(frame(hdr("S", 0, 57_600 * SEC) + b"M"))
    cases = [
        ("undamaged", whole, close, {}),
        ("another year", whole, close * 1.01, {"year": "drop"}),
        ("a wrong checksum", bad_crc, close, {"gzip": "drop"}),
        ("cut short", whole[: len(whole) // 2], close, {"gzip": "drop"}),
        ("cut short, then packed again", gzip.compress(day[: len(day) // 2]), close, None),
        ("an unknown type",
         gzip.compress(day[:tail] + frame(b"z" + bytes(20)) + day[tail:]), close, {"stream": "look"}),
        ("a delete of no order", gzip.compress(day[:tail] + stray + day[tail:]), close, {"book": "drop"}),
        # The same order arrives twice: an anomaly, and no orphan.
        ("an order added twice",
         gzip.compress(rebuild(day, lambda m: [m, m] if m == add else m)), close, {"book": "drop"}),
        ("a circuit breaker", gzip.compress(day[:tail] + breaker + day[tail:]), close, {"halt": "look"}),
        ("no start of hours", gzip.compress(rebuild(day, lambda m: None if m[:1] == b"S" and m[11:] == b"Q" else m)),
         close, {"hours": "drop"}),
    ]  # fmt: skip
    with tempfile.TemporaryDirectory() as t:
        for name, data, spy, want in cases:
            f = Path(t) / "day.gz"
            f.write_bytes(data)
            cmd = [sys.executable, M6 / "check_day.py", "--bin", build, "--file", f, "--day", "20990101"]
            cmd += ["--symbols", "AAA,SPY", "--spy-close", str(spy), "--dir", t]
            p = subprocess.run(list(map(str, cmd)), capture_output=True, text=True, check=False)
            report = Path(t) / "check_20990101.json"
            r = json.loads(report.read_text()) if report.exists() else {"rules": {}, "verdict": p.stderr}
            report.unlink(missing_ok=True)
            got = {k: v for k, (v, _) in r["rules"].items() if v != "pass"}
            if want is None:  # half a file: at least these, and no crash
                good = {"stream": "drop", "hours": "drop"}.items() <= got.items()
            else:
                good = got == want and r["verdict"] == (next(iter(want.values())) if want else "keep")
            if name == "undamaged":
                good = good and r["messages"] == n and r["bytes"] == len(whole)
            if not good:
                print(f"  {name}: {got}, {r['verdict']}")
                ok = False
        ok = slices(build, Path(t)) and ok
    return ok


def slices(build: Path, t: Path) -> bool:
    """The simulator and the book must not notice the new numbers, even with references that make no sense."""

    def orders(f):
        out = t / "orders.gz"
        cmd = [build / "itch-passive", "--symbols", "AAA,SPY", "--end", "36590", "--out", out, f]
        subprocess.run(list(map(str, cmd)), check=True, capture_output=True)
        rows = [x.split("\t") for x in gzip.open(out, "rt").read().splitlines()]
        keep = [i for i, c in enumerate(rows[0]) if not c.endswith("_msg")]  # positions in the file do change
        return [[r[i] for i in keep] for r in rows]

    def book(f):
        cmd = [build / "itch-book", "--every", "1", "--symbols", "AAA,SPY", f]
        p = subprocess.run(list(map(str, cmd)), check=True, capture_output=True, text=True)
        return [x for x in p.stdout.splitlines() if not x.startswith("snap")]  # its checksum covers the numbers

    ok = True
    for seed in range(12):
        rng, seen = random.Random(seed), []

        def damage(m, rng=rng, seen=seen):
            if m[:1] in b"AF":
                seen.append(m[11:19])
            if seen and m[:1] in b"AFECXDU" and rng.random() < 0.01:
                m = m[:11] + (rng.choice(seen) if rng.random() < 0.7 else rng.randbytes(4).rjust(8, b"\0")) + m[19:]
            if seen and m[:1] == b"U" and rng.random() < 0.03:
                m = m[:19] + rng.choice(seen) + m[27:]
            return m

        day = synth.stream(20_000, seed)
        files = {k: t / k for k in ("day", "plain", "new")}
        files["day"].write_bytes(rebuild(day, damage) if seed % 2 else day)
        for k, flag in (("plain", []), ("new", ["--renumber"])):
            with open(files[k], "wb") as o:
                cmd = [build / "itch-slice", *flag, "--symbols", "AAA,SPY", files["day"]]
                subprocess.run(list(map(str, cmd)), stdout=o, stderr=subprocess.DEVNULL, check=True)
        want = orders(files["day"])
        if not (want == orders(files["plain"]) == orders(files["new"]) and book(files["plain"]) == book(files["new"])):
            print(f"  slices: seed {seed}")
            ok = False
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", type=Path)
    a = ap.parse_args()
    checks = [("rules", rules), ("last trades", last_trades)]
    if a.build:
        checks.append(("programs", lambda: programs(a.build.resolve())))
    failed = 0
    for name, check in checks:
        ok = check()
        failed += not ok
        print(f"{name}: {'MATCH' if ok else 'FAIL'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
