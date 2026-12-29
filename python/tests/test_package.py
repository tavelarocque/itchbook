"""The installed package. Run from anywhere: pytest python/tests

It tests what python/ adds. The simulator has its own tests (m12/test_sim.py, m12/ref/), and those run against the
installed library as well: ITCHSIM=$(python -c "import itchbook; print(itchbook.LIBRARY)") pytest m12/test_sim.py
"""

from __future__ import annotations

import gzip
import hashlib
import subprocess
import sys
import warnings
from pathlib import Path

import itchbook as ib
import numpy as np
import pytest
from itchbook import __main__ as demo

SEC = ib.SEC
REPO = Path(__file__).resolve().parents[2]


def digest(x: bytes) -> str:
    return hashlib.sha256(x).hexdigest()[:12]


@pytest.fixture(scope="module")
def file(tmp_path_factory) -> Path:
    return ib.sample_file(tmp_path_factory.mktemp("day") / "day.itch")


@pytest.fixture(scope="module")
def day(file) -> ib.Day:
    return ib.read(file, "MADEUP")


# ---- the same simulator as the study's ------------------------------------------------------------------------------
def test_the_simulator_is_the_frozen_one():
    if not (REPO / "m12" / "itchsim.py").exists():
        pytest.skip("not in the repository")
    installed = Path(ib.__file__).parent / "m12" / "itchsim.py"
    assert installed.read_bytes() == (REPO / "m12" / "itchsim.py").read_bytes()


# ---- the made-up day ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("seed", "want"), [(1, "6ca755019223"), (2, "991bca4ebd8f"), (3, "d5bb9bbaad66"), (4, "38f735bf49e8")]
)
def test_a_seed_gives_the_same_bytes_everywhere(tmp_path, seed, want):
    assert digest(ib.sample_file(tmp_path / "x", seed).read_bytes()) == want


def test_the_made_up_day_is_a_market(day):
    assert (day.symbol, day.category, len(day.events)) == ("MADEUP", "Q", 195_539)
    q = day.quotes()
    q = q[(q["ts"] >= 34_200 * SEC) & (q["trading"] == 1)]
    assert (q["bid"] > 0).all() and (q["ask"] > q["bid"]).all()  # never empty, locked or crossed
    long = np.diff(np.append(q["ts"].astype(np.int64), 57_600 * SEC))
    assert long[q["ask"] - q["bid"] == ib.TICK].sum() > 0.95 * long.sum()


def test_cancellations_come_from_the_back(day):
    """The one thing the made-up day copies from real ones, seen by the simulator itself and not by the generator."""
    ahead, all_ = 0.0, 0.0
    sim = ib.Sim(day, queue="uniform")
    demo.maker(sim)
    left, moved = sim.flow()
    for k in range(4, 14):  # the middle of the queue
        ahead, all_ = ahead + moved[k], all_ + left[k]
    assert all_ > 100_000
    assert 0.01 < ahead / all_ < 0.15  # evenly spread it would be about one half


# ---- numbers, the same on every machine -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("queue", "fills", "early", "cash"),
    [
        ("exact", 811, 0, -82.99),
        ("pessimistic", 812, 0, -86.30),
        ("uniform", 1127, 31, -70.97),
        ("optimistic", 1038, 41, -39.91),
    ],
)
def test_numbers_of_the_demonstration(day, queue, fills, early, cash):
    sim = ib.Sim(day, queue=queue)
    demo.maker(sim)
    f = sim.fills()
    worth = sim.cash + sim.position * day.mid(demo.END) / 10_000
    share = 100 * (f["shares"] * (f["ahead"] > 0)).sum() / f["shares"].sum()
    assert (len(f), round(share), round(worth, 2)) == (fills, early, cash)


def test_the_order_of_the_demonstration(day):
    price, seen, filled, early = demo.follow(day)
    assert price == 200_800
    ahead = [a for _, a, _ in seen]
    assert ahead == sorted(ahead, reverse=True)  # nobody gets in front
    assert seen[0][1] == seen[0][2] == 2120  # both start behind the same shares
    at = [t for t, *_ in seen].index(early)
    assert seen[at][1] == 1040 and seen[at][2] is None and seen[at - 1][2] is not None
    assert early < filled <= seen[-1][0] + SEC // 10


def test_it_runs_as_a_program(file):
    for args in ([], [str(file), "MADEUP"]):
        out = subprocess.run([sys.executable, "-m", "itchbook", *args], capture_output=True, text=True, check=True)
        assert "The guess had it filled while 1,040 shares were still ahead of it." in out.stdout
        assert ("It says nothing about a real market" in out.stdout) == (not args)
        assert out.stderr == ""
    out = subprocess.run([sys.executable, "-m", "itchbook", "nowhere.gz", "AMD"], capture_output=True, text=True)
    assert out.returncode == 1 and out.stderr.startswith("itchbook: there is no file") and out.stdout == ""


def test_orders_are_sent_on_the_minute(day, monkeypatch):
    sent = []

    class Watched(ib.Sim):
        def buy(self, *order):
            sent.append(self.now)
            return super().buy(*order)

    monkeypatch.setattr(demo, "Sim", Watched)
    demo.follow(day)
    assert len(sent) > 10 and all(t % (60 * SEC) == 0 for t in sent)


def test_the_table_counts_what_is_still_held(day, monkeypatch, capsys):
    """At 15:55 of the sample day nothing is, so a minute and a half earlier is a better test."""
    monkeypatch.setattr(demo, "END", 57_200 * SEC)
    demo.show_day(day)
    rows = capsys.readouterr().out.splitlines()[-4:]
    assert [rows[0].split()[-1], rows[2].split()[-1]] == ["-83.49", "-71.47"]


