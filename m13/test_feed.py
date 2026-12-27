"""Paper cases for the feed: packets by hand, and what has to come out (docs/src/m13_live.md)."""

from __future__ import annotations

import os
import random
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(os.environ.get("M13_BUILD", ROOT / "build" / "m13"))
sys.path.insert(0, str(ROOT / "m13" / "ref"))
from moldref import pack  # noqa: E402

S = b"SESSION001"
END = 0xFFFF


STARTED: list[subprocess.Popen] = []


def start(cmd: list, **kw) -> subprocess.Popen:
    STARTED.append(subprocess.Popen(cmd, **kw))
    return STARTED[-1]


@pytest.fixture(autouse=True)
def nothing_stays_behind():
    """A test that fails in the middle must not leave its receiver running for ever."""
    yield
    for q in STARTED:
        if q.poll() is None:
            q.kill()
            q.wait()
    STARTED.clear()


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


def test_asks_again_when_the_answer_was_only_a_part():
    # 2 to 9 are missing. One packet answers one request, so the next request follows at once. A packet of a line that
    # fills a part of the hole is no answer, and then the answer is still waited for.
    events = [(0, 0, p(1, 1)), (1, 0, p(10, 10)), 101, (150, 2, p(2, 3)), 150, (200, 0, p(4, 4)), 201, 1_199, 1_200]
    out, n = feed([*events, (1_250, 2, p(5, 9))], most=3)
    assert out == [1, ("R", 101, 2, 3), 2, 3, ("R", 150, 4, 3), 4, ("R", 1_200, 5, 3), 5, 6, 7, 8, 9, 10]
    assert n["holes"] == 1


def test_gives_up_only_what_it_has_asked_for():
    out, n = feed([(0, 0, p(1, 1)), (1, 0, p(10, 10)), 101, 1_101, 3_101, 3_101, (3_150, 2, p(5, 9))], most=3)
    assert out == [1, ("R", 101, 2, 3), ("R", 1_101, 2, 3), ("L", 2, 3), ("R", 3_101, 5, 3), 5, 6, 7, 8, 9, 10]
    assert n["lost"] == 3 and n["holes"] == 1


def test_numbers_that_no_message_has():
    for bad in (0, 2**64 - 1, 2**64 - 2**32):
        for count in (None, 0, END):
            out, n = feed([(0, 0, pack(S, bad, [m(1)] * (count is None), count)), (1, 0, p(7, 8))], first=0)
            assert out == [7, 8] and n["malformed"] == 1


def test_an_end_that_was_none():
    out, n = feed([(0, 0, p(1, 3)), (1, 0, pack(S, 3, [], END)), (2, 0, p(4, 4))])
    assert out == [1, 2, 3, 4] and n["finished"] == 0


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


def test_an_absurd_number_does_not_end_the_day():
    # Without a limit one stray packet would make it give up all numbers before 2^63, and then every real one is old.
    out, n = feed([(0, 0, p(1, 2)), (1, 0, pack(S, 2**63, [m(9)])), (2, 1, pack(S, 2**40, [], END)), (3, 0, p(3, 3))])
    assert out == [1, 2, 3] and n["malformed"] == 2 and n["finished"] == 0 and n["holes"] == 0
    out, _ = feed([(0, 0, p(1, 2)), (1, 0, pack(S, 2**32 + 3, [m(9)])), 101])
    assert out == [1, 2, ("R", 101, 3, 50)]  # the largest that is believed


def test_another_session_is_not_ours():
    other = pack(b"SESSION002", 2, [m(2)])
    out, n = feed([(0, 0, p(1, 1)), (1, 0, other), (2, 0, p(2, 2))])
    assert out == [1, 2] and n["other_session"] == 1


def test_coming_late():
    assert feed([(0, 0, p(40, 41)), (1, 0, p(42, 42))], first=0)[0] == [40, 41, 42]
    assert feed([(0, 0, p(40, 41)), 100], window=64)[0] == [("R", 100, 1, 39)]
    assert feed([(0, 0, p(40, 41)), 100], window=16)[0] == [("R", 100, 1, 41)]  # too far ahead to be kept


