"""G-B4 (v5b6_g1.md §4.4), offline: the calibration's factors, null and controls on planted T rows."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def cg():
    keep = list(sys.path)
    spec = importlib.util.spec_from_file_location("calib_g1", ROOT / "analysis" / "g1" / "calib_g1.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.INNER = 300
    yield m
    sys.path[:] = keep


def t_rows(cg, noise: float = 2.0) -> dict:
    rng = np.random.default_rng(9)
    rows = {}
    for c in cg.rg.CELLS8:
        for s in cg.rg.s2.SEEDS_T:
            base = {"ttc3": 40.0 + (s % 13), "b451": 30.0 + (s % 7), "all_delay": 200.0 + (s % 17)}
            for a in ("p333", "3E-L", "PR_l1_b3_c2", "V0c0", "M5c0"):
                rows[f"{c}|{s}|{a}"] = {k: v + rng.normal(0, noise) for k, v in base.items()}
    return rows


def test_factors_put_the_lowest_statistic_on_its_target(cg):
    rows = t_rows(cg)
    seeds = list(cg.rg.s2.SEEDS_T)
    opps = [cg.arrays(rows, seeds, [o]) for o in ("p333", "3E-L")]
    X0 = cg.arrays(rows, seeds, ["PR_l1_b3_c2"])
    for k, t in cg.TARGET.items():
        f = cg.factor(X0, opps, k, t)
        got = min(cg.stat(cg.scaled(X0, {kk: f if kk == k else 1.0 for kk in cg.KEYS}), Y, k) for Y in opps)
        assert got == pytest.approx(t, abs=1e-6)


def test_spread_is_each_learners_median_over_the_mean():
    spec = importlib.util.spec_from_file_location("calib_g1b", ROOT / "analysis" / "g1" / "calib_g1.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    rows = [{"name": f"nominal|{s}|M5c{i}", "ttc3": 10.0 * (i + 1), "all_delay": 100.0} for i in range(5) for s in range(3)]
    rows += [{"name": f"surge|1|M5c0", "ttc3": 1e6, "all_delay": 1e6}]
    sp = m.spread(rows)
    assert sp["ttc3"] == pytest.approx([1 / 3, 2 / 3, 1.0, 4 / 3, 5 / 3]) and sp["all_delay"] == pytest.approx([1.0] * 5)


def test_null_rarely_passes_and_the_planted_controls_pass(cg):
    rows = t_rows(cg)
    sp = {"ttc3": [0.95, 0.98, 1.0, 1.02, 1.05], "all_delay": [0.999, 1.0, 1.0, 1.0, 1.001]}
    res = cg.calibrate(rows, list(cg.rg.s2.SEEDS_T), ["p333", "3E-L"], "PR_l1_b3_c2", sp, w=1, outer=30)
    assert res["null_pass"] <= 0.1 and res["null_void"] <= 0.1
    assert res["pr_control"] >= 0.8
    assert 0.0 <= res["pt_power"] <= 1.0 and set(res["ok"]) == {"null", "void", "pr_control"}
