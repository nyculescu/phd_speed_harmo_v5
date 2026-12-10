"""Audit 2026-11-26, wave 2, plant and environment: F8 (position tables), F9 (plant settings across runs), F12 (first observation),
E1 (the rules' decision clock), E7 (flow floor, column 13) and the wide braking fields (hand-off 15).

No simulation runs. Where a test needs a road, libsumo's functions are replaced by a scripted one (`Road`) and SUMO's start raises;
`evaluate.run_one` gets a stand-in environment. The behaviour before the audit is read from the code at 07cb891 (git), loaded
beside today's modules, and compared on the same scripted road."""
import copy
import importlib.util
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

import libsumo
import numpy as np
import pytest

from v5b2.freeway import disturbances as pt, environments as be, evaluate as ps, merge_bind_check as bm, vehicles as fl
from v5b2.sim import runner

ROOT = Path(__file__).resolve().parent.parent
OLD = "07cb891"
# Lane-0 lengths read from the cached networks' net.xml (m32_242b95105c, r2m3_096c8f0288), the ones today's code builds.
M32_LANES = {"1": 3000.0, "2": 498.3, "3a": 294.72, "3": 1196.0, "4": 1000.0, "5": 500.0, "r": 391.66, "rj": 28.33}
R2M3_LANES = {"1": 3000.0, "2": 498.3, "3a": 294.72, "3": 1194.3, "4a": 294.72, "4": 996.0, "5": 500.0, "r": 391.66, "rj": 28.33, "r2": 391.66, "rj2": 28.33}
SEED = 7_440_203 # a stored job's seed (confirmatory 3 map); it only draws a demand list here
_OLD = {}
PLAIN = (bool, int, float, str, tuple, list, dict, frozenset, type(None))


def old(path: str):
    """The module at 07cb891, imported under its own name beside today's modules."""
    if path not in _OLD:
        try:
            src = subprocess.run(["git", "-C", str(ROOT), "show", f"{OLD}:{path}"], capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            pytest.skip(f"needs the git history ({OLD})")
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(f"old_{Path(path).stem}", loader=None))
        exec(compile(src, f"{OLD}:{path}", "exec"), mod.__dict__)
        _OLD[path] = mod
    return _OLD[path]


SIM = pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")


@pytest.fixture(autouse=True)
def no_sumo(monkeypatch, request):
    """SUMO cannot start in this file outside the tests named test_sim_, and the plant settings a test changes are put back afterwards."""
    def refuse(*a, **k):
        raise AssertionError("SUMO was started")
    if not request.node.name.startswith("test_sim_"):
        monkeypatch.setattr(libsumo, "start", refuse)
    saved = {k: copy.deepcopy(v) for k, v in vars(fl).items() if k.isupper() and isinstance(v, PLAIN)}
    yield
    for k, v in saved.items():
        cur = getattr(fl, k)
        if isinstance(v, dict) and isinstance(cur, dict):
            cur.clear()
            cur.update(v)
        else:
            setattr(fl, k, v)


class Road:
    """A scripted road in place of libsumo: vehicles with a road, lane, position, speed, entry time and an acceleration per step."""

    def __init__(self, lanes: dict, cars: dict | None = None, dt: float = 0.1):
        self.lanes, self.cars, self.dt, self.t = lanes, cars or {}, dt, 0.0
        self.leader = {}

    def ids(self):
        return [v for v, c in self.cars.items() if c.get("enter", 0.0) <= self.t + 1e-9]

    def accel(self, v):
        a = self.cars[v].get("a", 0.0)
        return a(round(self.t / self.dt)) if callable(a) else a

    def install(self, monkeypatch):
        V, L, E, S = libsumo.vehicle, libsumo.lane, libsumo.edge, libsumo.simulation

        def c(v):
            return self.cars[v]
        for mod, name, fn in (
                (V, "getIDList", lambda: self.ids()), (V, "getIDCount", lambda: len(self.ids())), (V, "getRoadID", lambda v: c(v)["road"]),
                (V, "getLanePosition", lambda v: c(v)["pos"]), (V, "getSpeed", lambda v: c(v)["speed"]), (V, "getAcceleration", self.accel),
                (V, "getLeader", lambda v, d=0.0: self.leader.get(v)), (V, "getFollower", lambda v, d=0.0: None),
                (V, "getLaneIndex", lambda v: c(v).get("lane", 1)), (V, "getLaneID", lambda v: f"{c(v)['road']}_{c(v).get('lane', 1)}"),
                (V, "getMinGap", lambda v: 2.5), (V, "getLength", lambda v: 5.0), (V, "getFuelConsumption", lambda v: 1.0),
                (V, "getNeighbors", lambda v, m: []), (V, "setTau", lambda v, x: None), (V, "setMaxSpeed", lambda v, x: None),
                (L, "getLength", lambda x: self.lanes[x.rsplit("_", 1)[0]]), (L, "getLastStepVehicleNumber", lambda x: 0),
                (L, "getLastStepVehicleIDs", lambda x: []), (L, "getIDList", lambda: [f"{e}_0" for e in self.lanes]),
                (L, "getLastStepMeanSpeed", lambda x: 20.0), (L, "getLastStepHaltingNumber", lambda x: 0), (L, "setMaxSpeed", lambda x, s: None),
                (E, "getLastStepVehicleIDs", lambda e: []), (S, "getCollisions", lambda: []), (S, "getPendingVehicles", lambda: []),
                (S, "getArrivedIDList", lambda: []), (S, "getArrivedNumber", lambda: 0), (S, "getStartingTeleportNumber", lambda: 0)):
            monkeypatch.setattr(mod, name, fn)
        return self


