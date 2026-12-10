"""G-B3 (v5b6_g1.md §2.2, §6), offline: P-R's grid jobs and its pick."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pr():
    keep = list(sys.path)
    spec = importlib.util.spec_from_file_location("g1_pr", ROOT / "analysis" / "g1" / "pr.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    yield m
    sys.path[:] = keep


def test_the_grid_has_5120_runs_on_t_in_the_eight_cells(pr):
    js = pr.jobs("rd")
    assert len(js) == 16 * 8 * 40 == 5_120 and len({j[0] for j in js}) == len(js)
    assert {j[3] for j in js} == set(pr.s2.SEEDS_T)
    assert {j[0].split("|")[0] for j in js} == {c["id"] for c in pr.s2.TUNE}


def test_each_rule_is_stage_1s_ap_with_its_levels_and_the_clock_band_at_its_threshold(pr):
    x = pr.s01.scenario(7_528_100)
    for ce in pr.s2.TUNE:
        assert pr.cfg("PR_l1_b3_c2", ce, x) == pr.s01.c4_cfg("AP", ce, x)
        for (long, base, th), n in zip(pr.RULES, pr.NAMES):
            c = pr.cfg(n, ce, x)
            assert c["ctrl"]["approach"] == {"th": float(th), "long": long, "base": base}
            assert c["ctrl"]["env"]["event_clock"] == {**pr.s01.EVENT_CLOCK, "closing": float(th)}


def test_the_jobs_pass_the_run_guards(pr):
    from v5b2.freeway import evaluate as ev
    for n, c, *_ in pr.jobs("rd")[:16]:
        ev.check_cfg(c, n)
        ev.geometry_guard(c, c["ctrl"]["env"])


def rows_for(pr, eff: dict) -> dict:
    """f08 and each rule on T: delay 100, ttc3 10, b451 20 for f08; a rule adds (d %, c, b) in every cell and scenario."""
    rows = {}
    for ce in pr.s2.TUNE:
        for s in pr.s2.SEEDS_T:
            rows[f"{ce['id']}|{s}|p333"] = {"all_delay": 100.0, "ttc3": 10.0, "b451": 20.0}
            for n in pr.NAMES:
                d, c, b = eff[n]
                rows[f"{ce['id']}|{s}|{n}"] = {"all_delay": 100.0 + d, "ttc3": 10.0 + c, "b451": 20.0 + b}
    return rows


def test_the_pick_is_the_lowest_c_within_the_delay_and_braking_bounds(pr):
    eff = {n: (0.0, 1.0, 0.0) for n in pr.NAMES}
    eff[pr.NAMES[0]] = (0.3, -2.0, 0.4)     # D 0.3, C -20, Bk 2: qualifies
    eff[pr.NAMES[1]] = (2.0, -5.0, 0.0)     # D 2: out
    eff[pr.NAMES[2]] = (0.0, -6.0, 2.0)     # Bk 10: out
    res = pr.pick(rows_for(pr, eff), set())
    assert res["pick"] == pr.NAMES[0] and not res["fallback"]
    assert res["rules"][pr.NAMES[0]]["C"] == pytest.approx(-20.0) and res["rules"][pr.NAMES[0]]["D"] == pytest.approx(0.3)
    assert res["rules"][pr.NAMES[2]]["Bk"] == pytest.approx(10.0)


def test_without_a_qualifying_rule_the_pick_is_the_lowest_loss(pr):
    eff = {n: (2.0, -float(k), 0.0) for k, n in enumerate(pr.NAMES)}
    res = pr.pick(rows_for(pr, eff), set())
    assert res["fallback"] and res["pick"] == pr.NAMES[-1]
