"""G-B4 (v5b6_g1.md §4.2-§4.3, §5), offline: the G1 reader on planted rows."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def rg():
    keep = list(sys.path)
    spec = importlib.util.spec_from_file_location("read_g1", ROOT / "analysis" / "g1" / "read_g1.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.B = 400
    yield m
    sys.path[:] = keep


OPP = ["p333", "3E-L", "LA"]


def planted(rg, eff: dict, seed: int = 5) -> dict:
    """Each arm's ttc3, b451 and delay: an opponent level per cell and scenario with noise, times (1 - effect) for the probes."""
    rng = np.random.default_rng(seed)
    rows = {}
    arms = rg.PT + rg.PR + rg.LPR + OPP + ["nc"]
    for c in rg.CELLS10:
        for s in rg.SEEDS_G:
            base = {"ttc3": 40.0 + (s % 13), "b451": 30.0 + (s % 7), "all_delay": 200.0 + (s % 17), "ttc2": 5.0, "ttc3_s_hi": 9.0}
            for a in arms:
                f = eff.get(a, {})
                rows[f"{c}|{s}|{a}"] = {k: v * (1.0 - f.get(k, 0.0)) + rng.normal(0, 0.5) for k, v in base.items()}
    return rows


def test_vectorised_bootstrap_equals_a_plain_loop(rg):
    rng = np.random.default_rng(1)
    X, Y = rng.normal(size=(5, 30)), rng.normal(size=(3, 30))
    d = rg.draws(30, 5, 3, b=50)
    fast = rg.boot_medians(X, Y, d)
    slow = [np.median([Y[m, s] - X[l, s] for l in li for m in mi for s in si]) for si, li, mi in zip(*d)]
    assert np.allclose(fast, slow, atol=0, rtol=0)


def test_draw_order_is_scenarios_then_probe_then_opponent_learners(rg):
    si, li, mi = rg.draws(160, 5, 1, b=7)
    r = np.random.default_rng(rg.SEED)
    assert (si == r.integers(0, 160, (7, 160))).all() and (li == r.integers(0, 5, (7, 5))).all() and (mi == r.integers(0, 1, (7, 1))).all()


def test_a_safer_timed_rule_at_equal_delay_passes(rg):
    rows = planted(rg, {"PR": {"ttc3": 0.15}})
    res = rg.reading(rows, OPP, [], [])
    pr, pt = res["probes"]["P-R"], res["probes"]["P-T"]
    assert pr["pass"] and all(not v["failed"] for v in pr["deciding"].values())
    assert pr["deciding"]["LA"]["ttc3"]["e"] == pytest.approx(15.0, abs=1.5)
    assert not pt["pass"] and all("ttc3" in v["failed"] for v in pt["deciding"].values())
    assert rg.outcome(res, valid=False) == "pass: P-R (the edge is reachable by a timed rule)"


def test_a_safer_but_slower_teacher_is_a_trade_off(rg):
    rows = planted(rg, {f"PTc{i}": {"ttc3": 0.15, "all_delay": -0.02} for i in range(5)})
    res = rg.reading(rows, OPP, [], [])
    pt = res["probes"]["P-T"]
    assert not pt["pass"] and pt["ttc3_everywhere"] and all(v["failed"] == ["delay"] for v in pt["deciding"].values())
    assert rg.outcome(res, valid=True) == "trade-off (G1g): the author decides"
    assert rg.outcome(res, valid=False) == "void: P-T not valid, P-R does not pass"


def test_nothing_better_stops_and_losses_void(rg):
    rows = planted(rg, {})
    res = rg.reading(rows, OPP, [], [])
    assert rg.outcome(res, valid=True) == "stop: no room on this actuator"
    lost = [f"{rg.CELLS10[0]}|{s}|LA" for s in rg.SEEDS_G[140:173]]
    assert not rg.reading(rows, OPP, [], lost[:32])["void_by_losses"]
    res = rg.reading(rows, OPP, [], lost)
    assert res["kept"] == 287 and res["void_by_losses"] and rg.outcome(res, True).startswith("void")


