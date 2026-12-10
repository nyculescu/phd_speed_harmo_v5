"""Audit 1, metrics (post hoc, audit 2026-11-26): the two braking classes on constructed peaks, the binding of a side file to its row,
the rate formulas and the class delay reference on synthetic rows, and T1116's statistic as re-implemented."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.audit1 import metrics as am # noqa: E402
from v5b2.freeway import measures as me # noqa: E402


def cap_steps() -> np.ndarray:
    """A full service-braking step as SUMO computes it, (v_next - v) / 0.1 with v_next = v - 4.5 x 0.1, over a range of speeds."""
    v = np.arange(0.5, 40.0, 0.25)
    return ((v - 4.5 * 0.1) - v) / 0.1


def old_rule(a) -> np.ndarray:
    """measures.py's events_ge45: the peak's bin is 3 or higher, which is peak <= -4.5 in float64."""
    return np.array([me.bin_of(float(x), me.PEAK_EDGES) >= 3 for x in a])


def test_limits_are_the_benchmarks():
    assert am.edges() == (4.49, 4.51)


def test_stored_rule_splits_cap_level_steps_and_the_classes_do_not():
    a = cap_steps()
    assert np.abs(a + 4.5).max() < 1e-12 # every value is the cap
    old = old_rule(a)
    assert old.any() and not old.all() # the defect: rounding decides
    assert (old == (a <= -4.5)).all()
    reach, beyond = am.classes(a)
    assert reach.all() and not beyond.any()


def test_float32_storage_hides_the_split():
    a32 = cap_steps().astype(np.float32)
    assert (a32 == np.float32(-4.5)).all()
    reach, beyond = am.classes(a32)
    assert reach.all() and not beyond.any()


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_just_above_at_and_just_below_the_cap(dtype):
    cap = dtype(-4.5)
    near = np.array([np.nextafter(cap, dtype(0)), cap, np.nextafter(cap, dtype(-10))], dtype)
    reach, beyond = am.classes(near)
    assert reach.all() and not beyond.any()
    reach, beyond = am.classes(np.array([-4.48, -4.52, -3.0, -9.0], dtype))
    assert reach.tolist() == [False, True, False, True]
    assert beyond.tolist() == [False, True, False, True]


def test_values_on_the_limits_themselves():
    reach, _ = am.classes(np.array([-4.49, np.nextafter(-4.49, 0.0)]))
    assert reach.tolist() == [True, False]
    _, beyond = am.classes(np.array([-4.51, np.nextafter(-4.51, -10.0)]))
    assert beyond.tolist() == [False, True]


def test_tolerances_are_nested():
    p = np.array([-4.4, -4.46, -4.495, -4.5, -4.505, -4.54, -4.6])
    got = {t: tuple(int(x.sum()) for x in am.classes(p, t)) for t in am.TOLS}
    assert got == {1e-6: (4, 3), 1e-3: (4, 3), 0.01: (5, 2), 0.05: (6, 1)}


def test_counted_share():
    assert am.counted_share(15, 105, 5) == 0.1
    assert am.counted_share(5, 5, 5) is None
    with pytest.raises(ValueError):
        am.counted_share(106, 105, 5)
    with pytest.raises(ValueError):
        am.counted_share(4, 105, 5)


BRK = np.array([(0, -3.2, 0.3, 310.0, 5.0), (0, -4.5, 0.5, 320.0, 5.0), (0, -4.5, 0.2, 330.0, 5.0), (0, -6.0, 0.4, 340.0, 5.0),
                (1, -4.5, 0.5, 350.0, 5.0), (1, -4.5, 1.0, 360.0, 5.0), (1, -9.0, 0.1, 370.0, 5.0), (1, -4.2, 0.5, 380.0, 5.0),
                (2, -4.0, 0.6, 390.0, 5.0), (2, -4.6, 0.2, 400.0, 5.0)], np.float32)
ROADS = np.array(["3", "4a", "ramp2", "4", "4a", "1", "2", "3a", "4a", "5"])


def test_events_per_class():
    e = am.events(BRK)
    assert {c: (e[c]["n"], e[c]["n_reach"], e[c]["n_beyond"]) for c in am.CLASSES} == {"car": (4, 3, 1), "alks": (4, 3, 1), "truck": (2, 1, 1)}
    assert e["car"]["s_reach"] == pytest.approx(1.1) and e["car"]["s_beyond"] == pytest.approx(0.4)
    assert e["alks"]["s"] == pytest.approx(2.1) and e["alks"]["s_reach"] == pytest.approx(1.6)


def test_side_record():
    s = am.side_record(BRK, ROADS)
    assert s["tol"]["0.01"]["car"][:2] == [3, 1]
    # events, peak -4.5, below -4.5, peak -4.0, at the cap, at the cap in 0.5-s multiples, at the cap but not -4.5, all in 0.5-s multiples,
    # peak -4.51, peak -9.0, below -9.0
    assert s["x32"]["car"] == [4, 2, 1, 0, 2, 1, 0, 1, 0, 0, 0]
    assert s["x32"]["alks"] == [4, 2, 1, 0, 2, 2, 0, 3, 0, 1, 0]
    assert s["x32"]["truck"][3] == 1
    assert s["alks_past"] == [0, 1] # the one ALKS event at -9.0 is in or out by rounding
    assert s["merge2"] == [3, 0] # peaks on 4a or ramp 2: two cars and one ALKS at the cap, none beyond
    # per road: reach, beyond, reach and beyond wide, then their seconds
    assert s["road"]["4a"] == [2, 0, 2, 0, pytest.approx(1.0), 0.0, pytest.approx(1.0), 0.0] # a car and an ALKS at the cap; the truck at -4.0 is neither
    assert s["road"]["5"] == [1, 1, 1, 1, pytest.approx(0.2), pytest.approx(0.2), pytest.approx(0.2), pytest.approx(0.2)] and s["road"]["3"][:4] == [0, 0, 0, 0]
    assert sum(v[0] for v in s["road"].values()) == sum(s["tol"]["0.01"][c][0] for c in am.CLASSES)
    assert len(am.ROAD_VARIANTS) == len(s["road"]["4a"])


def row_for(brk: np.ndarray, counted_at_cap: dict) -> dict:
    """A row whose pack fields describe brk; of each class's cap-level events, counted_at_cap[c] fell on the counted side."""
    r = {"b45_step": 0.5}
    for i, c in enumerate(am.CLASSES):
        x = brk[brk[:, 0] == i]
        pk = [0] * 9
        for p in x[:, 1].astype(float):
            pk[me.bin_of(p, me.PEAK_EDGES)] += 1
        at = int((x[:, 1] == np.float32(-4.5)).sum())
        pk[3] -= at - counted_at_cap.get(c, 0) # float32 -4.5 lands in bin 3; the row's float64 peak may have been above -4.5
        pk[2] += at - counted_at_cap.get(c, 0)
        ah = [0] * 30
        ah[9], ah[10], ah[11], ah[12] = 1, 2, 3, 4
        r |= {f"m_peak_{c}": pk, f"m_events_{c}": len(x), f"m_event_s_{c}": float(x[:, 2].astype(float).sum()), f"m_ah_{c}": ah,
              f"m_dist_m_{c}": 1.0e6, f"m_n_{c}": 400_000}
    return r


