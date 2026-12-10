"""Audit 1, metrics, wave 2 (post hoc, audit 2026-11-26): the T1116 road groups and speed bands, rates per vehicle-km and per
vehicle-hour, read16's mode rule, the plant record's ratios, the merge-2 stand-ins of C1 check (a), the form gap of ch03, the wave-1
sentence check and what wave 1's events limits can show, all on constructed data."""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.audit1 import metrics as am # noqa: E402
from analysis.audit1 import metrics2 as m2 # noqa: E402

TAG16 = "6df3256" # the commit whose code wrote the T1116 rows


def at_tag(path: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT), "show", f"{TAG16}:{path}"], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"commit {TAG16}, which wrote the T1116 rows, is not in this clone: {r.stderr.strip()}")
    return r.stdout


def row16(**kw) -> dict:
    """A T1116 record whose groups and bands add up to its close-following count."""
    d = {
        "name": "nominal|7526000|nc", "seed": 7526000, "ttc_net": 10.0, "ttc3": 10.0, "ttc3_r_4a": 6.0, "ttc3_r_rest": 4.0,
        "ttc3_s_lo": 5.0, "ttc3_s_hi": 5.0, "b449": 1.0}
    return d | kw


def test_groups_are_the_ones_evaluate_writes():
    src = at_tag("v5b2/freeway/evaluate.py")
    m = re.search(r'road = road if road in \("3", "4a"\) else "ramp2" if road in \("r2", "rj2"\) else "rest"', src)
    assert m, "the road grouping of the close-following count is not the one at the tag"
    assert re.search(r'band = "lo" if s < 5\.0 else "mid" if s < 10\.0 else "hi"', src)
    assert set(m2.ROAD16) == {"3", "4a", "ramp2", "rest"} and m2.BAND16 == ("lo", "mid", "hi")


def test_rest_holds_the_junction_internal_edges():
    # netconvert at the tag builds junction-internal edges (':<node>_<i>'), which the grouping's else sends to rest
    net = at_tag("v5b2/freeway/network.py")
    assert "netconvert" in net.lower() and "--no-internal-links" not in net
    for node in ('"m"', '"ae"', '"d"', '"e2"', '"rm2"'):
        assert node in net, node
    rest = m2.HOLDS16["rest"]
    assert "junction-internal" in rest and "nodes m and ae" in rest and "nodes d and e2" in rest and "node rm2" in rest
    assert "without its junction-internal edges" in m2.HOLDS16["4a+ramp2"] and "count in rest" in m2.HOLDS16["4a+ramp2"]
    assert "junction-internal" in m2.HOLDS16["3+rest"] and "junction-internal" in m2.HOLDS16["all"]
    assert "not the junction-internal edges" in m2.HOLDS16["4a"] and "not the junction-internal edges" in m2.HOLDS16["ramp2"]


def test_the_output_names_the_group_that_holds_the_upstream_acceleration_section():
    assert "3a" in m2.HOLDS16["rest"] and "ramp 1" in m2.HOLDS16["rest"] and "3a_0" in m2.HOLDS16["rest"]
    assert "no acceleration-lane end" in m2.HOLDS16["3"] and "4a_0" in m2.HOLDS16["4a"]
    assert set(m2.HOLDS16) == set(m2.GROUPS16)
    assert set(m2.GROUPS16["3+rest"]) | set(m2.GROUPS16["4a+ramp2"]) == {f"ttc3_r_{g}" for g in m2.ROAD16}


def test_absent_first_hit_counters_read_0_and_other_gaps_raise():
    d = row16()
    assert m2.need16(d, "ttc3_r_3") == 0.0 and m2.need16(d, "ttc2") == 0.0 and m2.need16(d, "alks_b451_step") == 0.0
    with pytest.raises(ValueError, match="absent and is not a first-hit counter"):
        m2.need16(d, "vs")
    with pytest.raises(ValueError, match="None"):
        m2.need16(d | {"ttc3_r_3": None}, "ttc3_r_3")


