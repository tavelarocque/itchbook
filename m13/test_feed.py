"""Paper cases for the feed: packets by hand, and what has to come out (docs/src/m13_live.md)."""

from __future__ import annotations

import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(os.environ.get("M13_BUILD", ROOT / "build" / "m13"))
sys.path.insert(0, str(ROOT / "m13" / "ref"))
from moldref import pack  # noqa: E402

S = b"SESSION001"
END = 0xFFFF


def m(k: int) -> bytes:
    return b"message %d" % k


def p(first: int, last: int) -> bytes:
    return pack(S, first, [m(k) for k in range(first, last + 1)])


def feed(events, first=1, wait=100, retry=1_000, tries=2, window=16, most=50):
    """events: (time, line, packet) or a time alone, when the caller looks at the clock."""
    rows = [f"T {e}" if isinstance(e, int) else f"P {e[0]} {e[1]} {e[2].hex()}" for e in events]
    r = subprocess.run([BUILD / "mold-replay", *map(str, (first, wait, retry, tries, window, most))],
                       input="\n".join(rows) + "\n", capture_output=True, text=True, check=True)  # fmt: skip
    *log, last = [line.split(" ") for line in r.stdout.splitlines()]
    out, came = [], {}
    for what, *x in log:
        if what == "D":
            assert bytes.fromhex(x[2]) == m(int(x[0]))
            came[int(x[0])] = int(x[1])
            out.append(int(x[0]))
        else:
            out.append((what, *map(int, x)))
    return out, {"came": came} | {k: int(v) for k, v in zip(last[::2], last[1::2], strict=True)}


def test_two_lines_give_one_stream():
    out, n = feed([(0, 0, p(1, 3)), (1, 1, p(1, 3)), (5, 1, p(4, 4)), (6, 0, p(4, 4))])
    assert out == [1, 2, 3, 4]
    assert (n["a"], n["b"], n["repeated"], n["holes"]) == (3, 1, 4, 0)


def test_the_other_line_fills_a_hole_in_time():
    out, n = feed([(0, 0, p(1, 2)), (1, 0, p(5, 6)), (50, 1, p(3, 4)), 101, 5_000])
    assert out == [1, 2, 3, 4, 5, 6]
    assert (n["held"], n["requests"], n["holes"]) == (2, 0, 1)
    assert n["came"] == {1: 0, 2: 0, 3: 50, 4: 50, 5: 1, 6: 1}


def test_asks_after_the_wait_and_again_and_then_gives_up():
    out, n = feed([(0, 0, p(1, 2)), (1, 0, p(5, 6)), 100, 101, 1_100, 1_101, 2_100, 2_101, 9_999])
    assert out == [1, 2, ("R", 101, 3, 2), ("R", 1_101, 3, 2), ("L", 3, 2), 5, 6]
    assert (n["lost"], n["requests"], n["next"]) == (2, 2, 7)


def test_a_repeat_may_be_cut_differently():
    out, n = feed([(0, 0, p(1, 1)), (1, 0, p(6, 7)), 101, (150, 2, p(2, 4)), (160, 2, p(5, 7))])
    assert out == [1, ("R", 101, 2, 4), 2, 3, 4, 5, 6, 7]
    assert n["r"] == 4 and n["repeated"] == 2  # 6 and 7 were there already


def test_asks_for_a_little_at_a_time():
    # 2 to 9 are missing and a request may name three. The next one goes out when the last is answered, without a wait,
    # and not while the answer is still coming in.
    events = [(0, 0, p(1, 1)), (1, 0, p(10, 10)), 101, (150, 2, p(2, 3)), 151, 1_100, (1_120, 2, p(4, 4)), 1_120]
    out, n = feed([*events, (1_200, 2, p(5, 7)), 1_201, 2_300], most=3)
    want = [1, ("R", 101, 2, 3), 2, 3, 4, ("R", 1_120, 5, 3), 5, 6, 7, ("R", 1_201, 8, 2), ("R", 2_300, 8, 2)]
    assert out == want and n["holes"] == 1


def test_a_heartbeat_tells_of_a_loss_at_the_end():
    out, _ = feed([(0, 0, p(1, 2)), (10, 0, pack(S, 5, [])), 110])
    assert out == [1, 2, ("R", 110, 3, 2)]


