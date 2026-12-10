"""G-B1 (v5b6_g1.md §6): the actor option `inputs`, offline. The stored path keeps its sizes and keys; each input reads its own
source (a fake simulator with a known scene); a stored checkpoint brings the option into evaluation."""
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from v5b2.freeway import environments as be, disturbances as pt, vehicles as fl
from v5b2.freeway import train_per_cav as tp

PLANT = {"fix_x": True, "geom": "r2m3", "tau_rise": 0.05, "ramp_shares": [0.1, 0.2]}
LEN = {"1": 3000.0, "2": 500.0, "3a": 300.0, "3": 1196.0, "4a": 300.0, "4": 1000.0, "5": 500.0, "r": 28.0, "rj": 392.0, "r2": 28.0, "rj2": 392.0}
L = fl.LIMIT
F = pt.FREE_LIMIT


def test_stored_sizes_and_keys_do_not_change():
    assert be.CAV_LOCAL == 16 and be.CAV_GLOBAL == 10
    assert be.cav_sizes() == (16, 4)
    assert be.cav_sizes(move_action=True) == (16, 3)
    assert be.cav_sizes(base_rule={"zones": [0, 0, 0]}) == (17, 3)
    assert be.cav_sizes(lane_action=True) == (18, 12)
    assert be.cav_sizes(speed_action=True) == (17, 12)
    assert be.cav_sizes(residual=(0, 1)) == (16, 3)
    assert tp.acts_through({}) == {}
    assert tp.acts_through({"move_action": False, "inputs": None}) == {}
    assert tp.ACT_KEYS == ("base_rule", "move_action", "event_clock", "inputs", "q_follow")


def test_widths_of_the_two_sets():
    assert len(be.N_INPUTS) == 34 and len(be.PRIV_INPUTS) == 18
    assert list(be.INPUTS["priv"])[:34] == list(be.N_INPUTS)
    assert be.cav_sizes(inputs="n", move_action=True) == (34, 3)
    assert be.cav_sizes(inputs="priv", move_action=True) == (52, 3)
    assert be.cav_sizes(inputs="priv") == (52, 4)
    assert not {"x_km", "x_300", "hold_left", "rate"} & set(be.INPUTS["priv"])     # no absolute position, no dead hold input (V387)


def test_the_option_is_refused_where_it_cannot_read_its_sources():
    with pytest.raises(ValueError, match="fix_x"):
        be.CavEnv(plant={}, inputs="n")
    with pytest.raises(ValueError, match="plain gap action"):
        be.CavEnv(plant=PLANT, inputs="n", base_rule={"zones": [0, 0, 0]})
    with pytest.raises(ValueError, match="not in"):
        be.CavEnv(plant=PLANT, inputs="all")
    e = be.CavEnv(plant=PLANT, inputs="priv", move_action=True)
    assert (e.n_local, e.n_level) == (52, 3)


def test_scale_inputs_moves_only_its_own_column_and_refuses_a_missing_source():
    spec = be.INPUTS["priv"]
    raw = {k: (lo + hi) / 2 * s for k, (s, lo, hi, _) in spec.items()}
    base = be.scale_inputs(raw, spec)
    for j, k in enumerate(spec):
        row = be.scale_inputs(raw | {k: raw[k] + 0.1 * spec[k][0]}, spec)
        assert [i for i, (a, b) in enumerate(zip(base, row)) if a != b] == [j], k
        absent = be.scale_inputs(raw | {k: None}, spec)[j]
        s, lo, hi, a = spec[k]
        assert absent == min(max(a / s, lo), hi), k
    with pytest.raises(KeyError):
        be.scale_inputs({k: v for k, v in raw.items() if k != "speed"}, spec)
    with pytest.raises(KeyError):
        be.scale_inputs({**{k: v for k, v in raw.items() if k != "speed"}, "speeed": 1.0}, spec)


def test_input_report_finds_a_dead_input_and_the_clipped_share():
    spec = {"a": (1.0, 0.0, 1.0, 0.0), "b": (1.0, 0.0, 1.0, 0.0)}
    r = be.input_report(np.array([[0.0, 0.5], [0.5, 0.5], [1.0, 0.5], [0.2, 0.5]]), spec)
    assert r["a"] == {"clipped": 0.5, "dead": False}
    assert r["b"] == {"clipped": 0.0, "dead": True}


