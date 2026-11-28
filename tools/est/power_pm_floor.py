#!/usr/bin/env python3
"""Post hoc: power of the registered P-M test in a world where beta declines with size and is floored at 0.

POST HOC AND DESCRIPTIVE. Not part of the registered analysis, not in the plan registered on OSF, and nothing
here changes a Phase 3d-2, Phase 4 or Phase 5 result. Every price response is synthetic; this is a simulation,
not a test of the paper.

Why. Phase 3d-2's power world for P-M is WB (worlds3d2): on the exploration stocks' real signs, sizes and
timestamps, each order's kernel is (1 + l)^-beta(q) with beta(q) linear in log q, 0.6 at the median log size of
the stock's bottom size quintile and -0.3 at the median of its top quintile, clipped to [-0.3, 0.6]. The authors
of the model under test pointed out (Nov 2026) that this is outside their model: there
beta_hat(a) = beta_m - (a + 1/2) lambda' sigma_l^2 declines with order size and never goes below 0.

Worlds here.
  WB         the frozen world, rerun unchanged (the reproduction check)
  WB-floor0  the same line floored at 0: beta(q) = max(0, wb_beta(q)). Same beta at small sizes (0.6 at and
             below the bottom-quintile anchor), same slope in log q, 0 from two thirds of the way between the two
             anchors upward

Everything else is the frozen machinery, imported and never modified: the exploration stocks and the panel
construction (worlds3d2.tick_bin_flows), the tests and their settings (phase3d2.run_tick_bin, B = 200, P-M
design b3_l16_L128_m50), the one Holm family of the four tests in Q-T1 and Q-T3 (analyse3d2.family), 100 panels.

How the floor enters. worlds3d2.semi_response looks wb_beta up in its module at call time. For the duration of
one panel's generation, worlds3d2.wb_beta is replaced by a function that calls the frozen wb_beta and takes the
maximum with 0, and is then restored (generator). WB runs with nothing replaced. The replacement is checked per
panel (it was called, and no beta below 0 was produced).

Paired panels. Both worlds use phase3d2.panel_rng("WB", tick bin, i), the registered study's generator for WB's
panel i. wb_beta draws nothing, so panel i of the two worlds has the same resampled stocks, burn-in stretches,
random walk and bootstrap draws; only the kernel differs. The WB rerun therefore repeats the registered WB panels
and is compared with the saved chunks record by record where they are on disk.

Steps (each resumes from the chunks already saved under ~/CODE/itch-data/power_pm_floor/):
  repro    WB, then the reproduction check against the registered rates 0.02 (Q-T1) and 0.22 (Q-T3)
  floor    WB-floor0; refuses to start unless the reproduction check holds
  analyse  rates per tick bin with Monte Carlo standard errors; writes data/phase5/power_pm_floor.json and the
           note in docs/phase5_secondary.md (only when both worlds are complete and the check holds)
  note     re-inserts the note from the saved JSON (phase5.py render rewrites the document without it)
  all      repro, floor, analyse in order

    uv run --group analysis python tools/est/power_pm_floor.py all [--workers 3] [--panels N]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from contextlib import contextmanager
from pathlib import Path

import numpy as np

import analyse3d2 as A
import explore as E
import phase3d2 as D
import prereg3d as C
import primary3d as P
import worlds3d2 as W

REPO = Path(__file__).resolve().parents[2]
JSON_OUT = REPO / "data" / "phase5" / "power_pm_floor.json"
DOC = REPO / "docs" / "phase5_secondary.md"
HEADING = "## P-M power with beta floored at 0 (post hoc, after author correction)"
OUT = Path(os.environ.get("POWER_PM_FLOOR_OUT", E.data_dir() / "power_pm_floor"))  # chunks; override for smoke runs
LABEL = "POST HOC AND DESCRIPTIVE. Not part of the registered analysis."

BASE, FLOORED = "WB", "WB-floor0"
WORLDS = (BASE, FLOORED)
FLOOR = 0.0
N_PANELS = D.N_STUDY[BASE]  # 100, as the registered study's WB
DESIGN = D.DEFAULT_PM  # b3_l16_L128_m50: the design the rule chose in Phase 3d-2 and the frozen Phase 4 design
KEY = W.design_key(DESIGN)
REGISTERED = {"Q-T1": 0.02, "Q-T3": 0.22}  # WB's P-M after Holm, docs/phase3d2_report.md and the paper's Section 5
CONDITIONS = ("slope_declines_with_log_q", "top_bin_upper_below_0")
FROZEN_WB_BETA = W.wb_beta
DEFINITIONS = {
    BASE: "frozen worlds3d2 WB: beta(q) linear in log q from 0.6 (median log size of the stock's bottom size "
    "quintile) to -0.3 (median of its top quintile), clipped to [-0.3, 0.6]",
    FLOORED: "max(0, WB's beta(q)): 0.6 at and below the bottom-quintile anchor, the same slope in log q, 0 from "
    "two thirds of the way between the two anchors upward",
}


# ---- the floored world -----------------------------------------------------------------------------------------


def floored_beta(q: np.ndarray, m1: float, m5: float, betas=W.WB_BETA) -> np.ndarray:
    """The frozen WB beta(q), floored at FLOOR."""
    return np.maximum(FLOOR, FROZEN_WB_BETA(q, m1, m5, betas))


@contextmanager
def generator(world: str):
    """The frozen generator for `world`. WB: nothing is replaced. WB-floor0: worlds3d2.wb_beta is floored_beta for
    the duration and the frozen function is put back on exit, whatever happens. Yields what the replacement saw
    (calls, orders, orders at the floor, smallest and largest beta); all zero or None in WB."""
    if world not in WORLDS:
        raise ValueError(f"unknown world {world!r}")
    if W.wb_beta is not FROZEN_WB_BETA:
        raise RuntimeError("worlds3d2.wb_beta is already replaced")
    seen = {"calls": 0, "orders": 0, "at_floor": 0, "min": None, "max": None}
    if world == FLOORED:

        def beta(q, m1, m5, betas=W.WB_BETA):
            b = floored_beta(q, m1, m5, betas)
            seen["calls"] += 1
            seen["orders"] += len(b)
            seen["at_floor"] += int(np.sum(b == FLOOR))
            seen["min"] = float(b.min()) if seen["min"] is None else min(seen["min"], float(b.min()))
            seen["max"] = float(b.max()) if seen["max"] is None else max(seen["max"], float(b.max()))
            return b

        W.wb_beta = beta
    try:
        yield seen
    finally:
        W.wb_beta = FROZEN_WB_BETA


def check_applied(world: str, seen: dict) -> None:
    """The setting the generator actually used: the floor in WB-floor0 (called, nothing below it), nothing in WB."""
    if world == BASE and seen["calls"]:
        raise RuntimeError("WB ran through the replaced wb_beta")
    if world == FLOORED and (not seen["calls"] or seen["min"] < FLOOR):
        raise RuntimeError(f"the floor was not applied: {seen}")


# ---- jobs (chunks of phase3d2.CHUNK_PANELS panels of one world and tick bin) -----------------------------------


def chunk_path(world: str, tb: str, start: int) -> Path:
    return OUT / "study" / f"{world}_{tb}_{start:03d}.json"


def job(args) -> str:
    """As phase3d2.study_job, for one of WORLDS at the one design, with the registered WB generator per panel."""
    world, tb, start, count = args
    path = chunk_path(world, tb, start)
    if path.exists():
        return str(path)
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    recs = []
    for i in range(start, start + count):
        rng = D.panel_rng(BASE, tb, i)
        tg = time.time()
        with generator(world) as seen:
            flows = W.tick_bin_flows(BASE, tb, rng)
        check_applied(world, seen)
        gen_s = time.time() - tg
        tm: dict = {}
        r = D.run_tick_bin(flows, tb, rng, [DESIGN], log_time=tm)
        r.update(panel=i, world=world, floor_seen=seen, seconds={"generate": gen_s, **tm})
        recs.append(r)
        del flows
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(recs))
    tmp.rename(path)
    return str(path)


def jobs(world: str, n: int) -> list:
    js = [(world, tb, s, min(D.CHUNK_PANELS, n - s)) for tb in C.TICK_BINS for s in range(0, n, D.CHUNK_PANELS)]
    return sorted(js, key=lambda j: j[1] != "Q-T1")  # the largest tick bin first


def run_world(world: str, n: int, workers: int) -> None:
    print(f"{world}: {n} panels", flush=True)
    D.run_jobs(job, jobs(world, n), workers, lambda j: chunk_path(*j[:3]).exists())


# ---- analysis ---------------------------------------------------------------------------------------------------


def load(world: str, out: Path | None = None) -> dict:
    """{tick bin: {panel: record}} from the saved chunks."""
    st: dict = {tb: {} for tb in C.TICK_BINS}
    for tb in C.TICK_BINS:
        for f in sorted(((out or OUT) / "study").glob(f"{world}_{tb}_*.json")):
            for r in json.loads(f.read_text()):
                st[tb][r["panel"]] = r
    return st


def common(st: dict) -> list[int]:
    return sorted(set.intersection(*(set(st[tb]) for tb in C.TICK_BINS)))


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list:
    """Wilson 95 % interval of a rate (the MC SE sqrt(r (1 - r) / n) is 0 at r = 0 or 1)."""
    if not n:
        return [None, None]
    p = k / n
    mid, half = p + z * z / (2 * n), z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    lo, hi = float((mid - half) / (1 + z * z / n)), float((mid + half) / (1 + z * z / n))
    return [0.0 if k == 0 else max(0.0, lo), 1.0 if k == n else min(1.0, hi)]  # exact at the ends


def rate(x) -> dict:
    """Share of panels, with analyse3d2's MC SE sqrt(r (1 - r) / n) and a Wilson 95 % interval."""
    x = [bool(v) for v in x]
    r, se, n = A.rate(x)
    return {"rate": r, "mc_se": se, "count": int(sum(x)), "n": n, "wilson95": wilson(int(sum(x)), n)}