# ---- the picture of the day: a server by hand, and what itch-live makes of it ----


def add(ref: int, shares: int = 100, price: int = 10_000) -> bytes:
    t = (36_000 * 10**9 + ref).to_bytes(6, "big")
    return (
        b"A\0\1\0\0"
        + t
        + ref.to_bytes(8, "big")
        + b"B"
        + shares.to_bytes(4, "big")
        + b"STOCK   "
        + price.to_bytes(4, "big")
    )


def delete(ref: int, second: int = 36_001) -> bytes:
    return b"D\0\1\0\0" + (second * 10**9).to_bytes(6, "big") + ref.to_bytes(8, "big")


def soup(*packets: bytes) -> bytes:
    return b"".join(len(x).to_bytes(2, "big") + x for x in packets)


HELLO = b"A" + S + b"%20d" % 1
DAY = [add(1), add(2), add(3), delete(1), add(4)]  # messages 1 to 5
ORDERS = [b"S" + x for x in DAY[:3]]  # the picture before message 4
GOOD = soup(HELLO, *ORDERS, b"SG" + b"%20d" % 4)


def late(*answers: bytes | None, live=(2, 5), at_a_time=1 << 20, threads=1, **more):
    """itch-live asks for a picture as often as there are answers. The live packets come before the last answer. If an
    answer is None the server says nothing at all. More: at= says before which answer which packets come instead, then=
    after which one, after= come one by one at the end, quiet= is itch-live's patience, options= its other options."""
    first, last = live
    ends = pack(S, last + 1, [], END)
    at = more.get("at", {len(answers) - 1: [pack(S, first, DAY[first - 1 : last]), ends]})
    door = socket.create_server(("127.0.0.1", 0))
    door.settimeout(20)
    udp = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(3)]
    for u in udp:
        u.bind(("127.0.0.1", 0))
    ports = [u.getsockname()[1] for u in udp]
    for u in udp:
        u.close()
    where = [x for k, n in zip(("--a", "--b", "--repeats", "--pictures"), [*ports, door.getsockname()[1]], strict=True)
             for x in (k, f"127.0.0.1:{n}")]  # fmt: skip
    p = start(
        [
            BUILD / "itch-live",
            *where,
            "--quiet",
            str(more.get("quiet", 3)),
            "--threads",
            str(threads),
            *more.get("options", []),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    with door, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as line:
        for k, answer in enumerate(answers):
            s, _ = door.accept()
            with s:
                assert s.recv(100) == soup(b"L" + b" " * 26 + b"%20d" % 1)
                if k in at:
                    for packet in at[k]:
                        line.sendto(packet, ("127.0.0.1", ports[0]))
                    # Give it the time to put them aside: they must not be used before the picture is there.
                    s.settimeout(0.05)
                    with pytest.raises(TimeoutError):
                        s.recv(1)
                    s.settimeout(20)
                if answer is None:
                    s.settimeout(20)
                    while heard := s.recv(3):  # until the client has had enough
                        assert heard == soup(b"R")
                    continue
                for n in range(0, len(answer), at_a_time):
                    s.sendall(answer[n : n + at_a_time])
                time.sleep(0.05 if k in more.get("then", {}) else 0)
                for packet in more.get("then", {}).get(k, []):
                    line.sendto(packet, ("127.0.0.1", ports[0]))
        door.close()
        for packet in more.get("after", []):
            time.sleep(0.1)
            line.sendto(packet, ("127.0.0.1", ports[0]))
        out, err = p.communicate(timeout=30)
    got = dict(line.split("\t") for line in out.splitlines() if line.count("\t") == 1)
    return p.returncode, got, err + "".join(x + "\n" for x in out.splitlines() if x.startswith("snap"))


def test_a_picture_and_what_comes_after():
    # Messages 2 and 3 are in the picture already, 4 and 5 are new: one order goes and one comes.
    code, got, err = late(GOOD)
    assert code == 0 and got == {"messages": "2", "end_live_orders": "3", "end_levels": "1"}
    assert "a picture up to message 3" in err


def test_a_picture_in_small_pieces():
    code, got, _ = late(soup(HELLO, b"H", *ORDERS[:2], b"H", ORDERS[2], b"SG" + b"%20d" % 4, b"Z"), at_a_time=1)
    assert code == 0 and got["end_live_orders"] == "3"


def test_a_picture_and_nothing_after_it():
    code, got, _ = late(soup(HELLO, *ORDERS, b"SG" + b"%20d" % 4), live=(2, 3))
    assert code == 0 and got == {"messages": "0", "end_live_orders": "3", "end_levels": "1"}


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        (soup(b"JS"), "the login was refused"),
        (soup(HELLO, *ORDERS), "the connection ended too early"),
        (GOOD[:-1], "the connection ended too early"),
        (soup(HELLO, *ORDERS, b"Z"), "the picture has no end"),
        (soup(HELLO, *ORDERS, b"SG" + b" " * 20), "the end of the picture has no number"),
        (soup(HELLO, *ORDERS, b"SG" + b"%20d" % 0), "the end of the picture has no number"),
        (soup(HELLO, *ORDERS, b"SG" + b"%20d" % (2**64 + 4)), "the end of the picture has no number"),
        (soup(HELLO, *ORDERS, b"SG" + b"%19d" % 4), "the end of the picture has no number"),
        (soup(HELLO, *ORDERS, b"SG" + b"%19dx" % 4), "the end of the picture has no number"),
        (soup(*ORDERS, b"SG" + b"%20d" % 4), "data before the login was accepted"),
        (soup(HELLO, b"", *ORDERS), "a packet without a type"),
    ],
)
def test_a_bad_picture_is_thrown_away_and_the_next_one_is_used(answer, why):
    code, got, err = late(answer, GOOD)
    assert "no picture: " + why in err
    assert code == 0 and got == {"messages": "2", "end_live_orders": "3", "end_levels": "1"}


