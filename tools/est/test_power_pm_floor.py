"""Tests for power_pm_floor.py (post hoc: P-M power with beta floored at 0). Every input is synthetic; no data
file is read and nothing is written in the repository.

The floor (same beta at small sizes, same slope, never below 0), the generator swap and its restore, the floored
response against a direct sum on the same draws, WB left bit-identical, the rates and the Holm family, the
reproduction check, and the note's section handling, each with planted bugs that must be caught.

    uv run --group dev --group analysis pytest tools/est/test_power_pm_floor.py
"""

from __future__ import annotations

import copy
from typing import NamedTuple

import numpy as np
import power_pm_floor as PF
import pytest
from test_3d2 import CELL, direct

import gen3 as G
import panel3c as PC
import prereg3d as C
import worlds3d2 as W


@pytest.fixture(autouse=True)
def restore_wb_beta():
    """Every test leaves worlds3d2.wb_beta as the frozen function (a planted bug may leave it replaced)."""
    yield
    W.wb_beta = PF.FROZEN_WB_BETA


# ---- the floor -------------------------------------------------------------------------------------------------


def check_floored_beta():
    """max(0, WB): equal to WB wherever WB is at or above 0 (0.6 at and below the bottom anchor, the same
    slope), 0 from two thirds of the way between the anchors upward, never increasing in size."""
    q = np.exp(np.random.default_rng(1).normal(5, 1, 4000))
    m1, m5 = W.wb_anchors(q)
    zero = m1 + (m5 - m1) * 2 / 3
    pts = np.exp(np.array([m1 - 1, m1, (m1 + zero) / 2, zero, (zero + m5) / 2, m5, m5 + 1]))
    assert np.allclose(PF.floored_beta(pts, m1, m5), [0.6, 0.6, 0.3, 0.0, 0.0, 0.0, 0.0], atol=1e-12)
    assert np.allclose(W.wb_beta(pts, m1, m5), [0.6, 0.6, 0.3, 0.0, -0.15, -0.3, -0.3], atol=1e-12)
    wb, fl = W.wb_beta(q, m1, m5), PF.floored_beta(q, m1, m5)
    assert wb.min() == -0.3 and fl.min() == 0.0 and fl.max() == wb.max() == 0.6
    assert np.array_equal(fl[wb >= 0], wb[wb >= 0]) and np.all(fl[wb < 0] == 0.0)
    assert np.all(np.diff(PF.floored_beta(np.sort(q), m1, m5)) <= 1e-15)
    lo = np.exp(np.linspace(m1, zero, 50))[1:-1]  # the slope in log size is WB's, -0.9 / (m5 - m1)
    assert np.allclose(np.diff(PF.floored_beta(lo, m1, m5)) / np.diff(np.log(lo)), -0.9 / (m5 - m1))
    assert np.all(PF.floored_beta(q, 3.0, 3.0) == 0.15)  # coincident anchors: WB's midpoint, above the floor


def check_generator_swaps_and_restores():
    """WB: nothing replaced. WB-floor0: wb_beta floored for the duration, the frozen function back afterwards,
    after an exception too; what it produced is recorded; an unknown world and a nested swap are refused."""
    q = np.exp(np.random.default_rng(2).normal(5, 1, 500))
    m1, m5 = W.wb_anchors(q)
    with PF.generator(PF.BASE) as seen:
        assert W.wb_beta is PF.FROZEN_WB_BETA
        W.wb_beta(q, m1, m5)
    assert seen == {"calls": 0, "orders": 0, "at_floor": 0, "min": None, "max": None}
    PF.check_applied(PF.BASE, seen)
    with PF.generator(PF.FLOORED) as seen:
        assert W.wb_beta is not PF.FROZEN_WB_BETA
        b = W.wb_beta(q, m1, m5)
        assert np.array_equal(b, np.maximum(0.0, PF.FROZEN_WB_BETA(q, m1, m5)))
        with pytest.raises(RuntimeError):
            with PF.generator(PF.FLOORED):
                pass
    assert W.wb_beta is PF.FROZEN_WB_BETA
    assert seen["calls"] == 1 and seen["orders"] == 500 and seen["min"] == 0.0 and seen["max"] == 0.6
    assert seen["at_floor"] == int(np.sum(PF.FROZEN_WB_BETA(q, m1, m5) <= 0)) > 0
    PF.check_applied(PF.FLOORED, seen)
    with pytest.raises(KeyError):
        with PF.generator(PF.FLOORED):
            raise KeyError("inside the swap")
    assert W.wb_beta is PF.FROZEN_WB_BETA
    with pytest.raises(ValueError):
        with PF.generator("W0"):
            pass