def mean_sd(v) -> dict | None:
    x = np.array([np.nan if a is None else a for a in v], dtype=float)
    x = x[np.isfinite(x)]
    if not len(x):
        return None
    return {"mean": float(x.mean()), "sd": float(x.std(ddof=1)) if len(x) > 1 else None, "n": int(len(x))}


def summarise(st: dict) -> dict:
    """P-M per family tick bin over the panels present in every tick bin. One Holm family per panel
    (analyse3d2.family: the evaluable pairs of the four tests in Q-T1 and Q-T3, family-wise 0.05).
      before_holm      evaluable and p <= 0.05 (p = max(p_slope, p_top))
      rejected         Holm rejects the pair
      passed           Holm rejects AND both registered conditions hold (the report's and the paper's rate)
      each condition   the registered sub-condition holds (the upper bound of its interval is below 0), whether
                       or not anything is rejected; a pair that is not evaluable counts as not holding
      p_slope, p_top   the one-sided p-value (below 0) is at most 0.05. A p-value is the largest of the three
                       methods'; a condition reads the upper bound of the widest of the three methods' 90 %
                       intervals (primary3d.p_value, interval), so the two need not agree"""
    pan = common(st)
    fams = [A.family({tb: st[tb][i] for tb in C.TICK_BINS}, KEY) for i in pan]
    out = {
        "panels": len(pan),
        "family_size_mean": float(np.mean([f["family_size"] for f in fams])) if fams else None,
        "by_tick_bin": {},
        "per_panel": {},
    }
    for tb in C.FAMILY_TICK_BINS:
        decs = [f["decisions"][("P-M", tb)] for f in fams]
        pm = [st[tb][i]["pm"][KEY] for i in pan]
        cond = {c: [bool(r["evaluable"] and r["conditions"][c]) for r in pm] for c in CONDITIONS}
        nb = DESIGN.n_bins
        beta = [r.get("beta") if r["evaluable"] and r.get("beta") else [None] * nb for r in pm]
        out["by_tick_bin"][tb] = {
            "evaluable": rate(d["evaluable"] for d in decs),
            "before_holm": rate(d["raw"] for d in decs),
            "rejected": rate(d["rejected"] for d in decs),
            "passed": rate(d["passed"] for d in decs),
            **{c: rate(cond[c]) for c in CONDITIONS},
            "both_conditions": rate(a and b for a, b in zip(*(cond[c] for c in CONDITIONS), strict=True)),
            **{f"{k}_le_alpha": rate(r["evaluable"] and r[k] <= A.ALPHA for r in pm) for k in ("p_slope", "p_top")},
            "beta_hat_by_bin": [mean_sd([b[k] for b in beta]) for k in range(nb)],
            "slope": mean_sd([r.get("slope") for r in pm]),
            "top": mean_sd([r.get("top") for r in pm]),
        }
        out["per_panel"][tb] = [
            {
                "panel": i,
                "evaluable": r["evaluable"],
                "p": r.get("p"),
                "p_slope": r.get("p_slope"),
                "p_top": r.get("p_top"),
                "conditions": r.get("conditions"),
                "beta_hat": r.get("beta"),
                "slope": r.get("slope"),
                "top": r.get("top"),
                "rejected": d["rejected"],
                "passed": d["passed"],
            }
            for i, r, d in zip(pan, pm, decs, strict=True)
        ]
    return out