def test_bind16():
    assert m2.bind16(row16()) == []
    assert m2.bind16(row16(ttc3_r_rest=3.0, ttc3_s_hi=6.0, ttc3=11.0)) == ["ttc3 11.0 is not ttc_net 10.0", "the road groups add up to 9.0, ttc3 is 11.0"]
    assert m2.bind16(row16(ttc3_s_lo=4.0)) == ["the speed bands add up to 9.0, ttc3 is 10.0"]
    with pytest.raises(RuntimeError, match="road groups"):
        m2.slim16(row16(ttc3_r_rest=3.0) | {"pert_log": []})


def test_slim16_records_the_absent_counters_and_the_slowdown():
    d = m2.slim16(row16() | {"pert_log": [{"t": 1}], "cfg": {}})
    assert d["slowdown"] is True and "ttc3_r_3" in d["absent"] and "ttc3_r_4a" not in d["absent"] and "cfg" not in d


def test_rates_per_km_and_per_vehicle_hour():
    d = row16(dist=2000.0, vs=7200.0)
    assert m2.value16(d, "ttc_net/km") == pytest.approx(10.0 / 2.0 * 1000.0)
    assert m2.value16(d, "ttc_net/vh") == pytest.approx(10.0 / 2.0)
    assert m2.value16(d, "4a+ramp2") == 6.0 and m2.value16(d, "mid+hi") == 5.0
    with pytest.raises(ValueError, match="no exposure"):
        m2.value16(row16(dist=0.0, vs=1.0), "ttc_net/km")


def test_mode_rule_is_read16s():
    assert m2.mode_totals(np.array([19.0, 19.5, 20.0])) and not m2.mode_totals(np.array([20.0, 20.0, 1.0]))


def test_a_rate_per_vehicle_hour_gives_the_per_vehicle_second_effect():
    rng = np.random.default_rng(1)
    n = 60
    vs = rng.uniform(5e5, 6e5, n)
    P, o = rng.poisson(300, (n, 5)).astype(float), rng.poisson(330, n).astype(float)
    idx = am.draw16(n, 5, 500, np.random.default_rng(2))
    for tot in (False, True):
        per_vs = am.effect16(1000.0 * P / vs[:, None], 1000.0 * o / vs, -1, idx, tot)
        per_vh = am.effect16(3600.0 * P / vs[:, None], 3600.0 * o / vs, -1, idx, tot)
        assert all(am.same(per_vs[k], per_vh[k]) for k in ("e", "lo", "hi"))


def test_largest_moves_reads_both_result_shapes_and_flags_a_move_over_1_point():
    def w1(c, r):
        return {
            "per": {"TTC < 3 s": {"e": c}, "braking harder than the limit": {"e": c}},
            "alternatives": {"ttc_net_km": {"e": c + 0.5}, "ttc_net_vs": {"e": r}, "b451_km": {"e": c}, "b451_vs": {"e": c}}}
    pairs = {f"{t} vs {o}": w1(10.0, 10.9) for t in am.DRL16 for o in m2.CONTROLLERS16}
    res = m2.largest_moves(pairs)
    assert res["ttc_net per vehicle-second (or hour)"]["within_1_point"] and res["ttc_net per 1,000 vehicle-km"]["within_1_point"]
    pairs["M5 vs 3ex2"] = w1(11.82, 13.15)
    res = m2.largest_moves(pairs)
    x = res["ttc_net per vehicle-second (or hour)"]
    assert not x["within_1_point"] and x["largest"] == "M5 vs 3ex2" and x["move"] == pytest.approx(1.33)
    own = {f"{t} vs {o}": {"ttc_net": {"ttc_net": {"e": 1.0}, "ttc_net/km": {"e": 1.5}, "ttc_net/vh": {"e": 3.0}}} for t in am.DRL16 for o in m2.CONTROLLERS16}
    res = m2.largest_moves(own, measures=("ttc_net",), w1=False)
    assert res["ttc_net per 1,000 vehicle-km"]["within_1_point"] and not res["ttc_net per vehicle-second (or hour)"]["within_1_point"]


def ratio_rows(name: str, one: float, step: float, zero_step_at: int | None = None) -> dict:
    """500 runs with fixed counts; at index zero_step_at the step count is 0 and the one-second count 3."""
    out = {}
    for i, s in enumerate(m2.SEEDS16):
        z = i == zero_step_at
        out[s] = {
            "name": name, "b45_net": 3.0 if z else one, "b45_step": 0.0 if z else step, "alks_b449": 9.0, "alks_b449_step": 10.0,
            "alks_b451": 3.0, "alks_b451_step": 5.0}
    return out