def fake_ls(veh: dict, nb: dict, maxspeed: dict):
    lane_of = lambda v: veh[v]["lane"]
    vehicle = SimpleNamespace(
        getIDList=lambda: list(veh), getRoadID=lambda v: lane_of(v).rsplit("_", 1)[0], getLaneID=lane_of,
        getLanePosition=lambda v: veh[v]["pos"], getSpeed=lambda v: veh[v]["v"], getAcceleration=lambda v: veh[v].get("a", 0.0),
        getLeader=lambda v, d: veh[v].get("lead", ("", -1.0)), getFollower=lambda v, d: veh[v].get("fol", ("", -1.0)),
        getNeighbors=lambda v, m: nb.get((v, m), []), getLaneIndex=lambda v: int(lane_of(v).rsplit("_", 1)[1]),
        getWaitingTime=lambda v: veh[v].get("wait", 0.0))
    lane = SimpleNamespace(getLength=lambda x: LEN[x.rsplit("_", 1)[0]], getMaxSpeed=lambda x: maxspeed.get(x, F),
                           getLastStepVehicleIDs=lambda x: [v for v in veh if lane_of(v) == x])
    edge = SimpleNamespace(getLaneNumber=lambda e: 4 if e in ("3a", "4a") else 3)
    return SimpleNamespace(vehicle=vehicle, lane=lane, edge=edge)


@pytest.fixture
def scene(monkeypatch):
    """Road starts from the 3a start: 3 at 300, 4a at 1,496, 4 at 1,796, 5 at 2,796. Ego a at 400 on edge 3, lane 1."""
    veh = {
        "a": {"lane": "3_1", "pos": 100.0, "v": 20.0, "a": -1.0, "lead": ("b", 35.0), "fol": ("d", 20.0)},
        "b": {"lane": "3_1", "pos": 140.0, "v": 18.0, "lead": ("c", 30.0)},
        "c": {"lane": "3_1", "pos": 172.0, "v": 15.0},
        "d": {"lane": "3_1", "pos": 78.0, "v": 22.0},
        "e": {"lane": "3_2", "pos": 112.0, "v": 25.0},
        "f": {"lane": "3_0", "pos": 98.0, "v": 19.0},
        "h": {"lane": "3_1", "pos": 450.0, "v": 30.0},
        "i": {"lane": "4a_0", "pos": 290.0, "v": 0.2, "wait": 12.0},
        "j": {"lane": "4a_0", "pos": 200.0, "v": 10.0},
        "k": {"lane": "3a_0", "pos": 200.0, "v": 5.0},
        "m": {"lane": ":m_0_0", "pos": 3.0, "v": 26.0},
    }
    # SUMO's modes: bit 0 set = right, bit 1 set = leaders; left leaders 2, right leaders 3, right followers 1
    nb = {("a", 2): [("x", 150.0), ("e", 10.0)], ("a", 3): [("f", -2.0)], ("a", 1): [("g", 120.0)]}
    monkeypatch.setattr(be, "ls", fake_ls(veh, nb, {"4_2": 10.0}))
    env = be.CavEnv(plant=PLANT, inputs="priv", move_action=True)
    env.sim = SimpleNamespace(t=1000.0)
    env.alks_all, env.on, env.ramp = {"a", "b", "k", "m"}, {"a"}, {"k"}
    env.lvl, env.v2v_cur, env.moved = {"a": 2}, {"a": 1.0}, {"a": 970.0}
    env.link_t0, env.n_xlast = {"a": 940.0}, {"m": 2900.0}
    env.share, env.q, env.demand_ramp = 0.3, 4300.0, None
    return env


def unscaled(env, row: list) -> dict:
    return dict(zip(be.INPUTS[env.inputs], row))


