"""T1111: the over-limit braking trace, its episode classes and the study. No simulation: libsumo is replaced by a stand-in."""
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from v5b2.freeway.brake_trace import AGE_NONE, FIELDS, OverTrace

ROOT = Path(__file__).resolve().parents[1]
PATH = os.pathsep.join(str(p) for p in (ROOT, ROOT / "analysis" / "t1111", ROOT / "analysis" / "t1107"))


class Sumo:
    """Vehicles as dicts: road, lane, pos, v, a, tau, cap, lead (id, gap), cls."""

    def __init__(self, veh):
        self.veh = veh
        self.vehicle, self.lane = self, SimpleNamespace(getLength=lambda x: 300.0)

    def getIDList(self):
        return list(self.veh)

    def getRoadID(self, v):
        return self.veh[v]["road"]

    def getLaneIndex(self, v):
        return self.veh[v]["lane"]

    def getLaneID(self, v):
        return f"{self.veh[v]['road']}_{self.veh[v]['lane']}"

    def getLanePosition(self, v):
        return self.veh[v].get("pos", 100.0)

    def getTau(self, v):
        return self.veh[v].get("tau", 1.6)

    def getLeader(self, v, d):
        return self.veh[v].get("lead")

    def getMaxSpeed(self, v):
        return self.veh[v].get("cap", 36.0)

    def getAllowedSpeed(self, v):
        return 36.0

    def getAcceleration(self, v):
        return self.veh[v].get("a", 0.0)

    def getSpeed(self, v):
        return self.veh[v].get("v", 25.0)

    def getVehicleClass(self, v):
        return self.veh[v].get("cls", "passenger")


def rec(tr, i=-1):
    return dict(zip(FIELDS, tr.rows[i]))


def test_only_alks_over_the_limit_are_recorded_and_nothing_is_written():
    veh = {"a": {"road": "3", "lane": 1, "a": -4.6}, "h": {"road": "3", "lane": 1, "a": -6.0}, "b": {"road": "3", "lane": 2, "a": -4.51}}
    env = SimpleNamespace(alks_all={"a", "b"}, on={"a"}, lvl={"a": 3})
    before = (dict(env.lvl), set(env.on))
    tr = OverTrace(Sumo(veh), env, 4.51)
    tr.step(10.0, "rest")
    assert [r[1] for r in tr.rows] == ["a"] and (env.lvl, env.on) == before     # the limit itself is not over it; a human is not traced
    r = rec(tr)
    assert r["bound"] is True and r["level"] == 3 and r["lead"] is None and r["lead_cls"] == "none" and r["tau_rise_age"] == AGE_NONE


def test_ages_of_a_cut_in_an_unbinding_and_a_rate_limited_rise():
    veh = {"a": {"road": "4a", "lane": 1, "tau": 0.8, "lead": ("L", 20.0)}, "L": {"road": "4a", "lane": 1}, "h": {"road": "4a", "lane": 0, "cls": "truck"}}
    env = SimpleNamespace(alks_all={"a", "L"}, on={"a"}, lvl={"a": 3})
    s = Sumo(veh)
    tr = OverTrace(s, env, 4.51)
    tr.step(100.0, "rest")
    veh["h"]["lane"] = 1     # the truck moves into the gap
    veh["a"]["lead"] = ("h", 6.0)
    env.on = set()
    tr.step(100.1, "rest")
    for k, t in enumerate((101.0, 102.0)):     # the gap command rises 0.2 s per second
        veh["a"]["tau"] = 1.0 + 0.2 * k
        tr.step(t, "rest")
    veh["a"]["a"] = -5.0
    veh["h"] |= {"v": 18.0, "a": -1.0}
    tr.step(102.5, "rest")
    r = rec(tr)
    assert (r["lead"], r["lead_cls"], r["gap"]) == ("h", "truck", 6.0)
    assert r["lead_since"] == pytest.approx(2.4) and r["lead_lc_age"] == pytest.approx(2.4) and r["own_lc_age"] == AGE_NONE
    assert r["unbound_age"] == pytest.approx(2.4) and r["bound"] is False
    assert r["tau_rise_age"] == pytest.approx(0.5) and r["tau_rise_from"] == 0.8 and r["tau"] == 1.2


