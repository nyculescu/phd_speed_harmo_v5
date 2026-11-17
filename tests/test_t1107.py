"""T1107 build (protocol t1107.md rev. 2, §9.1): truck-ALKS assignment and type, the ramp, scenario draws, arms, seeds, training checks."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis/t1107")]
import study  # noqa: E402
import tbcheck  # noqa: E402
from v5b2.freeway import environments as be, merge_bind_check as bm, vehicles as fl  # noqa: E402
from v5b2.freeway.disturbances import random_slowdown  # noqa: E402

SEED = 7_518_002


@pytest.fixture(autouse=True)
def restore_vehicle_globals():
    """bm.setup applies the v199 plant to the vehicle module's globals; test files run after this one expect the defaults."""
    import copy
    import types
    keep = {k: copy.deepcopy(v) for k, v in vars(fl).items()
            if not k.startswith("__") and not isinstance(v, (types.ModuleType, types.FunctionType, type))}
    yield
    for k, v in keep.items():
        setattr(fl, k, v)


def demand(share: float, seed: int = SEED):
    return fl.FleetDemand(seed, [(0.0, 1800.0, 5300.0)], bm.setup(share, 0.1))


def test_truck_alks_nest_and_count():
    sets = {s: {v.vid for v in demand(s).veh if v.truck_body} for s in (0.5, 0.925, 0.95, 0.975, 1.0)}
    trucks = {v.vid for v in demand(0.5).veh if v.cls == "truck"}
    assert not sets[0.5] and not sets[0.925]
    assert sets[0.95] <= sets[0.975] <= sets[1.0] == trucks and len(sets[0.95]) < len(sets[1.0])


def test_truck_alks_keeps_every_other_draw():
    a, b = demand(0.925).veh, demand(1.0).veh
    assert [(v.vid, v.depart, v.lane, v.length, v.width) for v in a] == [(v.vid, v.depart, v.lane, v.length, v.width) for v in b]
    for x, y in zip(a, b):
        if y.truck_body:
            assert x.cls == "truck" and y.cls == "alks" and y.sf == 1.0 and y.tau == fl.ALKS_TAU and y.desired == fl.TRUCK_MAX
        else:
            assert (x.cls, x.sf, x.tau) == (y.cls, y.sf, y.tau)


def test_full_share_float_edge():
    assert 1.0 - fl.B_TRUCK_SHARE == 0.925
    assert all(v.cls == "alks" for v in demand(1.0).veh)


def test_truck_alks_vtype():
    veh = demand(1.0).veh
    v = next(v for v in veh if v.truck_body)
    car = next(v for v in veh if v.cls == "alks" and not v.truck_body).vtype_xml()
    model = car.split('carFollowModel="')[1].split('"')[0]     # the plant's ALKS model (IDM on v199), whatever it is
    x = v.vtype_xml()
    for k, val in (("vClass", "trailer"), ("maxSpeed", "25"), ("accel", "1.1"), ("decel", "4"), ("emergencyDecel", "7"), ("carFollowModel", model), ("tau", "1.6")):
        assert f'{k}="{val}"' in x, (k, x)
    assert float(x.split('length="')[1].split('"')[0]) >= fl.TRUCK_LEN[0]


def test_human_truck_vtype_unchanged_at_half():
    t = next(v for v in demand(0.5).veh if v.cls == "truck")
    assert not t.truck_body and 'vClass="trailer"' in t.vtype_xml() and 'carFollowModel="Krauss"' in t.vtype_xml()


def test_ramp_profile():
    p = be.ramp_profile((4600.0, 5900.0), 300.0, 1800.0)
    assert len(p) == 26 and p[0] == (0.0, 300.0, 4600.0)
    assert [x[0] for x in p[1:]] == [300.0 + 60.0 * i for i in range(25)] and p[-1][1] == 1800.0
    assert p[1][2] == pytest.approx(4600.0 + 1300.0 * 0.5 / 25) and p[-1][2] == pytest.approx(5900.0 - 1300.0 * 0.5 / 25)
    assert all(a[2] < b[2] for a, b in zip(p[1:], p[2:]))