def test_ratios16_pooled_and_per_run():
    R = {"nc": ratio_rows("nc", 94.0, 100.0), "V0c0": ratio_rows("V0c0", 80.0, 100.0), "V0c1": ratio_rows("V0c1", 100.0, 100.0, zero_step_at=7)}
    out = m2.ratios16(R, {"nc": ["nc"], "V0": ["V0c0", "V0c1"]})
    x = out["nc"]["b45_net/b45_step"]
    assert x["pooled"] == pytest.approx(0.94) and x["pooled_within_7_percent"] and x["runs"] == 500 and x["runs_with_step_count"] == 500
    y = out["V0"]["b45_net/b45_step"]
    # pooled over both learners: (80 x 500 + 100 x 499 + 3) / (100 x 999); the run without a step count is left out per run only
    assert y["pooled"] == pytest.approx(89903.0 / 99900.0) and not y["pooled_within_7_percent"]
    assert y["median_per_run"] == pytest.approx(0.8) and y["min_per_run"] == pytest.approx(0.8) and y["max_per_run"] == pytest.approx(1.0)
    assert y["runs"] == 1000 and y["runs_with_step_count"] == 999
    assert out["V0"]["alks_b449/alks_b449_step"]["pooled"] == pytest.approx(0.9) and out["V0"]["alks_b451/alks_b451_step"]["median_per_run"] == pytest.approx(0.6)
    for d in R["nc"].values():
        d["alks_b451_step"] = 0.0
    with pytest.raises(ValueError, match="no run has a alks_b451_step count"):
        m2.ratios16(R, {"nc": ["nc"]})


def test_form_gaps_tell_medians_from_means():
    # a mean in place of any median moves a value: 28 for either difference, 200 for the opponent's median of 100
    R = {a: {} for a in m2.ARMS16}
    for i, s in enumerate(m2.SEEDS16):
        o = 1100.0 if i % 10 == 0 else 100.0
        tail = 200.0 if i % 10 == 1 else 0.0
        for a in m2.ARMS16:
            v = o if a in am.OPP16 else o + tail + (40.0 if a.endswith("c4") else 0.0)
            R[a][s] = {"name": f"nominal|{s}|{a}", "b45_net": v, "b449": v, "b451": v, "all_delay": v, "ttc_net": v}
    g = m2.form_gaps(R, keys=("b451",))
    assert len(g) == len(am.DRL16) * len(m2.CONTROLLERS16)
    for x in g.values():
        x = x["b451"]
        assert x["opp_median"] == 100.0 and x["registered"] == pytest.approx(0.0, abs=1e-12)
        assert x["mean_of_five"] == pytest.approx(-8.0) and x["gap"] == pytest.approx(8.0)


def side_rec(road: dict, merge2: list) -> dict:
    return {"name": "SL450|nc", "seed": 7489020, "side": {"road": road, "merge2": merge2}}


def test_merge2_adds_4a_and_ramp_2_in_the_order_of_side_record():
    assert am.ROAD_VARIANTS[:2] == ("ev_reach45", "ev_beyond45")
    road = {"4a": [5, 2, 6, 1, 3.0, 1.0, 3.5, 0.5], "ramp2": [1, 0, 1, 0, 0.5, 0.0, 0.5, 0.0], "3": [9, 9, 9, 9, 9.0, 9.0, 9.0, 9.0]}
    x = m2.merge2(side_rec(road, [6, 2]))
    assert x["m2:ev_reach45"] == 6 and x["m2:ev_beyond45"] == 2 and x["m2:ev_beyond45@0.05"] == 1 and x["m2:s_beyond45@0.05"] == 0.5
    assert m2.merge2(side_rec({}, [0, 0]))["m2:s_reach45"] == 0.0
    with pytest.raises(RuntimeError, match="side.merge2"):
        m2.merge2(side_rec(road, [7, 2]))