def close_result() -> dict:
    h = runner.Health()
    h.add("WARN", "H-E1", 1.0, "not drained")
    return {"health": h.summary(), "identities_end": {"I1": 0, "I2_plain": 0, "I2_minus_teleporting": 0, "teleporting": 0}, "sumo_errors": 0,
            "sumo_stats": {"teleports": 0}, "teleports": 0, "time_to_teleport": "-1", "stuck_max": 0, "stuck_end": 0, "wall_s": 1.0}


class Sim:
    """Stands in for CrashSim: steps the scripted road's clock."""

    def __init__(self, road: Road, folder: Path):
        self.road, self.log_file, self.stat_file = road, folder / "sumo.log", folder / "stats.xml"

    @property
    def t(self):
        return self.road.t

    def start(self):
        self.road.t = 0.0

    def step(self):
        self.road.t = round(self.road.t + self.road.dt, 6)

    def close(self, drained):
        return close_result()


def scripted_reset(monkeypatch, tmp_path, road: Road, *mods):
    """reset() runs on the scripted road: no network is built and the runner is a stand-in."""
    monkeypatch.setattr(fl, "build_net", lambda cfg: tmp_path)
    monkeypatch.setattr(fl, "all_green", lambda geom: None)
    for m in mods:
        monkeypatch.setattr(m, "CrashSim", lambda *a, **k: Sim(road, tmp_path))
    road.install(monkeypatch)


# F8: the position tables

def test_the_old_tables_are_m32s_built_road_starts():
    """Every stored row that reads the tables ran on m32 with a 300-m lane (scan in the report); there they are the built starts."""
    x = dict(zip(M32_LANES, np.cumsum([0.0] + [M32_LANES[e] for e in ("1", "2", "3a", "3", "4")])))
    for e, v in be.ROAD_X.items():
        assert v == pytest.approx(x[e], abs=0.005), e
    for e, v in ps.ST_OFFSET.items():
        assert v == pytest.approx(x[e], abs=0.005), e
    assert pt.EDGE4_X == be.ROAD_X["4"] and be.old_tables_fit({}) and be.old_tables_fit({"geom": "m32", "accel_len": 300.0})
    assert not be.old_tables_fit({"geom": "r2m3"}) and not be.old_tables_fit({"accel_len": 600.0})


def test_main_starts_come_from_the_built_lanes(monkeypatch):
    Road(R2M3_LANES).install(monkeypatch)
    x = be.main_starts("r2m3")
    assert x == pytest.approx({"1": 0.0, "2": 3000.0, "3a": 3498.3, "3": 3793.02, "4a": 4987.32, "4": 5282.04, "5": 6278.04})
    assert x["4"] - be.ROAD_X["4"] == pytest.approx(293.02) and be.ZonePattern.X_FIX["4"] == pytest.approx(x["4"])
    Road(M32_LANES).install(monkeypatch)
    assert be.main_starts("m32") == pytest.approx({**be.ROAD_X, "5": ps.ST_OFFSET["5"]}, abs=0.005)


def oracle_env(module, plant: dict):
    env = module.CavEnv(plant=plant)
    env.cfg = SimpleNamespace(geom=plant.get("geom", "m32"))
    d = 400.0
    env.pert = SimpleNamespace(oracle_now=(pt.EDGE4_X - d, 10.0), hw_now=(pt.EDGE4_X - d, pt.EDGE4_X + pt.EDGE4_LEN, 1))
    return env


GRID = [(road, pos) for road in ("1", "2", "3a", "3", "4a", "4", "5", "r", "rj", "r2", "rj2") for pos in (0.0, 50.0, 194.0, 290.0, 600.0, 799.0, 995.0, 1190.0)]


def caps(env, road: Road) -> list:
    out = []
    for r, p in GRID:
        road.cars = {"v": {"road": r, "pos": p, "speed": 20.0}}
        out.append((r, p, env._oracle_cap("v"), env._hw_level("v", 3)))
    return out


@pytest.mark.parametrize("lanes, geom", [(M32_LANES, "m32"), (R2M3_LANES, "r2m3")])
def test_without_x_built_the_oracle_caps_are_those_of_07cb891(monkeypatch, lanes, geom):
    road = Road(lanes).install(monkeypatch)
    assert caps(oracle_env(be, {"geom": geom}), road) == caps(oracle_env(old("v5b2/freeway/environments.py"), {"geom": geom}), road)