def test_ramp_arrivals_follow_profile():
    p = be.ramp_profile((4500.0, 6000.0), 300.0, 1800.0)
    d = fl.FleetDemand(SEED, p, bm.setup(0.5, 0.1)).depart_times
    first, last = sum(300.0 <= t < 600.0 for t in d), sum(1500.0 <= t < 1800.0 for t in d)
    assert first < last


def test_scenario_draws():
    q0, q1, s = study.draws(7_520_000, 0.0, 0.5)
    q0b, q1b, sb = study.draws(7_520_000, 0.5, 1.0)
    assert (q0, q1) == (q0b, q1b) and sb == pytest.approx(0.5 + s)
    assert all(4500.0 <= x <= 6000.0 for x in (q0, q1))


def test_scenario_table_committed_and_complete():
    rows = study.load_scenarios()
    assert len(rows) == 960 and len({x["id"] for x in rows}) == 960
    for part, (lo, hi, ref, first) in study.WINDOWS.items():
        w = [x for x in rows if x["part"] == part]
        assert len(w) == 200 and all(lo <= x["share"] <= hi and x["ref"] == ref for x in w)
        assert {x["seed"] for x in w} == set(range(first, first + 200))
    assert all(x["slowdown"] == random_slowdown(x["seed"]) for x in rows[:50])
    seeds = [x["seed"] for x in rows]
    assert all(7_519_000 <= s <= 7_520_799 for s in seeds)


def test_arms():
    names = study.arm_names()
    assert len(names) == 56 and len(set(names)) == 56 and "nc" in names and "p333" in names and "MPC-F" in names
    c = study.arm_cfg("p333", 0.75, (5000.0, 5500.0))
    stored = study.ARMS["rules"]["p333"]
    assert c["ctrl"]["cav_rule"] == stored["ctrl"]["cav_rule"] and c["ctrl"]["env"] == {**stored["ctrl"]["env"], "perturb": {"kind": "random"}}
    assert c["share"] == 0.75 and c["ramp"] == [5000.0, 5500.0] and c["t1107"] is True
    assert {k: v for k, v in c.items() if k not in ("ctrl", "share", "ramp", "t1107")} == {k: v for k, v in stored.items() if k != "ctrl"}
    nc = study.arm_cfg("nc", 0.5, None, perturb=None)
    assert "ctrl" not in nc and "ramp" not in nc
    p = study.arm_cfg("M6c3", 0.6, (4500.0, 4500.0))
    assert p["ctrl"]["pt"] == str(study.RUNS / "train_M6/C3_final.pt") and p["ctrl"]["env"]["hold"] == 10.0


def test_jobs_unique():
    rows = study.load_scenarios()[:10]
    j = study.jobs(rows, study.arm_names(), "/tmp/rd")
    assert len({(n, q, s) for n, _, q, s, _ in j}) == 560


def test_training_env():
    e1, e6 = study.env_for("M1", {"0.25": {}}), study.env_for("M6", {"0.5": {}})
    assert e1["share"] == 0.25 and "share_range" not in e1 and e6["share_range"] == [0.5, 1.0] and "share" not in e6
    assert "ref" not in e1["plant"] and e1["plant"]["ref_share"] == {"0.25": {}} and e1["seed0"] == study.SEED0
    assert {k: v for k, v in e1["plant"].items() if k != "ref_share"} == {k: v for k, v in study.ENV_V3["plant"].items() if k != "ref"}


def test_training_seeds_in_range():
    seeds = [tbcheck.expected_seed(i, e, u) for i in range(5) for e in range(3) for u in (0, 499)]
    assert min(seeds) == 7_510_001 and max(seeds) <= study.TRAIN_LAST
    assert be.SHARE_SALT != 910_000


def test_expected_share():
    x = tbcheck.expected_share("M5", 7_510_123)
    assert 0.25 <= x <= 0.5 and x == tbcheck.expected_share("M5", 7_510_123) and tbcheck.expected_share("M3", 1) == 0.75