def check_applied_catches():
    """A WB panel that went through the replacement, a floored panel that did not, and a beta below the floor."""
    none = {"calls": 0, "orders": 0, "at_floor": 0, "min": None, "max": None}

    def refused(world: str, seen: dict) -> bool:
        try:
            PF.check_applied(world, seen)
        except RuntimeError:
            return True
        return False

    assert refused(PF.BASE, {**none, "calls": 1, "min": 0.0, "max": 0.6})
    assert refused(PF.FLOORED, none)
    assert refused(PF.FLOORED, {**none, "calls": 1, "min": -0.3, "max": 0.6})
    assert not refused(PF.BASE, none) and not refused(PF.FLOORED, {**none, "calls": 1, "min": 0.0, "max": 0.6})


def _flow():
    S_, D_, N = 2, 3, 40
    rng = np.random.default_rng(4)
    eps = np.where(rng.random(S_ * D_ * N) < 0.5, -1.0, 1.0)
    return S_, D_, N, np.full((S_, D_), N), eps, np.exp(rng.normal(3, 1, S_ * D_ * N))


def check_floored_response_direct():
    """The floored mid on stationary days equals a direct sum with the floored betas over [burn-in, day], plus
    the random walk; WB through generator(WB) is bit-identical to the frozen call; and the two worlds consume
    the same draws (paired panels), yet differ."""
    S_, D_, N, Nsd, eps, q = _flow()
    burn = 60
    r0 = np.random.default_rng(7)
    r1, r2, r3 = copy.deepcopy(r0), copy.deepcopy(r0), copy.deepcopy(r0)
    plain = W.semi_response("WB", CELL, eps, q, Nsd, r0, burn=burn)
    with PF.generator(PF.BASE) as seen:
        base = W.semi_response("WB", CELL, eps, q, Nsd, r1, burn=burn)
    PF.check_applied(PF.BASE, seen)
    assert np.array_equal(plain, base)
    with PF.generator(PF.FLOORED) as seen:
        lm = W.semi_response("WB", CELL, eps, q, Nsd, r2, burn=burn)
    PF.check_applied(PF.FLOORED, seen)
    assert seen["calls"] == S_ * D_ and seen["orders"] == S_ * D_ * (N + burn) and seen["at_floor"] > 0
    assert r1.bit_generator.state == r2.bit_generator.state  # the same draws were taken in both worlds
    assert not np.allclose(lm, base)
    theta = 1 / G.mean_q_psi(CELL, 0.5, "lognormal")
    exp, ser = [], []
    for i in range(S_ * D_):
        s, d = divmod(i, D_)
        b = W.burn_index(s * D_ * N, Nsd[s], d, burn, r3)
        ii = np.concatenate([b, np.arange(i * N, (i + 1) * N)])
        beta = np.maximum(0.0, PF.FROZEN_WB_BETA(q[ii], *W.wb_anchors(q[s * D_ * N : (s + 1) * D_ * N])))
        assert beta.min() == 0.0
        exp.append(direct(eps[ii] * q[ii] ** 0.5 * theta, beta))
        ser.append(len(ii))
    ser = np.array(ser)
    sst = np.concatenate([[0], np.cumsum(ser)[:-1]])
    rw = PC.random_walk(sst, ser, 1.0, r3)
    want = np.concatenate([e[burn:] + rw[a + burn : a + n] for e, a, n in zip(exp, sst, ser, strict=True)])
    assert np.allclose(lm, want, rtol=1e-7, atol=1e-7)