@pytest.mark.parametrize("counted", [{"car": 0, "alks": 0}, {"car": 1, "alks": 2}, {"car": 2, "alks": 1}])
def test_bind_accepts_any_rounding_outcome(counted):
    assert am.bind(row_for(BRK, counted), am.events(BRK)) == []


def test_bind_names_what_is_wrong():
    r = row_for(BRK, {"car": 1, "alks": 1})
    r["m_events_car"] += 1
    r["m_peak_alks"][3] += 5
    r["m_event_s_truck"] *= 2
    r["b45_step"] = 50.0
    bad = am.bind(r, am.events(BRK))
    assert len(bad) == 4 and bad[0].startswith("car") and "outside" in bad[1] and bad[2].startswith("truck") and "b45_step" in bad[3]


def test_histogram_bounds_follow_the_packs_bins():
    assert [me.a_bin(x) for x in (-5.2, -4.7, -4.2, -3.9)] == [9, 10, 11, 12]
    assert me.a_bin(-4.5) == 11 and me.a_bin(float(np.nextafter(-4.5, -10.0))) == 10 # the bin edge at the cap has the rounding problem too
    h = am.hist_times(row_for(BRK, {}))
    assert h["t_lt50"] == pytest.approx(0.1 * 3 * 1) # bins 0-9, all classes
    assert h["t_lt40"] == pytest.approx(0.1 * 2 * 6) # bins 0-11, cars and ALKS
    assert h["t_lt40_all"] == pytest.approx(0.1 * 3 * 6)
    assert h["alks_t_lt40"] == pytest.approx(0.6) and h["alks_t_lt50"] == pytest.approx(0.1)


