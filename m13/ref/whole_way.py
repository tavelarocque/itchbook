#!/usr/bin/env python3
"""The whole way: a file, itch-send, real sockets with a bad network, itch-live, and the book at the other end.

    whole_way.py [--build build/m13]                              made-up days
    whole_way.py --file DAY.gz --book build/release/itch-book [--max-messages N] [--rate N] [--threads 2]

The number of messages, every checksum of the whole market and what is left at
the end have to equal those of a book that read the file: the independent
Python book of M2 for the made-up days, itch-book for a real one. If the repeat
server is switched off, messages are lost for good, and then itch-live has to
say so, or to start again from a picture of the day if somebody serves one.
"""

from __future__ import annotations

import argparse
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
BAD = {"--loss": 0.05, "--both": 0.01, "--twice": 0.05, "--swap": 0.05}


def shape(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith(("messages\t", "end_", "snap\t"))]


def play(build: Path, file, live=(), send=(), group=False, late=False, pictures="") -> tuple[int, list[str], str]:
    """Returns the receiver's exit code, its lines and what everybody said on the way. `pictures` names who serves them:
    "itch-send" itself, or "itch-picture", which listens to the same lines and therefore needs multicast."""
    port = random.randrange(20_000, 60_000)
    host = "239.13.13.13" if group else "127.0.0.1"
    where = ["--a", f"{host}:{port}", "--b", f"{host}:{port + 1}", "--repeats", f"127.0.0.1:{port + 2}"]
    door = ["--pictures", f"127.0.0.1:{port + 3}"] if pictures else []
    from_sender = door if pictures == "itch-send" else []
    pipes = {"text": True, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}

    def sender():
        return subprocess.Popen(
            [build / "itch-send", *where, *from_sender, "--linger", "1", *map(str, send), str(file)], **pipes
        )

    if pictures == "itch-picture":
        p = subprocess.Popen([build / "itch-picture", *where, *door], **pipes)
        p.stderr.readline()
    if late:
        s = sender()
        time.sleep(1.2 if pictures else 0.3)
    receiver = subprocess.Popen([build / "itch-live", *where, *door, *map(str, live)], **pipes)
    said = receiver.stderr.readline()  # it says when it listens
    if not late:
        s = sender()
    s_err = s.communicate()[1]
    out, err = receiver.communicate()
    if pictures == "itch-picture":
        err += p.communicate()[1] + f"itch-picture ended with code {p.returncode}\n"
    if s.returncode:
        raise SystemExit(s_err)
    return receiver.returncode, shape(out), s_err + said + err


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "m13")
    ap.add_argument("--file", type=Path)
    ap.add_argument("--book", type=Path, default=ROOT / "build" / "release" / "itch-book")
    ap.add_argument("--max-messages", type=int)
    ap.add_argument("--rate", type=float, default=1e6)
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--good", action="store_true", help="a network without faults")
    a = ap.parse_args()
    bad = [x for kv in BAD.items() for x in kv]
    if a.file:
        some = ["--max-messages", str(a.max_messages)] if a.max_messages else []
        r = subprocess.run([a.book, *some, a.file], capture_output=True, text=True, check=False)
        code, got, said = play(a.build, a.file, ["--threads", a.threads],
                               ["--rate", a.rate, "--keep", 1 << 22, *some, *([] if a.good else bad)])  # fmt: skip
        print(said, end="")
        same = code == 0 and got == shape(r.stdout)
        print(f"{len(got)} lines", "MATCH" if same else f"DIFFERENT, exit {code}")
        return int(not same)

    sys.path[:0] = [str(ROOT / "m6" / "ref"), str(ROOT / "tools" / "itchref")]
    import bookref
    import synth

    wrong = 0
    with tempfile.TemporaryDirectory() as d:
        file = Path(d) / "day.itch"
        for k, (live, send, group) in enumerate((
            ([], [], False),
            ([], bad, False),
            (["--threads", 2], bad, False),
            ([], bad, True),  # over multicast, as the real feed comes
            (["--wait", 0], [*bad, "--from", "10:00:00", "--speed", 5000], False),
        )):  # fmt: skip
            file.write_bytes(synth.stream(40_000, seed=1300 + k))
            want = shape(bookref.run(str(file), 30, [], 5, None))
            code, got, said = play(a.build, file, live, ["--rate", 200_000, "--seed", k, *send], group)
            ok = code == 0 and got == want
            wrong += not ok
            print(" ".join(map(str, live + send)) or "a good network", "MATCH" if ok else f"DIFFERENT, exit {code}")
            print("  " + "\n  ".join(x.strip() for x in said.splitlines() if "First by" in x or "holes" in x))
            if not ok:
                print(said)
        # Out of order, and nothing lost: every packet has to come twice.
        code, got, said = play(a.build, file, [], ["--rate", 200_000, "--swap", 0.3])
        packets = [int(re.search(p, said)[1]) for p in (r"in (\d+) packets a line", r"(\d+) packets, ")]
        ok = code == 0 and got == want and packets[1] >= 2 * packets[0]
        wrong += not ok
        print("out of order:", f"{packets[0]} packets a line, {packets[1]} came", "MATCH" if ok else "DIFFERENT")
        # The receiver starts 0.3 seconds late, and gets the start of the day as one long repeat.
        code, got, said = play(a.build, file, [], ["--rate", 100_000], late=True)
        repeats = int(re.search(r"by a repeat (\d+)", said)[1])
        ok = code == 0 and got == want and repeats > 5_000
        wrong += not ok
        print("a late start:", f"{repeats} messages by repeats", "MATCH" if ok else f"DIFFERENT, exit {code}")
        # The same with a picture of the day. The sender keeps 0.8 seconds, too little to repeat the start.
        # With 0.2 seconds a machine with two processors and four busy programs lost messages for good.
        for live, who in (([], "itch-send"), (["--threads", 2], "itch-send"), ([], "itch-picture")):
            send = ["--rate", 20_000, "--keep", 1 << 14, *bad]
            code, got, said = play(a.build, file, live, send, group=who == "itch-picture", late=True, pictures=who)
            applied, snaps = int(got[0].split("\t")[1]), [x for x in got if x.startswith("snap")]
            ok = (
                code == 0 and got[1:3] == want[1:3] and snaps == want[len(want) - len(snaps) :] and 0 < applied < 45_000
            )
            ok = ok and (who == "itch-send" or "itch-picture ended with code 0" in said)
            wrong += not ok
            how = "MATCH" if ok else f"DIFFERENT, exit {code}"
            print(f"a late start with a picture from {who}:", f"{applied} live messages", how)
            if not ok:
                print(said)
        # Lost for good, and a picture to start again from. The checksums before and after the losses are right.
        # A checksum every minute: of the 630 after ten o'clock hardly any may be missing, and none may be wrong.
        by_minute = shape(bookref.run(str(file), 1, [], 5, None))
        for live in ([], ["--threads", 2]):
            live = [*live, "--retry", 200, "--tries", 2, "--every", 1]
            send = ["--rate", 20_000, "--both", 0.0003, "--keep", 1]
            code, got, said = play(a.build, file, live, send, pictures="itch-send")
            again = re.search(r"built the book again (\d+) times", said)
            snaps = [x for x in got if x.startswith("snap")]
            ok = code == 0 and again and got[1:3] == want[1:3] and set(snaps) <= set(by_minute) and len(snaps) >= 625
            wrong += not ok
            how = "MATCH" if ok else f"DIFFERENT, exit {code}"
            print("lost for good:", again and again[0], f"{len(snaps)} checksums", how)
            if not ok:
                print(said)
        # What nobody repeats is missing for itch-picture too. It must not serve that, and itch-live has to give up.
        send = ["--rate", 20_000, "--both", 0.001, "--keep", 1]
        code, got, said = play(a.build, file, [], send, group=True, pictures="itch-picture")
        ok = code == 3 and "itch-picture ended with code 3" in said and "giving up" in said
        ok = ok and {x for x in got if x.startswith("snap")} <= set(want)
        wrong += not ok
        print("a loss for good in itch-picture:", "no more pictures" if ok else f"WRONG, exit {code}\n{said}")
        # Nobody answers: what is lost on both lines stays lost, and the program must not keep that to itself.
        code, got, said = play(
            a.build, file, ["--retry", 200, "--tries", 2], ["--rate", 200_000, "--both", 0.02, "--keep", 1]
        )
        lost = int(re.search(r"lost (\d+)", said[said.index("holes") :])[1])
        ok = code == 3 and lost > 0 and "the book is wrong" in said and {x for x in got if "snap" in x} <= set(want)
        wrong += not ok
        print("no repeats:", f"{lost} messages lost, exit {code}", "as it should be" if ok else "WRONG")
    print("MATCH" if not wrong else f"{wrong} WRONG")
    return int(wrong > 0)


if __name__ == "__main__":
    sys.exit(main())