def test_with_x_built_the_oracle_caps_cover_4a_and_stop_at_edge_4(monkeypatch):
    """d = 400 m: on r2m3 the window is the last 105.28 m of edge 3 and all of 4a; the old table capped 400 m before 4a instead."""
    road = Road(R2M3_LANES).install(monkeypatch)
    got = {(r, p): (o, h) for r, p, o, h in caps(oracle_env(be, {"geom": "r2m3", "x_built": True}), road)}
    free = be.FREE_MAX_SPEED
    assert got[("4a", 0.0)] == got[("4a", 290.0)] == (10.0, 1) and got[("3", 1190.0)] == (10.0, 1)
    assert got[("3", 799.0)] == got[("3", 995.0)] == (free, 3) # 995 m into edge 3 is 199.3 + 294.72 m before edge 4
    assert got[("4", 0.0)] == got[("4", 995.0)] == (free, 1) and got[("5", 0.0)] == (free, 3) and got[("rj2", 0.0)] == (free, 3)
    before = {(r, p): (o, h) for r, p, o, h in caps(oracle_env(be, {"geom": "r2m3"}), road)}
    assert before[("4a", 0.0)] == (free, 3) and before[("3", 799.0)] == (10.0, 1) # the fault x_built removes


def test_on_m32_x_built_moves_no_cap(monkeypatch):
    road = Road(M32_LANES).install(monkeypatch)
    assert caps(oracle_env(be, {"x_built": True}), road) == caps(oracle_env(be, {}), road)


@pytest.mark.parametrize("c", [
    {"geom": "r2m3", "ctrl": {"cav_rule": [3, 3, 3], "st": True}},
    {"geom": "r2m3", "ctrl": {"env": {"perturb": {"kind": "slowdown", "times": [600.0], "dur": 120.0, "limit_kmh": 40.0, "oracle": {"d": 400.0, "cap_kmh": 60.0}}}}},
    {"accel_len": 600.0, "ctrl": {"env": {"perturb": {"kind": "slowdown", "times": [600.0], "dur": 120.0, "limit_kmh": 40.0, "hw_oracle": {"d": 400.0, "level": 1, "after": 60.0}}}}}])
def test_a_table_on_a_road_it_does_not_describe_is_refused_unless_x_built(c):
    with pytest.raises(ValueError, match="set x_built"):
        ps.check_cfg(c, "arm")
    ps.check_cfg({**c, "x_built": True}, "arm")


def test_the_stored_forms_that_read_the_tables_are_accepted():
    """As stored (phase 2 rows: no geom key, 300-m lane): st beside cav_rule, oracle and hw_oracle in a slowdown."""
    for c in ({"ctrl": {"cav_rule": [3, 3, 3], "st": True}}, {"ctrl": {"st": True}},
              {"ctrl": {"env": {"perturb": {"kind": "slowdown", "oracle": {"d": 400.0, "cap_kmh": 60.0}}}}},
              {"ctrl": {"cav_rule": [3, 3, 3], "env": {"perturb": {"kind": "slowdown", "hw_oracle": {"d": 400.0, "level": 1, "after": 60.0}}}}}):
        ps.check_cfg(c, "arm")


def test_an_environment_refuses_an_oracle_on_r2m3_without_x_built():
    spec = {"kind": "slowdown", "times": [600.0], "dur": 120.0, "limit_kmh": 40.0, "oracle": {"d": 400.0, "cap_kmh": 60.0}}
    with pytest.raises(ValueError, match="set the plant key x_built"):
        be.CavEnv(plant={"geom": "r2m3"}, perturb=spec)
    be.CavEnv(plant={"geom": "r2m3", "x_built": True}, perturb=spec)
    be.CavEnv(plant={}, perturb=spec)
    be.CavEnv(plant={"geom": "r2m3"}, perturb={"kind": "random"})


# F9: plant settings across runs in one process

A = {"tau_scale": 0.9, "asl_scale": 1.0, "sigma_scale": 0.5, "accel": 3.2, "model": "EIDM", "accel_len": 450, "lcAssertive": 2.0, "human_undertake": 0}
B = {"smooth": True, "ease": True, "lcAssertive": 1.4, "smooth_s": 8.0, "ease_max": 4.4, "tau_rise": 0.2, "taper_fast": True, "fix_x": True, "geom": "r2m3",
     "ctrl": {"cav_rule": [3, 3, 3], "env": {"hold": 10.0}}}


class Stop(Exception):
    pass


def set_up(c: dict, share: float = 0.5, tau: float | None = None) -> None:
    """An environment as run_one builds it, reset up to the network build: the plant settings are all set by then."""
    def stop(cfg):
        raise Stop
    build, fl.build_net = fl.build_net, stop
    try:
        env = be.make(cav=True, decision=5.0, alks_asl=0.5, ref_delay=True, share=share, levels=(5300.0,), run_dir="/nonexistent", seeds=[SEED],
                      report_net=True, plant=ps.to_plant(c), tau=tau, **c.get("ctrl", {}).get("env", {}))
        with pytest.raises(Stop):
            env.reset()
    finally:
        fl.build_net = build


def module_state() -> dict:
    from v5b2.freeway import controllers as ct
    return {m.__name__: {k: repr(v) for k, v in sorted(vars(m).items()) if k.isupper() and isinstance(v, PLAIN)} for m in (fl, bm, pt, ct, be)}


def fresh_state(c: dict) -> dict:
    """The module state after set_up(c) in a new process."""
    code = (f"import json, sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]; import test_plant_env_w2 as t; "
            f"t.set_up(json.loads({json.dumps(json.dumps(c))})); print(json.dumps(t.module_state()))")
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"} | {"OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.splitlines()[-1])


def test_two_configurations_in_sequence_leave_the_state_of_a_fresh_process():
    """Every setting a configuration can reach is set again by the next reset (this held before the audit too)."""
    set_up(A, share=0.3, tau=1.2)
    set_up(B)
    assert module_state() == fresh_state(B)