def test_rates():
    assert am.per_kvkm(50.0, 2_000_000.0) == 25.0 # 50 events over 2,000 vehicle-km
    assert am.per_kvs(50.0, 100_000.0) == 0.5
    for f in (am.per_kvkm, am.per_kvs):
        for x in (0.0, None, -1.0):
            with pytest.raises(ValueError):
                f(1.0, x)


def plain(arm: str, ttc: float, vs: float, n: float) -> dict:
    return {"name": f"S|{arm}", "seed": 1, "q": 5300.0, "ttc_net": ttc, "vs": vs, "dist": 20.0 * vs, "N": n, "all_delay": 1000.0}


def test_equal_counts_differ_as_rates_when_vehicles_wait_outside():
    a, b = am.flat(plain("a", 100.0, 500_000.0, 500_000.0)), am.flat(plain("b", 100.0, 250_000.0, 500_000.0))
    assert a["ttc_net"] == b["ttc_net"]
    assert a["ttc_net_vs"] == pytest.approx(0.2) and b["ttc_net_vs"] == pytest.approx(0.4)
    assert a["ttc_net_km"] == pytest.approx(10.0) and b["ttc_net_km"] == pytest.approx(20.0)
    assert a["pending_vs"] == 0.0 and b["pending_vs"] == 250_000.0


def test_missing_exposure_raises():
    with pytest.raises(ValueError):
        am.flat(plain("a", 100.0, 0.0, 500_000.0))


def packed(dist_step: float = 3.0e6) -> dict:
    return {"name": "TRUCK|nc", "seed": 7, "q": 5300.0, "N": 600_000.0, "vs": 500_000.0, "dist": 3.0e6, "dist_step": dist_step, "ttc_net": 600.0, "all_delay": 600_000.0 - 3.0e6 / am.REF,
            "b45_step": 12.0, "pk": {"car": [9, 8, 7, 6, 5, 0, 0, 0, 0], "alks": [1, 1, 1, 4, 0, 0, 0, 0, 0], "truck": [0] * 9},
            "dist_c": {"car": 1.5e6, "alks": 1.2e6, "truck": 0.3e6}, "n_c": {"car": 2_500_000, "alks": 2_000_000, "truck": 500_000},
            "t_lt40": 30.0, "t_lt50": 3.0, "t_lt40_all": 31.0, "alks_t_lt40": 20.0, "alks_t_lt50": 1.0, "b45_merge2": 4.0, "ttc_away": 300.0, "away_vs": 300_000.0, "away_m": 6.0e6,
            "side": {"tol": {f"{t:g}": {"car": [40, 5, 9.0, 1.0], "alks": [20, 0, 6.0, 0.0], "truck": [0, 0, 0.0, 0.0]} for t in am.TOLS}, "merge2": [30, 2], "alks_past": [0, 2]}}


def test_flat_pack_record():
    x = am.flat(packed())
    assert x["events_ge45"] == 15.0
    assert (x["ev_reach45"], x["ev_beyond45"], x["s_reach45"], x["alks_ev_reach45"]) == (60.0, 5.0, 15.0, 20.0)
    assert x["ev_reach45_km"] == pytest.approx(60.0 / 3.0) and x["ev_reach45_vs"] == pytest.approx(1000.0 * 60.0 / 500_000.0)
    assert x["b45_step_km"] == pytest.approx(4.0)
    assert x["ttc_away_km"] == pytest.approx(50.0) and x["ttc_away_vs"] == pytest.approx(1.0)
    assert x["truck_dist_share"] == pytest.approx(0.1)
    assert (x["alks_past_ex"], x["alks_past"], x["alks_past_in"]) == (0.0, 0.0, 2.0)
    assert x["all_delay_cls"] < x["all_delay_cap"] < x["all_delay"] # slower references leave less delay