def test_merge2_on_a_real_side_record():
    brk = np.array([[0, -4.5, 1.0, 10.0, 1.0], [1, -4.51, 0.5, 11.0, 1.0], [1, -5.0, 1.5, 12.0, 1.0], [1, -4.5, 0.5, 13.0, 1.0]], np.float32)
    road = np.array(["4a", "ramp2", "4a", "3"])
    s = am.side_record(brk, road)
    x = m2.merge2({"name": "x", "seed": 1, "side": s})
    assert x["m2:ev_reach45"] == 3 and x["m2:ev_beyond45"] == 2 and x["m2:ev_beyond45@0.05"] == 1
    assert x["m2:s_beyond45"] == pytest.approx(2.0) and x["m2:s_beyond45@0.05"] == pytest.approx(1.5)


def test_summary_a():
    a = {"label": "SENSITIVE", "label_null_rate": 0.04, "n_tests": 3, "tests": {
        "SL450|nc|ttc_merge2": {"pt": -34.6, "ci": (-61.0, -15.2), "sensitive": True},
        "SL450|nc|b45_merge2": {"pt": -3.4, "ci": (-14.0, 2.0), "sensitive": False},
        "SL600|p333|ttc_merge2": {"pt": -98.2, "ci": (-170.0, -48.0), "sensitive": True},
        "SL600|p333|b45_merge2": "not readable (median 0 at 295 m)"}}
    s = m2.summary_a(a)
    assert s["sensitive_of_read"] == [2, 3] and s["sensitive_falls_pct"] == [34.6, 98.2] and s["not_readable"] == ["SL600|p333|b45_merge2"]


def c2_row(pair: str, b: bool, mean_diff: float, max_p: float = 2.0, share: float = 0.1, a: bool = True) -> dict:
    return {
        "pair": pair, "reg": True, "a": a, "b": b, "could_fail": False, "share_nonzero_P": share, "share_nonzero_O": 0.05, "median_P": 0.0,
        "mean_diff": mean_diff, "mean_diff_ub95": mean_diff + 0.2, "max_P": max_p}


def c2_file(rows: list, sens: dict | None = None) -> dict:
    tot = {
        "applications": len(rows), "could_fail": 0, "reg_fail": 0, "a_fail": sum(not r["a"] for r in rows), "b_fail": sum(not r["b"] for r in rows),
        "b_fail_with_mean_diff_at_or_under_0": sum(not r["b"] and r["mean_diff"] <= 0 for r in rows), "n_seeds": 20}
    if sens is None:
        sens = {"registered": {"verdict": {"X2.tuned_won": True}, "numbers": {"X2": {"tuned": 4}}}, "changed_under": {}, "variants": {
            "C2a means": {"verdict": {"X2.tuned_won": True}, "numbers": {"X2": {"tuned": 4}}, "changed": []},
            "C2b upper bound": {"verdict": {"X2.tuned_won": False}, "numbers": {"X2": {"tuned": 1}}, "changed": ["X2.tuned_won"]}}}
        sens["changed_under"] = {"C2b upper bound": ["X2.tuned_won"]}
    return {"C2_events": tot | {"rows": rows}, "sensitivity": sens}