def test_a_setting_written_outside_a_run_does_not_reach_the_next_run():
    """As human_calibration.py:66, :132-134, reference_day.py:506-509 and incident_zone.py:105-106 write them."""
    fl.HDV_ACCEL, fl.LIMIT, fl.HDV_TAU_FIXED, fl.HDV_SIGMA_STEP = 2.0, 25.0, 1.2, 0.5
    fl.WEATHER, fl.RAMP_LC_ASSERTIVE, fl.CAV_APPARENT_DECEL = "heavy", 2.0, 3.0
    fl.SHARES = (0.925, 0.075, 0.0, 0.0, 0.0)
    fl.CAV_MODELS["acc"] = "IDM"
    set_up(B)
    assert module_state() == fresh_state(B)


def test_a_fresh_process_gets_the_plant_of_07cb891():
    """Rule 3: in a fresh process, as every stored run had, the plant settings are those the reset of 07cb891 gives."""
    new = fresh_state(B)
    code = (f"import json, sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]; import test_plant_env_w2 as t; m = t.old('v5b2/freeway/environments.py'); "
            f"t.be.make = m.make; t.set_up(json.loads({json.dumps(json.dumps(B))})); print(json.dumps(t.module_state()))")
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"} | {"OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-2000:]
    was = json.loads(r.stdout.splitlines()[-1])
    assert new["v5b2.freeway.vehicles"] == was["v5b2.freeway.vehicles"] and new["v5b2.freeway.merge_bind_check"] == was["v5b2.freeway.merge_bind_check"]


# F12: the first observation of an episode

def first_road(env) -> Road:
    """Two automated cars and a human car on edge 2, in bins 0 and 2."""
    def alks(i):
        return [v.vid for v in env.dem.veh if v.cls == "alks"][i]
    road = Road(M32_LANES)
    road.ids = lambda: [alks(0), alks(1), "h"] if getattr(env, "dem", None) else []
    spots = {0: (50.0, 10.0), 1: (150.0, 20.0), 2: (450.0, 25.0)}

    class Cars(dict):
        def __getitem__(self, v):
            i = 2 if v == "h" else [alks(0), alks(1)].index(v)
            return {"road": "2", "pos": spots[i][0], "speed": spots[i][1], "lane": 1}
    road.cars = Cars()
    return road


def two_episodes(module, monkeypatch, tmp_path, plant: dict) -> list:
    env = module.CavEnv(plant=plant, warm=2.0, episode=10.0, levels=(4600.0, 5300.0), seeds=[SEED], run_dir=str(tmp_path), alks_asl=0.5)
    scripted_reset(monkeypatch, tmp_path, first_road(env), module)
    out = [env.reset()[0]]
    env.flow_ema = 0.9 # the smoothed flow a previous episode ended with
    out.append(env.reset()[0])
    env.sim = None
    return out


def test_by_default_the_first_observation_is_that_of_07cb891(monkeypatch, tmp_path):
    new = two_episodes(be, monkeypatch, tmp_path / "new", {})
    was = two_episodes(old("v5b2/freeway/environments.py"), monkeypatch, tmp_path / "old", {})
    for a, b in zip(new, was):
        assert a[0] == b[0] and np.array_equal(a[1], b[1]) and np.array_equal(a[2], b[2]) and np.array_equal(a[3], b[3])
    (_, lo1, g1, _), (_, lo2, g2, _) = new
    assert g1[-1] == 0.0 and g2[-1] == np.float32(0.9 / (5300.0 / 3600.0) / 1.5) # 0, then the episode before's value
    assert (lo1[:, 12] == 1.0).all() and (lo2[:, 12] == 1.0).all() # no bins yet


def test_with_fresh_obs_the_first_observation_reads_this_episode(monkeypatch, tmp_path):
    for ids, lo, g, due in two_episodes(be, monkeypatch, tmp_path, {"fresh_obs": True}):
        assert g[-1] == np.float32(1.0 / 1.5) and due.all()
        assert lo[:, 12].tolist() == pytest.approx([15.0 / fl.LIMIT, 15.0 / fl.LIMIT], rel=1e-6) # both cars in bin 0: (10 + 20) / 2


def test_fresh_obs_reaches_the_plant_and_is_off_by_default():
    assert ps.to_plant({"fresh_obs": True})["fresh_obs"] is True and "fresh_obs" not in ps.to_plant(B)


# E7: the flow reward's floor and column 13

def flow_env(module, monkeypatch, gap: float, **kw):
    road = Road(M32_LANES, {"a": {"road": "3", "pos": 100.0, "speed": 20.0}, "b": {"road": "3", "pos": 101.0, "speed": 20.0}}).install(monkeypatch)
    road.leader = {"a": ("b", gap)}
    env = module.CavEnv(**kw)
    env.alks_all, env.ep, env.acc = {"a", "b"}, {"gap25": 0, "stop_gap": 0}, defaultdict(float)
    return env


@pytest.mark.parametrize("gap", [10.0, -8.0])
def test_by_default_the_flow_reward_is_that_of_07cb891(monkeypatch, gap):
    new, was = flow_env(be, monkeypatch, gap), flow_env(old("v5b2/freeway/environments.py"), monkeypatch, gap)
    assert new._net_stats() == was._net_stats() and dict(new.acc) == dict(was.acc)


