"""T1109: the longer unbound gap, selectable speed caps, the two scripted wrappers, the study's arms and the reader. No simulation."""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from v5b2.freeway import environments as be

ROOT = Path(__file__).resolve().parents[1]
BASES = {"2": -500.0, "3a": 0.0, "3": 294.72, "4a": 1489.02, "4": 1783.74}


class Veh:
    def __init__(self, road, pos, lane=0, lead=None):
        self.road, self.pos, self.lane, self.lead, self.tau = road, pos, lane, lead, {}

    def getIDList(self):
        return ["a"]

    def getRoadID(self, v):
        return self.road

    def getLanePosition(self, v):
        return self.pos

    def getLaneIndex(self, v):
        return self.lane

    def getLeader(self, v, d):
        return self.lead

    def setTau(self, v, tau):
        self.tau[v] = tau


def env(monkeypatch, veh, off_gap=None):
    e = object.__new__(be.CavEnv)
    e.off_gap, e.off_last, e.ramp, e.x_base = off_gap, {}, {"r1"}, {"built": BASES}
    e.alks_all, e.v2v_lead, e.v2v_down, e.v2v_cur, e.lvl, e.on = {"a", "r1", "b"}, {}, False, {}, {}, set()
    e.pert = e.hw_type = None
    e.headways, e.plant, e.ep = be.HEADWAYS_S, {"tau_rise": 0.2}, {"commands": 0, "alks_s": 0, "v2v_s": 0}
    monkeypatch.setattr(be, "ls", SimpleNamespace(vehicle=veh))
    return e


def test_no_off_gap_is_the_contract_gap_and_reads_nothing(monkeypatch):
    e = env(monkeypatch, None)     # any read of the simulator would fail
    assert e._off_tau("a") == be.ALKS_TAU0


@pytest.mark.parametrize("road, pos, lane, side, want", [
    ("4a", 10.0, 2, False, 2.4), ("3", 1000.0, 0, False, 2.4), ("3", 800.0, 0, False, 1.6), ("4", 5.0, 0, False, 1.6),
    ("4a", 10.0, 1, True, 2.4), ("4a", 10.0, 2, True, 1.6), ("3", 1000.0, 0, True, 2.4), ("3", 1000.0, 1, True, 1.6)])
def test_off_gap_sections_and_merge_side(monkeypatch, road, pos, lane, side, want):
    og = {"tau": 2.4, "x": [[1189.02, 1783.74]]} | ({"merge_side": True} if side else {})
    e = env(monkeypatch, Veh(road, pos, lane), og)
    assert e._off_tau("a") == want


def test_off_gap_leaves_ramp_vehicles_and_keeps_the_value_in_a_junction(monkeypatch):
    v = Veh("4a", 10.0, 2)
    e = env(monkeypatch, v, {"tau": 2.0, "x": [[1489.02, 1783.74]]})
    assert e._off_tau("r1") == be.ALKS_TAU0 and e._off_tau("a") == 2.0
    v.road = ":d_0"
    assert e._off_tau("a") == 2.0 and e._off_tau("b") == be.ALKS_TAU0


def test_off_gap_is_never_shorter_than_the_contract(monkeypatch):
    e = env(monkeypatch, Veh("4a", 10.0, 2), {"tau": 1.0, "x": [[1489.02, 1783.74]]})
    assert e._off_tau("a") == be.ALKS_TAU0


def test_unbound_gap_rises_at_the_limited_rate_and_returns(monkeypatch):
    v = Veh("4a", 10.0, 2)
    e = env(monkeypatch, v, {"tau": 2.0, "x": [[1489.02, 1783.74]]})
    seen = []
    for _ in range(4):
        e._v2v()
        seen.append(v.tau["a"])
    assert seen == pytest.approx([1.8, 2.0, 2.0, 2.0]) and "a" not in e.on
    v.road = "4"
    e._v2v()
    assert v.tau["a"] == be.ALKS_TAU0


def test_bound_vehicle_keeps_its_level_inside_a_section(monkeypatch):
    v = Veh("4a", 10.0, 2, lead=("b", 30.0))
    e = env(monkeypatch, v, {"tau": 2.4, "x": [[1489.02, 1783.74]]})
    e.lvl["a"] = 3
    e._v2v()     # first sight of the leader: not bound yet
    e._v2v()
    assert "a" in e.on and v.tau["a"] < be.ALKS_TAU0     # moving to 0.8 s


def test_speed_caps():
    e = object.__new__(be.CavEnv)
    e.ep, e.speed_lvl, e.caps = {}, {"a": 2}, (None, 70 / 3.6, 50 / 3.6)
    assert e._cap_target("a") == pytest.approx(50 / 3.6) and e._cap_target("b") == be.FREE_MAX_SPEED
    with pytest.raises(ValueError, match="speed_caps"):
        be.CavEnv.__init__(object.__new__(be.CavEnv), speed_caps=(70, 50), plant={})
    with pytest.raises(ValueError, match="off_gap"):
        be.CavEnv.__init__(object.__new__(be.CavEnv), off_gap={"tau": 2.0, "x": [[0, 1]]}, plant={})


def obs(rows, due=None):
    lo = np.zeros((len(rows), be.CAV_LOCAL), np.float32)
    for i, (x, ramp, lane) in enumerate(rows):
        lo[i, 0], lo[i, 2], lo[i, 3] = x / 1000.0, ramp, lane / 3.0
    ids = [f"v{i}" for i in range(len(rows))]
    return ids, lo, None, np.array(due if due is not None else [True] * len(rows))