SAME_FIELDS = ("n_stocks", "Ns", "rho", "evaluability", "tests")


def same_record(new: dict, old: dict) -> bool:
    """Every saved number of the panel's tick bin equal (JSON floats): the three range tests and P-M at KEY."""
    return all(new[k] == old[k] for k in SAME_FIELDS) and new["pm"][KEY] == old["pm"].get(KEY)


def reproduction(st: dict, saved: dict | None, n_ref: int = N_PANELS) -> dict:
    """The WB rerun against the registered rates. Within Monte Carlo error: |rate - registered| <= 2 SE, SE that
    of the difference of two independent rates at the registered value, sqrt(r0 (1 - r0) (1 / n + 1 / n_ref))
    (CHOICE: the SE at the registered rate, so the bound is not 0 when the rerun's rate is 0). `saved` is the
    registered study's WB chunks ({tick bin: {panel: record}}) when on disk: the same generator and the same
    draws, so every record should be equal; the count is reported beside the rates."""
    s = summarise(st)
    out = {"panels": s["panels"], "by_tick_bin": {}, "ok": s["panels"] > 0}
    for tb, r0 in REGISTERED.items():
        r = s["by_tick_bin"][tb]["passed"]
        se = float(np.sqrt(r0 * (1 - r0) * (1 / max(r["n"], 1) + 1 / n_ref)))
        ok = bool(r["n"] and abs(r["rate"] - r0) <= 2 * se)
        out["by_tick_bin"][tb] = {
            "registered": r0,
            "rerun": r["rate"],
            "mc_se": r["mc_se"],
            "difference": r["rate"] - r0 if r["n"] else None,
            "bound_2se": 2 * se,
            "within_mc_error": ok,
        }
        out["ok"] &= ok
    if saved is not None:
        pairs = [(tb, i) for tb in C.TICK_BINS for i in sorted(st[tb]) if i in saved[tb]]
        diff = [f"{tb} panel {i}" for tb, i in pairs if not same_record(st[tb][i], saved[tb][i])]
        out["saved_records"] = {"compared": len(pairs), "identical": len(pairs) - len(diff), "different": diff}
    return out