def test_flow_floor_stops_an_overlap_from_paying_an_unbounded_negative(monkeypatch):
    """Gap -8 m (bumper gap -5.5 m) behind a 5-m car: spacing -0.5 m, so the old term is 0.4 x (20 / -0.5) / 0.6."""
    plain, floor = flow_env(be, monkeypatch, -8.0), flow_env(be, monkeypatch, -8.0, flow_floor=True)
    plain._net_stats()
    floor._net_stats()
    assert plain.stats["a"][2] == pytest.approx(-40.0) and floor.stats["a"][2] == 0.0
    assert floor.acc["a"] - plain.acc["a"] == pytest.approx(0.4 * 40.0 / be.Q_REF)
    with pytest.raises(ZeroDivisionError): # spacing exactly 0 stops the old reward
        flow_env(be, monkeypatch, -7.5)._net_stats()
    zero = flow_env(be, monkeypatch, -7.5, flow_floor=True)
    zero._net_stats()
    assert zero.stats["a"][2] == 0.0


def test_column_13_describes_merge_1_only(monkeypatch):
    road = Road(R2M3_LANES).install(monkeypatch)
    env = be.CavEnv(plant={"geom": "r2m3"})
    env.l2 = R2M3_LANES["2"]
    zones = {}
    for r in ("3a", "4a", "rj2", "r2"):
        road.cars = {"v": {"road": r, "pos": 10.0, "speed": 20.0}}
        zones[r] = env._zone("v")
    assert zones == {"3a": be.ZONE_MERGE, "4a": be.ZONE_DOWN, "rj2": be.ZONE_UP, "r2": be.ZONE_UP}
    doc = " ".join(be.ZoneEnv._zone.__doc__.split())
    assert "column 13" in doc and "merge 1, not merge 2" in doc


# run_one on a stand-in environment: E1 (the decision clock), the wide braking fields, F8's st field

SEQ = (-4.44, -4.45, -4.5, -4.51, -4.55, -4.56, -9.0, -3.0, -2.0, 0.0, 1.0)
CARS = {"a1": {"road": "3", "pos": 50.0, "speed": 20.0, "a": lambda k: SEQ[k % 11]},
        "a2": {"road": "4a", "pos": 50.0, "speed": 20.0, "a": lambda k: SEQ[(k + 5) % 11], "enter": 6.0},
        "h1": {"road": "4", "pos": 50.0, "speed": 20.0, "a": lambda k: SEQ[(k + 3) % 11]}}


class StandIn:
    """What run_one reads from an environment, on the scripted road: 5-s steps of 10 x 0.1-s steps per second, the per-vehicle
    10-s decision clock of CavEnv._obs, and the actions each step was given."""

    def __init__(self, road: Road, log: dict, **kw):
        self.road, self.log, self.kw = road, log, kw
        self.plant, self.dt, self.warm, self.t_end = kw.get("plant", {}), 0.1, 1.0, 21.0
        self.hold = kw.get("hold", 30.0)
        self.sim, self.cfg, self.pert = SimpleNamespace(t=0.0), SimpleNamespace(geom=self.plant.get("geom", "m32")), None
        self.alks_all = {"a1", "a2"}
        self.dem = SimpleNamespace(veh=[], route_of=[], by_id={})
        self.ep = {k: 0 for k in ("q", "seed", "passed", "arrived", "N", "mean_v", "E15", "E30", "out_E30", "brake3", "brake45", "out_b3", "collisions",
                                  "contact_steps", "stop_gap", "gap25", "steps", "dist_s")}
        self.health = runner.row_health(close_result(), ("H-R4",))
        self.asked = {}
        log["steps"] = []

    def _sim_step(self):
        self.road.t = self.sim.t = round(self.sim.t + self.dt, 6)

    def _second(self):
        for _ in range(10):
            self._sim_step()
        return 0.0

    def _obs(self):
        ids = [v for v in self.road.ids() if v in self.alks_all]
        t = self.sim.t
        due = np.array([t - self.asked.get(v, -1e9) >= self.hold - 1e-9 for v in ids], dtype=bool)
        for v, d in zip(ids, due):
            if d:
                self.asked[v] = t
        return ids, np.zeros((len(ids), be.CAV_LOCAL), np.float32), np.zeros(10, np.float32), due

    def reset(self):
        while self.sim.t < self.warm - 1e-9:
            self._sim_step()
        return self._obs(), {}

    def step(self, act):
        self.log["steps"].append((self.sim.t, dict(act) if isinstance(act, dict) else list(act)))
        for _ in range(5):
            self._second()
        tr = self.sim.t >= self.t_end - 1e-9
        return self._obs(), 0.0, False, tr, {"ep": dict(self.ep)} if tr else {}

    def close(self):
        pass


class Rule:
    """Records when it is called and asks level 2 for every vehicle it is given."""

    def __init__(self, log: dict, road: Road):
        self.log_, self.road, self.log, self.t0, self.diag = log, road, [], {}, {}

    def __call__(self, o):
        self.log_.setdefault("calls", []).append(self.road.t)
        return {v: 2 for v in o[0]}


