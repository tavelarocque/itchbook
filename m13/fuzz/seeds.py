#!/usr/bin/env python3
"""Good inputs for fuzz_feed.cpp to start from: a random byte string hardly ever becomes a login or a picture.

seeds.py FOLDER
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ref"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "m6" / "ref"))
from moldref import pack  # noqa: E402

import synth  # noqa: E402

SESSION = b"SESSION001"


def main() -> int:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    day, stream, at = [], synth.stream(400, seed=5), 0
    while at + 2 <= len(stream):
        n = int.from_bytes(stream[at : at + 2], "big")
        day.append(stream[at + 2 : at + 2 + n])
        at += 2 + n
    day = [m for m in day if m]
    rng = random.Random(1)
    for k in range(20):
        # Any packets: time, line, length, packet. The arbiter's session is that of the first.
        out, s = b"\0", 1
        for _ in range(12):
            n = rng.randrange(4)
            p = pack(SESSION, s, day[s : s + n])[:255]
            out += bytes([rng.randrange(40), rng.randrange(3), len(p)]) + p
            s += n + (rng.random() < 0.2)
        (folder / f"packets{k}").write_bytes(out)
        (folder / f"well_made{k}").write_bytes(b"\1" + rng.randbytes(400))
        # A picture, cut into pieces of up to 256 bytes.
        first = rng.randrange(len(day) - 40)
        packets = [b"A" + SESSION + b"%20d" % 1, *(b"S" + m for m in day[first : first + 40]), b"SG" + b"%20d" % 9]
        whole = b"".join(len(x).to_bytes(2, "big") + x for x in packets)
        out = b"\2"
        while whole:
            n = rng.randrange(1, 257)
            out += bytes([len(whole[:n]) - 1]) + whole[:n]
            whole = whole[n:]
        (folder / f"picture{k}").write_bytes(out)
    (folder / "login").write_bytes(b"\3")
    (folder / "login_session").write_bytes(b"\3" + b"".join(bytes([19 + k, c]) for k, c in enumerate(SESSION)))
    (folder / "login_other").write_bytes(b"\3" + b"".join(bytes([19 + k, c]) for k, c in enumerate(b"SESSION002")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
