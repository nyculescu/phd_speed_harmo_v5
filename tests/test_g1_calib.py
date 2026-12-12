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


def test_spread_is_each_learners_paired_difference_from_the_five(cg):
    """Scenario s adds 100 s to every learner: the five's mean is 30 + 100 s, its median 130."""
    rows = [{"name": f"nominal|{s}|M5c{i}", "ttc3": 10.0 * (i + 1) + 100.0 * s, "all_delay": 100.0 + s} for i in range(5) for s in range(3)]
    rows += [{"name": "surge|1|M5c0", "ttc3": 1e6, "all_delay": 1e6}, {"name": "nominal|9|M5c0", "ttc3": 1e6, "all_delay": 1e6}]
    sp = cg.spread(rows)
    assert sp["ttc3"] == pytest.approx([1 + d / 130 for d in (-20, -10, 0, 10, 20)]) and sp["all_delay"] == pytest.approx([1.0] * 5)


def test_null_rarely_passes_and_the_planted_controls_pass(cg):
    rows = t_rows(cg)
    sp = {"ttc3": [0.95, 0.98, 1.0, 1.02, 1.05], "all_delay": [0.999, 1.0, 1.0, 1.0, 1.001]}
    res = cg.calibrate(rows, list(cg.rg.s2.SEEDS_T), ["p333", "3E-L"], "PR_l1_b3_c2", sp, w=1, outer=30)
    assert res["null_pass"] <= 0.1 and res["null_void"] <= 0.1
    assert res["pr_control"] >= 0.8
    assert 0.0 <= res["pt_power"] <= 1.0 and set(res["ok"]) == {"null", "void", "pr_control"}


def test_the_setup_splits_the_candidates_by_the_equal_delay_rule(cg, tmp_path):
    """Planted on T: lr400_16_1 and O2 are 3 % slower than f08 in every run, 3ex2 0.5 % slower, every other arm equal. A run of T's
    is lost, and one of block R's, which is not on T."""
    import json
    s2, slow = cg.rg.s2, {"lr400_16_1": 3.0, "3ex2": 0.5, "O2": 3.0}

    def lines(arms) -> str:
        return "".join(json.dumps({"name": f"{c}|{s}|{a}", "all_delay": (200.0 + s % 17) * (1.0 + slow.get(a, 0.0) / 100.0)}) + "\n"
                       for c in cg.rg.CELLS8 for s in s2.SEEDS_T for a in arms)
    for d, f, txt, dr, lost in (("main", "s2.jsonl", lines(s2.O1), "drops.json", [f"R|{cg.rg.CELLS8[0]}|0.25|4500|7528950"]),
                                ("picks", "picks.jsonl", lines(("O1L~clock", "O2")), "drops_picks.json", []),
                                ("pr", "pr.jsonl", "", "drops_pr.json", []), ("t", "t.jsonl", "", "drops_t.json", [f"{cg.rg.CELLS8[2]}|7528103|V0c0"])):
        (tmp_path / d).mkdir()
        (tmp_path / d / f).write_text(txt)
        (tmp_path / d / dr).write_text(json.dumps({"failed_once": [], "lost": lost}))
    g = {"pr_pick": "PR_l0_b3_c3", "o1l": "L400_16_1", "o1l_clock": True, "o2_clock": False}
    st = cg.make_setup(g, tmp_path / "t", tmp_path / "pr", tmp_path / "main", tmp_path / "picks")
    assert st["slower"] == ["O2", "lr400_16_1"] and st["on_g"] == {"O1L~clock": "O1L", "O2": "O2"} and st["pr_pick"] == "PR_l0_b3_c3"
    assert st["deciding"][0] == "p333" and len(st["deciding"]) == 29 - 2 and {"3ex2", "O1L~clock"} <= set(st["deciding"])
    assert not {"nc", "na", "O2", "lr400_16_1"} & set(st["deciding"])
    assert st["lost"] == [f"{cg.rg.CELLS8[2]}|7528103|V0c0"] and 7_528_103 not in st["kept"] and len(st["kept"]) == 39
    assert st["equal_delay"]["3ex2"]["e"] == pytest.approx(0.5) and st["equal_delay"]["O2"]["lo"] > 0
    assert st["t_rows"] == [str(tmp_path / d / f) for d, f in (("main", "s2.jsonl"), ("picks", "picks.jsonl"), ("pr", "pr.jsonl"), ("t", "t.jsonl"))]