def test_each_input_reads_its_source(scene):
    glob = [0.1 * (i + 1) for i in range(10)]
    a, k, m = (unscaled(scene, r) for r in scene._n_rows(["a", "k", "m"], glob))
    want_a = {"speed": 20 / L, "accel": -1 / 3, "gap_cmd": 2 / 3, "gap_applied": 1 / 3, "since_move": 30 / 120, "link": 1.0,
              "link_age": 60 / 120, "lane": 1 / 3, "on_ramp": 0.0,
              "lead_gap": 0.35, "lead_tgap": 35 / 20 / 3, "lead_closing": 0.2, "lead_alks": 1.0, "lead2_relayed": 1.0, "lead2_speed": 15 / L,
              "fol_gap": 0.2, "fol_closing": 0.2, "fol_alks": 0.0,
              "left_ahead_gap": 0.1, "left_ahead_dv": 0.5, "left_behind_gap": 1.0, "left_behind_dv": 0.0,
              "right_ahead_gap": -0.02, "right_ahead_dv": -0.1, "right_behind_gap": 1.0, "right_behind_dv": 0.0,
              "merge_to_start": 1.096, "merge_to_end": 1.396, "merge_len": 0.3,
              "v_200": (18 + 15 + 25) / 3 / L, "v_400": 30 / L, "v_800": 1.0, "accel_n": 2 / 40, "accel_v": 5.1 / L,
              "stand_n": 0.2, "stand_wait": 0.2, "share": 0.3, "q": 0.86, "ramp1": 0.5, "ramp2": 1.0,
              "slow_dist": 1.396, "slow_ratio": 10 / F, **{f"g{i}": glob[i] for i in range(10)}}
    assert a == pytest.approx(want_a)
    assert k["on_ramp"] == 1.0 and k["link"] == 0.0 and k["since_move"] == 1.0 and k["lead_gap"] == 1.0 and k["lead_tgap"] == 2.0
    assert (k["merge_to_start"], k["merge_to_end"], k["accel_n"], k["accel_v"]) == pytest.approx((-0.2, 0.1, 1 / 40, 5 / L))
    assert (k["stand_n"], k["slow_dist"]) == pytest.approx((0.0, (1796 - 200) / 1000))
    assert m["merge_to_start"] == 3.5 and m["merge_len"] == 0.0 and m["slow_dist"] == 3.5 and m["slow_ratio"] == 1.0
    assert scene.n_xlast["a"] == 400.0 and scene.n_xlast["m"] == 2900.0     # a car inside a junction keeps its last place


def test_the_link_age_starts_when_the_link_does_and_ends_with_it(scene):
    scene.link_t0 = {}
    row = unscaled(scene, scene._n_rows(["a"], [0.0] * 10)[0])
    assert row["link_age"] == 0.0 and scene.link_t0 == {"a": 1000.0}
    scene.sim.t, scene.on = 1060.0, set()
    row = unscaled(scene, scene._n_rows(["a"], [0.0] * 10)[0])
    assert row["link"] == 0.0 and row["link_age"] == 0.0 and scene.link_t0 == {}


def test_the_demand_input_follows_a_ramped_profile(scene):
    scene.demand_ramp, scene.warm, scene.t_end = (4000.0, 5000.0), 300.0, 2100.0
    prof = be.ramp_profile(scene.demand_ramp, 300.0, 2100.0)
    for t in (100.0, 300.0, 1000.0, 2099.0):
        scene.sim.t = t
        assert scene._q_now() == next(q for a, b, q in prof if a <= t < b)
    assert scene._q_now() > 4000.0


def test_a_stored_checkpoint_brings_its_inputs_into_evaluation(tmp_path):
    env_kw = {"inputs": "priv", "move_action": True, "event_clock": {"min_s": 5.0, "max_s": 30.0}, "decision": 5.0}
    sizes = be.cav_sizes(**env_kw)
    net = tp.Net(*sizes)
    path = tmp_path / "p.pt"
    torch.save({"net": net.state_dict(), "scale": 1.0, "u": 0, "n_local": sizes[0], "n_act": sizes[1], "act_env": tp.acts_through(env_kw)}, path)
    kw = {"cav": True, "decision": 5.0} | tp.act_env(str(path))     # as evaluate.run_one builds it
    assert kw["inputs"] == "priv" and kw["move_action"] is True and kw["event_clock"] == env_kw["event_clock"]
    assert be.cav_sizes(**kw) == sizes
    g = tp.Greedy(str(path))
    rows = np.random.default_rng(1).uniform(0, 1, (3, sizes[0])).astype(np.float32)
    out = g((["a", "b", "c"], rows, np.zeros(10, np.float32), np.array([True, False, True])))
    assert set(out) == {"a", "c"} and all(x in (0, 1, 2) for x in out.values())