def test_class_distances_must_add_up():
    with pytest.raises(ValueError):
        am.flat(packed(dist_step=3.1e6))


def test_class_reference_speeds():
    from v5b2.freeway import vehicles as fl
    assert (am.CAR_SF, am.TRUCK_SF, am.TRUCK_MAX, am.TRUCK_SHARE) == (fl.CAR_SF, fl.TRUCK_SF, fl.TRUCK_MAX, fl.B_TRUCK_SHARE)
    assert am.REF == pytest.approx(fl.LIMIT)
    h = am.inv_speed()
    assert h["desired"]["alks"] == h["stored"]["car"] == 1.0 / am.REF
    assert h["desired"]["car"] > 1.0 / (0.98 * am.REF) # the mean of 1 / x is above 1 / the mean
    assert h["desired"]["truck"] >= 1.0 / am.TRUCK_MAX == h["cap"]["truck"]
    rng = np.random.default_rng(1)
    car = np.mean([1.0 / (fl._normc(rng, *fl.CAR_SF) * fl.LIMIT) for _ in range(40_000)])
    truck = np.mean([1.0 / min(fl._normc(rng, *fl.TRUCK_SF) * fl.LIMIT, fl.TRUCK_MAX) for _ in range(40_000)])
    assert h["desired"]["car"] == pytest.approx(car, rel=2e-3) and h["desired"]["truck"] == pytest.approx(truck, rel=2e-3)


def test_class_delay():
    h = am.inv_speed()
    only_alks = {"alks": 2.0e6, "car": 0.0, "truck": 0.0}
    assert am.class_delay(1.0e5, only_alks, h["desired"]) == pytest.approx(1.0e5 - 2.0e6 / am.REF)
    mixed = am.fleet_dist(2.0e6, 0.4)
    assert sum(mixed.values()) == pytest.approx(2.0e6) and mixed["truck"] == pytest.approx(0.075 * 2.0e6)
    assert am.class_delay(1.0e5, mixed, h["cap"]) == pytest.approx(1.0e5 - 1.85e6 / am.REF - 0.15e6 / 25.0)
    assert am.class_delay(1.0e5, mixed, h["desired"]) < am.class_delay(1.0e5, mixed, h["stored"])


def test_effect16_on_known_differences():
    n = 50
    o = 100.0 + np.arange(n, dtype=float)
    P = np.repeat(o[:, None], 5, axis=1) - 10.0
    same_draw = (np.arange(n)[None, :], np.arange(5)[None, :])
    x = am.effect16(P, o, -1, same_draw, False)
    assert x["e"] == pytest.approx(10.0 / np.median(o) * 100.0) and x["lo"] == pytest.approx(x["e"]) and x["hi"] == pytest.approx(x["e"])
    t = am.effect16(P, o, -1, same_draw, True)
    assert t["e"] == pytest.approx(10.0 * n / o.sum() * 100.0) and t["totals"]
    assert np.isnan(am.effect16(P, np.zeros(n), -1, same_draw, False)["e"])
    idx = am.draw16(n, 5, 200, np.random.default_rng(3))
    y = am.effect16(P + np.random.default_rng(4).normal(0, 3, P.shape), o, -1, idx, False)
    assert y["lo"] <= y["e"] <= y["hi"]


def test_lines_of_the_benchmark_rule():
    assert am.line16("TTC < 3 s", {"e": 6.0, "lo": 0.1}) and not am.line16("TTC < 3 s", {"e": 4.9, "lo": 0.1}) and not am.line16("TTC < 3 s", {"e": 9.0, "lo": 0.0})
    assert am.line16("braking harder than the limit", {"e": -9.0, "lo": -4.9}) and not am.line16("braking harder than the limit", {"e": 3.0, "lo": -5.0})
    assert am.line16("delay", {"e": 0.0, "lo": -0.9}) and not am.line16("delay", {"e": 0.0, "lo": -1.0})


