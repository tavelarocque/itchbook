"""Run the M6 checks that need only Python. They run in their own process: m6/ref and tools/est both have a synth.py."""

import subprocess
import sys
from pathlib import Path

M6 = Path(__file__).resolve().parent


def passes(*command):
    p = subprocess.run([sys.executable, *map(str, command)], capture_output=True, text=True, check=False)
    assert p.returncode == 0, p.stdout + p.stderr


def test_forecasts_metrics_planted_answers_and_verdicts():
    passes(M6 / "ref" / "analyseref.py")


def test_the_real_order_analysis_by_hand():
    passes(M6 / "lone_fates.py", "--self-test")


def test_the_rules_for_dropping_a_day():
    passes(M6 / "ref" / "dayref.py")


def test_the_report_shows_everything_that_was_promised():
    passes(M6 / "ref" / "reportref.py")


def test_the_registered_run_cannot_start_early_or_twice():
    passes(M6 / "ref" / "runref.py")