def test_validity_rule_3_calls_a_clearly_worse_teacher(rg):
    rows = planted(rg, {f"PTc{i}": {"ttc3": -0.2} for i in range(5)})
    assert rg.reading(rows, OPP, [], [])["validity_3"]["clearly_worse"]
    assert not rg.reading(planted(rg, {}), OPP, [], [])["validity_3"]["clearly_worse"]


def test_a_slower_candidate_is_printed_and_decides_nothing(rg):
    rows = planted(rg, {"PR": {"ttc3": 0.15}, "LA": {"all_delay": -0.05}})
    res = rg.reading(rows, ["p333", "3E-L"], ["LA"], [])
    assert res["probes"]["P-R"]["pass"] and "LA" in res["probes"]["P-R"]["slower"]


def test_the_second_reader_agrees_within_1e_9(rg):
    spec = importlib.util.spec_from_file_location("read_g1_b", ROOT / "analysis" / "g1" / "read_g1_b.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    cases = [({"PR": {"ttc3": 0.15}}, []), ({f"PTc{i}": {"ttc3": 0.15, "all_delay": -0.02} for i in range(5)}, []),
             ({}, [f"{rg.CELLS10[0]}|{s}|LA" for s in rg.SEEDS_G[140:173]]), ({"PR": {"ttc3": 0.06, "b451": -0.03}}, [f"{rg.CELLS8[2]}|7529005|PR"])]
    for eff, lost in cases:
        rows = planted(rg, eff)
        a = rg.reading(rows, ["p333", "3E-L"], ["LA"], lost)
        c = b.reading_b(rows, ["p333", "3E-L"], ["LA"], lost, B=rg.B)
        assert (a["kept"], a["void_by_losses"]) == (c["kept"], c["void_by_losses"])
        for p in ("P-T", "P-R"):
            for part in ("deciding", "slower"):
                for o, x in a["probes"][p][part].items():
                    y = c["probes"][p][part][o]
                    assert x["failed"] == y["failed"]
                    for k in ("all_delay", "ttc3", "b451"):
                        for q in ("e", "lo", "hi"):
                            assert (x[k][q] is None) == (y[k][q] is None) and (x[k][q] is None or abs(x[k][q] - y[k][q]) <= 1e-9), (p, o, k, q)
            assert (a["probes"][p]["pass"], a["probes"][p]["ttc3_everywhere"]) == (c["probes"][p]["pass"], c["probes"][p]["ttc3_everywhere"])
        for q in ("e", "lo", "hi"):
            assert abs(a["validity_3"][q] - c["validity_3"][q]) <= 1e-9
        assert a["validity_3"]["clearly_worse"] == c["validity_3"]["clearly_worse"]
        for valid in (True, False):
            assert rg.outcome(a, valid) == b.outcome_b(c, valid)


def test_both_readers_and_the_jobs_use_the_same_scenarios(rg):
    mods = {}
    keep = list(sys.path)
    for n in ("read_g1_b", "g1"):
        spec = importlib.util.spec_from_file_location(f"seeds_{n}", ROOT / "analysis" / "g1" / f"{n}.py")
        mods[n] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mods[n])
    sys.path[:] = keep
    assert list(rg.SEEDS_G) == mods["read_g1_b"].SEEDS == list(mods["g1"].SEEDS_G) and len(set(rg.SEEDS_G)) == 320
    assert rg.MAX_LOST == mods["read_g1_b"].MAX_LOST == 32


def test_the_setup_names_the_opponents_as_on_g(rg, tmp_path):
    for d, lost in (("a", ["R295-10-10-t05|7529005|O2"]), ("b", [])):
        (tmp_path / d).mkdir()
        (tmp_path / d / "drops_g.json").write_text(json.dumps({"failed_once": [], "lost": lost, "dropped_scenarios": []}))
    cal = {"deciding": ["p333", "L1000_19_2", "O2"], "slower": ["3e"], "on_g": {"L1000_19_2": "O1L", "O2": "O2"}}
    st = rg.make_setup(cal, tmp_path / "pt", [tmp_path / "a", tmp_path / "b"])
    assert st["deciding"] == ["p333", "O1L", "O2"] and st["slower"] == ["3e"] and st["lost"] == ["R295-10-10-t05|7529005|O2"]
    assert st["g_rows"] == [str(tmp_path / d / "g.jsonl") for d in ("a", "b")] and len(st["tb"]) == 5