def test_events_limit_says_c2a_could_not_fail_and_reads_c2b_beside_it(tmp_path, monkeypatch):
    rows = [c2_row("X1 d0 vs p333", True, 0.05), c2_row("X2 d0 vs p333", False, 0.1, share=0.2), c2_row("X2 d1 vs p333", False, -0.05, share=0.0)]
    for st in m2.C2_STUDIES:
        (tmp_path / f"infer_{st}.json").write_text(json.dumps(c2_file(rows)))
    s6 = c2_file(rows, sens={"registered": {"verdict": {}, "numbers": {}}, "changed_under": {}, "variants": {}})
    (tmp_path / "infer_s6.json").write_text(json.dumps(s6))
    monkeypatch.setattr(m2, "OUT", tmp_path)
    out = m2.events_limit()
    x = out["studies"]["round1"]
    assert x["largest_count_in_a_run"] == 2.0 and x["a_could_fail_at_most"] == 0 and x["applications_with_mean_excess_above_0"] == 2
    assert x["share_nonzero_policy"] == [0.0, pytest.approx(0.1), 0.2] and x["applications_with_policy_median_0"] == 1.0
    assert x["verdict_changes"]["C2a"] == {"fields": {}, "tuned_counts": {}}
    assert x["verdict_changes"]["C2b"] == {"fields": {"X2.tuned_won": [True, False]}, "tuned_counts": {"X2.tuned": [4, 1]}}
    assert x["by_cell"]["X2"] == {"applications": 2, "b_fail": 2, "b_fail_with_mean_diff_at_or_under_0": 1} and x["by_cell"]["X1"]["b_fail"] == 0
    assert out["studies"]["s6"]["verdict_changes"] == "no C2 variant in its sensitivity table" and out["studies"]["s6"]["by_cell"] is None
    t = out["registered_studies"]
    assert t["applications"] == 12 and t["a_could_fail_at_most"] == 0 and t["b_fail"] == 8 and t["b_fail_with_mean_diff_at_or_under_0"] == 4
    assert t["share_nonzero_policy"] == [0.0, 0.2] and set(t["verdicts_changed_under"]["C2b"]) == {"conf3", "conf3b", "round1", "round2"}
    assert t["verdicts_changed_under"]["C2a"] == {}
    # a run with more than 5 events is where C2a could fail
    (tmp_path / "infer_conf3.json").write_text(json.dumps(c2_file(rows + [c2_row("X1 d2 vs p333", True, 1.0, max_p=7.0)])))
    assert m2.events_limit()["registered_studies"]["a_could_fail_at_most"] == 1


def test_events_limit_stops_on_totals_or_changes_that_disagree(tmp_path, monkeypatch):
    rows = [c2_row("X2 d0 vs p333", False, 0.1)]
    for st in m2.C2_STUDIES:
        (tmp_path / f"infer_{st}.json").write_text(json.dumps(c2_file(rows)))
    monkeypatch.setattr(m2, "OUT", tmp_path)
    m2.events_limit()
    f = c2_file(rows)
    f["C2_events"]["a_fail"] = 1
    (tmp_path / "infer_round2.json").write_text(json.dumps(f))
    with pytest.raises(RuntimeError, match="a_fail"):
        m2.events_limit()
    f = c2_file(rows)
    f["sensitivity"]["changed_under"] = {}
    (tmp_path / "infer_round2.json").write_text(json.dumps(f))
    with pytest.raises(RuntimeError, match="changed_under"):
        m2.events_limit()


def cf_block(shown: bool, lo: dict, nulls: dict | None) -> dict:
    x = {"lower_bounds": lo, "all_lower_bounds_above_0": all(v > 0 for v in lo.values()), "not_above_0": [a for a, v in lo.items() if v <= 0], "shown": shown}
    return x | ({"nulls": nulls} if nulls is not None else {})


def test_cf_statement_follows_bounds_and_nulls(tmp_path, monkeypatch):
    keys = ("ev_reach45", "ev_beyond45", "ev_beyond45@0.05", "ev_reach45@0.05", "s_reach45", "s_beyond45", "s_beyond45@0.05", "t_lt40", "t_lt50")
    si = {k: cf_block(False, {"a": -1.0, "b": 2.0}, None) for k in keys}
    si["ev_beyond45@0.05"] = cf_block(True, {"a": 3.3, "b": 2.0}, {"a": {"ok": True}, "b": {"ok": True}})
    cf = {"braking_shown": {"stored_field": "b45_step", "stored": False, "lower_bounds": {"a": -2.0, "b": 1.0}, "stand_ins": si}}
    (tmp_path / "metrics_cf.json").write_text(json.dumps(cf))
    monkeypatch.setattr(m2, "OUT", tmp_path)
    out = m2.cf_statement()
    assert out["stored"]["not_above_0"] == ["a"] and out["classes"]["events beyond 4.55"]["shown"] and out["classes"]["events beyond 4.55"]["changes"]
    assert not out["classes"]["events reaching 4.49"]["shown"] and out["classes"]["events beyond 4.55"]["smallest_lower_bound"] == 2.0
    si["ev_beyond45@0.05"]["nulls"]["a"]["ok"] = False
    (tmp_path / "metrics_cf.json").write_text(json.dumps(cf))
    with pytest.raises(RuntimeError, match="does not follow"):
        m2.cf_statement()