def test_a_day_without_such_an_order(day, monkeypatch, capsys):
    monkeypatch.setattr(demo, "START", demo.END)
    demo.show_order(day)
    assert "The guess filled none of those" in capsys.readouterr().out


def test_another_made_up_day(capsys):
    assert demo.main(["--seed", "2"]) == 0
    first = capsys.readouterr().out.partition("\n")[0]
    assert first == "A made-up day of a made-up stock, 196,307 events. It says nothing about a real market."


# ---- reading --------------------------------------------------------------------------------------------------------
def test_one_name_or_several(file, day):
    one, many = ib.read(file, "MADEUP"), ib.read(file, ["MADEUP", "MADEUP"])
    assert isinstance(one, ib.Day) and list(many) == ["MADEUP"]
    assert one.events.tobytes() == many["MADEUP"].events.tobytes() == day.events.tobytes()


def test_packed_and_unpacked_are_the_same(file, day, tmp_path):
    packed = tmp_path / "day.gz"
    packed.write_bytes(gzip.compress(file.read_bytes(), 1))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert ib.read(packed, "MADEUP").events.tobytes() == day.events.tobytes()


def test_days_are_kept_on_request(file, day, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ib.read(file, "MADEUP", out="new/folder")
    assert [p.name for p in Path("new/folder").iterdir()] == ["MADEUP.ev"]
    assert ib.Day("new/folder/MADEUP.ev").events.tobytes() == day.events.tobytes()


def test_nothing_is_left_behind(file, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    ib.read(file, "MADEUP")
    with pytest.raises(LookupError):
        ib.read(file, "AMD")
    assert list(tmp_path.iterdir()) == []


def test_a_day_is_not_replaced_by_accident(file, tmp_path):
    ib.read(file, "MADEUP", out=tmp_path)
    other = ib.sample_file(tmp_path / "other", seed=2)
    before = (tmp_path / "MADEUP.ev").read_bytes()
    with pytest.raises(
        FileExistsError, match=r"open it with Day\(.*MADEUP.ev.\)\. If it is another one, give each day its own folder"
    ):
        ib.read(other, "MADEUP", out=tmp_path)
    assert (tmp_path / "MADEUP.ev").read_bytes() == before
    ib.read(other, "MADEUP", out=tmp_path, overwrite=True)
    assert (tmp_path / "MADEUP.ev").read_bytes() != before


def test_what_was_found_is_kept_although_a_name_is_missing(file, tmp_path):
    with pytest.raises(LookupError, match="day.itch: AMD.*The other 1 are in"):
        ib.read(file, ["AMD", "MADEUP"], out=tmp_path / "a")
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["MADEUP.ev"]
    with pytest.raises(LookupError):
        ib.read(file, "AMD", out=tmp_path / "b")
    assert not (tmp_path / "b").exists()  # made for nothing, so gone again


@pytest.mark.parametrize("closing", [b"", b"\0\0"])
def test_an_unpacked_file_cut_between_two_messages(file, tmp_path, closing):
    """Nothing in it is damaged, so only the missing end tells."""
    (tmp_path / "x").write_bytes(file.read_bytes()[:-14] + closing)
    with pytest.warns(UserWarning, match="only the first part"):
        ib.read(tmp_path / "x", "MADEUP")
    (tmp_path / "y").write_bytes(file.read_bytes() + closing)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ib.read(tmp_path / "y", "MADEUP")


def test_the_reader_itself_fails(file, tmp_path, monkeypatch):
    broken = tmp_path / "reader"
    broken.write_text("#!/bin/sh\necho no room on the disk >&2\nexit 1\n")
    broken.chmod(0o755)
    monkeypatch.setattr("itchbook._read.READER", broken)
    with pytest.raises(OSError, match="no room on the disk"):
        ib.read(file, "MADEUP")


@pytest.mark.filterwarnings("ignore:.*only the first part")
@pytest.mark.parametrize("cut", [1, 50, 3_000_000])
def test_a_file_cut_short(file, tmp_path, cut):
    (tmp_path / "x").write_bytes(file.read_bytes()[:-cut])
    with pytest.raises(ValueError, match="damaged, cut short"):
        ib.read(tmp_path / "x", "MADEUP", out=tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_a_packed_file_cut_short(file, tmp_path):
    whole = gzip.compress(file.read_bytes(), 1)
    (tmp_path / "x.gz").write_bytes(whole[: len(whole) // 2])
    with pytest.raises(ValueError, match="damaged, cut short"):
        ib.read(tmp_path / "x.gz", "MADEUP")


@pytest.mark.filterwarnings("ignore:.*only the first part")
@pytest.mark.parametrize("what", [b"", b"time,price\n1,2\n", bytes(range(256)) * 20])
def test_not_such_a_file(tmp_path, what):
    (tmp_path / "x").write_bytes(what)
    with pytest.raises(ValueError, match="is empty|damaged, cut short"):
        ib.read(tmp_path / "x", "AMD")


def test_no_such_file_or_stock(file, tmp_path):
    for path in (tmp_path / "x", tmp_path):
        with pytest.raises(FileNotFoundError):
            ib.read(path, "AMD")
    with pytest.raises(LookupError, match="day.itch: AMD, T"):
        ib.read(file, ["AMD", "MADEUP", "T"])


@pytest.mark.parametrize("name", ["", "amd", "../AMD", "A,B", "A/B", "TOOLONGNAME", "..", "A B", 7, None])
def test_what_is_no_name(file, name):
    with pytest.raises(ValueError, match="is not the name of a stock"):
        ib.read(file, [name])


def test_no_name_at_all(file):
    with pytest.raises(ValueError, match="no stock"):
        ib.read(file, [])