# ---- rates, the family, the reproduction check ---------------------------------------------------------------


def _rec(p_pm: float, slope_ok: bool, top_ok: bool, evaluable: bool = True) -> dict:
    """A saved tick-bin record: the three range tests evaluable at p = 0.5; P-M as given."""
    pm = {"evaluable": evaluable, "reason": "reach"}
    if evaluable:
        pm.update(
            p=p_pm,
            p_slope=p_pm,
            p_top=p_pm,
            slope=-0.4,
            top=-0.1,
            beta=[0.8, 0.1, -0.1],
            conditions={PF.CONDITIONS[0]: slope_ok, PF.CONDITIONS[1]: top_ok},
        )
    return {
        "n_stocks": 5,
        "Ns": [1000] * 5,
        "rho": [0.2] * 5,
        "evaluability": {t: {"evaluable": True, "reason": "reach"} for t in ("P-V", "P-R", "P-F")},
        "tests": {t: {"p": 0.5, "conditions": {"c": True}, "range_used": [8, 64]} for t in ("P-V", "P-R", "P-F")},
        "pm": {PF.KEY: pm},
    }


def _study(t1: list, t3: list) -> dict:
    """{tick bin: {panel: record}} from per-panel (p, slope_ok, top_ok) in Q-T1 and Q-T3; Q-T2 not evaluable."""
    n = len(t1)
    return {
        "Q-T1": {i: _rec(*t1[i]) for i in range(n)},
        "Q-T2": {i: _rec(0.5, False, False, evaluable=False) for i in range(n)},
        "Q-T3": {i: _rec(*t3[i]) for i in range(n)},
    }


def check_summarise():
    """One Holm family of 8 per panel: p = 0.006 is rejected (<= 0.05 / 8), p = 0.04 only before Holm; passed
    needs both conditions; each condition is counted whether or not anything is rejected."""
    t1 = [(0.006, True, True), (0.006, True, False), (0.04, True, True), (0.5, False, False)]
    t3 = [(0.5, True, False), (0.5, True, False), (0.5, False, True), (0.5, True, True)]
    s = PF.summarise(_study(t1, t3))
    assert s["panels"] == 4 and s["family_size_mean"] == 8.0 and set(s["by_tick_bin"]) == set(C.FAMILY_TICK_BINS)
    a, b = s["by_tick_bin"]["Q-T1"], s["by_tick_bin"]["Q-T3"]
    assert (a["before_holm"]["count"], a["rejected"]["count"], a["passed"]["count"]) == (3, 2, 1)
    assert (a[PF.CONDITIONS[0]]["count"], a[PF.CONDITIONS[1]]["count"], a["both_conditions"]["count"]) == (3, 2, 2)
    assert (b["before_holm"]["count"], b["rejected"]["count"], b["passed"]["count"]) == (0, 0, 0)
    assert (b[PF.CONDITIONS[0]]["count"], b[PF.CONDITIONS[1]]["count"], b["both_conditions"]["count"]) == (3, 2, 1)
    assert a["p_slope_le_alpha"]["count"] == a["p_top_le_alpha"]["count"] == 3 and b["p_top_le_alpha"]["count"] == 0
    assert a["passed"]["rate"] == 0.25 and np.isclose(a["passed"]["mc_se"], np.sqrt(0.25 * 0.75 / 4))
    assert b["passed"]["mc_se"] == 0.0 and b["passed"]["wilson95"][0] == 0.0 and 0.4 < b["passed"]["wilson95"][1] < 0.6
    assert [x["mean"] for x in a["beta_hat_by_bin"]] == [0.8, 0.1, -0.1] and a["slope"]["mean"] == -0.4
    pp = s["per_panel"]["Q-T1"]
    assert [r["passed"] for r in pp] == [True, False, False, False] and pp[1]["rejected"]
    st = _study(t1, t3)
    del st["Q-T3"][3]  # a panel missing a tick bin is not a panel
    assert PF.summarise(st)["panels"] == 3