def test_labels_and_matching():
    assert [am.sign_label(lo, hi) for lo, hi in ((0.1, 2.0), (-2.0, -0.1), (-1.0, 1.0), (0.0, 1.0))] == ["better", "worse", "unclear", "unclear"]
    am.must_match("x", {"pt": 1.0 + 1e-12}, {"pt": 1.0}, ("pt",))
    with pytest.raises(RuntimeError):
        am.must_match("x", {"pt": 1.001}, {"pt": 1.0}, ("pt",))


def test_slim_reads_a_side_file_and_stops_on_a_foreign_one(tmp_path):
    np.savez_compressed(tmp_path / "S__nc__5300__1.npz", v=np.zeros((2, 2), np.float32), n=np.zeros((2, 2), np.float32), brk=BRK, brk_road=ROADS)
    road = {"1": {"rest": 10.0}, "4a": {"rest": 5.0}, "pending_main": {"rest": 3.0}}
    r = row_for(BRK, {"car": 1, "alks": 1}) | {"name": "S|nc", "seed": 1, "q": 5300.0, "m_st_file": "S__nc__5300__1.npz", "all_delay": 9.0, "N": 18.0,
                                               "m_road_ttc3": {"1": {"rest": 2}, "4a": {"rest": 7}}, "m_road_vs": road, "m_road_dist": road, "cfg": {}}
    d = am.slim(r, tmp_path)
    assert d["side"]["tol"]["0.01"]["alks"][:2] == [3, 1] and d["side"]["merge2"] == [3, 0]
    assert (d["ttc_away"], d["away_vs"], d["pend_vs"], d["net_vs"]) == (2.0, 10.0, 3.0, 15.0)
    assert "b45_merge2" not in d # no split, so the row has no b45_step_g_ counters to read as 0
    assert am.slim(r | {"cfg": {"split": True}, "b45_step_g_4a": 0.3}, tmp_path)["b45_merge2"] == 0.3
    assert json.loads(json.dumps(d)) == d # the compact record survives its file
    assert am.slim(r | {"m_road_ge45": {"4a": 2, "ramp2": 1, "1": 1, "2": 1, "4": 1, "5": 1}}, tmp_path)["side"]["road"]["4a"][:2] == [2, 0]
    with pytest.raises(RuntimeError):
        am.slim(r | {"m_road_ge45": {"4a": 4}}, tmp_path) # more events on 4a than reach the cap there
    r["m_events_alks"] = 99
    with pytest.raises(RuntimeError):
        am.slim(r, tmp_path)
    with pytest.raises(RuntimeError):
        am.slim(r | {"m_st_file": "absent.npz"}, tmp_path)


@pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")
def test_sim_stored_run_again_binds_and_keeps_its_braking_fields(tmp_path):
    """One stored S6 no-control run again, with the pack: the braking fields equal the stored row's and the new side file binds."""
    rows = am.RUNS / am.STUDIES["s6"][0][0]
    if not rows.is_file():
        pytest.skip("the stored S6 rows are not on this machine")
    stored = next(r for r in map(json.loads, rows.open()) if r["name"] == "S|nc" and r["seed"] == 7_480_400)
    from v5b2.freeway import evaluate as ev
    cfg = stored["cfg"] | {"measure": str(tmp_path / "st")}
    row = ev.run_one((stored["name"], cfg, stored["q"], stored["seed"], str(tmp_path / "rd")))
    for k in ("b3_step", "b45_step", "alks_b45_step", "b45_net", "m_peak_car", "m_peak_alks", "m_peak_truck", "m_events_car", "m_events_alks"):
        assert row[k] == stored[k], k
    brk, _ = am.load_side(tmp_path / "st" / row["m_st_file"])
    assert am.bind(row, am.events(brk)) == []


def test_limit_approach_step_sits_on_the_benchmarks_upper_limit():
    """SUMO brakes for a lower limit ahead at the cap plus NUMERICAL_EPS per step: -4.51 m/s², which `a < -4.51` splits by rounding."""
    a = am.cap_step(np.arange(0.5, 40.0, 0.25), am.LIMIT_STEP)
    assert np.abs(a + 4.51).max() < 1e-12
    counted = a < -4.51 # the rule of the benchmark's b451
    assert counted.any() and not counted.all()
    _, beyond = am.classes(a)
    assert (beyond == counted).all() # the 0.01 class inherits the split
    reach, beyond = am.classes(a, am.TOL_WIDE)
    assert reach.all() and not beyond.any() # the wide class does not
    a32 = a.astype(np.float32)
    assert am.classes(a32)[1].all() and not am.classes(a32, am.TOL_WIDE)[1].any() # float32 storage puts every one beyond at 0.01


