#!/usr/bin/env python3
"""The makers of the study, written again on the slow exchange, and their results worked out fill by fill.

    makerref.py [--days N] [--messages N]

maker.py sleeps until the best prices, the sizes or its orders change. This one
looks at the book at the end of every single moment. It reads the raw messages,
decides for itself, and marks each fill by looking the quotes up in a list.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import math  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "m12" / "ref")]
from exchref import PHI, Mine, SlowExchange, coarse, messages, num  # noqa: E402

sys.path.insert(0, str(ROOT / "m12"))
import maker  # noqa: E402
from itchsim import SEC, Day  # noqa: E402


def slow_maker(path, locate, how, queue, rule, delay, start, end, limit, exchange=SlowExchange):
    x = exchange(queue, rule)
    way, quotes = [], []  # (arrives, what, order), and (time, bid, ask, trading) after every moment
    work = {"B": None, "S": None}

    def send(t, what, o):
        way.append((t + delay, what, o))

    def decide(t):
        bid, ask, nb, na, trading, position = x.seen()
        both = trading and 0 < bid < ask
        for side, best in (("B", bid), ("S", ask)):
            toward = 1 if side == "B" else -1
            lean = toward * (nb - na) / (nb + na) if both else 0
            room = both and abs(position + toward * 100) <= limit or both and toward * position < 0
            o = work[side]
            if o is not None and o.status not in ("sent", "resting"):
                o = None
            if o is not None and (not room or o.price != best or (how == "leave" and lean < -0.5)):
                send(t, "cancel", o)
                o = None
            if o is not None and how == "pause":
                if not o.away and lean < -0.5:
                    o.away = True
                    send(t, "pause", o)
                elif o.away and lean > 0:
                    o.away = False
                    send(t, "resume", o)
            if o is None and room and (how == "stay" or lean > 0):
                o = Mine(len(x.mine), side, best, 100, False)
                o.away = False
                x.mine.append(o)
                send(t, "join", o)
            work[side] = o

    def moment(t):
        """Everything of ours that has arrived by t, then a look and a decision."""
        while way and way[0][0] <= t:
            _, what, o = way.pop(0)
            if what == "join":
                x.arrive(o)
            elif what == "cancel":
                x.withdraw(o)
            else:
                o.paused = what == "pause"
        bid, ask, *_, trading, _ = x.seen()
        quotes.append((t, bid, ask, trading))
        if start <= t < end:
            decide(t)
        elif t >= end and not closed[0]:  # the day is over, and whatever still rests is taken back
            closed[0] = True
            for o in work.values():
                if o is not None:
                    send(t, "cancel", o)

    def between(last, t):
        """The moments strictly between two messages: our arrivals, the start and the end."""
        while True:
            soon = [w[0] for w in way[:1]] + ([start] if last < start < t and started[0] is False else [])
            soon += [end] if last < end < t and not closed[0] else []
            soon = [s for s in soon if s < t]
            if not soon:
                return
            now = min(soon)
            started[0] = started[0] or now >= start
            x.now = now
            moment(now)

    started, closed, last = [False], [False], 0
    pending = None
    for b in messages(path):
        if num(b, 1, 2) != locate or chr(b[0]) not in "HAFECXDUP":
            continue
        t = num(b, 5, 6)
        if pending is not None and t != pending:
            started[0] = started[0] or pending >= start
            moment(pending)
            last = pending
        if t != last:
            between(last, t)
        x.message(b, t)
        pending = t
    moment(pending)
    between(pending, 1 << 62)
    return x, quotes


def worked_out(x, quotes, end, rebate):
    """What maker.result says, one fill at a time."""

    def mid(t):
        q = [q for q in quotes if q[0] <= t][-1]
        return (q[1] + q[2]) / 2 if q[3] and 0 < q[1] < q[2] else math.nan

    shares = weight = total = cash = early = swept = 0
    for t, _, price, n, side, why, ahead in x.fills:
        buy = side == "B"
        m = mid(t + SEC)
        shares += n
        cash += -price * n if buy else price * n
        early += n if ahead else 0
        swept += n if why == "swept" else 0
        if not math.isnan(m):
            weight += n
            total += n * ((m - price if buy else price - m) / 100 + rebate)
    dollars = (cash + x.position * mid(end)) / 10_000 + rebate / 100 * shares
    return {"orders": len(x.mine), "fills": len(x.fills), "shares": shares, "marked": weight, "ticks": total,
            "m": total / weight if weight else math.nan, "early": early, "swept": swept, "position": x.position,
            "dollars": dollars}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, default=ROOT / "build" / "m12")
    ap.add_argument("--days", type=int, default=4)
    ap.add_argument("--messages", type=int, default=8000)
    a = ap.parse_args()
    import synth

    bad = fills = runs = 0
    # The synthetic days go on until about 36,340 seconds, so the last orders are still wanted when they are taken back.
    start, end = 36_000 * SEC + 500_000_000, 36_300 * SEC
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for k in range(a.days):
            data = synth.stream(a.messages, seed=700 + k, seconds=400)
            (tmp / "d.itch").write_bytes(coarse(data, 50_000_000) if k % 2 else data)
            subprocess.run([a.build / "itch-events", "--symbols", "AAA,BBB", "--out", tmp, tmp / "d.itch"], check=True,
                           stdout=subprocess.DEVNULL)  # fmt: skip
            for s, locate in (("AAA", 1), ("BBB", 2)):
                day = Day(tmp / f"{s}.ev")
                for i, how in enumerate(maker.MAKERS):
                    for j, queue in enumerate(("exact", "uniform", "calibrated")):
                        rule, limit = ("checked", "lock", "strict")[(i + j + k) % 3], (1000, 300, 10**9)[(j + k) % 3]
                        delay = (1_000_000, 75_000_000)[(i + k) % 2]
                        phi = PHI if queue == "calibrated" else None
                        fast = maker.one(day, how, queue, rule, phi, delay, start, end, limit)
                        x, quotes = slow_maker(tmp / "d.itch", locate, how, queue, rule, delay, start, end, limit)
                        slow = worked_out(x, quotes, end, 0.15 if day.category in "QGS" else 0.20)
                        runs, fills = runs + 1, fills + slow["fills"]
                        for name, want in slow.items():
                            got = float(fast[name])
                            if abs(got - want) > 1e-6 * max(1, abs(want)) or math.isnan(got) != math.isnan(want):
                                bad += 1
                                if bad <= 10:
                                    print(f"day {k} {s} {how} {queue} {rule}: {name} {got}, slow version {want}")
    print(f"{runs} runs, {fills} fills, {bad} differences")
    print("MATCH" if bad == 0 and fills else "DIFFERENT")
    return bad > 0 or not fills


if __name__ == "__main__":
    sys.exit(main())