def check_wilson():
    assert PF.wilson(0, 0) == [None, None]
    lo, hi = PF.wilson(0, 100)
    assert lo == 0.0 and np.isclose(hi, 0.0370, atol=5e-4)
    lo, hi = PF.wilson(22, 100)
    assert np.isclose(lo, 0.1500, atol=5e-4) and np.isclose(hi, 0.3107, atol=5e-4)


def _wb(k1: int, k3: int, n: int = 100) -> dict:
    hit, miss = (0.001, True, True), (0.5, False, False)
    return _study([hit] * k1 + [miss] * (n - k1), [hit] * k3 + [miss] * (n - k3))


def check_reproduction():
    """Holds at the registered 0.02 and 0.22 and within 2 SE of them; fails outside in either tick bin, and with
    no panel; the saved records are compared number for number."""
    exact = PF.reproduction(_wb(2, 22), None)
    assert exact["ok"] and exact["by_tick_bin"]["Q-T3"]["difference"] == 0.0 and "saved_records" not in exact
    assert np.isclose(exact["by_tick_bin"]["Q-T3"]["bound_2se"], 2 * np.sqrt(0.22 * 0.78 * 0.02))
    assert PF.reproduction(_wb(5, 30), None)["ok"]  # +0.03 (bound 0.040) and +0.08 (bound 0.117)
    assert not PF.reproduction(_wb(7, 22), None)["ok"]  # Q-T1 off by 0.05
    assert not PF.reproduction(_wb(2, 40), None)["ok"]  # Q-T3 off by 0.18
    assert not PF.reproduction(_wb(2, 5), None)["ok"]
    assert not PF.reproduction({tb: {} for tb in C.TICK_BINS}, None)["ok"]
    new, old = _wb(2, 22), _wb(2, 22)
    old["Q-T3"][7]["pm"][PF.KEY]["p_top"] = 0.0011
    old["Q-T1"][3]["pm"]["b5_l32_L256_m50"] = {"evaluable": False}  # another design in the saved chunk is ignored
    sv = PF.reproduction(new, old)["saved_records"]
    assert sv == {"compared": 300, "identical": 299, "different": ["Q-T3 panel 7"]}
    old["Q-T1"][0]["tests"]["P-F"]["p"] = 0.25
    assert PF.reproduction(new, old)["saved_records"]["different"] == ["Q-T1 panel 0", "Q-T3 panel 7"]


# ---- the note --------------------------------------------------------------------------------------------------


def _record() -> dict:
    wb, fl = _wb(2, 22), _wb(0, 1)
    return {
        "generated": "2026-11-27 12:00:00 -0800",
        "git_head": "0" * 40,
        "script_sha256": "1" * 64,
        "settings": {"seed": 20261031, "pm_design": PF.KEY},
        "reproduction": PF.reproduction(wb, wb),
        "results": {PF.BASE: PF.summarise(wb), PF.FLOORED: PF.summarise(fl)},
        "truth_by_size_bin": {
            tb: {
                "stock_days": 96,
                **{
                    w: {"mean_beta_by_bin": [0.6, 0.1, v], "share_beta_le_0_by_bin": [0.0, 0.2, 1.0]}
                    for w, v in ((PF.BASE, -0.3), (PF.FLOORED, 0.0))
                },
            }
            for tb in C.FAMILY_TICK_BINS
        },
    }