def test_collapse_rule():
    r = np.r_[np.linspace(-1.0, 0.0, 100), np.zeros(400)] + np.tile(np.arange(7) * 0.01, 72)[:500]
    a, b, s, ok = tbcheck.collapse(r)
    assert ok and b > 0
    r2 = np.r_[np.zeros(400), -np.ones(100)]
    assert not tbcheck.collapse(r2)[3]


def test_data_files():
    assert json.loads((study.DATA / "env_v3.json").read_text()) == study.ENV_V3
    assert len(study.ARMS["rules"]) == 26


def planted(scen: list, effect: dict) -> dict:
    """Rows where arm a has delay base × (1 + effect[a]) on every scenario; other metrics equal."""
    import read
    T = {}
    for x in scen:
        base = 1000.0 + x["seed"] % 97
        for a in study.arm_names():
            e = effect.get(a[:2] if a[:2] in study.TRAININGS and a[2:3] == "c" else a, 0.0)
            T[(x["id"], a)] = {"name": f"{x['id']}|{a}", "all_delay": base * (1 + e), "ttc_net": 50.0, "passed": 4000.0, "N": 1.0}
    return T


def test_reader_on_planted_rows():
    import read
    scen = [x for x in study.load_scenarios() if x["part"] in ("W2", "F50")]
    T = planted(scen, {"M5": -0.10, "p333": 0.05})
    res = read.read(T, scen, set(), list(study.TRAININGS) + ["p333", "nc"])
    w2 = res["W2"]
    assert w2["ref"] == "M2" and w2["n"] == 200 and sum(v for k, v in w2["splits"].items() if k.startswith("share")) == 200
    d = w2["effects"]["all"]["M5"]["delay"]
    assert d["s1"][0] == pytest.approx(10.0, abs=0.6) and d["s2"][:3] == pytest.approx([10.0, 10.0, 10.0])
    assert w2["effects"]["all"]["p333"]["delay"]["s2"][0] == pytest.approx(-5.0)
    assert w2["effects"]["all"]["M1"]["close"]["s1"][:3] == [0.0, 0.0, 0.0]
    assert "M2" not in w2["effects"]["all"] and res["F50"]["ref"] == "M2"
    assert w2["spread"]["M5"]["leave_one_out"][0]["delay"][0] == pytest.approx(d["s1"][0])


def test_reader_drops_a_scenario_everywhere():
    import read
    scen = [x for x in study.load_scenarios() if x["part"] == "W4"]
    T = planted(scen, {})
    res = read.read(T, scen, {scen[0]["id"]}, list(study.TRAININGS) + ["nc"])
    assert res["W4"]["n"] == 199 and "share above 0.925 (truck-ALKS)" in res["W4"]["splits"]
    assert sum(v for k, v in res["W4"]["splits"].items() if k.startswith("share 0")) == 199


def _fake_run(j):
    """A stand-in for evaluate.run_one: one named run kills its worker without a Python exception."""
    import os
    if j[0] == CRASH:
        os._exit(3)
    return {"name": j[0]}


CRASH = "W1|7520002|p333"     # a constant: a spawned worker imports this module again


def test_slice_isolates_a_dead_worker_and_resumes(tmp_path):
    import evaluate_slice as es
    rows = [x for x in study.load_scenarios() if x["part"] == "W1"][:6]
    assert f"{rows[2]['id']}|p333" == CRASH
    res = es.slice_run("rules", 0, tmp_path, 4, fn=_fake_run, rows=rows, arm_list=["nc", "p333"])
    assert res["dropped_scenarios"] == [rows[2]["id"]]
    names = {json.loads(x)["name"] for x in (tmp_path / "rules_0.jsonl").read_text().splitlines()}
    assert len(names) == 11 and f"{rows[2]['id']}|p333" not in names
    with (tmp_path / "rules_0.jsonl").open("a") as f:
        f.write('{"name": "cut')
    res2 = es.slice_run("rules", 0, tmp_path, 4, fn=_fake_run, rows=rows, arm_list=["nc", "p333"])
    assert res2 == res and len((tmp_path / "rules_0.jsonl").read_text().splitlines()) == 11