def test_a_picture_that_is_ahead_of_the_lines():
    # Every live message would be dropped as old, and the book of the picture would look fine.
    code, got, err = late(soup(HELLO, *ORDERS, b"SG" + b"%20d" % 4_000))
    assert "its number is ahead of the lines" in err and "giving up" in err
    assert code == 3 and got == {"messages": "0"}


@pytest.mark.parametrize("threads", [1, 2])
def test_a_picture_of_another_session(threads):
    other = soup(b"AYESTERDAY " + HELLO[11:], *ORDERS, b"SG" + b"%20d" % 4)
    more = [pack(S, 6 + k, [m(k)]) for k in range(15)]
    code, got, err = late(other, after=more, quiet=1, threads=threads)
    assert "the lines carry another session" in err and code == 3 and got == {"messages": "0"}


def test_a_picture_that_is_older_than_the_loss():
    # The picture ends before 2, messages 2 and 3 are not on the lines, and nobody repeats them. The same picture again
    # would lead to the same hole. Messages 4 and 5 come only once, before the loss, and must not be forgotten.
    old = soup(HELLO, b"S" + DAY[0], b"SG" + b"%20d" % 2)
    ends = pack(S, 6, [], END)
    code, got, err = late(old, old, GOOD, at={0: [pack(S, 4, DAY[3:])], 2: [ends]})
    assert "messages 2 to 3 are lost" in err and "it is older than the loss" in err
    assert code == 0 and got == {"messages": "2", "end_live_orders": "3", "end_levels": "1"}


