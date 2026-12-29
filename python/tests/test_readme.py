"""What the README promises: its code runs, and the output it shows is the output there is."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import itchbook as ib

TEXT = (Path(__file__).resolve().parents[1] / "README.md").read_text()
BLOCKS = re.findall(r"^```(\w*)\n(.*?)^```$", TEXT, re.M | re.S)


def test_the_strategy_runs(tmp_path):
    first, second = (code for kind, code in BLOCKS if kind == "python")
    out = subprocess.run([sys.executable, "-c", first], capture_output=True, text=True, check=True, cwd=tmp_path)
    assert out.stdout.startswith("filled 100 -2008.0\n")
    # The second one reads a real day, which is not here. A made-up file under its name does.
    ib.sample_file(tmp_path / "12302019.NASDAQ_ITCH50.gz")
    made_up = second.replace('"AMD", "INTC", "T"', '"MADEUP"').replace("AMD", "MADEUP")
    assert made_up.count("MADEUP") == 3
    subprocess.run([sys.executable, "-c", made_up], check=True, cwd=tmp_path)


def test_the_output_is_what_comes_out():
    shown = next(code for kind, code in BLOCKS if kind == "")
    out = subprocess.run([sys.executable, "-m", "itchbook"], capture_output=True, text=True, check=True)
    assert shown.strip("\n") in out.stdout


def test_every_name_in_the_table_exists():
    sim = ib.Sim(ib.sample_day())
    sim.run(36_000 * ib.SEC)
    order = sim.buy(sim.bid, 100)
    table = TEXT[TEXT.index("| | |") : TEXT.index("Prices are whole numbers")]
    names = re.findall(r"`(sim|order|day)\.(\w+)", table)
    assert len(names) == 17
    for what, name in names:
        assert hasattr({"sim": sim, "order": order, "day": sim.day}[what], name), name
    assert len(sim.depth("B", 5)) == 5 and sim.size_at("B", sim.bid) == sim.bid_size
