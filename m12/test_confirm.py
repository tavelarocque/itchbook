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
    good = {"category": "Q", "etp": "N", "seconds": "20000.000", "one_tick": "0.900000", "mid": "5.0000"}
    good |= {"shares": "100000"}
    changes = {"GOOD": {}, "NYSE": {"category": "N"}, "BLANK": {"etp": " "}, "ARCA": {"category": "P"},
               "FUND": {"etp": "Y"}, "HALT": {"seconds": "19999.999"}, "WIDE": {"one_tick": "0.899999"},
               "CHEAP": {"mid": "4.9999"}, "QUIET": {"shares": "99999"}}  # fmt: skip
    lines = ["\t".join(["symbol", *good])] + ["\t".join([s, *(good | c).values()]) for s, c in changes.items()]
    (tmp_path / "t.tsv").write_text("\n".join(lines) + "\n")
    assert confirm_runs.pick(tmp_path / "t.tsv") == ["BLANK", "GOOD", "NYSE"]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_itch_ticks_against_a_slow_book(tmp_path, seed):
    import synth

    path = tmp_path / "d.itch"
    data = synth.stream(6_000, seed=seed, seconds=400)
    path.write_bytes(exchref.coarse(data, 50_000_000) if seed == 2 else data)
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


# ---- the numbers and the verdicts --------------------------------------------------------


def made_up(path: Path, days: list[str], stocks: int, seed: int, error=0.03, more=0.02, noise=0.02) -> None:
    rng = random.Random(seed)
    lines = ["day\tsymbol\tmaker\tqueue\trule\tshares\tm\tearly\tswept\tmean_ahead"]
    for d in days:
        drift = rng.gauss(0, 0.004)
        for s in range(stocks):
            for how, q, rule in confirm_runs.PLAN:
                m = {"stay": -0.2, "leave": -0.25, "pause": -0.22}[how] + rng.gauss(0, noise)
                if q == "uniform":
                    m += error + drift + (more if how != "stay" else 0)
                shares = rng.choice([999, 1000]) if rng.random() < 0.02 else rng.randrange(2_000, 90_000)
                text = "nan" if rng.random() < 0.002 else f"{m:.10g}"
                early = rng.randrange(shares) if q == "uniform" else 0
                lines.append(f"{d}\tS{s}\t{how}\t{q}\t{rule}\t{shares}\t{text}\t{early}\t0\t{rng.random() * 9000:.10g}")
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


def test_too_few_runs_and_too_few_stocks(tmp_path):
    made_up(tmp_path / "runs.tsv", ["a1", "b1", "c1"], 40, 9)
    got = both_versions(tmp_path, tmp_path / "runs.tsv", "a1/b1/c1")
    assert {r["verdict"] for r in got if r["rule"] == "checked"} == {"no test", "not tested"}
    made_up(tmp_path / "runs.tsv", ["a1", "b1", "c1", "d1"], 29, 9)
    lines = confirm.day_numbers(confirm.read(tmp_path / "runs.tsv"), "a1")
    assert lines[0] == {} and lines[1] <= 29


def test_a_day_on_paper():
    def stock(real, guess, real_leave, guess_leave, ahead):
        r = {}
        for rule in ("checked", "lock"):
            for how, a, b in (("stay", real, guess), ("leave", real_leave, guess_leave)):
                r[how, "exact", rule] = {"shares": 1_000, "m": a, "early": 0, "swept": 0, "mean_ahead": ahead}
                r[how, "uniform", rule] = {"shares": 1_100, "m": b, "early": 550, "swept": 0, "mean_ahead": ahead}
        for how in ("stay", "leave"):
            for q in ("pessimistic", "power3"):
                r[how, q, "checked"] = {"shares": 1_000, "m": -0.30, "early": 0, "swept": 0, "mean_ahead": ahead}
        r["pause", "exact", "checked"] = {"shares": 1_000, "m": -0.20, "early": 0, "swept": 0, "mean_ahead": ahead}
        return r

    runs = {("d", f"S{k}"): stock(-0.20, -0.16, -0.25, -0.17, 100 * k) for k in range(5)}
    runs["d", "S4"] = stock(-0.10, 0.10, -0.25, -0.15, 400)
    runs["d", "S5"] = stock(-0.20, -0.16, -0.25, -0.17, 500)
    runs["d", "S5"]["leave", "uniform", "lock"]["shares"] = 999  # one run with too few shares takes the stock out
    out, n = confirm.day_numbers(runs, "d", least=5)
    assert n == 5
    assert out["checked:stay"] == pytest.approx((4 * 0.04 + 0.20) / 5)
    assert out["checked:leave_more"] == pytest.approx((4 * 0.04 + (0.10 - 0.20)) / 5)
    assert out["checked:stay_short"] == pytest.approx(0.04) and out["checked:stay_long"] == pytest.approx(0.20)
    assert out["checked:stay_between"] == 1 and out["checked:stay_early"] == 0.5
    assert out["checked:stay_shares"] == pytest.approx(0.1) and out["checked:ahead"] == 200
    assert out["checked:place"] == pytest.approx(-0.05)
    assert out["checked:leaving"] == pytest.approx((4 * -0.05 - 0.15) / 5)
    assert out["checked:stay_pessimistic"] == pytest.approx((4 * -0.10 - 0.20) / 5)


def test_what_is_claimed():
    """The registered numbers. A change here is a change of the plan."""
    assert [(c.key, c.bound, c.sign) for c in confirm.CLAIMS] == [("stay", 0.02, 1), ("leave_more", 0.0, 1)]
    assert (confirm.LEAST_SHARES, confirm.LEAST_STOCKS, confirm.LEAST_RUNS) == (1_000, 30, 4)
    assert (confirm_runs.ONE_TICK, confirm_runs.PRICE, confirm_runs.SHARES, confirm_runs.SECONDS) == (
        0.9,
        5,
        10**5,
        20_000,
    )
    assert len(confirm_runs.PLAN) == len(set(confirm_runs.PLAN)) == 14