def test_what_waits_behind_a_second_hole_is_not_forgotten():
    # Messages 2 and 3 are missing, and 5 too. When 2 and 3 are given up, 4 is handed on and 6 still waits for 5. The
    # next picture ends with 5, and 6 comes only once, before the loss.
    old = soup(HELLO, b"S" + DAY[0], b"SG" + b"%20d" % 2)
    newer = soup(HELLO, *ORDERS[1:], b"S" + DAY[4], b"SG" + b"%20d" % 6)
    lines = {0: [pack(S, 4, DAY[3:4]), pack(S, 6, [add(6)])], 1: [pack(S, 7, [], END)]}
    code, got, err = late(old, newer, at=lines)
    assert "messages 2 to 3 are lost" in err
    assert code == 0 and got == {"messages": "1", "end_live_orders": "4", "end_levels": "1"}


def test_the_picture_after_the_end_of_the_day():
    # Whoever comes a moment after the last message still gets a picture.
    ports = random.sample(range(20_000, 60_000), 4)
    where = zip(("--a", "--b", "--repeats", "--pictures"), ports, strict=True)
    q = start([BUILD / "itch-picture", *(x for k, n in where for x in (k, f"127.0.0.1:{n}"))], stderr=subprocess.PIPE)
    q.stderr.readline()  # it listens
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as line:
        for x in (pack(S, 1, DAY), pack(S, 6, [], END)):
            line.sendto(x, ("127.0.0.1", ports[0]))
    time.sleep(0.3)
    with socket.create_connection(("127.0.0.1", ports[3]), timeout=10) as c:
        c.sendall(soup(b"L" + b" " * 26 + b"%20d" % 1))
        got = b""
        while part := c.recv(4096):
            got += part
            if b"SG" in got:
                break
    assert b"SG" + b"%20d" % 6 in got
    assert q.wait(timeout=10) == 0


def test_an_empty_message_does_not_start_a_book():
    # It has no time, so it cannot say which checksums are still to come. MoldUDP64 allows it, ITCH does not.
    code, got, err = late(GOOD, at={0: [pack(S, 4, [b"", DAY[3], DAY[4]]), pack(S, 7, [], END)]})
    assert code == 2 and got["end_live_orders"] == "3"
    assert "1 messages are none that ITCH knows, the first is number 4" in err
    assert err.count("snap") == 21 and "snap\t10:30:00" in err  # the live messages are of ten o'clock


def test_a_picture_that_does_not_fit_the_lines():
    # The number is right and order 1 is missing. Then message 4 withdraws an order that is not there.
    code, got, err = late(soup(HELLO, *ORDERS[1:], b"SG" + b"%20d" % 4))
    assert code == 3 and "1 messages do not fit the book" in err


def test_five_failures_have_to_be_in_a_row():
    # Four, then a good picture, then a loss and four again. Messages 6 and 7 are lost, and the last picture has them.
    no, newer = soup(b"JS"), soup(HELLO, *ORDERS[1:], b"S" + DAY[4], b"SG" + b"%20d" % 8)
    lines = {4: [pack(S, 4, DAY[3:])], 9: [pack(S, 8, [add(8)]), pack(S, 9, [], END)]}
    code, got, _ = late(*[no] * 4, GOOD, *[no] * 4, newer, at=lines, then={4: [pack(S, 8, [add(8)])]}, quiet=5)
    assert code == 0 and got == {"messages": "3", "end_live_orders": "4", "end_levels": "1"}


def test_a_server_that_says_nothing():
    code, got, err = late(None, GOOD)
    assert "no picture: the server is silent" in err
    assert code == 0 and got["end_live_orders"] == "3"


def test_how_long_a_packet_takes_counts_from_a_time_on():
    # Message 5 is of 10:01 at the latest, and message 6 of 10:40.
    after = [pack(S, 6, [delete(2, 38_400)]), pack(S, 7, [], END)]
    first = pack(S, 4, DAY[3:])
    for since, packets in (("00:00:00", 1), ("10:39:00", 1), ("10:41:00", 0)):
        code, _, err = late(GOOD, at={0: [first]}, after=after, options=["--measure-from", since])
        assert code == 0 and f"us, {packets} packets" in err