def test_the_end_of_the_session():
    out, n = feed([(0, 0, p(1, 2)), (10, 0, pack(S, 4, [], END)), 110, (120, 2, p(3, 3))])
    assert out == [1, 2, ("R", 110, 3, 1), 3] and n["finished"] == 1
    assert feed([(0, 0, p(1, 2)), (10, 0, pack(S, 4, [], END))])[1]["finished"] == 0


def test_beyond_the_window_is_dropped_and_asked_for_later():
    out, n = feed([(0, 0, p(1, 1)), (1, 0, p(3, 6)), (2, 1, p(2, 2)), 200, (300, 2, p(6, 6))], window=4)
    assert out == [1, 2, 3, 4, 5, ("R", 200, 6, 1), 6]
    assert n["too_far"] == 1


def test_damaged_packets_are_dropped_whole():
    good = p(1, 3)
    bad = [good[:19], good[:-1], good + b"\0", good[:18] + b"\0\4" + good[20:], pack(S, 1, [bytes(63)])]
    out, n = feed([*((k, 0, x) for k, x in enumerate(bad)), (9, 1, good)])
    assert out == [1, 2, 3] and n["malformed"] == len(bad)


def test_another_session_is_not_ours():
    other = pack(b"SESSION002", 2, [m(2)])
    out, n = feed([(0, 0, p(1, 1)), (1, 0, other), (2, 0, p(2, 2))])
    assert out == [1, 2] and n["other_session"] == 1


def test_coming_late():
    assert feed([(0, 0, p(40, 41)), (1, 0, p(42, 42))], first=0)[0] == [40, 41, 42]
    assert feed([(0, 0, p(40, 41)), 100], window=64)[0] == [("R", 100, 1, 39)]
    assert feed([(0, 0, p(40, 41)), 100], window=16)[0] == [("R", 100, 1, 41)]  # too far ahead to be kept


def itch(kind: bytes, t: int, rest: int = 1) -> bytes:
    body = kind + bytes(4) + t.to_bytes(6, "big") + bytes(rest)
    return len(body).to_bytes(2, "big") + body


def burst(tmp_path, times, *args):
    path = tmp_path / "x.itch"
    path.write_bytes(b"".join(itch(b"S", t) for t in times))
    r = subprocess.run([BUILD / "itch-burst", *args, path], capture_output=True, text=True, check=True)
    return [line.split("\t") for line in r.stdout.splitlines()]


def test_the_queue_on_paper(tmp_path):
    t = 10 * 3600 * 10**9
    # 100 ns each. Arrivals at 0, 0, 50, 400, 1000: the second waits 100, the third 150, the others not at all.
    # The first message comes before the open and does not count.
    rows = burst(tmp_path, [9 * 3600 * 10**9, t, t, t + 50, t + 400, t + 1_000], "--costs", "100")
    assert rows[0] == ["messages", "6", "5"]
    assert rows[2][:1] + rows[2][2:4] + rows[2][-1:] == ["100", "0.4000", "0", "150"]
    assert rows[4][0] == "0.2000"  # one of five has the stamp of the one before
    most = {int(r[0]): (int(r[1]), int(r[2])) for r in rows[6:]}
    assert most[1_000] == (4, t + 400)  # a window is open at its far end: the one 1,000 ns later is not in it
    assert most[10_000] == (5, t + 1_000)


def test_the_queue_against_a_plain_loop(tmp_path):
    rng = random.Random(4)
    t, times = 10 * 3600 * 10**9, []
    for _ in range(3_000):
        t += rng.choice([0, 0, 1, 90, 150, 400, 5_000])
        times.append(t)
    rows = burst(tmp_path, times, "--costs", "130")
    free, waits = 0, []
    for t in times:
        waits.append(max(0, free - t))
        free = max(free, t) + 130
    assert float(rows[2][2]) == pytest.approx(sum(w > 0 for w in waits) / 3_000, abs=5e-5)
    assert int(rows[2][-1]) == max(waits)
    assert int(rows[2][4]) == pytest.approx(sorted(waits)[2_699], rel=0.01)  # nine in ten wait no longer
    for width, most, _ in rows[6:9]:
        assert int(most) == max(
            sum(a - int(width) < b <= a for b in times[max(0, k - 400) : k + 1]) for k, a in enumerate(times)
        )


@pytest.mark.parametrize("args", [["--threads", "3"], ["--what", "1"], ["--every"]])
def test_wrong_options_are_refused(args):
    r = subprocess.run([BUILD / "itch-live", *args], capture_output=True, text=True, check=False)
    assert r.returncode == 1 and "itch-live:" in r.stderr