def test_reader_checks_rows_against_scenarios():
    import read
    scen = [x for x in study.load_scenarios() if x["part"] == "W3"][:3]
    T = {(x["id"], "nc"): {"share": x["share"], "ramp": [x["start"], x["end"]], "seed": x["seed"]} for x in scen}
    assert read.scenario_faults(T, scen) == []
    T[(scen[1]["id"], "nc")]["share"] += 0.01
    assert read.scenario_faults(T, scen) == [f"{scen[1]['id']}|nc"]


def test_policy_manifest(tmp_path):
    import hashlib
    import policy_manifest as pm
    sums = []
    for k, ms in enumerate((study.TRAININGS[:3], study.TRAININGS[3:])):     # two machines, three trainings each
        lines = []
        for m in ms:
            (tmp_path / f"train_{m}").mkdir()
            for i in range(study.LEARNERS):
                b = f"{m}{i}".encode()
                (tmp_path / f"train_{m}/C{i}_final.pt").write_bytes(b)
                lines.append(f"{hashlib.sha256(b).hexdigest()}  train_{m}/C{i}_final.pt")
        sums.append(tmp_path / f"sums_{k}")
        sums[-1].write_text("\n".join(lines) + "\n")
    assert len(pm.manifest(tmp_path, sums)) == 30 and (tmp_path / "policies.sha256").exists()
    (tmp_path / "train_M3/C2_final.pt").write_bytes(b"other")
    with pytest.raises(SystemExit):
        pm.manifest(tmp_path, sums)
    with pytest.raises(SystemExit):
        pm.manifest(tmp_path, sums[:1])


def test_ramp_check_can_fail():
    import checks
    ramp = (4600.0, 5900.0)
    edges = np.arange(0.0, 1860.0, 60.0)
    follows = np.histogram(fl.FleetDemand(study.SEEDS_SMOKE[3], be.ramp_profile(ramp, 300.0, 1800.0), bm.setup(0.5, 0.1)).depart_times, bins=edges)[0]
    flat = np.histogram(fl.FleetDemand(study.SEEDS_SMOKE[3], [(0.0, 1800.0, 4600.0)], bm.setup(0.5, 0.1)).depart_times, bins=edges)[0]
    assert checks.ramp_ok(checks.ramp_z(ramp, follows)) and not checks.ramp_ok(checks.ramp_z(ramp, flat))


def test_demand_ramp_survives_the_vehicle_sets():
    """The env's per-reset vehicle sets include `ramp` (ramp-route vehicle ids); the demand ramp must not share that name."""
    env = be.make(ramp=(4600.0, 5900.0), levels=(4600.0,))
    env.dem = fl.FleetDemand(SEED, be.ramp_profile(env.demand_ramp, 300.0, 1800.0), bm.setup(0.5, 0.1))
    env._demand_sets()
    assert env.demand_ramp == (4600.0, 5900.0) and isinstance(env.ramp, set) and env.ramp


def test_act_with_no_vehicle_due():
    """A step with no vehicle due in any env (M5 learner 2 crashed on it, V582) gives empty actions and draws no random number."""
    import torch
    from v5b2.freeway import train_per_cav as ct
    n_local, n_act = be.cav_sizes()
    net = ct.Net(n_local, n_act)
    obs = [([], np.zeros((0, n_local), np.float32), np.zeros(be.CAV_GLOBAL, np.float32), np.zeros(0, bool)) for _ in range(3)]
    torch.manual_seed(0)
    out = ct._act(net, 1.0, obs)
    assert len(out) == 3 and all(len(x[0]) == 0 and len(x[1]) == 0 for x in out)
    assert torch.rand(1).item() == (torch.manual_seed(0), torch.rand(1).item())[1]


def test_policy_arms_restricted(monkeypatch):
    import evaluate_slice as es
    monkeypatch.setenv("ONLY_TRAININGS", "M1 M2")
    monkeypatch.setattr(es, "policy_path", lambda m, i: Path(__file__))
    assert es.arms("policies") == [f"{m}c{i}" for m in ("M1", "M2") for i in range(study.LEARNERS)]
    monkeypatch.delenv("ONLY_TRAININGS")
    assert len(es.arms("policies")) == 30