def test_what_was_right_before_a_loss_stays():
    # Message 6 is of 10:40, so the checksum of 10:30 is made. Then 7 and 8 are lost, and the server is gone.
    first = pack(S, 4, [*DAY[3:], delete(2, 38_400)])
    code, got, err = late(GOOD, at={0: [first]}, after=[pack(S, 9, [add(9)])])
    assert "messages 7 to 8 are lost" in err and "giving up" in err
    assert code == 3 and got == {"messages": "3"} and err.count("snap") == 1 and "snap\t10:30:00" in err


@pytest.mark.parametrize("threads", [1, 2])
def test_five_times_without_a_picture(threads):
    code, got, err = late(*[soup(b"JS")] * 5, threads=threads)
    assert code == 3 and got == {"messages": "0"} and "giving up" in err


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


def test_the_queue_after_the_close(tmp_path):
    t = 16 * 3600 * 10**9
    rows = burst(tmp_path, [t - 200, t - 100, t, t], "--costs", "150")
    assert rows[0] == ["messages", "4", "2"] and rows[2][-1] == "50"


@pytest.mark.parametrize("delay", [1, 700, 6_000, 1_000_000])  # with the last one packets get full
def test_messages_in_packets(tmp_path, delay):
    rng = random.Random(delay)
    t, times = 10 * 3600 * 10**9, []
    for _ in range(3_000):
        t += rng.choice([0, 0, 1, 20, 90, 400, 5_000])
        times.append(t)
    rows = burst(tmp_path, times, "--costs", "130", "--delay", str(delay))
    packets, now = [], []
    for t in times:  # each message has 12 bytes and 2 for its length, and a packet 20 for its header
        full = 20 + 14 * (len(now) + 1) > 1_400
        if now and (t > now[0] + delay or full):
            packets.append((min(t, now[0] + delay), len(now)))
            now = []
        now.append(t)
    packets.append((now[0] + delay, len(now)))
    free, waits = 0, []
    for t, n in packets:
        for _ in range(n):
            waits.append(max(0, free - t))
            free = max(free, t) + 130
    assert float(rows[1][3]) == pytest.approx(3_000 / len(packets), abs=5e-3)
    assert float(rows[3][2]) == pytest.approx(sum(w > 0 for w in waits) / 3_000, abs=5e-5)
    assert int(rows[3][-1]) == max(waits)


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


@pytest.mark.parametrize("threads", ["1", "2"])
def test_a_slow_moment_loses_nothing(threads):
    # The program stands still while the packets come. Afterwards line A has a hole, and what fills it lies on line B
    # behind two hundred other packets. It is patient for a microsecond only, so it must not look at the clock before it
    # has read what is there.
    port = random.randrange(20_000, 60_000)
    where = [
        x for k, n in zip(("--a", "--b", "--repeats"), range(3), strict=True) for x in (k, f"127.0.0.1:{port + n}")
    ]
    p = start(
        [BUILD / "itch-live", *where, "--threads", threads, "--wait", "0", "--retry", "1", "--tries", "1"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    p.stderr.readline()  # it listens
    p.send_signal(signal.SIGSTOP)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as line:
        for x in (pack(S, 1, DAY[:1]), pack(S, 3, DAY[2:]), pack(S, 6, [], END)):
            line.sendto(x, ("127.0.0.1", port))
        for _ in range(200):
            line.sendto(pack(S, 1, []), ("127.0.0.1", port + 1))
        line.sendto(pack(S, 2, DAY[1:2]), ("127.0.0.1", port + 1))
    time.sleep(0.05)
    p.send_signal(signal.SIGCONT)
    out, err = p.communicate(timeout=30)
    assert p.returncode == 0 and "are lost" not in err and "requests 0" in err
    assert float(re.search(r"kernel to book.*max ([\d.]+)", err)[1]) > 45_000  # it counts from the kernel's stamp
    assert "messages\t5\n" in out


@pytest.mark.parametrize("args", [["--threads", "3"], ["--what", "1"], ["--every"]])
def test_wrong_options_are_refused(args):
    r = subprocess.run([BUILD / "itch-live", *args], capture_output=True, text=True, check=False)
    assert r.returncode == 1 and "itch-live:" in r.stderr