def test_rounding_by_speed_is_the_pattern_thread_3_reported():
    r = am.rounding_by_speed()
    cap = {k: v["a<=-4.5 on the cap step"] for k, v in r.items()}
    assert cap["1-2 m/s"] == 0.0 and cap["4-8 m/s"] == 1.0 and cap["8-16 m/s"] < 0.1 and cap["16-32 m/s"] == 0.0 and cap["32-40 m/s"] > 0.9
    lim = {k: v["a<-4.51 on the limit step"] for k, v in r.items()}
    assert lim["8-16 m/s"] < 0.1 and lim["16-32 m/s"] > 0.9 # at motorway speeds the limit step counts as "harder than the limit"


def test_alks_past_bounds_bracket_the_emergency_cap():
    brk = np.array([(1, -9.0, 0.1, 1.0, 0.0), (1, -6.0, 0.1, 1.0, 0.0), (1, -9.5, 0.1, 1.0, 0.0), (1, -4.8, 0.1, 1.0, 0.0), (0, -9.0, 0.1, 1.0, 0.0)], np.float32)
    s = am.side_record(brk, np.array(["1"] * 5))
    assert s["alks_past"] == [1, 2] # -6.0 always; the event at -9.0 by rounding
    assert s["x32"]["alks"][9:] == [1, 1] and s["x32"]["car"][9] == 1


def test_stand_ins_read_both_margins_and_the_alks_exposure():
    d = packed()
    d["alks_b45_step"] = 6.0
    d["side"]["tol"]["0.05"] = {"car": [40, 2, 9.0, 0.4], "alks": [20, 0, 6.0, 0.0], "truck": [0, 0, 0.0, 0.0]}
    x = am.stand_ins(d)
    assert set(x) == set(am.VARIANTS) | {f"alks_{k}" for k in am.VARIANTS}
    assert (x["b45_step"], x["alks_b45_step"]) == (12.0, 6.0)
    assert (x["ev_beyond45"], x["ev_beyond45@0.05"], x["s_beyond45@0.05"]) == (5.0, 2.0, 0.4)
    assert (x["alks_t_lt40"], x["t_lt50"]) == (20.0, 3.0)
    assert x["alks_b45_step_km"] == pytest.approx(6.0 / 1.2) and x["alks_b45_step_vs"] == pytest.approx(1000.0 * 6.0 / 200_000.0)
    del d["side"]
    with pytest.raises(ValueError):
        am.stand_ins(d)


def test_swap_replaces_only_the_two_braking_fields():
    T = {("S", "nc"): {1: {"b45_step": 3.0, "alks_b45_step": 2.0, "collisions": 1, "end_stop2": 7.0}}}
    SI = {("S", "nc"): {1: {"ev_beyond45": 0.5, "alks_ev_beyond45": 0.25}}}
    assert am.swap(T, SI, "ev_beyond45")[("S", "nc")][1] == {"b45_step": 0.5, "alks_b45_step": 0.25, "collisions": 1, "end_stop2": 7.0}
    assert T[("S", "nc")][1]["b45_step"] == 3.0 # the stored rows stay as they are


def test_diff_tree():
    assert am.diff_tree({"a": (1.0, 2.0), "b": [True, None, "x"]}, {"a": [1.0, 2.0 + 1e-12], "b": [True, None, "x"]}) == []
    assert am.diff_tree({"a": [1.0, 2.1]}, {"a": [1.0, 2.0]}) == ["/a/1"]
    assert am.diff_tree({"a": 1}, {"a": 1, "b": 2}) == ["/"]
    assert am.diff_tree([False], [True]) == ["/0"]


def test_m2_other_fails():
    from types import SimpleNamespace
    rm = SimpleNamespace(FULL_UB=0.05, COLL_EXCESS=0.05, DRAIN_VEH=2.0, BIND_LB=0.5)
    x = {"full_ub": 0.06, "coll_excess": 0.0, "stuck_rows": 0, "drain_excess": {"backlog": 2.5, "ramp1_queue": 0.1}, "cut_lb95": 0.4}
    assert am.m2_other_fails(x, rm) == ["full_ub", "drain_excess backlog", "cut_lb95 below the binding bar"]


