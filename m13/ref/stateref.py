#!/usr/bin/env python3
"""The picture of the day worked out a second time, and compared byte for byte.

    stateref.py [--build build/m13] [--days 6]
    stateref.py --file DAY.gz --messages N        a real day up to message N

First against itch-state, which writes the picture after so many messages into a
file. Then over TCP: this program logs in while the feed is running, as
itch-live does, at itch-send and at itch-picture. The picture has to be the one
at the number that comes with it. Logins that are wrong have to be refused.
"""

from __future__ import annotations

import argparse
import gzip
import random
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]


def messages(path: Path, most: int | None = None):
    opened = gzip.open(path) if path.read_bytes()[:2] == b"\x1f\x8b" else path.open("rb")
    with opened as f:
        k = 0
        while (head := f.read(2)) and k != most:
            if n := int.from_bytes(head, "big"):
                yield f.read(n)
                k += 1


class Picture:
    """Everything in dictionaries. They remember the order in which things came, and that order is the queue."""

    def __init__(self):
        self.events: list[bytes] = []
        self.stocks: dict[bytes, bytes] = {}
        self.actions: dict[bytes, bytes] = {}
        self.short: dict[bytes, bytes] = {}
        self.halts: dict[bytes, dict[bytes, bytes]] = {}  # by stock, then by market
        self.orders: dict[bytes, bytes] = {}  # by order number: the add message as it would be sent now

    def on(self, m: bytes) -> None:
        kind, who = m[:1], m[1:3]
        if kind == b"S":
            self.events.append(m)
        elif kind in b"RHY":
            {b"R": self.stocks, b"H": self.actions, b"Y": self.short}[kind][who] = m
        elif kind == b"h":
            self.halts.setdefault(who, {})[m[19:20]] = m
        elif kind in b"AF":
            self.orders.setdefault(m[11:19], m)
        elif kind in b"ECXD" and m[11:19] in self.orders:
            old = self.orders[m[11:19]]
            left = 0 if kind == b"D" else int.from_bytes(old[20:24], "big") - int.from_bytes(m[19:23], "big")
            if left <= 0:
                del self.orders[m[11:19]]
            else:
                self.orders[m[11:19]] = old[:20] + left.to_bytes(4, "big") + old[24:]
        elif kind == b"U" and m[11:19] in self.orders:
            old = self.orders.pop(m[11:19])
            if any(m[27:31]):  # time and number of the replace, side, stock and owner of the old order
                self.orders[m[19:27]] = (
                    old[:3] + m[3:11] + m[19:27] + old[19:20] + m[27:31] + old[24:32] + m[31:35] + old[36:]
                )

    def out(self) -> list[bytes]:
        by_stock = [d[s] for d in (self.stocks, self.actions, self.short) for s in self.stocks if s in d]
        halts = [
            self.halts[s][k] for s in self.stocks if s in self.halts for k in (b"Q", b"B", b"X") if k in self.halts[s]
        ]
        return self.events + by_stock + halts + list(self.orders.values())


def number(n: int) -> bytes:
    return b"%20d" % n


def login(port: int, name=b"", session=b" " * 10, first=1) -> tuple[bytes, list[bytes], int]:
    """Returns how the server answered, the messages, and the number at the end."""
    with socket.create_connection(("127.0.0.1", port), timeout=20) as s:
        body = b"L" + name.ljust(6) + b" " * 10 + session + number(first)
        s.sendall(len(body).to_bytes(2, "big") + body)
        data = bytearray()
        while part := s.recv(1 << 20):
            data += part
    at, packets = 0, []
    while at < len(data):
        n = int.from_bytes(data[at : at + 2], "big")
        packets.append(bytes(data[at + 2 : at + 2 + n]))
        at += 2 + n
    first_one = packets[0]
    if first_one[:1] != b"A":
        assert packets == [b"JS"], packets
        return first_one, [], 0
    assert first_one[11:] == number(1) and packets[-1] == b"Z" and all(p[:1] == b"S" for p in packets[1:-1])
    end = packets[-2][1:]
    assert end[:1] == b"G" and len(end) == 21
    return first_one[1:11], [p[1:] for p in packets[1:-2]], int(end[1:])


