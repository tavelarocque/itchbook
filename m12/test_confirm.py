"""The code of docs/src/m12_registration.md: which stocks, which numbers, and what counts as confirmed."""

from __future__ import annotations

import csv
import io
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "m12"), str(ROOT / "m12" / "ref")]
import confirm  # noqa: E402
import confirm_runs  # noqa: E402
import exchref  # noqa: E402

BUILD = Path(os.environ.get("ITCHSIM", ROOT / "build" / "m12" / "x")).parent
SEC = 10**9


def table(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


# ---- the stocks -----------------------------------------------------------------------


def test_the_rule_for_the_stocks(tmp_path):
    good = {
        "category": "Q",
        "etp": "N",
        "class": "C",
        "authenticity": "P",
        "seconds": "20000.000",
        "one_tick": "0.900000",
        "mid": "5.0000",
    }
    good |= {"shares": "100000"}
    changes = {"GOOD": {}, "NYSE": {"category": "N"}, "BLANK": {"etp": " "}, "TEST": {"authenticity": "T"},
               "ADS": {"class": "A"}, "UNIT": {"class": "U"}, "NOTE": {"class": "Q"}, "WARR": {"class": "W"},
               "PREF": {"class": "P"},               "ARCA": {"category": "P"},
               "FUND": {"etp": "Y"}, "HALT": {"seconds": "19999.999"}, "WIDE": {"one_tick": "0.899999"},
               "CHEAP": {"mid": "4.9999"}, "QUIET": {"shares": "99999"}}  # fmt: skip
    lines = ["\t".join(["symbol", *good])] + ["\t".join([s, *(good | c).values()]) for s, c in changes.items()]
    (tmp_path / "t.tsv").write_text("\n".join(lines) + "\n")
    assert confirm_runs.pick(tmp_path / "t.tsv") == ["ADS", "GOOD", "NYSE"]


@pytest.mark.parametrize(("seed", "start"), [(1, 36_000), (2, 35_800), (3, 57_100)])  # also over both ends of the time
def test_itch_ticks_against_a_slow_book(tmp_path, seed, start):
    import synth

    path = tmp_path / "d.itch"
    data = synth.stream(6_000, seed=seed, start=start, seconds=400)
    data, k, i = bytearray(exchref.coarse(data, 50_000_000) if seed == 2 else data), 0, 0
    while i < len(data):  # stocks of every kind
        if data[i + 2 : i + 3] == b"R":
            data[i + 2 + 19], data[i + 2 + 33] = b"QGSNAPZV"[k % 8], b"NY "[k % 3]
            data[i + 2 + 26], data[i + 2 + 29] = b"CUAWO"[k % 5], b"PT"[k % 2]
            k += 1
        if data[i + 2 : i + 3] == b"H" and data[i + 2 + 19 : i + 2 + 20] == b"H":  # halted, paused, or quotes only
            data[i + 2 + 19] = b"HPQ"[seed - 1]
        i += 2 + int.from_bytes(data[i : i + 2], "big")
    path.write_bytes(data)
    got = {
        r["symbol"]: r
        for r in table(subprocess.run([BUILD / "itch-ticks", path], capture_output=True, text=True, check=True).stdout)
    }
    name, orders, trading, since = {}, {}, {}, {}
    total = {}  # stock -> seconds, one tick, mid times seconds, shares
    num = exchref.num

    def quote(loc):
        bids = [p for s, side, p, n in orders.values() if s == loc and side == "B"]
        asks = [p for s, side, p, n in orders.values() if s == loc and side == "S"]
        return max(bids, default=0), min(asks, default=0)

    def pass_time(loc, t):
        a, b = max(since[loc], 36_000 * SEC), min(t, 57_300 * SEC)
        bid, ask = quote(loc)
        if b > a and trading.get(loc) and 0 < bid < ask:
            x = total[loc]
            x[0] += b - a
            x[1] += (b - a) * (ask - bid == 100)
            x[2] += (b - a) * (bid + ask) / 2
        since[loc] = t

    for b in exchref.messages(path):
        kind, loc, t = chr(b[0]), num(b, 1, 2), num(b, 5, 6)
        if kind == "R":
            name[loc], since[loc], total[loc] = b[11:19].decode().strip(), t, [0, 0, 0, 0]
            r = got[name[loc]]
            assert (r["category"], r["etp"]) == (chr(b[19]), chr(b[33]))
            assert (r["class"], r["authenticity"]) == (chr(b[26]), chr(b[29]))
        if kind not in "HAFECXDU":
            continue
        pass_time(loc, t)
        if kind == "H":
            trading[loc] = b[19:20] == b"T"
            continue
        ref = num(b, 11, 8)
        if kind in "AF":
            orders[ref] = [loc, chr(b[19]), num(b, 32, 4), num(b, 20, 4)]
        elif ref in orders:
            if kind == "U":
                loc, side, _, _ = orders.pop(ref)
                if num(b, 27, 4):
                    orders[num(b, 19, 8)] = [loc, side, num(b, 31, 4), num(b, 27, 4)]
            else:
                n = orders[ref][3] if kind == "D" else num(b, 19, 4)
                total[loc][3] += n if kind == "E" and 36_000 * SEC <= t < 57_300 * SEC else 0
                orders[ref][3] -= n
                if orders[ref][3] <= 0:
                    del orders[ref]
    for loc, symbol in name.items():
        pass_time(loc, 57_300 * SEC)
        seconds, one, mid, shares = total[loc]
        r = got.pop(symbol)
        assert float(r["seconds"]) == pytest.approx(seconds / SEC, abs=6e-4)
        assert int(r["shares"]) == shares
        if seconds:
            assert float(r["one_tick"]) == pytest.approx(one / seconds, abs=6e-7)
            assert float(r["mid"]) == pytest.approx(mid / seconds / 10_000, abs=6e-5)
    assert not got and sum(x[1] for x in total.values()) > 0


def test_a_cut_file_is_refused(tmp_path):
    import synth

    data = synth.stream(500, seed=1)
    for cut, why in ((7, "damaged"), (14, "no end of messages")):  # inside the last message, and just before it
        (tmp_path / "d.itch").write_bytes(data[:-cut])
        r = subprocess.run([BUILD / "itch-ticks", tmp_path / "d.itch"], capture_output=True, text=True, check=False)
        assert r.returncode == 2 and not r.stdout and why in r.stderr


def test_the_second_look_at_the_spreads(tmp_path):
    import synth

    (tmp_path / "d.itch").write_bytes(synth.stream(4_000, seed=5, seconds=300))
    ticks = subprocess.run([BUILD / "itch-ticks", tmp_path / "d.itch"], capture_output=True, text=True, check=True)
    rows = table(ticks.stdout)
    symbols = ",".join(r["symbol"] for r in rows)
    events = [BUILD / "itch-events", "--symbols", symbols, "--out", tmp_path / "ev", tmp_path / "d.itch"]
    subprocess.run(events, capture_output=True, check=True)

    def look(text: str) -> subprocess.CompletedProcess:
        (tmp_path / "t.tsv").write_text(text)
        ref = ROOT / "m12" / "ref" / "ticksref.py"
        call = [sys.executable, "-B", ref, tmp_path / "t.tsv", tmp_path / "ev"]
        return subprocess.run(call, capture_output=True, text=True, check=False)

    assert look(ticks.stdout).stdout.endswith("MATCH\n")
    for k in ("seconds", "one_tick", "mid"):
        old = "\t".join(rows[0].values())
        new = "\t".join((rows[0] | {k: f"{float(rows[0][k]) + 0.01:.6f}"}).values())
        assert ticks.stdout.count(old) == 1
        wrong = look(ticks.stdout.replace(old, new))
        assert wrong.returncode == 1 and wrong.stdout.endswith("1 differences\nDIFFERENT\n")


def test_the_runs_are_the_ones_of_the_plan(tmp_path):
    """Each of the fourteen lines of a stock is that maker with that guess under those rules."""
    import maker

    import synth

    (tmp_path / "d.itch").write_bytes(synth.stream(8_000, seed=6, seconds=400))
    symbol = synth.SYMBOLS[0].strip()
    events = [BUILD / "itch-events", "--symbols", symbol, "--out", tmp_path / "ev", tmp_path / "d.itch"]
    subprocess.run(events, capture_output=True, check=True)
    path = next((tmp_path / "ev").glob("*.ev"))
    got = confirm_runs.job((path, "20200130", "9.87"))
    plan = [("stay", "exact", "checked"), ("stay", "uniform", "checked"), ("leave", "exact", "checked")]
    plan += [("leave", "uniform", "checked"), ("stay", "exact", "lock"), ("stay", "uniform", "lock")]
    plan += [("leave", "exact", "lock"), ("leave", "uniform", "lock"), ("stay", "pessimistic", "checked")]
    plan += [("stay", "power3", "checked"), ("leave", "pessimistic", "checked"), ("leave", "power3", "checked")]
    plan += [("pause", "exact", "checked"), ("pause", "uniform", "checked")]
    assert [(r["maker"], r["queue"], r["rule"]) for r in got] == plan
    for r, (how, queue, rule) in zip(got, plan, strict=True):
        want = maker.one(confirm_runs.Day(path), how, queue, rule)
        assert repr({k: r[k] for k in want}) == repr(want) and r["mid"] == "9.87"
    assert len({repr({k: r[k] for k in want}) for r in got}) >= 12  # they are different runs


def test_the_third_exchange_is_the_slow_one(tmp_path):
    """runsref.py keeps the size of each level. exchref.py adds it up every time, and has to say the same."""
    import makerref
    import runsref

    import synth

    (tmp_path / "d.itch").write_bytes(exchref.coarse(synth.stream(5_000, seed=8, seconds=300), 50_000_000))
    start, end = 36_000 * SEC, 36_200 * SEC  # the messages go on after the end
    for how, queue, rule in (
        ("stay", "exact", "lock"),
        ("leave", "uniform", "checked"),
        ("pause", "power3", "checked"),
    ):
        for locate in (1, 2):
            args = (tmp_path / "d.itch", locate, how, queue, rule, 75_000_000, start, end, 1_000)
            slow, quotes = makerref.slow_maker(*args)
            quick, same = makerref.slow_maker(*args, runsref.Exchange)
            assert slow.fills == quick.fills and slow.fills and quotes == same
            assert [(o.status, o.ahead0, o.ended) for o in slow.mine] == [
                (o.status, o.ahead0, o.ended) for o in quick.mine
            ]


def test_the_third_exchange_serves_in_the_same_order():
    import runsref

    slow, quick = exchref.SlowExchange("exact", "checked"), runsref.Exchange("exact", "checked")
    for x in (slow, quick):
        x.trading = True
        for k, (side, price) in enumerate((("B", 9_900), ("B", 10_000), ("S", 10_300), ("B", 9_900), ("S", 10_100))):
            x.arrive(exchref.Mine(k, side, price, 100, False))
    assert [o.number for o in slow.served("B")] == [o.number for o in quick.served("B")] == [1, 0, 3]
    assert [o.number for o in slow.served("S")] == [o.number for o in quick.served("S")] == [4, 2]


def test_a_tie_may_go_either_way(tmp_path):
    import runsref

    import synth

    (tmp_path / "d.itch").write_bytes(synth.stream(6_000, seed=33, start=57_000, seconds=600))
    run = (tmp_path / "d.itch", 1, "Q", "stay", "uniform", "checked")
    first, ties = runsref.made(*run)
    assert ties == 2 and runsref.again((*run, first)) == (first, 2, 0)
    for tried, turned in enumerate(({0}, {1}), start=1):
        other, _ = runsref.made(*run, turned)
        assert other != first and runsref.again((*run, other)) == (other, 2, tried)
    mine, _, tried = runsref.again((*run, other | {"shares": other["shares"] + 1}))
    assert mine == first and tried == 0  # a difference that no tie explains stays one


def test_the_sample_of_the_runs(tmp_path):
    import synth

    (tmp_path / "d.itch").write_bytes(synth.stream(12_000, seed=9, start=57_000, seconds=600))
    symbols = [s.strip() for s in synth.SYMBOLS]
    events = [BUILD / "itch-events", "--symbols", ",".join(symbols), "--out", tmp_path / "ev", tmp_path / "d.itch"]
    subprocess.run(events, capture_output=True, check=True)
    rows = [r for s in symbols for r in confirm_runs.job((tmp_path / "ev" / f"{s}.ev", "d1", "9.87"))]

    def look() -> str:
        text = ["\t".join(rows[0]), *("\t".join(map(str, r.values())) for r in rows)]
        (tmp_path / "runs.tsv").write_text("\n".join(text) + "\n")
        call = [sys.executable, "-B", ROOT / "m12" / "ref" / "runsref.py", tmp_path / "runs.tsv", "--day", "d1"]
        call += ["--raw", tmp_path / "d.itch", "--stocks", "2", "--slicer", BUILD / "itch-slice"]
        r = subprocess.run(call, capture_output=True, text=True, check=False)
        assert (r.returncode == 0) == r.stdout.endswith("\nMATCH\n"), r.stderr
        return r.stdout

    assert max(exchref.num(b, 5, 6) for b in exchref.messages(tmp_path / "d.itch") if b[:1] == b"D") > 57_400 * SEC
    said = look()
    assert said.endswith("\nMATCH\n") and "28 runs" in said
    mine = [r for r in rows if r["symbol"] == said.split(",")[0]]
    for k, r in enumerate(mine):  # a wrong number in any of the fourteen runs is noticed
        name = ("shares", "m", "ticks", "m5", "m30", "mean_ahead", "early", "marked")[k % 8]
        r[name] += 0.01 if name[0] == "m" and name != "marked" else 1
    said = look()
    assert "14 differences" in said and said.endswith("DIFFERENT\n")


# ---- the numbers and the verdicts --------------------------------------------------------


def made_up(path: Path, days: list[str], stocks: int, seed: int, error=0.03, more=0.02, noise=0.02) -> None:
    rng = random.Random(seed)
    lines = ["day\tsymbol\tmid\tmaker\tqueue\trule\tshares\tmarked\tm\tticks\tm5\tm30\tearly\tmean_ahead"]
    for d in days:
        drift = rng.gauss(0, 0.004)
        mids = [rng.choice(["9.4999", "9.5", "10.02", "10.5", "10.5001", "31.7"]) for _ in range(stocks)]
        for s in range(stocks):
            for how, q, rule in confirm_runs.PLAN:
                m = {"stay": -0.2, "leave": -0.25, "pause": -0.22}[how] + rng.gauss(0, noise)
                if q == "uniform":
                    m += error + drift + (more if how != "stay" else 0)
                shares = rng.choice([999, 1000]) if rng.random() < 0.02 else rng.randrange(2_000, 90_000)
                text = "nan" if rng.random() < 0.002 else f"{m:.10g}"
                early = rng.randrange(shares) if q == "uniform" else 0
                marked = shares - rng.choice([0, 0, 100])
                ticks, ahead = "0" if text == "nan" else f"{m * marked:.10g}", f"{rng.random() * 9000:.10g}"
                late = [f"{m + rng.gauss(0, 0.01):.10g}" for _ in confirm_runs.LATER]
                row = [d, f"S{s}", mids[s], how, q, rule, shares, marked, text, ticks, *late, early, ahead]
                lines.append("\t".join(map(str, row)))
    path.write_text("\n".join(lines) + "\n")


def both_versions(tmp_path, runs: Path, days: str, *more: str) -> list[dict[str, str]]:
    out = tmp_path / "out.tsv"
    these = [runs, "--days", days, *more]
    subprocess.run([sys.executable, "-B", ROOT / "m12" / "confirm.py", *these, "--tsv", out, "--quiet"], check=True)
    r = subprocess.run(
        [sys.executable, "-B", ROOT / "m12" / "ref" / "confirmref.py", *these, "--against", out],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert r.returncode == 0 and r.stdout.endswith("MATCH\n"), r.stdout[-2000:] + r.stderr[-2000:]
    return table(out.read_text())


@pytest.mark.parametrize("seed", range(4))
def test_two_versions_agree(tmp_path, seed):
    days = ["a1", "b1", "c1", "c2", "c3", "d1", "d2", "e1"]
    made_up(
        tmp_path / "runs.tsv",
        days,
        44,
        seed,
        error=(0.045, 0.022, 0.0, 0.045)[seed],
        more=(0.02, 0.0, 0.02, -0.02)[seed],
    )
    got = both_versions(tmp_path, tmp_path / "runs.tsv", "a1/b1/c1,c2,c3/d1,d2/e1")
    verdict = {r["number"]: r["verdict"] for r in got if r["rule"] == "checked" and r["p"]}
    if seed == 0:
        assert verdict == {"stay": "confirmed", "leave_more": "confirmed"}
    if seed in (2, 3):
        assert "not shown" in verdict.values()


def test_a_wrong_number_is_noticed(tmp_path):
    days = ["a1", "b1", "c1", "d1"]
    made_up(tmp_path / "runs.tsv", days, 40, 5)
    good = both_versions(tmp_path, tmp_path / "runs.tsv", "a1/b1/c1/d1")
    for d in days:
        mids = {r["symbol"]: r["mid"] for r in table((tmp_path / "runs.tsv").read_text()) if r["day"] == d}
        head = "symbol\tcategory\tetp\tclass\tauthenticity\tseconds\tone_tick\tmid\tshares\n"
        body = (f"{s}\tQ\tN\tC\tP\t21000\t0.95\t{m}\t200000\n" for s, m in mids.items())
        (tmp_path / f"ticks_{d}.tsv").write_text(head + "".join(body))

    def look(rows) -> str:
        text = "\n".join("\t".join(x) for x in [list(rows[0]), *(list(r.values()) for r in rows)]) + "\n"
        (tmp_path / "x.tsv").write_text(text)
        call = [
            sys.executable,
            "-B",
            ROOT / "m12" / "ref" / "confirmref.py",
            tmp_path / "runs.tsv",
            "--days",
            "a1/b1/c1/d1",
        ]
        call += ["--against", tmp_path / "x.tsv", "--ticks", tmp_path]
        r = subprocess.run(call, capture_output=True, text=True, check=False)
        assert (r.returncode == 0) == r.stdout.endswith("\nMATCH\n")
        return r.stdout

    assert look(good).endswith("\nMATCH\n")
    for k, name in enumerate(("mean", "low", "high", "p", "holm", "a1", "d1")):
        rows = [dict(r) for r in good]
        rows[k % 4][name] = f"{float(rows[k % 4][name]) + 0.001:.6f}"
        assert look(rows).endswith("1 differences\nDIFFERENT\n"), name
    for name, value in (("verdict", "perhaps"), ("stocks", "1/2/3/4")):
        assert look([dict(good[0]) | {name: value}, *good[1:]]).endswith("1 differences\nDIFFERENT\n")
    assert look(good[:-1]).endswith("DIFFERENT\n") and look([*good, good[-1]]).endswith("DIFFERENT\n")
    (tmp_path / "ticks_c1.tsv").write_text((tmp_path / "ticks_c1.tsv").read_text().replace("S7\tQ", "S7\tP"))
    assert look(good).startswith("c1: 39 stocks by the rule, 40 with runs\n")
    text = (tmp_path / "ticks_c1.tsv").read_text().replace("S7\tP", "S7\tQ")
    (tmp_path / "ticks_c1.tsv").write_text(text + "S40\tQ\tN\tC\tP\t21000\t0.95\t9\t200000\n")
    assert look(good).startswith("c1: 41 stocks by the rule, 40 with runs\n")
    (tmp_path / "ticks_c1.tsv").write_text(text.replace("10.02", "10.03"))
    assert look(good).startswith("c1: a mid in the runs is not the one of the day\n")


def test_a_run_that_is_there_twice_or_not_at_all(tmp_path):
    made_up(tmp_path / "runs.tsv", ["a1"], 2, 1)
    lines = (tmp_path / "runs.tsv").read_text().splitlines()
    (tmp_path / "runs.tsv").write_text("\n".join([*lines, lines[1]]) + "\n")
    with pytest.raises(SystemExit, match="there twice"):
        confirm.read(tmp_path / "runs.tsv")
    (tmp_path / "runs.tsv").write_text("\n".join(lines[:-1]) + "\n")
    with pytest.raises(SystemExit, match="a1 S1 does not have the same runs"):
        confirm.read(tmp_path / "runs.tsv")
    (tmp_path / "runs.tsv").write_text("\n".join(lines) + "\n")
    call = [sys.executable, "-B", ROOT / "m12" / "confirm.py", tmp_path / "runs.tsv", "--days", "a1/b1"]
    r = subprocess.run(call, capture_output=True, text=True, check=False)
    assert r.returncode == 1 and "without stocks: b1" in r.stderr
    r = subprocess.run([*call, "--empty", "b1"], capture_output=True, text=True, check=False)
    assert r.returncode == 0 and "2/0" in r.stdout
    r = subprocess.run([*call, "--empty", "a1,b1"], capture_output=True, text=True, check=False)
    assert r.returncode == 1 and "without stocks: a1" in r.stderr


def test_too_few_runs_and_too_few_stocks(tmp_path):
    made_up(tmp_path / "runs.tsv", ["a1", "b1", "c1"], 40, 9)
    got = both_versions(tmp_path, tmp_path / "runs.tsv", "a1/b1/c1")
    assert {r["verdict"] for r in got if r["rule"] == "checked"} == {"no test", "not tested"}
    made_up(tmp_path / "runs.tsv", ["a1", "b1", "c1", "d1"], 29, 9)
    lines = confirm.day_numbers(confirm.read(tmp_path / "runs.tsv"), "a1")
    assert lines[0] == {} and lines[1] <= 29


def test_a_day_on_paper():
    def stock(real, guess, real_leave, guess_leave, ahead, mid=20.0):
        def run(shares, m, early=0):
            r = {"mid": mid, "shares": shares, "marked": shares, "m": m, "ticks": shares * m, "early": early}
            return r | {"mean_ahead": ahead, "m5": m / 2, "m30": m / 4}

        r = {}
        for rule in ("checked", "lock"):
            for how, a, b in (("stay", real, guess), ("leave", real_leave, guess_leave)):
                r[how, "exact", rule] = run(1_000, a)
                r[how, "uniform", rule] = run(1_100, b, 550)
        for how in ("stay", "leave"):
            for q in ("pessimistic", "power3"):
                r[how, q, "checked"] = run(1_000, -0.30)
        r["pause", "exact", "checked"] = run(1_000, -0.20)
        return r

    runs = {("d", f"S{k}"): stock(-0.20, -0.16, -0.25, -0.17, 100 * k) for k in range(5)}
    runs["d", "S4"] = stock(-0.10, 0.10, -0.25, -0.15, 400, mid=10.0)
    runs["d", "S5"] = stock(-0.20, -0.16, -0.25, -0.17, 500)
    runs["d", "S5"]["leave", "uniform", "lock"]["shares"] = 999  # one run with too few shares takes the stock out
    out, n = confirm.day_numbers(runs, "d", least=5)
    assert n == 5
    assert out["checked:stay"] == pytest.approx((4 * 0.04 + 0.20) / 5)
    assert out["checked:leave_more"] == pytest.approx((4 * 0.04 + (0.10 - 0.20)) / 5)
    assert out["checked:stay_short"] == pytest.approx(0.04) and out["checked:stay_long"] == pytest.approx(0.20)
    assert out["checked:stay_between"] == 1 and out["checked:stay_early"] == 0.5
    assert out["checked:stay_ticks"] == pytest.approx((4 * (200 - 176) + (100 + 110)) / 5)
    assert out["checked:stay_5s"] == pytest.approx(out["checked:stay"] / 2)
    assert out["checked:leave_more_30s"] == pytest.approx(out["checked:leave_more"] / 4)
    assert out["checked:stay_not10"] == pytest.approx(0.04) and out["checked:leave_more_not10"] == pytest.approx(0.04)
    assert out["checked:stay_pooled"] == out["lock:stay_pooled"] == pytest.approx((-0.16 * 4 + 0.10) / 5 + 0.18)
    assert out["checked:leave_more_pooled"] == pytest.approx((-0.17 * 4 - 0.15) / 5 + 0.25 - 0.072)
    assert out["checked:stay_median"] == pytest.approx(0.04) and out["checked:stay_part"] == 1
    assert out["checked:leave_more_median"] == pytest.approx(0.04) and out["checked:leave_more_part"] == 0.8
    assert out["checked:stay_shares"] == pytest.approx(0.1) and out["checked:ahead"] == 200
    assert out["checked:place"] == pytest.approx(-0.05)
    assert out["checked:leaving"] == pytest.approx((4 * -0.05 - 0.15) / 5)
    assert out["checked:stay_pessimistic"] == pytest.approx((4 * -0.10 - 0.20) / 5)


def test_the_report_shows_everything_and_every_verdict(tmp_path):
    import report

    days = ["20300101", "20300201", "20300301", "20300302", "20300401"]
    groups = "20300101/20300201/20300301,20300302/20300401"
    made_up(tmp_path / "runs.tsv", days, 40, 3, error=0.045, more=0.03)
    rows = both_versions(tmp_path, tmp_path / "runs.tsv", groups)

    def page(rows, *more) -> str:
        text = ["\t".join(rows[0]), *("\t".join(r.values()) for r in rows)]
        (tmp_path / "r.tsv").write_text("\n".join(text) + "\n")
        call = [sys.executable, "-B", ROOT / "m12" / "report.py", tmp_path / "r.tsv", "--days", groups]
        call += ["--out", tmp_path / "page.md", *more]
        r = subprocess.run(call, capture_output=True, text=True, check=False)
        return (tmp_path / "page.md").read_text() if r.returncode == 0 else r.stderr

    whole = page(rows)
    assert (tmp_path / "page.png").stat().st_size > 10_000 and whole.count(report.NONE) == 1
    assert "EXPLORATORY" not in whole
    for r in rows:  # the mean of every number, in one of the ways in which numbers are written there
        m = float(r["mean"])
        ways = {f"{m:.3f} [", f"{m:,.0f} [", f"{100 * m:.0f}% [", f"{100 * m:.1f}% ["}
        assert any(w in whole for w in ways), r["number"]
    assert all(f"| {d} |" in whole for d in days)
    for verdict in ("confirmed", "depends on the disputed fills", "not shown", "no test"):
        for k in ("stay", "leave_more"):
            other = [r | ({"verdict": verdict} if r["number"] == k and r["rule"] == "checked" else {}) for r in rows]
            assert f"Verdict: **{verdict}**. {report.SENTENCE[k, verdict]}" in page(other)
    assert "On days that were used before" in page(rows, "--exploratory", "why") and "nobody" not in page(
        rows, "--exploratory", "why"
    )
    ticks = {r["number"]: r for r in rows if r["number"].endswith("_ticks")}
    for stay, leave, word in (("10", "20", "leaves"), ("20", "10", "stays")):
        ticks["stay_ticks"]["mean"], ticks["leave_ticks"]["mean"] = stay, leave
        assert f"flattered the maker that {word} more: {stay} for" in page(rows)
    low = [
        r | ({"mean": "0.004", "low": "0.001", "high": "0.009"} if r["number"] == "leave_more" else {}) for r in rows
    ]
    assert "The whole interval lies below the bound of 0.01" in page(low)
    assert "| no |" in page([r | ({"mean": "0.019"} if r["number"] == "stay_median" else {}) for r in rows])
    lock = page([r | ({"mean": "0.777"} if r["rule"] == "lock" else {}) for r in rows])
    assert "| Lock rules | 0.777 [" in lock and "| Checked rules | 0.777 [" not in lock
    shown = lock.count("0.777 [") + lock.count("78% [") - 2  # the claims are there twice
    assert shown == sum(r["rule"] == "lock" for r in rows)
    assert report.NONE in page([r for r in rows if r["number"] != "place"])
    low = [r | ({"mean": "0.019"} if r["number"] == "stay_median" else {}) for r in rows]
    assert "The middle stock of a day has 0.019, which is not above the bound" in page(low)
    assert page(rows).count(", above the bound.") == 2 and page(low).count(", above the bound.") == 1
    low = [r | ({"mean": "0.019"} if r["number"] == "stay" else {}) for r in rows]
    assert "above the bound, unlike the average." in page(low)
    low = [r | ({"mean": "0.019"} if r["number"] in ("stay", "stay_median") else {}) for r in rows]
    assert "has 0.019, not above the bound either." in page(low) and "quoted that way" not in page(low)
    record = tmp_path / "started.json"
    record.write_text('{"commit": "aaa", "registered_commit": "aaa", "repair": 0}')
    assert "A repair" not in page(rows) and "A second start" not in page(rows)
    record.write_text('{"commit": "aaa", "registered_commit": "aaa", "repair": 1}')
    assert "**A second start with the registered code.**" in page(rows)
    record.write_text('{"commit": "bbb", "registered_commit": "aaa", "repair": 1}')
    assert "**A repair, and not the registered code.** Registered was commit aaa" in page(rows)
    record.unlink()
    part = tmp_path / "strict.tsv"
    call = [sys.executable, "-B", ROOT / "m12" / "confirm.py", tmp_path / "runs.tsv", "--days", groups[9:]]
    subprocess.run([*call, "--least-runs", "3", "--tsv", part, "--quiet"], check=True)
    mean = next(r["mean"] for r in table(part.read_text()) if r["number"] == "stay")
    assert f"| Error, stay, checked rules | {float(mean):.3f} [" in page(rows, "--strict", part)
    assert "not a part of these days" in page(rows, "--strict", tmp_path / "r.tsv")
    assert "has no place for surprise" in page([*rows, rows[-1] | {"number": "surprise"}])
    assert "a number is there twice" in page([*rows, rows[-1]])
    assert "not the days" in page(rows, "--days", "20300101/20300201")


def test_what_is_claimed():
    """The registered numbers. A change here is a change of the plan."""
    assert [(c.key, c.bound, c.sign) for c in confirm.CLAIMS] == [("stay", 0.02, 1), ("leave_more", 0.01, 1)]
    assert (confirm.LEAST_SHARES, confirm.LEAST_STOCKS, confirm.LEAST_RUNS) == (1_000, 30, 4)
    assert (confirm_runs.ONE_TICK, confirm_runs.PRICE, confirm_runs.SHARES, confirm_runs.SECONDS) == (
        0.9,
        5,
        10**5,
        20_000,
    )
    import inspect

    import maker

    how = {k: v.default for k, v in inspect.signature(maker.one).parameters.items()}
    assert (how["delay"], how["start"], how["end"], how["limit"]) == (10**6, 36_000 * SEC, 57_300 * SEC, 1_000)
    assert (maker.SHARES, maker.AGAINST) == (100, -0.5) and maker.REBATE == {"nasdaq": 0.15, "other": 0.20}
    assert (confirm_runs.LISTED, confirm_runs.CLASSES, confirm_runs.LATER) == ("QGSN", "CAOSL", (5, 30))
    assert len(confirm_runs.PLAN) == len(set(confirm_runs.PLAN)) == 14
