"""Golden rows: the comparison is tested without a simulation; the comparison of fresh runs with a stored golden file needs one.

To run the simulation part, on a machine set aside for runs, first once on the reference code, then on the code under test:
    python tests/sim/make_golden.py --code REFERENCE_TREE --out golden.json --work DIR
    V5B2_SIM_TESTS=1 V5B2_GOLDEN=golden.json python -m pytest tests/sim -q
V5B2_SIM_WORKERS sets the worker count (default 4); V5B2_GOLDEN_POLICIES and V5B2_GOLDEN_ARMS add policy rows as --policies, --arms.
"""
import json
import os
from pathlib import Path

import pytest

import make_golden as mg

needs_sim = pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")
GOLDEN = Path(os.environ.get("V5B2_GOLDEN", Path(__file__).with_name("golden_rows.json")))


def test_key_order_does_not_matter_and_every_value_does():
    a = {"q": 5300.0, "passed": 2106, "flow_min": [35, 36], "m_road_ttc3": {"3": {"hold": 2.0, "rest": 1.0}, "4a": {"rest": 0.0}}, "delay": None}
    b = json.loads(json.dumps({"delay": None, "m_road_ttc3": {"4a": {"rest": 0.0}, "3": {"rest": 1.0, "hold": 2.0}}, "flow_min": [35, 36], "passed": 2106, "q": 5300.0}))
    assert list(a) != list(b) and mg.differs(a, b) == []
    assert mg.differs(a, {**b, "passed": 2106.0}) == [] # one number, written as an integer or a float
    assert mg.differs(a, {**b, "passed": 2107}) == ["passed: 2106 != 2107"]
    assert mg.differs(a, {**b, "q": 5300.0000000001}) == ["q: 5300.0 != 5300.0000000001"]
    assert mg.differs(a, {**b, "flow_min": [36, 35]}) == ["flow_min[0]: 35 != 36", "flow_min[1]: 36 != 35"]
    assert mg.differs(a, {**b, "flow_min": [35]}) == ["flow_min: 2 != 1 items"]
    assert mg.differs(a, {**b, "m_road_ttc3": {"3": {"hold": 2.0, "rest": 1.5}, "4a": {"rest": 0.0}}}) == ["m_road_ttc3.3.rest: 1.0 != 1.5"]
    assert mg.differs(a, {k: v for k, v in b.items() if k != "delay"}) == ["delay: only in the first"]
    assert mg.differs(a, {**b, "extra": 1}) == ["extra: only in the second"]
    assert mg.differs(a, {**b, "delay": 0.0}) == ["delay: None != 0.0"]
    assert mg.differs({"x": float("nan"), "ok": True}, {"ok": True, "x": float("nan")}) == [] and mg.differs({"ok": True}, {"ok": 1}) == ["ok: True != 1"]


def test_a_row_is_compared_without_its_folders_and_its_health():
    row = {"name": "E30|nc", "cfg": {"measure": "/work/st"}, "q": 5300.0, "seed": 7489160, "lv": (1, 2), "health": {"status": "WARN"}}
    assert mg.values(row) == {"name": "E30|nc", "q": 5300.0, "seed": 7489160, "lv": [1, 2]}
    assert mg.values({k: v for k, v in row.items() if k != "health"}) == mg.values(row) # a row from before the audit fixes


def test_golden_files_compare_jobs_values_and_side_files():
    a = {"rows": {"j1": {"passed": 1}, "j2": {"passed": 2}}, "side": {"j1": {"v": "aa"}, "j2": {}}}
    assert mg.compare(a, json.loads(json.dumps(a))) == []
    assert mg.compare(a, {"rows": {"j1": {"passed": 1}, "j2": {"passed": 3}}, "side": {"j1": {"v": "ab"}, "j2": {}}}) == ["j1 side file.v: 'aa' != 'ab'", "j2.passed: 2 != 3"]
    assert mg.compare(a, {"rows": {"j1": {"passed": 1}}, "side": {"j1": {"v": "aa"}}}) == ["jobs: 2 != 1 items"]


def new_fields() -> list:
    """The row fields the audit added for a replay job: evaluate.WIDE_BRAKE and the pack's new counts."""
    from v5b2.freeway import measures
    from v5b2.freeway.evaluate import WIDE_BRAKE
    return [*WIDE_BRAKE, *measures.cap_keys(), *(f"m_{k}_{c}" for c in measures.CLASSES for k in ("split1", "jerk", "jerk_n"))]