def test_c4_cross_check_stops_on_a_disagreement():
    gaps = {f"{t} vs {o}": {k: {"registered": 1.0, "mean_of_five": 0.5} for k in m2.C4_NAMES} for t in am.DRL16 for o in m2.CONTROLLERS16}
    c4 = {"effects": {f"{n}|{m}": {"read16": 1.0, "mean_of_5": 0.5, "totals": False} for n in gaps for m in m2.C4_NAMES.values()}}
    assert m2.c4_cross(gaps, c4)["values_compared"] == 2 * len(gaps) * len(m2.C4_NAMES)
    c4["effects"]["V0 vs 3ex1|delay"]["mean_of_5"] = 0.6
    with pytest.raises(RuntimeError, match="c4.json"):
        m2.c4_cross(gaps, c4)


def test_a_zero_opponent_median_is_not_readable():
    x = m2.with_label(am.effect16(np.ones((10, 5)), np.zeros(10), -1, am.draw16(10, 5, 50, np.random.default_rng(0)), False))
    assert x["e"] is None and x["label"] == "not readable: opponent median 0"
    y = m2.with_label(am.effect16(np.zeros((10, 1)), np.ones(10), -1, am.draw16(10, 1, 50, np.random.default_rng(0)), True))
    assert y["label"] == "better" and y["mode"] == "totals" and y["e"] == pytest.approx(100.0)


def test_the_drawn_slowdown_is_the_logged_one():
    # values of the stored rows of scenarios 7,526,000 and 7,526,196 (all arms log the same slowdown)
    edge, t0, dur = m2.slowdown16(7_526_000)
    assert edge == "4" and t0 == pytest.approx(495.77, abs=0.01) and dur == pytest.approx(130.97, abs=0.01)
    assert m2.bind_slowdown(7_526_000, [[496, True], [627, False]]) == []
    assert m2.slowdown16(7_526_196) is None and m2.bind_slowdown(7_526_196, []) == []
    assert m2.bind_slowdown(7_526_000, [[520, True], [627, False]]) and m2.bind_slowdown(7_526_000, []) and m2.bind_slowdown(7_526_196, [[1, True], [2, False]])


def test_spearman_with_ties():
    x = np.array([0.0, 0.0, 1.0, 5.0, 2.0])
    assert m2.ranks(x).tolist() == [0.5, 0.5, 2.0, 4.0, 3.0]
    assert m2.spearman(x, 2 * x + 1) == pytest.approx(1.0) and m2.spearman(x, -x) == pytest.approx(-1.0)
    assert m2.spearman(x, np.ones(5)) is None


def test_where16b_cross_check_stops_on_a_disagreement():
    pairs = {"V0 vs 3ex1": {g: {"median_form": {"e": 1.0}, "opp_median_per_run": 5.0, "mean_diff_per_run": -2.0} for g in m2.W16B.values()}}
    w = {"V0 vs 3ex1": {g: {"e": 1.0, "opp_median": 5.0, "mean_diff_per_run": -2.0} for g in m2.W16B}}
    assert m2.where16b_cross(pairs, w)["values_compared"] == len(m2.W16B)
    w["V0 vs 3ex1"]["road 3"]["e"] = 0.0
    with pytest.raises(RuntimeError, match="where16b"):
        m2.where16b_cross(pairs, w)


def test_one_process_and_no_workers_option(capsys):
    """RULES_WAVE2.md:10, the night limit: one worker process per batch and never a process pool."""
    tree = ast.parse(Path(m2.__file__).read_text())
    mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    spawn = sorted(m for m in mods if m.split(".")[0] in ("multiprocessing", "concurrent", "subprocess", "threading"))
    assert not spawn, f"metrics2 imports {spawn}"
    # metrics.py's pmap and extract and read_c1's screen start pools
    used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not used & {"pmap", "extract", "screen"}
    assert not hasattr(m2, "MAX_WORKERS") and not hasattr(m2, "pmap")
    with pytest.raises(SystemExit) as e:
        m2.main(["roads", "--workers", "2"])
    assert e.value.code == 2 and "unrecognized arguments: --workers 2" in capsys.readouterr().err