def check_note():
    """The note opens with its heading and the post hoc label, carries each world's rates per tick bin, has no em
    or en dash, and labels every bullet as the document does."""
    text = PF.render_note(_record())
    lines = text.splitlines()
    assert lines[0] == PF.HEADING and lines[2].startswith("Post hoc and descriptive.")
    assert "not part of the registered analysis" in lines[2]
    assert "—" not in text and "–" not in text
    assert all(ln.startswith(("- **Measurement", "- **Choice")) for ln in lines if ln.startswith("- "))
    rows = [ln for ln in lines if ln.startswith(f"| {PF.FLOORED} | Q-T3 | 100 |")]
    assert len(rows) == 1 and "| 0.01 (0.010) [0.002, 0.054] |" in rows[0]
    assert any(ln.startswith(f"| {PF.BASE} | Q-T1 | 100 |") and "0.02 (0.014)" in ln for ln in lines)
    assert "300 are equal number for number" in text
    assert f"| {PF.BASE} | Q-T3 | 0.22 (0.041) | 0.22 (0.041) |" in lines
    assert sum(ln.startswith("## ") for ln in lines) == 1  # one section, no further level-2 heading inside it


def check_put_section():
    """Appended once, replaced in place on a second call, and everything outside the section kept byte for byte,
    a later section included."""
    doc = "# Phase 5\n\n- **Measurement.** x\n\n## Planned, not run in Phase 5\n\n- Planned, not run in Phase 5: y\n"
    one = PF.put_section(doc, PF.HEADING + "\n\nfirst\n")
    assert one == doc + "\n" + PF.HEADING + "\n\nfirst\n"
    two = PF.put_section(one, PF.HEADING + "\n\nsecond\n\n")
    assert two == doc + "\n" + PF.HEADING + "\n\nsecond\n" and "first" not in two
    assert PF.put_section(two, PF.HEADING + "\n\nsecond\n") == two
    later = one + "\n## Later\n\nz\n"
    out = PF.put_section(later, PF.HEADING + "\n\nthird\n")
    assert out == doc + "\n" + PF.HEADING + "\n\nthird\n" + "\n## Later\n\nz\n"


def check_settings():
    """The registered study's settings: WB's 100 panels, the chosen P-M design, the registered rates, and the
    registered generator of WB's panel i for both worlds."""
    import phase3d2 as D
    import primary3d as P

    assert PF.N_PANELS == 100 and PF.DESIGN == P.PMParams(3, 16, 128, 50) and PF.KEY == "b3_l16_L128_m50"
    assert PF.REGISTERED == {"Q-T1": 0.02, "Q-T3": 0.22} and PF.FLOOR == 0.0 and W.WB_BETA == (0.6, -0.3)
    assert PF.WORLDS == ("WB", "WB-floor0") and D.SEED == 20261031
    js = PF.jobs(PF.FLOORED, 100)
    assert len(js) == 150 and js[0][1] == "Q-T1" and {j[3] for j in js} == {2}
    assert sorted(j[2] for j in js if j[1] == "Q-T3") == list(range(0, 100, 2))
    assert PF.jobs(PF.BASE, 3)[-1][2:] == (2, 1)


CHECKS = {
    f.__name__: f
    for f in [
        check_floored_beta,
        check_generator_swaps_and_restores,
        check_applied_catches,
        check_floored_response_direct,
        check_summarise,
        check_wilson,
        check_reproduction,
        check_note,
        check_put_section,
        check_settings,
    ]
}


@pytest.mark.parametrize("name", list(CHECKS))
def test_power_pm_floor(name):
    CHECKS[name]()


class Bug(NamedTuple):
    id: str
    func: str
    old: str
    new: str
    caught_by: tuple[str, ...]