def over_tcp(build: Path, file: Path, day: list[bytes], who: str) -> tuple[list[int], int]:
    """Asks for pictures while the feed runs. Returns the numbers they had, and how many things were wrong."""
    wrong, port = 0, random.randrange(20_000, 60_000)
    where = [x for k, v in zip(("--a", "--b", "--repeats", "--pictures"), range(4), strict=True)
             for x in (k, f"127.0.0.1:{port + v}")]  # fmt: skip
    said = {"stderr": subprocess.PIPE}
    if who == "itch-picture":
        listener = subprocess.Popen([build / "itch-picture", *where, "--linger", "3"], **said)
        listener.stderr.readline()
        sender = subprocess.Popen([build / "itch-send", *where[:-2], "--rate", "10000", "--linger", "3", file], **said)
    else:
        sender = subprocess.Popen([build / "itch-send", *where, "--rate", "10000", "--linger", "3", file], **said)
    for _ in range(100):  # until it is there and has heard something
        time.sleep(0.1)
        try:
            if login(port + 3)[2] > 1:
                break
        except ConnectionRefusedError:
            pass
    numbers = []
    for _ in range(8):
        session, got, n = login(port + 3)
        p = Picture()
        for m in day[: n - 1]:
            p.on(m)
        numbers.append(n)
        if got != p.out() or session != b"ITCHBOOK13":
            print(f"{who}, before message {n}: DIFFERENT")
            wrong += 1
        time.sleep(0.05)
    refused = [login(port + 3, first=2), login(port + 3, session=b"YESTERDAY "), login(port + 3, first=0)]
    accepted = login(port + 3, name=b"TAVE", session=b"ITCHBOOK13")
    if [r[0] for r in refused] != [b"JS"] * 3 or not accepted[1]:
        print("the wrong logins were let in, or a good one was not")
        wrong += 1
    with socket.create_connection(("127.0.0.1", port + 3)) as s:  # and one who says nothing must not stop the feed
        s.sendall(b"\0")
        sender.communicate()
        if who == "itch-picture":
            listener.communicate()
            wrong += listener.returncode != 0
    if sender.returncode or sorted(numbers) != numbers or numbers[0] == numbers[-1]:
        print("the feed did not go on:", numbers)
        wrong += 1
    return numbers, wrong


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "m13")
    ap.add_argument("--days", type=int, default=6)
    ap.add_argument("--file", type=Path)
    ap.add_argument("--messages", type=int, default=3_000_000)
    a = ap.parse_args()

    def fast(n, file) -> list[bytes]:
        r = subprocess.run([a.build / "itch-state", str(n), file], capture_output=True, check=True)
        out, at = [], 0
        while at < len(r.stdout):
            size = int.from_bytes(r.stdout[at : at + 2], "big")
            out.append(r.stdout[at + 2 : at + 2 + size])
            at += 2 + size
        return out

    if a.file:
        p = Picture()
        with gzip.open(a.file) as f:
            for _ in range(a.messages):
                p.on(f.read(int.from_bytes(f.read(2), "big")))
        same = fast(a.messages, a.file) == p.out()
        print(f"{len(p.orders)} orders, {len(p.stocks)} stocks:", "MATCH" if same else "DIFFERENT")
        return int(not same)

    sys.path.insert(0, str(ROOT / "m6" / "ref"))
    import synth

    rng, compared, wrong = random.Random(13), 0, 0
    with tempfile.TemporaryDirectory() as d:
        file = Path(d) / "day.itch"
        for k in range(a.days):
            file.write_bytes(synth.stream(20_000, seed=1400 + k))
            day = list(messages(file))
            # The made-up days have no tracking numbers, no short sale rules and no halts of a single market.
            day = [m[:3] + rng.randbytes(2) + m[5:] for m in day]
            for m in [m for m in day if m[:1] == b"R"]:
                more = [b"Y" + m[1:19] + bytes([what]) for what in rng.sample(b"012", 2)]
                more += [b"h" + m[1:19] + rng.choice([b"Q", b"B", b"X"]) + what for what in (b"H", b"T", b"H")]
                for x in more:
                    day.insert(rng.randrange(len(day) // 4, len(day)), x)
            # A stock may be told again during the day, and then the last word counts.
            for m in [m for m in day if m[:1] == b"R"][::2]:
                day.insert(rng.randrange(len(day) // 4, len(day)), m[:19] + b"N" + m[20:])
            file.write_bytes(b"".join(len(m).to_bytes(2, "big") + m for m in day))
            for n in [0, len(day), *(rng.randrange(len(day)) for _ in range(6))]:
                p = Picture()
                for m in day[:n]:
                    p.on(m)
                compared += len(p.out())
                if fast(n, file) != p.out():
                    print(f"day {k}, after {n} messages: DIFFERENT")
                    wrong += 1
        # Over TCP while the feed runs: from the sender itself, and from itch-picture, which only listens to it.
        for who in ("itch-send", "itch-picture"):
            numbers, bad = over_tcp(a.build, file, day, who)
            print(f"over TCP from {who}, at", *numbers, "WRONG" if bad else "")
            wrong += bad
    print(f"{compared} messages in {a.days * 8} pictures from files")
    print("MATCH" if not wrong else f"{wrong} WRONG")
    return int(wrong > 0)


if __name__ == "__main__":
    sys.exit(main())