def test_m2_braking_bound_is_decided_by_rounding_on_the_stored_field():
    """Two arms with the same events at and beyond the cap fail M2's braking bound when rounding counts more cap-level steps in one."""
    rm, _ = am.readers2()
    import read6
    n = 60
    st = read6.Stat(n)
    reach = np.random.default_rng(0).integers(90, 110, n).astype(float)
    beyond = np.full(n, 10.0)
    base, var = beyond + 0.3 * (reach - beyond), beyond + 0.6 * (reach - beyond)
    fails = lambda num, den: (lambda p, lo, _: p > rm.BRAKE_RATIO and lo > rm.BRAKE_LB)(*rm.boot_ratio(st, num, den, "mean"))
    assert fails(var, base)
    assert not fails(reach, reach) and not fails(beyond, beyond)


def test_jerk_per_second_of_exposure():
    a = {"name": "X1|nc", "seed": 1, "jerk_step": 1.2e6, "jerk": 2.4e5, "vs": 8.0e5, "n_c": {"car": 4_000_000, "alks": 3_000_000, "truck": 1_000_000}}
    b = a | {"vs": 6.0e5, "n_c": {"car": 3_000_000, "alks": 2_250_000, "truck": 750_000}}
    ra, rb = am.jerk_rates(a), am.jerk_rates(b)
    assert ra["jerk_step"] == rb["jerk_step"] # equal sums, as the stored column shows them
    assert ra["jerk_step/vs"] == pytest.approx(1.5) and rb["jerk_step/vs"] == pytest.approx(2.0) # a has more exposure
    assert ra["jerk/vs"] == pytest.approx(0.3) and ra["jerk_step/vs10"] == pytest.approx(1.5) and ra["vs/vs10"] == pytest.approx(1.0)
    assert "jerk_step/vs10" not in am.jerk_rates({k: v for k, v in a.items() if k != "n_c"})
    for bad in ({"vs": 0.0}, {"vs": None}, {"n_c": {"car": 0, "alks": 0, "truck": 0}}):
        with pytest.raises(ValueError):
            am.jerk_rates(a | bad)


def test_flips():
    assert am.flips({"a": 1.0, "b": 2.0, "c": 3.0}, {"a": 1.0, "b": 3.0, "c": 2.0}) == [("b", "c")]
    assert am.flips({"a": 1.0, "b": 1.0}, {"a": 2.0, "b": 1.0}) == [] # a tie orders nothing


def test_only_first_hit_counters_read_0_and_any_other_gap_raises():
    """An absent first-hit counter is 0; a None, or an absent key that is not a first-hit counter, stops the reading (repair round 2)."""
    x = am.flat(plain("a", 100.0, 500_000.0, 500_000.0))
    assert x["b45_step"] == 0.0 and x["alks_full_events"] == 0.0 # first-hit counters that never fired
    assert "passed" not in x and "b449" not in x and "alks_b449_step" not in x # never carried: left out, not 0
    for k in ("collisions", "delay", "b45_step", "all_delay"):
        with pytest.raises(ValueError):
            am.flat(plain("a", 100.0, 500_000.0, 500_000.0) | {k: None})
    with pytest.raises(ValueError):
        am.flat({k: v for k, v in plain("a", 100.0, 500_000.0, 500_000.0).items() if k != "N"})
    t16 = {"name": "nominal|1|V0c0", "seed": 1, "b449": 3.0}
    assert am.need(t16, "alks_b451_step") == 0.0 # a first-hit counter of t1116/core's rows
    with pytest.raises(ValueError):
        am.need({"name": "S|nc", "seed": 1}, "alks_b451_step")
    with pytest.raises(ValueError):
        am.val({"a": None}, "a", "S|nc 1")
    with pytest.raises(ValueError):
        am.val({}, "a", "S|nc 1")