def truth_by_bin() -> dict:
    """What the two worlds put in the estimator's size bins, on the exploration flow itself (every exploration
    stock once, no resampling, no response): per tick bin, over the stock-days whose realised bin count is the
    design's (tie_bins on the R2-clipped sizes, as pm_moments; the reach rule is not applied), the mean over
    stock-days of the bin's mean per-order beta, and the share of its orders with beta at or below 0."""
    out = {}
    for tb in C.FAMILY_TICK_BINS:
        acc: dict = {w: [] for w in WORLDS}
        low: dict = {w: [] for w in WORLDS}
        n_sd = 0
        for cell in W.cells_of(tb):
            fc = W.flow_cache(cell)
            lengths = fc["Nsd"].ravel().astype(np.int64)
            starts = np.concatenate([[0], np.cumsum(lengths)[:-1]])
            qc = P.r2_clip(fc["q"], lengths, W.N_DAYS)
            per = fc["Nsd"].sum(axis=1)
            s0 = np.concatenate([[0], np.cumsum(per)[:-1]])
            for s in range(len(per)):
                qs = fc["q"][s0[s] : s0[s] + per[s]]
                m1, m5 = W.wb_anchors(qs)
                for d in range(W.N_DAYS):
                    i = s * W.N_DAYS + d
                    sl = slice(starts[i], starts[i] + lengths[i])
                    b, upper = P.tie_bins(qc[sl], DESIGN.n_bins, DESIGN.min_runs_per_bin)
                    if len(upper) != DESIGN.n_bins - 1:
                        continue
                    n_sd += 1
                    cnt = np.bincount(b, minlength=DESIGN.n_bins)
                    for w, fn in ((BASE, FROZEN_WB_BETA), (FLOORED, floored_beta)):
                        beta = fn(fc["q"][sl], m1, m5)
                        acc[w].append(np.bincount(b, beta, minlength=DESIGN.n_bins) / cnt)
                        low[w].append(np.bincount(b, beta <= 0, minlength=DESIGN.n_bins) / cnt)
        out[tb] = {
            "stock_days": n_sd,
            **{
                w: {
                    "mean_beta_by_bin": np.mean(acc[w], axis=0).tolist(),
                    "share_beta_le_0_by_bin": np.mean(low[w], axis=0).tolist(),
                }
                for w in WORLDS
            },
        }
    return out