def test_cap_drop_and_road_change_is_not_a_lane_change():
    veh = {"a": {"road": "3", "lane": 1, "cap": 36.0}}
    env = SimpleNamespace(alks_all={"a"})     # no control: the environment has no binding state
    tr = OverTrace(Sumo(veh), env, 4.51)
    tr.step(1.0, "hold")
    veh["a"] |= {"road": "4a", "lane": 2, "cap": 30.0, "a": -9.0, "v": 33.0}
    tr.step(1.1, "hold")
    r = rec(tr)
    assert r["own_lc_age"] == AGE_NONE and r["cap_drop_age"] == 0.0 and r["bound"] is False and r["level"] is None and r["period"] == "hold"


@pytest.fixture
def trace(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "analysis" / "t1107"))
    monkeypatch.syspath_prepend(str(ROOT / "analysis" / "t1111"))
    for m in ("study", "trace"):
        sys.modules.pop(m, None)
    import trace as tm
    yield tm
    for m in ("study", "trace"):
        sys.modules.pop(m, None)


def step(**kw):
    r = dict(t=0.0, veh="a", a=-5.0, v=20.0, road="3", lane=1, to_end=500.0, tau=1.6, tau_rise_age=AGE_NONE, tau_rise_from=None,
             tau_fall_age=AGE_NONE, bound=False, unbound_age=AGE_NONE, bound_age=AGE_NONE, level=0, lead="L", lead_cls="hdv", gap=30.0,
             lead_v=20.0, lead_a=0.0, lead_since=AGE_NONE, lead_lc_age=AGE_NONE, own_lc_age=AGE_NONE, cap_drop_age=AGE_NONE,
             over_allowed=-5.0, period="rest") | kw
    return [r[k] for k in FIELDS]


def test_episodes_split_by_vehicle_and_by_a_pause(trace):
    tr = [step(t=1.0), step(t=1.1), step(t=1.2, veh="b"), step(t=1.9), step(t=1.3)]
    eps = sorted(trace.episodes(tr), key=lambda e: (e[0]["veh"], e[0]["t"]))
    assert [(e[0]["veh"], len(e)) for e in eps] == [("a", 3), ("a", 1), ("b", 1)]


@pytest.mark.parametrize("kw, want", [
    (dict(road="4a", lane=0, to_end=60.0, lead_since=1.0, lead_lc_age=1.0), "lane end"),
    (dict(road="4a", lane=1, to_end=60.0), "other"),
    (dict(over_allowed=2.0, own_lc_age=1.0), "speed cap"),
    (dict(cap_drop_age=0.5), "speed cap"),
    (dict(own_lc_age=2.0, lead_since=2.0), "own lane change"),
    (dict(lead_since=2.0, lead_lc_age=2.5, tau_rise_age=1.0), "cut-in"),
    (dict(lead_since=2.0, lead_lc_age=40.0, tau_rise_age=1.0), "new leader"),
    (dict(tau_rise_age=2.0, lead_a=-6.0), "gap command rises"),
    (dict(lead_a=-4.5, v=30.0), "leader brakes hard"),
    (dict(v=20.0, lead_v=14.0), "closing fast"),
    (dict(gap=70.0), "no leader near"),
    (dict(lead=None, lead_cls="none", gap=None, lead_v=None, lead_a=None, lead_since=1.0), "no leader near"),
    (dict(), "other"),
])
def test_classes_in_their_fixed_order(trace, kw, want):
    assert trace.classify([dict(zip(FIELDS, step(**kw)))]) == want


def test_study_and_scripts_load_on_the_job_path():
    code = ("import study, checks, evaluate_slice, trace; sc = study.load_scenarios(); j = study.jobs(sc[:1], study.ARMS_TRACED, 'rd');"
            "assert study.RUNS.name == 't1111' and len(sc) == 12 and sc[1]['id'] == study.s8.load_scenarios()[25]['id'];"
            "assert len(j) == 9 and all(c['trace_over'] for _, c, *_ in j) and 'trace_over' not in study.s8.arm_cfg('nc', 0.4, None)")
    r = subprocess.run([sys.executable, "-c", code], env=os.environ | {"PYTHONSAFEPATH": "1", "PYTHONPATH": PATH}, cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