def test_arm_row_stops_on_a_value_a_run_lacks():
    full = {"N": 600.0, "vs": 590.0, "pending_vs": 10.0, "brake_net": 9.0, "b3_step": 10.0, "b45_net": 3.0, "b45_step": 3.1, "ttc_half": 5.0, "ttc_net": 5.0,
            "collisions": 0.0, "finished_pct": 80.0, "all_delay": 100.0, "alks_b45_step": 1.0, "brake45": 1.0, "passed": 500.0}
    A = {1: dict(full), 2: dict(full)}
    assert am.arm_row(A)["runs"] == 2
    del A[2]["passed"]
    with pytest.raises(ValueError):
        am.arm_row(A)
    A[2]["passed"], A[2]["b449"] = 500.0, 4.0 # one run with the T1116 fields and one without
    with pytest.raises(ValueError):
        am.arm_row(A)


def test_bind_roads():
    side = am.side_record(BRK, ROADS)
    assert am.bind_roads({"m_road_ge45": {"4a": 2, "ramp2": 1, "4": 1, "1": 1, "2": 1, "5": 1}}, side) == []
    assert am.bind_roads({"m_road_ge45": {"4a": 0, "4": 1, "2": 1, "5": 1}}, side) == [] # rounding put every cap event on the other side
    bad = am.bind_roads({"m_road_ge45": {"4": 1, "2": 1, "5": 0, "junction": 1}}, side)
    assert len(bad) == 2 and bad[0].startswith("5") and bad[1].startswith("junction")


def test_swap_c1_replaces_the_braking_fields_and_the_group_of_the_variant():
    rc = am.readers()[0]
    side = am.side_record(BRK, ROADS)
    SI = {("E30", "nc"): {1: {"ev_beyond45": 2.0, "alks_ev_beyond45": 1.0, "s_reach45": 4.0, "alks_s_reach45": 2.0, "t_lt50": 0.3, "alks_t_lt50": 0.1, "road": side["road"]}}}
    T = {("E30", "nc"): {1: {"b45_step": 9.0, "events_ge45": 8.0, "alks_b45_step": 5.0, "g_b45": {"merge2": 7.0}, "g_ge45": {"merge2": 6.0}, "passed": 3.0}}}
    ev = am.swap_c1(rc, T, SI, "ev_beyond45")[("E30", "nc")][1]
    assert (ev["b45_step"], ev["events_ge45"], ev["alks_b45_step"], ev["passed"]) == (2.0, 2.0, 1.0, 3.0)
    assert ev["g_b45"] == {"merge2": 7.0} and ev["g_ge45"] == rc.by_group({g: v[1] for g, v in side["road"].items()})
    assert (ev["g_ge45"]["down"], ev["g_ge45"]["event"], ev["g_ge45"]["merge2"]) == (2.0, 1.0, 0.0) # beyond: the car on 4, the truck on 5, the ALKS at -9 on 2
    s = am.swap_c1(rc, T, SI, "s_reach45")[("E30", "nc")][1]
    assert s["g_ge45"] == {"merge2": 6.0} and s["g_b45"]["merge2"] == pytest.approx(1.2)
    t = am.swap_c1(rc, T, SI, "t_lt50")[("E30", "nc")][1]
    assert (t["b45_step"], t["g_b45"], t["g_ge45"]) == (0.3, {"merge2": 7.0}, {"merge2": 6.0}) # no group stand-in for a histogram bound
    assert T[("E30", "nc")][1]["b45_step"] == 9.0


def test_below():
    means = {"w0": 1.0, "w1": 3.0, "a": 2.5, "b": 1.5}
    assert am.below(means, ("w0", "w1"), ("a", "b")) == {"a": True, "b": False}


def test_cf_arm_medians_follow_read_cf():
    from types import SimpleNamespace
    arr = {("w0", "k"): np.array([1.0, 3.0]), ("w1", "k"): np.array([3.0, 5.0]), ("r", "k"): np.array([2.0, 2.0]),
           ("w0", "all_delay"): np.array([1.0, 1.0]), ("w1", "all_delay"): np.array([1.0, 1.0]), ("r", "all_delay"): np.array([0.5, 0.5])}
    rcf = SimpleNamespace(V3W=("w0", "w1"), col=lambda a, k: arr[(a, k)])
    assert am.cf_arm_medians(rcf, ["r"], ("all_delay", "k")) == [{"arm": "r", "all_delay": 0.5, "k": 2.0}, {"arm": "v3w", "all_delay": 1.0, "k": 3.0}]