def stand_in(monkeypatch, lanes=M32_LANES, cars=CARS) -> tuple:
    from v5b2.freeway import merge_variants as mv, supervisory as sup, train_per_cav as tp
    road = Road(lanes, copy.deepcopy(cars)).install(monkeypatch)
    log = {}
    monkeypatch.setattr(be, "make", lambda **kw: StandIn(road, log, **kw))
    rule = lambda *a, **k: Rule(log, road)
    for m, names in ((be, ("CavRule", "LocalRule", "ZonePattern", "AdaptiveOn4a", "OwnState", "RoadLevels", "ZoneOwnState", "ApproachRule")),
                     (tp, ("Greedy", "TailMean", "ZoneSwitch")), (sup, ("Asch", "MpcF", "build_rule")), (mv, ("Told", "Detect"))):
        for n in names:
            monkeypatch.setattr(m, n, rule)
    monkeypatch.setattr(tp, "act_env", lambda p: {})
    return road, log


KINDS = {
    "cav_rule": {"cav_rule": [3, 3, 3]}, "local_rule": {"local_rule": {"r": 400.0, "th": 16.0, "level": 1}}, "pattern": {"pattern": [1, 3, 1, 3, 1]},
    "adaptive_4a": {"adaptive_4a": {"r": 400.0, "th": 16.0, "level": 1, "road_level": 1}}, "own_state": {"own_state": {"level": 1, "th": 10.0}},
    "road_levels": {"road_levels": {"4a": 1}}, "pt": {"pt": "policy.pt"}, "zone_own_state": {"zone_own_state": {"zones": []}}, "pts": {"pts": ["a.pt", "b.pt"]},
    "switch": {"switch": {"own_state": {"level": 1, "th": 10.0}, "pt": "policy.pt", "x_from": 500.0}},
    "asch": {"asch": {"steady": {"cav_rule": [3, 3, 3]}, "dist": {"cav_rule": [1, 1, 1]}, "theta_kmh": 55.0, "tau_s": 30.0, "h_kmh": 5.0}},
    "mpcf": {"mpcf": {"model": "m.pt"}}, "told": {"told": {"base": {"cav_rule": [3, 3, 3]}, "d": 500.0, "L": 1, "after": 60.0}},
    "detect": {"detect": {"base": {"cav_rule": [3, 3, 3]}, "r": 400.0, "th": 16.0, "L": 1, "after": 60.0}}, "approach": {"approach": {"th": 2.0}}}
NEW_KINDS = {"approach"} # added on v5b6, so 07cb891 has no run to compare with
# Row fields the benchmark line added after 07cb891 (T1108, V622): braking at the service limit and beyond it.
T1108_FIELDS = {"b449", "b451", "alks_b449", "alks_b451", "alks_b449_step", "alks_b451_step"}


def run(module, monkeypatch, tmp_path, c: dict, lanes=M32_LANES, cars=CARS) -> tuple:
    road, log = stand_in(monkeypatch, lanes, cars)
    row = module.run_one(("arm", c, 5300.0, SEED, str(tmp_path)))
    return row, log


def test_every_per_vehicle_controller_kind_is_covered():
    assert set(KINDS) == set(ps.RULE_KEYS)


@pytest.mark.parametrize("kind", sorted(set(KINDS) - NEW_KINDS))
def test_by_default_every_rule_is_called_and_applied_as_in_07cb891(monkeypatch, tmp_path, kind):
    c = {"ctrl": {**KINDS[kind], "env": {"hold": 10.0}}}
    _, new = run(ps, monkeypatch, tmp_path, c)
    _, was = run(old("v5b2/freeway/evaluate.py"), monkeypatch, tmp_path, c)
    assert new == was and new["calls"] == [1.0, 6.0, 11.0, 16.0] # every 5-s step
    assert [sorted(a) for _, a in new["steps"]] == [["a1"], ["a1", "a2"], ["a1", "a2"], ["a1", "a2"]]


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_per_car_clock_applies_a_rule_only_for_vehicles_whose_clock_is_due(monkeypatch, tmp_path, kind):
    """The rule is still called at every step, so its own state moves as before; only the due vehicles' levels are passed on."""
    _, log = run(ps, monkeypatch, tmp_path, {"ctrl": {**KINDS[kind], "per_car_clock": True, "env": {"hold": 10.0}}})
    assert log["calls"] == [1.0, 6.0, 11.0, 16.0]
    assert log["steps"] == [(1.0, {"a1": 2}), (6.0, {"a2": 2}), (11.0, {"a1": 2}), (16.0, {"a2": 2})]


@pytest.mark.parametrize("ctrl", [{"per_car_clock": True}, {"zones": [1, 1, 1], "per_car_clock": True}])
def test_per_car_clock_needs_a_per_vehicle_controller(ctrl):
    with pytest.raises(ValueError, match="per_car_clock is an option of a per-vehicle controller"):
        ps.check_cfg({"ctrl": ctrl}, "arm")