def test_a_field_only_the_newer_file_holds_is_listed_apart_and_a_changed_value_still_fails():
    """Integration review of waves 1-2: golden rows of 07cb891 against today's differ only by new fields and side arrays. They are
    additions (rule 3 allows them); a value or array of the reference that changed or went missing still fails."""
    j = mg.jobs()[0]
    k = mg.key_of(j["name"], j["q"], j["seed"])
    old = {"rows": {k: mg.values(j["stored"]), "H2|nc|5300|1": {"passed": 2}}, "side": {k: {"brk": "aa", "st": "bb"}, "H2|nc|5300|1": {}}}
    new = json.loads(json.dumps(old))
    new["rows"][k] |= dict.fromkeys(new_fields(), 0.0)
    new["rows"]["H2|nc|5300|1"]["st_cells"] = 65
    new["side"][k] |= {"brk_vid": "cc", "brk_t0": "dd"}
    assert len(new_fields()) == 29 and not set(new_fields()) & set(old["rows"][k])
    assert mg.compare(old, new) == []
    added = mg.additions(old, new)
    assert added == [*sorted(f"{k}.{x}" for x in new_fields()), f"{k} side file.brk_t0", f"{k} side file.brk_vid", "H2|nc|5300|1.st_cells"]
    assert mg.additions(old, json.loads(json.dumps(old))) == []
    bad = json.loads(json.dumps(new))
    bad["rows"][k]["all_delay"] += 1.0
    bad["side"][k]["brk"] = "ab"
    assert mg.compare(old, bad) == [f"{k}.all_delay: {old['rows'][k]['all_delay']!r} != {bad['rows'][k]['all_delay']!r}", f"{k} side file.brk: 'aa' != 'ab'"]
    lost = json.loads(json.dumps(new))
    del lost["rows"][k]["passed"], lost["side"][k]["st"]
    assert mg.compare(old, lost) == [f"{k}.passed: only in the first", f"{k} side file.st: only in the first"]
    assert mg.compare(new, old) != [] # the reference comes first: the older file lacks what the newer one holds
    nested = json.loads(json.dumps(new))
    nested["rows"][k]["m_road_ttc3"]["9"] = {"rest": 0.0}
    assert mg.compare(old, nested) == [f"{k}.m_road_ttc3.9: only in the second"] # inside an existing field every key counts


def test_the_compare_command_lists_additions_and_fails_only_on_a_difference(tmp_path, capsys):
    a = {"rows": {"j1": {"passed": 1}}, "side": {"j1": {"brk": "aa"}}}
    b = {"rows": {"j1": {"passed": 1, "b445": 0.0}}, "side": {"j1": {"brk": "aa", "brk_vid": "cc"}}}
    for name, x in (("a", a), ("b", b), ("c", {**b, "rows": {"j1": {"passed": 2, "b445": 0.0}}})):
        (tmp_path / f"{name}.json").write_text(json.dumps(x))
    assert mg.main(["--compare", str(tmp_path / "a.json"), str(tmp_path / "b.json")]) == 0
    out = capsys.readouterr().out
    assert "equal" in out and "2 addition(s) only in the second" in out and "j1.b445" in out and "j1 side file.brk_vid" in out
    assert mg.main(["--compare", str(tmp_path / "a.json"), str(tmp_path / "c.json")]) == 1
    assert "j1.passed: 1 != 2" in capsys.readouterr().out


def test_the_fixed_jobs_repeat_stored_runs():
    J = mg.jobs()
    assert [(j["name"], j["seed"], j["pack"], j["stored_binding"]) for j in J] == [
        ("E30|nc", 7489160, True, True), ("E30|p333", 7489160, True, True), ("E30|lr400_16_1", 7489160, True, True),
        ("E30|nc", 7489603, True, True), ("H2|nc", 7440203, False, False)]
    assert all(j["q"] == 5300.0 for j in J) and len({mg.key_of(j["name"], j["q"], j["seed"]) for j in J}) == 5
    assert J[0]["cfg"] == J[3]["cfg"] and J[4]["cfg"]["ctrl"]["env"]["perturb"] == {"kind": "burst", "cycle": 120.0}
    assert J[1]["cfg"]["ctrl"]["cav_rule"] == [3, 3, 3] and J[2]["cfg"]["ctrl"]["local_rule"] == {"r": 400, "th": 16, "level": 1}
    for j in J[:3]: # the stored row repeats itself on its traffic keys, and those leave out what differs by run or machine
        assert mg.against_stored(mg.values(j["stored"]), j["stored"]) == []
        assert mg.against_stored({**mg.values(j["stored"]), "wall_s": 1.0, "commit": "x", "lv_n_3": -1.0, "tau_mismatch": 9.0}, j["stored"]) == []
        assert mg.against_stored({**mg.values(j["stored"]), "all_delay": 0.0}, j["stored"]) == [f"all_delay: {j['stored']['all_delay']!r} != 0.0"]
    assert mg.against_stored({"collisions": 1}, {"collisions": 1, "passed": 2106}) == ["passed: not in the fresh row"]
    with pytest.raises(SystemExit, match="give --policies"):
        mg.jobs(arms=("w0u250",))