def saved_wb() -> dict | None:
    """The registered study's WB chunks (phase3d2's output directory), read only; None when not on disk."""
    st = load(BASE, D.OUT)
    return st if any(st.values()) else None


def git_head() -> str:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True)
    return r.stdout.strip() or "unknown"


def analyse(with_truth: bool = True) -> dict:
    st = {w: load(w) for w in WORLDS}
    rec = {
        "label": LABEL,
        "what": "Power of the registered P-M test on real exploration flow with synthetic responses, in a world "
        "where beta declines with log size and is floored at 0, beside the registered world WB rerun.",
        "why": "The authors of the model under test pointed out (Nov 2026) that WB, where beta falls to -0.3 for "
        "the largest orders, is outside their model: beta_hat(a) = beta_m - (a + 1/2) lambda' sigma_l^2 declines "
        "with order size and never goes below 0.",
        "generated": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "git_head": git_head(),
        "script": "tools/est/power_pm_floor.py",
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "settings": {
            "seed": D.SEED,
            "panel_generator": "phase3d2.panel_rng('WB', tick bin, i) in both worlds (paired panels)",
            "panels_planned": N_PANELS,
            "pm_design": KEY,
            "n_boot": C.N_BOOT,
            "family": "the four primary tests in Q-T1 and Q-T3 (up to 8 pairs), Holm at family-wise 0.05",
            "floor": FLOOR,
            "wb_anchors_beta": list(W.WB_BETA),
        },
        "worlds": DEFINITIONS,
        "conditions": {
            CONDITIONS[0]: "beta-hat declines across the size bins: the upper bound of the slope's interval is below 0",
            CONDITIONS[1]: "the upper bound of the top size bin's beta-hat is below 0",
        },
        "reproduction": reproduction(st[BASE], saved_wb()),
        "results": {w: summarise(st[w]) for w in WORLDS},
    }
    if with_truth:
        rec["truth_by_size_bin"] = truth_by_bin()
    rec["complete"] = bool(rec["reproduction"]["ok"] and all(rec["results"][w]["panels"] == N_PANELS for w in WORLDS))
    return rec