def expected_wide(road_cars: dict, warm: float = 1.0, t_end: float = 21.0) -> dict:
    """The new fields counted from the script itself: steps after the warm-up, and the 1-Hz samples at each whole second."""
    w = dict.fromkeys(ps.WIDE_BRAKE, 0.0)
    for k in range(1, int(round(t_end * 10)) + 1):
        t = k / 10.0
        here = [v for v, c in road_cars.items() if c.get("enter", 0.0) <= t + 1e-9]
        for v in here:
            a, alks = road_cars[v]["a"](k), v.startswith("a")
            if t > warm + 1e-9:
                for key, hit in (("b445_step", a <= -4.45), ("b455_step", a < -4.55)):
                    w[key] += 0.1 * hit
                    w["alks_" + key] += 0.1 * (hit and alks)
            if k % 10 == 0 and t > warm + 1e-9:
                for key, hit in (("b445", a <= -4.45), ("b455", a < -4.55)):
                    w[key] += hit
                    w["alks_" + key] += hit and alks
    return w


def test_the_wide_braking_fields_count_at_445_and_beyond_455(monkeypatch, tmp_path):
    row, _ = run(ps, monkeypatch, tmp_path, {"ctrl": {"cav_rule": [3, 3, 3], "env": {"hold": 10.0}}})
    want = expected_wide(CARS)
    assert {k: row[k] for k in ps.WIDE_BRAKE} == pytest.approx(want, rel=1e-12)
    assert want["b445"] > want["b455"] > 0 and want["b445_step"] > want["b455_step"] > want["alks_b455_step"] > 0
    assert list(row)[-len(ps.WIDE_BRAKE) - 1:] == [*ps.WIDE_BRAKE, "health"]


@pytest.mark.parametrize("c", [{"ctrl": {"cav_rule": [3, 3, 3], "st": True, "env": {"hold": 10.0}}}, {"ctrl": {"zones": [1, 1, 1]}}, {}])
def test_every_field_of_07cb891_keeps_its_value(monkeypatch, tmp_path, c):
    """Rule 3 on the stand-in: the row of 07cb891's run_one, field by field, and nothing new except the wide fields, health and
    the benchmark line's T1108 fields."""
    new, _ = run(ps, monkeypatch, tmp_path, c)
    was, _ = run(old("v5b2/freeway/evaluate.py"), monkeypatch, tmp_path, c)
    assert set(new) - set(was) == {*ps.WIDE_BRAKE, "health", *T1108_FIELDS}
    for k, v in was.items():
        assert new[k] == v, k
    assert was["b45"] > 0 and was["b45_step"] > 0 and sum(was["st_n"] if "st_n" in was else [1]) > 0


