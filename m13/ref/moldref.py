#!/usr/bin/env python3
"""The arbiter of m13 written a second time, and random bad networks to compare the two on.

    moldref.py [--build build/m13] [--runs 400] [--seed 1]

A sender puts numbered messages into packets and sends each on two lines. A
network loses, repeats, delays and damages them, and a repeat server answers
requests, sometimes late and sometimes not at all. This version keeps
everything in dictionaries and sets. It runs first and in a closed loop, so its
requests are answered. Then mold-replay gets the same packets at the same times
and has to write the same log, line for line.

What the log says is also checked against what was sent: every message once, in
order, unchanged, and missing only where a loss was reported.
"""

from __future__ import annotations

import argparse
import heapq
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def pack(session: bytes, first: int, messages: list[bytes], count: int | None = None) -> bytes:
    head = session + first.to_bytes(8, "big") + (len(messages) if count is None else count).to_bytes(2, "big")
    return head + b"".join(len(m).to_bytes(2, "big") + m for m in messages)


class Slow:
    def __init__(self, first, wait, retry, tries, window, most):
        self.wait, self.retry, self.tries, self.window, self.most = wait, retry, tries, window, most
        self.next = first
        self.session = None
        self.known: dict[int, tuple[bytes, int]] = {}  # messages that came too early, and when
        self.highest = 0  # one more than the highest number heard of
        self.end = None
        self.hole = None  # (the number that is missing, asked how often, when to act)
        self.asked: set[int] = set()  # what the last request named and has not come
        self.wanted: set[int] = set()  # what was missing when it was sent
        self.log: list[str] = []
        self.n = Counter()

    def give(self, m, came):
        self.log.append(f"D {self.next} {came} {m.hex()}")
        self.n["delivered"] += 1
        self.next += 1

    def packet(self, line, p, now):
        self.n["packets"] += 1
        messages = self.split(p)
        if messages is None:
            self.n["malformed"] += 1
            return
        if self.session is None:
            self.session = p[:10]
        if p[:10] != self.session:
            self.n["other_session"] += 1
            return
        first, count = int.from_bytes(p[10:18], "big"), int.from_bytes(p[18:20], "big")
        if self.next == 0:
            self.next = first
        if first > self.next + 2**32:  # no day is that long
            self.n["malformed"] += 1
            return
        if count == 0xFFFF:
            self.end = first
        self.highest = max(self.highest, first + len(messages))
        for s, m in enumerate(messages, first):
            if s < self.next or s in self.known:
                self.n["repeated"] += 1
            elif s >= self.next + self.window:
                self.n["too_far"] += 1
            else:
                self.n["abr"[line]] += 1
                self.known[s] = m, now
                self.n["held"] += s != self.next
                while self.next in self.known:
                    self.give(*self.known.pop(self.next))
        self.look(now)

    @staticmethod
    def split(p):
        if len(p) < 20:
            return None
        count, rest, out = int.from_bytes(p[18:20], "big"), p[20:], []
        for _ in range(0 if count == 0xFFFF else count):
            if len(rest) < 2:
                return None
            n = int.from_bytes(rest[:2], "big")
            if n > 62 or len(rest) < 2 + n:
                return None
            out.append(rest[2 : 2 + n])
            rest = rest[2 + n :]
        return None if rest else out

    def look(self, now):
        if self.next >= self.highest:
            self.hole, self.asked, self.wanted = None, set(), set()
        elif self.hole is None or self.hole[0] != self.next:
            if self.next in self.asked:
                self.hole = (self.next, 0, now + self.retry)
            elif self.next in self.wanted:
                self.hole = (self.next, 0, now)
            else:
                self.n["holes"] += 1
                self.hole = (self.next, 0, now + self.wait)

    def poll(self, now):
        """Returns a request, or nothing."""
        if self.hole is None or now < self.hole[2]:
            return None
        until = min((s for s in self.known), default=self.highest)
        missing = until - self.next
        if self.hole[1] < self.tries:
            self.hole = (self.next, self.hole[1] + 1, now + self.retry)
            self.n["requests"] += 1
            ask = min(missing, self.most)
            self.asked = set(range(self.next, self.next + ask))
            self.wanted = set(range(self.next, until))
            self.log.append(f"R {now} {self.next} {ask}")
            return self.next, ask
        self.log.append(f"L {self.next} {missing}")
        self.n["lost"] += missing
        self.next = until
        self.hole, self.asked, self.wanted = None, set(), set()
        while self.next in self.known:
            self.give(*self.known.pop(self.next))
        self.look(now)
        return None

    def last_line(self):
        names = "packets malformed other_session delivered repeated held too_far holes requests lost a b r".split()
        done = self.end is not None and self.next >= self.end
        return " ".join(f"{k} {self.n[k]}" for k in names) + f" next {self.next} finished {int(done)}"