# ---- the note -----------------------------------------------------------------------------------------------------


def _r(x: dict) -> str:
    return f"{x['rate']:.2f} ({x['mc_se']:.3f})"


def _w(x: dict) -> str:
    return f"[{x['wilson95'][0]:.3f}, {x['wilson95'][1]:.3f}]"


def _ms(x: dict | None) -> str:
    return "n/a" if x is None else f"{x['mean']:+.2f} ({x['sd']:.2f})"


def render_note(rec: dict) -> str:
    rp, res = rec["reproduction"], rec["results"]
    L = [
        HEADING,
        "",
        "Post hoc and descriptive. This section is not part of the registered analysis, was not in the plan "
        "registered on OSF, and changes no Phase 3d-2, Phase 4 or Phase 5 result. It is a simulation: real "
        "exploration-stock signs, sizes and timestamps with synthetic price responses of known truth. It is not a "
        "test of the paper. It is written by `tools/est/power_pm_floor.py`, not by `tools/est/phase5.py`; "
        "`phase5.py render` rewrites this file without it and `power_pm_floor.py note` puts it back. The words "
        '"rejection" and "Holm" in this section refer to the simulated panels\' own family of eight tests, not to '
        "a decision on the real data.",
        "",
        "- **Measurement. Why this was run.** The power world for P-M in Phase 3d-2 (WB, `tools/est/worlds3d2.py`) "
        "sets each order's decay exponent beta(q) linear in log size, 0.6 at the median log size of the stock's "
        "bottom size quintile and -0.3 at the median of its top quintile, clipped to [-0.3, 0.6]. In Nov 2026 the "
        "authors of the model under test pointed out that this world is outside their model: "
        "beta_hat(a) = beta_m - (a + 1/2) lambda' sigma_l^2 declines with order size and never goes below 0.",
        "- **Choice: Floored world.** WB-floor0 is beta(q) = max(0, WB's beta(q)): the same 0.6 at small sizes, the "
        "same slope in log size, and 0 from two thirds of the way between the two anchors upward. Nothing else "
        "changes: the exploration stocks, the panel construction, 100 panels, B = 200, the P-M design "
        f"{rec['settings']['pm_design']}, the four tests in Q-T1 and Q-T3 as one Holm family at family-wise 0.05. "
        "No frozen file is modified; the floor is applied by replacing `worlds3d2.wb_beta` for the duration of "
        "one panel's generation, and each panel checks that it was applied.",
        "- **Choice: Paired panels.** Both worlds use the registered generator of WB's panel i (seed "
        f"{rec['settings']['seed']}), so panel i has the same resampled stocks, burn-in stretches, random walk and "
        "bootstrap draws in both; only the kernel differs.",
        "- **Choice: What is reported.** Rates are shares of the panels, with Monte Carlo standard error "
        "sqrt(r (1 - r) / n) in brackets (0 when the rate is 0 or 1, so a Wilson 95 % interval is given beside the "
        "main rate). A condition's rate counts the panels in which the registered sub-condition holds, whether or "
        "not anything is rejected.",
    ]
    by = rp["by_tick_bin"]
    sv = rp.get("saved_records")
    L.append(
        "- **Measurement. Reproduction of the registered world.** WB rerun with this script, "
        f"{rp['panels']} panels: P-M after Holm with both conditions "
        + "; ".join(
            f"{tb} {by[tb]['rerun']:.2f} ({by[tb]['mc_se']:.3f}) against the registered {by[tb]['registered']:.2f} "
            f"(difference {by[tb]['difference']:+.2f}, bound 2 SE = {by[tb]['bound_2se']:.3f})"
            for tb in by
        )
        + (
            f". Of {sv['compared']} saved panel records of the registered study (three tick bins), "
            f"{sv['identical']} are equal number for number to the rerun's."
            if sv
            else ". The registered study's saved chunks were not on disk, so no record-by-record comparison was made."
        )
    )
    L += [
        "",
        "Rates over the panels, MC SE in brackets. Rejection after Holm with both conditions is the rate the "
        "Phase 3d-2 report and the paper give for WB.",
        "",
        "| world | tick bin | panels | before Holm | rejection after Holm | after Holm, both conditions "
        "(Wilson 95 %) | beta-hat declines across size bins | top bin upper bound below 0 | both conditions |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for w in WORLDS:
        for tb, r in res[w]["by_tick_bin"].items():
            L.append(
                f"| {w} | {tb} | {res[w]['panels']} | {_r(r['before_holm'])} | {_r(r['rejected'])} | "
                f"{_r(r['passed'])} {_w(r['passed'])} | {_r(r[CONDITIONS[0]])} | {_r(r[CONDITIONS[1]])} | "
                f"{_r(r['both_conditions'])} |"
            )
    L += [
        "",
        "P-M's test value is the larger of two one-sided values (slope below 0, top bin below 0), each the largest "
        "of three methods'. A condition instead reads the upper bound of the widest of the three methods' 90 % "
        "intervals, so the two need not agree. Share of the panels in which each one-sided value is at most 0.05:",
        "",
        "| world | tick bin | slope, one-sided test at 0.05 | top bin, one-sided test at 0.05 |",
        "|---|---|---|---|",
    ]
    for w in WORLDS:
        for tb, r in res[w]["by_tick_bin"].items():
            L.append(f"| {w} | {tb} | {_r(r['p_slope_le_alpha'])} | {_r(r['p_top_le_alpha'])} |")
    L += [
        "",
        "Mean over the panels (SD over the panels in brackets) of the estimates the two conditions are read from.",
        "",
        "| world | tick bin | beta-hat, bottom size bin | middle | top | slope of beta-hat in log size |",
        "|---|---|---|---|---|---|",
    ]
    for w in WORLDS:
        for tb, r in res[w]["by_tick_bin"].items():
            L.append(f"| {w} | {tb} | " + " | ".join(_ms(b) for b in r["beta_hat_by_bin"]) + f" | {_ms(r['slope'])} |")
    tr = rec.get("truth_by_size_bin")
    if tr:
        L += [
            "",
            "The truth each world puts in the estimator's three size bins, on the exploration flow itself (every "
            "exploration stock once, stock-days with three realised bins): mean per-order beta, and in brackets the "
            "share of the bin's orders with beta at or below 0.",
            "",
            "| world | tick bin | stock-days | true beta, bottom size bin | middle | top |",
            "|---|---|---|---|---|---|",
        ]
        for w in WORLDS:
            for tb, t in tr.items():
                cells = [
                    f"{m:+.2f} ({s:.2f})"
                    for m, s in zip(t[w]["mean_beta_by_bin"], t[w]["share_beta_le_0_by_bin"], strict=True)
                ]
                L.append(f"| {w} | {tb} | {t['stock_days']} | " + " | ".join(cells) + " |")
    L += [
        "",
        "- **Measurement. Reading the floored world.** In WB-floor0 the largest orders' true beta is 0, so the "
        "second registered condition (top bin upper bound below 0) is false in truth there: the rate at which it "
        "holds is an error rate, and a rejection with both conditions is a false one on that condition. The first "
        "condition (beta-hat declines across the size bins) is true in both worlds. `worlds3d2.BY_CONSTRUCTION` "
        "records the same point for the Paper II preset, which also clips beta at 0.",
        f"- **Measurement. Where the numbers are.** `data/phase5/power_pm_floor.json` (per-panel values included), "
        f"generated {rec['generated']} at git HEAD {rec['git_head']} with `tools/est/power_pm_floor.py` "
        f"(SHA-256 {rec['script_sha256']}).",
    ]
    text = "\n".join(L) + "\n"
    if "—" in text or "–" in text:
        raise ValueError("an em or en dash in the note")
    return text


def put_section(text: str, section: str) -> str:
    """`text` with the note as its section HEADING: replaced in place when present (up to the next level-2
    heading or the end), appended otherwise. Everything outside the section is kept byte for byte."""
    section = section.rstrip("\n") + "\n"
    i = text.find(HEADING)
    if i < 0:
        return text.rstrip("\n") + "\n\n" + section
    j = text.find("\n## ", i + len(HEADING))
    return text[:i] + section + ("" if j < 0 else text[j:])


def write(rec: dict) -> None:
    """The JSON first (the note can be re-inserted from it alone), then the note. Complete runs only."""
    if not rec["complete"]:
        raise SystemExit("not written: the reproduction check failed or a world is short of its panels")
    JSON_OUT.write_text(json.dumps(rec, indent=1) + "\n")
    DOC.write_text(put_section(DOC.read_text(), render_note(rec)))
    print(f"wrote {JSON_OUT} and the note in {DOC}", flush=True)


def show(rec: dict) -> None:
    rp = rec["reproduction"]
    print(f"reproduction ({rp['panels']} panels): " + ("holds" if rp["ok"] else "DOES NOT HOLD"), flush=True)
    for tb, r in rp["by_tick_bin"].items():
        print(f"  {tb}: rerun {r['rerun']:.3f} against registered {r['registered']:.2f}, bound {r['bound_2se']:.3f}")
    if "saved_records" in rp:
        sv = rp["saved_records"]
        print(f"  saved records compared {sv['compared']}, identical {sv['identical']}, different {sv['different']}")
    for w in WORLDS:
        for tb, r in rec["results"][w]["by_tick_bin"].items():
            print(
                f"{w} {tb} ({rec['results'][w]['panels']} panels): before Holm {_r(r['before_holm'])}, rejected "
                f"{_r(r['rejected'])}, passed {_r(r['passed'])}, slope condition {_r(r[CONDITIONS[0]])}, top "
                f"condition {_r(r[CONDITIONS[1]])}",
                flush=True,
            )


def gate() -> None:
    rp = reproduction(load(BASE), saved_wb())
    if not rp["ok"]:
        print(json.dumps(rp, indent=1), flush=True)
        raise SystemExit("the WB rerun does not reproduce the registered rates within Monte Carlo error; stopping")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["repro", "floor", "analyse", "note", "all"])
    ap.add_argument("--panels", type=int, default=None, help="fewer panels (a smoke run; nothing is written)")
    ap.add_argument("--workers", type=int, default=min(3, os.cpu_count() or 1))
    a = ap.parse_args(argv)
    if a.workers > 3:
        raise SystemExit("at most 3 workers")
    if a.step == "note":
        DOC.write_text(put_section(DOC.read_text(), render_note(json.loads(JSON_OUT.read_text()))))
        return 0
    if DESIGN != P.PMParams(3, 16, 128, 50):
        raise SystemExit("the P-M design is not b3_l16_L128_m50")
    lock = D.acquire_lock(OUT)  # noqa: F841 (held until the process ends)
    n = N_PANELS if a.panels is None else min(a.panels, N_PANELS)
    t0 = time.time()
    if a.step in ("repro", "all"):
        run_world(BASE, n, a.workers)
    if a.step in ("repro", "floor", "all"):
        gate()
    if a.step in ("floor", "all"):
        run_world(FLOORED, n, a.workers)
    if a.step in ("analyse", "all"):
        rec = analyse()
        show(rec)
        (OUT / "report").mkdir(parents=True, exist_ok=True)
        (OUT / "report" / "power_pm_floor.json").write_text(json.dumps(rec, indent=1) + "\n")
        if rec["complete"]:
            write(rec)
        else:
            print("incomplete or failed check: nothing written in the repository", flush=True)
    print(f"{a.step}: {time.time() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