def test_with_x_built_the_st_field_places_4a_and_edge_4_from_the_built_lanes(monkeypatch, tmp_path):
    ctrl = {"cav_rule": [3, 3, 3], "st": True, "env": {"hold": 10.0}}
    row, _ = run(ps, monkeypatch, tmp_path, {"geom": "r2m3", "x_built": True, "ctrl": ctrl}, R2M3_LANES)
    n = np.array(row["st_n"]).reshape(ps.ST_T, row["st_cells"]).sum(0)
    cells = {j: int(n[j]) for j in np.nonzero(n)[0]}
    assert cells == {int((3793.02 + 50.0) // 100): 20, int((4987.32 + 50.0) // 100): 16, int((5282.04 + 50.0) // 100): 20} # a2 enters at 6 s
    with pytest.raises(ValueError, match="set x_built"): # without the key the same configuration is refused, not misplaced
        run(ps, monkeypatch, tmp_path, {"geom": "r2m3", "ctrl": ctrl}, R2M3_LANES)
    was, _ = run(old("v5b2/freeway/evaluate.py"), monkeypatch, tmp_path, {"geom": "r2m3", "ctrl": ctrl}, R2M3_LANES)
    n = np.array(was["st_n"]).reshape(ps.ST_T, ps.ST_X).sum(0)
    assert {j: int(n[j]) for j in np.nonzero(n)[0]} == {38: 20, 50: 20} # 07cb891: 4a dropped, edge 4 put where 4a starts


EDGE5 = {"h100": {"road": "5", "pos": 100.0, "speed": 20.0}, "h300": {"road": "5", "pos": 300.0, "speed": 20.0},
         "h490": {"road": "5", "pos": 490.0, "speed": 20.0}}


def st_cells(row) -> dict:
    n = np.array(row["st_n"]).reshape(ps.ST_T, row["st_cells"]).sum(0)
    return {int(j): int(n[j]) for j in np.nonzero(n)[0]}


def test_with_x_built_the_st_grid_spans_the_built_main_route(monkeypatch, tmp_path):
    """r2m3's main route ends at 6,778.04 m, past the 65 cells sized for m32's 6,489.02 m; the last 278.04 m of edge 5 must count."""
    ctrl = {"cav_rule": [3, 3, 3], "st": True, "env": {"hold": 10.0}}
    row, _ = run(ps, monkeypatch, tmp_path, {"geom": "r2m3", "x_built": True, "ctrl": ctrl}, R2M3_LANES, EDGE5)
    assert row["st_cells"] == 68 and len(row["st_n"]) == ps.ST_T * 68
    assert st_cells(row) == {int((6278.04 + x) // 100): 20 for x in (100.0, 300.0, 490.0)} == {63: 20, 65: 20, 67: 20}
    row, _ = run(ps, monkeypatch, tmp_path, {"x_built": True, "ctrl": ctrl}, M32_LANES, EDGE5) # m32: 6,489.02 m, the old 65 cells
    assert row["st_cells"] == ps.ST_X and st_cells(row) == {60: 20, 62: 20, 64: 20}


def test_a_position_beyond_the_st_grid_raises(monkeypatch, tmp_path):
    ctrl = {"cav_rule": [3, 3, 3], "st": True, "env": {"hold": 10.0}}
    far = {"h": {"road": "5", "pos": 600.0, "speed": 20.0}} # 100 m past the end of edge 5, which only a broken road gives
    with pytest.raises(RuntimeError, match="beyond the 68-cell grid"):
        run(ps, monkeypatch, tmp_path, {"geom": "r2m3", "x_built": True, "ctrl": ctrl}, R2M3_LANES, far)


def test_without_x_built_the_st_field_is_that_of_07cb891_up_to_the_end_of_m32(monkeypatch, tmp_path):
    """Control: on m32 the default grid and its cells are 07cb891's, the last cell included."""
    c = {"ctrl": {"cav_rule": [3, 3, 3], "st": True, "env": {"hold": 10.0}}}
    new, _ = run(ps, monkeypatch, tmp_path, c, M32_LANES, EDGE5)
    was, _ = run(old("v5b2/freeway/evaluate.py"), monkeypatch, tmp_path, c, M32_LANES, EDGE5)
    assert new["st_n"] == was["st_n"] and new["st_v"] == was["st_v"] and "st_cells" not in new
    n = np.array(was["st_n"]).reshape(ps.ST_T, ps.ST_X).sum(0)
    assert {int(j): int(n[j]) for j in np.nonzero(n)[0]} == {60: 20, 62: 20, 64: 20}


def test_per_car_clock_is_not_a_controller_for_the_geometry_guard():
    """The guard judges the controller; the clock option reads no geometry, so it neither admits nor refuses one."""
    la = {"local_rule": {"r": 400.0, "th": 16.0, "level": 1}}
    for lanes in ({"accel_len": 600.0}, {"accel_len": 600.0, "accel2_len": 600.0}):
        ps.geometry_guard({"ctrl": {**la, "per_car_clock": True}} | lanes, {})
        ps.geometry_guard({"ctrl": la} | lanes, {})
        for ctrl in ({"pattern": [1, 3, 1, 3, 1]}, {"cav_rule": [1, 3, 3]}):
            for x in (ctrl, {**ctrl, "per_car_clock": True}):
                with pytest.raises(ValueError, match="reads 300-m geometry"):
                    ps.geometry_guard({"ctrl": x} | lanes, {})


# Needs a simulation (V5B2_SIM_TESTS=1): one stored rule run repeated, and four resets of the real plant

REPLAY = ROOT / "analysis/vv/data/cf_replay_rows.jsonl"


@SIM
def test_sim_a_stored_rule_row_repeats_and_carries_the_wide_fields(tmp_path):
    """E30 p333 at seed 7489160 (stored at 4dfefca): every stored traffic value again, and the new fields nest around the old ones."""
    stored = next(r for r in map(json.loads, REPLAY.open()) if r["name"] == "E30|p333" and r["seed"] == 7_489_160)
    cfg = {**stored["cfg"], "measure": str(tmp_path / "st")} # the stored row holds the pack's fields; its cfg does not keep the pack's folder
    row = ps.run_one((stored["name"], cfg, stored["q"], stored["seed"], str(tmp_path / "rd")))
    fresh = json.loads(json.dumps(row)) # a stored row went through JSON, which turns tuples into lists
    skip = {"cfg", "name", "commit", "ctrl_sha256", "files", "m_st_file", "wall_s", "cell", "cell_spec", "arm", "learner", "tau_on_n", "tau_on_match", "tau_mismatch"}
    for k, v in stored.items():
        if k not in skip and not k.startswith(("m_dec_", "lv_sum_", "lv_n_")):
            assert fresh[k] == v, k
    assert row["b445"] >= row["b45"] >= row["b455"] and row["b445_step"] >= row["b45_step"] >= row["b455_step"]
    assert row["alks_b445_step"] >= row["alks_b45_step"] >= row["alks_b455_step"] and row["alks_b445"] <= row["b445"]
    assert not ps.health_fatal(row)


@SIM
def test_sim_fresh_obs_on_the_real_plant(tmp_path):
    """The stored E30 plant, warm-up 60 s, two episodes each way (seed of the stored job above)."""
    stored = next(r for r in map(json.loads, REPLAY.open()) if r["name"] == "E30|p333")
    out = {}
    for fresh in (False, True):
        plant = {**ps.to_plant({k: v for k, v in stored["cfg"].items() if k != "ctrl"}), **({"fresh_obs": True} if fresh else {})}
        env = be.CavEnv(plant=plant, warm=60.0, episode=10.0, levels=(4600.0, 5300.0), seeds=[7_489_160], run_dir=str(tmp_path / str(fresh)), alks_asl=0.5,
                        hold=10.0, report_net=True, ref_delay=True)
        try:
            out[fresh] = [env.reset()[0] for _ in range(2)]
        finally:
            env.close()
    (_, lo1, g1, _), (_, _, g2, _) = out[False]
    assert g1[-1] == 0.0 and g2[-1] == np.float32((4600.0 / 3600.0) / (5300.0 / 3600.0) / 1.5) and (lo1[:, 12] == 1.0).all()
    for _, lo, g, _ in out[True]:
        assert g[-1] == np.float32(1.0 / 1.5) and (lo[:, 12] < 1.0).any()