def test_cap_ahead_adds_the_cap_only_where_it_is_slow_ahead():
    r = be.CapAhead.__new__(be.CapAhead)
    r.base, r.x, r.th, r.cap = (lambda o: {v: 3 for v in o[0]}), (889.02, 1489.02), 10.0, 2
    r.look = SimpleNamespace(_ahead=lambda v: {"v0": 5.0, "v1": 20.0, "v2": 5.0, "v3": 5.0, "v4": None}[v])
    out = r(obs([(1000.0, 0, 0), (1000.0, 0, 0), (500.0, 0, 0), (1000.0, 1, 0), (1000.0, 0, 0)]))
    assert out == {"v0": 3 + 4 * 2, "v1": 3, "v2": 3, "v3": 3, "v4": 3}


def test_keep_left_asks_only_on_the_named_lane_inside_the_section_at_a_decision():
    r = be.KeepLeft(lambda o: {v: 1 for v in o[0]}, (989.02, 1489.02), lane=0)
    out = r(obs([(1200.0, 0, 0), (1200.0, 0, 1), (500.0, 0, 0), (1200.0, 1, 0), (1200.0, 0, 0)], due=[True, True, True, True, False]))
    assert out == {"v0": 1 + 4 * be.LANE_LEFT, "v1": 1, "v2": 1, "v3": 1, "v4": 1}


@pytest.fixture(scope="module")
def st():
    spec = importlib.util.spec_from_file_location("study_t1109", ROOT / "analysis" / "t1109" / "study.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_scripts_load_under_this_study():
    # the job's path: this study first, then T1107's scripts
    import os, subprocess
    env = os.environ | {"PYTHONSAFEPATH": "1", "PYTHONPATH": os.pathsep.join(str(p) for p in (ROOT, ROOT / "analysis" / "t1109", ROOT / "analysis" / "t1107"))}
    r = subprocess.run([sys.executable, "-c", "import study, checks, evaluate_slice, envelope; assert study.RUNS.name == 't1109'"],
                       env=env, cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]


def test_study_arms_and_scenarios(st):
    names = st.arm_names()
    assert len(names) == 24 and len(set(names)) == 24 and set(st.NULL).isdisjoint(names) and all(a in st.ARMS["rules"] for a in st.NULL)
    sc = st.load_scenarios()
    assert len(sc) == 40 and sc[0]["seed"] == 7_522_000 and all(0.25 <= x["share"] <= 0.5 for x in sc)
    base = st.s8.arm_cfg("3ex2", 0.4, None)
    for a in list(st.NEW) + list(st.NULL):     # each new arm is 3ex2 plus environment options or a wrapper
        c = st.s8.arm_cfg(a, 0.4, None)
        assert c["ctrl"]["zone_own_state"] == base["ctrl"]["zone_own_state"] and {k: v for k, v in c.items() if k != "ctrl"} == {k: v for k, v in base.items() if k != "ctrl"}
        extra = {k: v for k, v in c["ctrl"]["env"].items() if k not in base["ctrl"]["env"] or base["ctrl"]["env"][k] != v}
        assert extra or set(c["ctrl"]) - set(base["ctrl"]), a
    assert st.ARMS["rules"]["Gside_24"]["ctrl"]["env"]["off_gap"] == {"tau": 2.4, "x": [[1189.02, 1783.74]], "merge_side": True}
    assert "off_gap" not in json.dumps(st.s8.arm_cfg("3ex2", 0.4, None))     # the stored rule is untouched


def test_reader_verdicts(st, tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "study", st)
    monkeypatch.syspath_prepend(str(ROOT / "analysis" / "t1109"))
    sys.modules.pop("envelope", None)
    import envelope
    rng = np.random.default_rng(3)
    base = {"all_delay": 1e5, "delay_p95": 100.0, "passed": 2000.0, "ttc_net": 400.0, "ttc2": 80.0, "brake_net": 2400.0, "b449": 900.0, "b451": 60.0,
            "jerk": 1.9e5, "vs": 5e5, "a2": 2e5, "fuel_km": 7.8e4, "collisions": 0.0}
    plant = {"Gap_20": {"ttc_net": 0.8}, "S600_50": {"ttc_net": 0.8, "all_delay": 1.05}, "A500": {"all_delay": 1.04}}
    with (tmp_path / "env_0.jsonl").open("w") as f:
        for x in st.load_scenarios():
            lvl = 1.0 + (x["start"] + x["end"] - 9000.0) / 6000.0
            for a in st.arm_names():
                r = {k: v * lvl * (1.0 + 0.01 * rng.standard_normal()) if k not in ("vs", "collisions") else v for k, v in base.items()}
                for k, fac in plant.get(a, {}).items():
                    r[k] *= fac
                f.write(json.dumps({"name": f"{x['id']}|{a}", **r}) + "\n")
    envelope.read(tmp_path)
    res = json.loads((tmp_path / "reading.json").read_text())["arms"]
    assert res["Gap_20"]["verdict"] == "gain, no harm" and res["S600_50"]["verdict"] == "gain with harm" and res["A500"]["verdict"] == "harm"
    assert res["H5"]["verdict"] == "no effect" and res["M5"]["verdict"] == "no effect"
    out = capsys.readouterr().out
    assert "longer unbound gap: SURVIVES with Gap_20" in out and "speed cap before merge 2: dropped" in out
