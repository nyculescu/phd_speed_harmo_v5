"""T1108: comfort terms in the v3 reward and the per-zone rule as the hybrid's base. No simulation: libsumo is replaced by a stand-in."""
from collections import defaultdict
from types import SimpleNamespace

import numpy as np
import pytest

from v5b2.freeway import environments as be

ZONES = [{"crowd": 15, "free": 3, "level": 0, "th": 0.4}, {"crowd": 7, "free": 3, "level": 3, "th": 24.5}, {"crowd": 23, "free": 2, "level": 1, "th": 18.9},
         {"crowd": 7, "free": 3, "level": 0, "th": 8.0}, {"crowd": 16, "free": 3, "level": 2, "th": 12.7}]


class Veh:
    """Two ALKS on one lane: F follows L at 30 m, closing at 2 m/s (TTC 15 s, no close-following)."""

    def __init__(self, acc):
        self.acc = acc

    def getIDList(self):
        return ["L", "F"]

    def getSpeed(self, v):
        return {"L": 20.0, "F": 22.0}[v]

    def getAcceleration(self, v):
        return self.acc[v]

    def getLeader(self, v, d):
        return ("L", 27.5) if v == "F" else None

    def getMinGap(self, v):
        return 2.5

    def getLength(self, v):
        return 5.0

    def getRoadID(self, v):
        return "1"

    def getLanePosition(self, v):
        return {"L": 130.0, "F": 100.0}[v]


def env(monkeypatch, acc, **kw):
    e = object.__new__(be.CavEnv)
    e.reward_mode, e.w_flow, e.w_safety, e.w_attr = "v3", 0.4, 10.0, 0.0
    e.w_emerg, e.w_jerk = kw.get("w_emerg", 0.0), kw.get("w_jerk", 0.0)
    e.alks_all, e.ep, e.prev_acc = {"L", "F"}, defaultdict(int), {}
    e.acc, e.cacc = defaultdict(float), defaultdict(float)
    monkeypatch.setattr(be, "ls", SimpleNamespace(vehicle=Veh(acc)))
    return e


def test_comfort_terms_off_leave_v3_as_it_was(monkeypatch):
    a = env(monkeypatch, {"L": -1.0, "F": -5.0})
    a._net_stats()
    b = env(monkeypatch, {"L": -1.0, "F": -5.0}, w_emerg=0.0, w_jerk=0.0)
    b._net_stats()
    assert dict(a.acc) == dict(b.acc) and "r_emerg" not in b.ep and b.prev_acc == {}


def test_emergency_term_charges_the_vehicle_and_half_to_its_leader(monkeypatch):
    base = env(monkeypatch, {"L": -1.0, "F": -5.0})
    base._net_stats()
    e = env(monkeypatch, {"L": -1.0, "F": -5.0}, w_emerg=2.0)
    e._net_stats()
    assert e.acc["F"] - base.acc["F"] == pytest.approx(-10.0 * 2.0 * 1.0)
    assert e.acc["L"] - base.acc["L"] == pytest.approx(-10.0 * 2.0 * 0.5)
    assert e.ep["r_emerg"] == pytest.approx(1.5) and "r_jerk" not in e.ep     # a term at weight 0 is not logged
    assert e.ep["r_safe"] == pytest.approx(1.5)     # F brakes hard: 1 for F, 0.5 for its leader L; no TTC flag


def test_no_emergency_term_below_the_threshold(monkeypatch):
    base = env(monkeypatch, {"L": -1.0, "F": -4.4})     # hard braking (3 m/s²) but not emergency (4.5 m/s²)
    base._net_stats()
    e = env(monkeypatch, {"L": -1.0, "F": -4.4}, w_emerg=2.0)
    e._net_stats()
    assert dict(e.acc) == pytest.approx(dict(base.acc))


@pytest.mark.parametrize("acc", [-4.5, -4.499999999999993, -4.500000000000007, -4.49])
def test_service_limit_braking_is_charged_whatever_its_rounding(monkeypatch, acc):
    base = env(monkeypatch, {"L": -1.0, "F": acc})
    base._net_stats()
    e = env(monkeypatch, {"L": -1.0, "F": acc}, w_emerg=2.0)
    e._net_stats()
    assert e.acc["F"] - base.acc["F"] == pytest.approx(-20.0) and e.ep["r_emerg"] == pytest.approx(1.5)


def test_jerk_term_reads_the_change_since_the_last_second(monkeypatch):
    e = env(monkeypatch, {"L": -1.0, "F": -5.0}, w_jerk=0.05)
    e._net_stats()     # first second: no earlier value, so no jerk
    assert e.ep["r_jerk"] == 0.0 and e.prev_acc == {"L": -1.0, "F": -5.0}
    first = dict(e.acc)
    base = env(monkeypatch, {"L": -1.0, "F": -3.5})
    base._net_stats()
    be.ls.vehicle.acc = {"L": -1.0, "F": -3.5}     # F changes by 1.5 m/s² in one second: half a jerk unit
    e.acc = defaultdict(float)
    e._net_stats()
    assert e.acc["F"] - base.acc["F"] == pytest.approx(-10.0 * 0.05 * 0.5)
    assert e.acc["L"] == pytest.approx(base.acc["L"]) and first["L"] != 0.0
    assert e.ep["r_jerk"] == pytest.approx(0.5)


def test_jerk_unit_is_capped(monkeypatch):
    e = env(monkeypatch, {"L": 0.0, "F": 2.0}, w_jerk=0.05)
    e._net_stats()
    be.ls.vehicle.acc = {"L": 0.0, "F": -7.0}
    e._net_stats()
    assert e.ep["r_jerk"] == pytest.approx(1.0)


def test_comfort_terms_need_the_v3_reward():
    with pytest.raises(ValueError, match="v3 reward only"):
        be.CavEnv.__init__(object.__new__(be.CavEnv), reward_mode="attr", w_emerg=1.0, plant={})


def test_per_zone_rule_as_base():
    e = object.__new__(be.CavEnv)
    for base, cls in (({"zones": ZONES}, be.ZoneOwnState), ({"level": 1, "th": 15, "crowd": 10}, be.OwnState)):
        e.rule = be.ZoneOwnState(base["zones"]) if "zones" in base else be.OwnState(**base)
        assert isinstance(e.rule, cls)
    assert be.cav_sizes(base_rule={"zones": ZONES}) == (be.CAV_LOCAL + 1, 3)


def test_zero_offsets_are_the_per_zone_rule():
    e = object.__new__(be.CavEnv)
    e.headways, e.ids, e.offset, e.ep = be.HEADWAYS_S, ["a", "b"], {}, {"offset_moves": 0}
    e.base_lvl = {"a": 3, "b": 0}
    assert e._residual({"a": 1, "b": 1}) == {"a": 3, "b": 0}     # action 1 is offset 0
    assert e._residual({"a": 2, "b": 0}) == {"a": 3, "b": 0}     # clipped at both ends
    e.base_lvl = {"a": 2, "b": 1}
    assert e._residual({"a": 0, "b": 2}) == {"a": 1, "b": 2}