BUGS = [
    Bug(
        "no floor",
        "floored_beta",
        "np.maximum(FLOOR, FROZEN_WB_BETA(q, m1, m5, betas))",
        "FROZEN_WB_BETA(q, m1, m5, betas)",
        ("check_floored_beta", "check_generator_swaps_and_restores", "check_floored_response_direct"),
    ),
    Bug(
        "a ceiling at 0 in place of a floor",
        "floored_beta",
        "np.maximum(FLOOR,",
        "np.minimum(FLOOR,",
        ("check_floored_beta", "check_floored_response_direct"),
    ),
    Bug(
        "the floor shifts the whole line (beta + 0.3)",
        "floored_beta",
        "np.maximum(FLOOR, FROZEN_WB_BETA(q, m1, m5, betas))",
        "FROZEN_WB_BETA(q, m1, m5, betas) + 0.3",
        ("check_floored_beta", "check_floored_response_direct"),
    ),
    Bug(
        "the floored world generated with the frozen beta",
        "generator",
        "if world == FLOORED:",
        "if False:",
        ("check_generator_swaps_and_restores", "check_floored_response_direct"),
    ),
    Bug(
        "WB generated with the floor",
        "generator",
        "if world == FLOORED:",
        "if True:",
        ("check_generator_swaps_and_restores", "check_floored_response_direct"),
    ),
    Bug(
        "the frozen beta not put back",
        "generator",
        "    finally:\n        W.wb_beta = FROZEN_WB_BETA",
        "    finally:\n        pass",
        ("check_generator_swaps_and_restores",),
    ),
    Bug(
        "an unapplied floor not noticed",
        "check_applied",
        'if world == FLOORED and (not seen["calls"] or seen["min"] < FLOOR):',
        "if False:",
        ("check_applied_catches",),
    ),
    Bug(
        "passed counted without Holm",
        "summarise",
        '"passed": rate(d["passed"] for d in decs),',
        '"passed": rate(d["raw"] for d in decs),',
        ("check_summarise",),
    ),
    Bug(
        "passed counted without the conditions",
        "summarise",
        '"passed": rate(d["passed"] for d in decs),',
        '"passed": rate(d["rejected"] for d in decs),',
        ("check_summarise",),
    ),
    Bug(
        "the two conditions swapped",
        "summarise",
        "**{c: rate(cond[c]) for c in CONDITIONS},",
        "**{c: rate(cond[k]) for c, k in zip(CONDITIONS, CONDITIONS[::-1])},",
        ("check_summarise",),
    ),
    Bug(
        "the reproduction check always holds",
        "reproduction",
        'ok = bool(r["n"] and abs(r["rate"] - r0) <= 2 * se)',
        "ok = True",
        ("check_reproduction",),
    ),
    Bug(
        "the reproduction check reads the rejection rate before Holm",
        "reproduction",
        'r = s["by_tick_bin"][tb]["passed"]',
        'r = s["by_tick_bin"][tb]["evaluable"]',
        ("check_reproduction",),
    ),
    Bug(
        "saved records compared on P-M's p alone",
        "same_record",
        'return all(new[k] == old[k] for k in SAME_FIELDS) and new["pm"][KEY] == old["pm"].get(KEY)',
        'return new["pm"][KEY]["p"] == old["pm"][KEY]["p"]',
        ("check_reproduction",),
    ),
    Bug(
        "the note's section appended again on a second call",
        "put_section",
        "i = text.find(HEADING)",
        "i = -1",
        ("check_put_section",),
    ),
    Bug(
        "a later section dropped when the note is replaced",
        "put_section",
        'return text[:i] + section + ("" if j < 0 else text[j:])',
        "return text[:i] + section",
        ("check_put_section",),
    ),
]


@pytest.mark.parametrize("bug", BUGS, ids=[b.id for b in BUGS])
def test_planted_bug_is_caught(bug, mutate):
    mutate(PF, bug.func, bug.old, bug.new)
    for name in bug.caught_by:
        with pytest.raises(Exception):  # noqa: B017 (an assertion or a crash both count as caught)
            CHECKS[name]()
