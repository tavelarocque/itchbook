"""What the README promises: its code runs, and the output it shows is the output there is."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import itchbook as ib

TEXT = (Path(__file__).resolve().parents[1] / "README.md").read_text()
BLOCKS = re.findall(r"^```(\w*)\n(.*?)^```$", TEXT, re.M | re.S)
SHOWN = [code for kind, code in BLOCKS if kind == ""]


def run(code: str, where: Path) -> str:
    return subprocess.run(
        [sys.executable, "-W", "error", "-c", code], capture_output=True, text=True, check=True, cwd=where
    ).stdout


def test_the_code_runs(tmp_path):
    first, maker, real = (code for kind, code in BLOCKS if kind == "python")
    assert run(first, tmp_path).startswith("<Order 0: buy 100 at 20.08, filled>\n[(")
    assert run(maker, tmp_path) == SHOWN[2]
    # The last one reads a real day, which is not here. A made-up file under its name does.
    ib.sample_file(tmp_path / "12302019.NASDAQ_ITCH50.gz")
    made_up = real.replace('"AMD", "INTC", "T"', '"MADEUP"').replace("AMD", "MADEUP")
    assert made_up.count("MADEUP") == 3
    run(made_up, tmp_path)


def test_the_output_is_what_comes_out():
    """And all of it: tests/demo.txt is what the program printed when it was last looked at by eye."""
    out = subprocess.run([sys.executable, "-m", "itchbook"], capture_output=True, text=True, check=True).stdout
    assert out == (Path(__file__).parent / "demo.txt").read_text()
    for part in SHOWN[:2]:
        assert part.strip("\n") in out


def test_every_name_in_the_table_exists():
    sim = ib.Sim(ib.sample_day())
    sim.run(36_000 * ib.SEC)
    order = sim.buy(sim.bid, 100)
    table = TEXT[TEXT.index("| | |") : TEXT.index("Prices are whole numbers")]
    names = re.findall(r"`(sim|order|day)\.(\w+)", table)
    assert len(names) == 26
    for what, name in names:
        assert hasattr({"sim": sim, "order": order, "day": sim.day}[what], name), name
    row = next(line for line in table.splitlines() if "sim.fills()" in line)
    assert re.findall(r"`(\w+)`", row) == list(sim.fills().dtype.names)
    row = next(line for line in table.splitlines() if "day.quotes()" in line)
    assert re.findall(r"`(\w+)`", row) == list(sim.day.quotes().dtype.names)
    row = next(line for line in table.splitlines() if "order.status" in line)
    assert re.findall(r"`(\w+)`", row) == list(ib.STATUS)
    assert len(sim.depth("B", 5)) == 5 and sim.size_at("B", sim.bid) == sim.bid_size