def one(rng: random.Random, tool: Path) -> Counter:
    """One bad network."""
    session = b"ITCH%06d" % rng.randrange(10**6)
    total = rng.choice([1, 5, 200, 1_500])
    sent = [rng.randbytes(rng.choice([0, 1, 12, 36, 50, 62])) for _ in range(total)]
    late = rng.random() < 0.2  # we come in when the session is already running
    options = {"first": 0 if late else 1, "wait": rng.choice([0, 50, 500]), "retry": rng.choice([100, 2_000]),
               "tries": rng.choice([0, 1, 3, 8]), "window": rng.choice([4, 64, 1024]),
               "most": rng.choice([1, 3, 40, 1_000])}  # fmt: skip
    loss = rng.choice([0, 0.01, 0.2, 0.6])
    both = rng.choice([0, 0, 0.05, 0.3])  # lost on both lines at once
    deaf = rng.choice([0, 0, 0.3, 1.0])  # requests that nobody answers
    twice, slow, damage = rng.choice([0, 0.1]), rng.choice([0, 30, 1_000]), rng.choice([0, 0, 0.05])

    queue: list[tuple[int, int, int, bytes]] = []  # time, tie, line, packet
    ties = iter(range(10**9))

    def send(at, line, p):
        for _ in range(1 + (rng.random() < twice)):
            if rng.random() >= loss:
                q = p
                if rng.random() < damage:
                    k = rng.randrange(4)
                    if k == 0:
                        q = p[: rng.randrange(len(p))]
                    elif k == 1:
                        q = p + b"\0"
                    elif k == 2:
                        q = b"OTHER" + p[5:]
                    else:
                        q = p[:18] + rng.randrange(65536).to_bytes(2, "big") + p[20:]
                    # Damage that still reads as a good packet of this session would be a lie nobody can detect: UDP's
                    # checksum is there for that. Leave such packets out.
                    if Slow.split(q) is not None and q[:10] == session:
                        q = p
                heapq.heappush(queue, (at + 10 + (rng.randrange(slow) if slow else 0), next(ties), line, q))

    at, s = 100, rng.randrange(1, total + 1) if late else 1
    while s <= total:
        n = min(rng.randrange(1, 9), total - s + 1)
        p = pack(session, s, sent[s - 1 : s - 1 + n])
        if rng.random() >= both:
            send(at, 0, p)
            send(at + 3, 1, p)
        if rng.random() < 0.05:
            send(at + 5, rng.randrange(2), pack(session, s + n, []))  # a heartbeat
        s += n
        at += rng.choice([0, 1, 20, 400])
    for k in range(40):  # the end is said again and again
        send(at + 500 * k, k % 2, pack(session, total + 1, [], 0xFFFF))

    slow_one, events, now, last = Slow(**options), [], 0, at + 10**9
    while queue or slow_one.hole:
        act = slow_one.hole[2] if slow_one.hole else None
        if queue and (act is None or queue[0][0] <= act):
            now, _, line, p = heapq.heappop(queue)
            events.append(f"P {now} {line} {p.hex()}")
            slow_one.packet(line, p, now)
        else:
            now = max(now, act + rng.choice([0, 0, 7]))
            if rng.random() < 0.3:  # and a call that comes too early
                events.append(f"T {max(0, act - 1)}")
                slow_one.poll(max(0, act - 1))
            events.append(f"T {now}")
            ask = slow_one.poll(now)
            if ask and rng.random() >= deaf:
                first, n = ask
                first_answer = now + 200
                while n > 0:  # packets of another size than the first time
                    k = min(n, rng.randrange(1, 20))
                    if first <= total:
                        send(first_answer, 2, pack(session, first, sent[first - 1 : first - 1 + k]))
                    first, n = first + k, n - k
        if now > last:
            raise SystemExit("this network never ends")

    want = [*slow_one.log, slow_one.last_line()]
    args = [str(options[k]) for k in ("first", "wait", "retry", "tries", "window", "most")]
    r = subprocess.run([tool, *args], input="\n".join(events) + "\n", capture_output=True, text=True, check=False)
    got = r.stdout.splitlines()
    if r.returncode or got != want:
        k = next((k for k, (a, b) in enumerate(zip(got, want, strict=False)) if a != b), min(len(got), len(want)))
        print(f"DIFFERENT with {options}, exit {r.returncode} {r.stderr[-300:]}\n  line {k}")
        print("   fast:", *got[k : k + 2], sep="\n     ")
        print("   slow:", *want[k : k + 2], sep="\n     ")
        raise SystemExit(1)

    # And the log against what was sent.
    at = None
    for row in want[:-1]:
        what, *x = row.split(" ")
        if what == "D":
            assert at is None or int(x[0]) == at, "out of order"
            assert bytes.fromhex(x[2]) == sent[int(x[0]) - 1], "changed on the way"
            at = int(x[0]) + 1
        elif what == "L":
            assert at is None or int(x[0]) == at
            at = int(x[0]) + int(x[1])
    n = slow_one.n
    n["networks"], n["networks with a loss"] = 1, int(n["lost"] > 0)
    n["finished"] = int(want[-1].endswith("finished 1"))
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "m13")
    ap.add_argument("--runs", type=int, default=400)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rng, all_of = random.Random(a.seed), Counter()
    for _ in range(a.runs):
        all_of += one(rng, a.build / "mold-replay")
    print("  ".join(f"{k} {v}" for k, v in sorted(all_of.items())))
    for k in ("malformed", "other_session", "repeated", "held", "too_far", "requests", "lost", "r"):
        if not all_of[k]:
            print(f"nothing was ever {k}, so this says little")
            return 1
    print("MATCH")
    return 0


if __name__ == "__main__":
    sys.exit(main())