def test_the_fixed_jobs_pass_the_key_validation():
    from v5b2.freeway import evaluate as ps
    for j in mg.jobs():
        ps.check_cfg({**j["cfg"], "measure": "/work/st"}, j["name"])


@pytest.fixture(scope="module")
def golden() -> dict:
    if not GOLDEN.is_file():
        pytest.fail(f"no golden file at {GOLDEN}: make it on the reference code with tests/sim/make_golden.py and set V5B2_GOLDEN")
    return json.loads(GOLDEN.read_text())


@pytest.fixture(scope="module")
def fresh(tmp_path_factory) -> dict:
    J = mg.jobs(os.environ.get("V5B2_GOLDEN_POLICIES"), tuple(x for x in os.environ.get("V5B2_GOLDEN_ARMS", "").split(",") if x))
    return {"jobs": J} | mg.run(J, tmp_path_factory.mktemp("golden"), int(os.environ.get("V5B2_SIM_WORKERS", "4")))


@needs_sim
def test_fresh_rows_equal_the_golden_rows(fresh, golden):
    """Stored rows stay reproducible: every value of every row, and every side-file array, as the reference code gave them. Fields
    the reference does not hold are printed as additions."""
    bad = mg.compare(golden, fresh)
    print(f"additions over {GOLDEN}:", mg.additions(golden, fresh))
    assert not bad, f"{len(bad)} difference(s) from {GOLDEN} (made from {golden['meta']['commit']}): {bad[:20]}"


@needs_sim
def test_fresh_rows_carry_a_health_without_a_fatal_code(fresh):
    """F2, F13, B3 on real runs: the field is there, the identities hold, and collisions alone do not make a row fatal.
    The burst job is included: the runner counts its vehicles due from the moved departures."""
    for j in fresh["jobs"]:
        k = mg.key_of(j["name"], j["q"], j["seed"])
        h, row = fresh["health"][k], fresh["rows"][k]
        assert h is not None, f"{k}: no health field"
        assert h["fatal"] == [], f"{k}: {h['fatal']} {h['first_fail']}"
        assert h["sumo_errors"] == 0 and h["identities_end"]["I2_plain"] == 0 and h["identities_end"]["I1"] == 0, k
        assert float(h["time_to_teleport"]) <= 0 and h["teleports_step"] == 0 and row["teleports"] == 0, k
        assert ("H-R4" in h["codes"]) == (h["sumo_stats"]["collisions"] > 0), k
        assert h["stuck_max"] >= h["stuck_end"] >= 0 and ("log" in h) == bool(h["fatal"]), k


@needs_sim
def test_the_run_with_a_stored_collision_exercises_the_collision_identity(fresh):
    k = mg.key_of("E30|nc", mg.Q, mg.COLLISION["seed"])
    h = fresh["health"][k]
    assert fresh["rows"][k]["collisions"] == 1 and h["sumo_stats"]["collisions"] >= 1
    assert h["codes"]["H-R4"][0] == "FAIL" and "H-E3" not in h["codes"] and h["fatal"] == []


@needs_sim
def test_fresh_rule_rows_repeat_the_stored_rows(fresh):
    """The stored rows were made at 4dfefca on the CF rental; rule and no-control rows are expected equal on any machine (V518-V519)."""
    bad = {}
    for j in fresh["jobs"]:
        if j["stored_binding"]:
            k = mg.key_of(j["name"], j["q"], j["seed"])
            if d := mg.against_stored(fresh["rows"][k], j["stored"]):
                bad[k] = d[:10]
    assert not bad, bad
