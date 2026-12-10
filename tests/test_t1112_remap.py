"""T1112's remap (t1112/core 1fcd54d): per-zone rules on longer acceleration lanes, and the geometry guard. No simulation."""
from types import SimpleNamespace

import numpy as np
import pytest

from v5b2.freeway import environments as be
from v5b2.freeway.evaluate import geometry_guard


def test_guard_still_refuses_what_reads_300_m_geometry():
    long_ = {"accel_len": 600.0, "accel2_len": 600.0, "fix_x": True}
    zones = {"ctrl": {"zone_own_state": {"zones": []}}}
    for c in (zones, {"ctrl": {"pattern": [3, 1, 3, 3, 3]}}, {"ctrl": {"own_state": {"level": 1, "th": 10}}}, {"ctrl": {"road_levels": {"4a": 1}}}, {"ctrl": {"cav_rule": [1, 3, 3]}}):
        with pytest.raises(ValueError):
            geometry_guard(c | long_, {}) # no remap: positions would be read on the wrong scale
        with pytest.raises(ValueError):
            geometry_guard(c | long_ | {"x_remap": True, "fix_x": False}, {})
        geometry_guard(c | long_ | {"x_remap": True}, {})
    remap = long_ | {"x_remap": True}
    for c in ({"ctrl": {"cav_rule": [1, 3, 3], "speed": 1}}, {"ctrl": {"asch": {}}}, {"ctrl": {"switch": {}}},
              {"ctrl": {"mpcf": {"actions": [{"cav_rule": [3, 3, 3]}, {"pattern": [3, 1, 3, 3, 3]}]}}}):
        with pytest.raises(ValueError):
            geometry_guard(c | remap, {})
    geometry_guard({"ctrl": {"mpcf": {"actions": [{"cav_rule": [3, 3, 3]}, {"local_rule": {"r": 400}}, zones["ctrl"]]}}} | remap, {})
    with pytest.raises(ValueError):
        geometry_guard(zones | remap, {"base_rule": {"zones": []}})


def test_zone_pattern_keeps_a_long_lane_in_its_zone(monkeypatch):
    length = {"3a_0": 594.72, "4a_0": 594.72}
    pos = {}
    monkeypatch.setattr(be, "ls", SimpleNamespace(vehicle=SimpleNamespace(getRoadID=lambda v: pos[v][0], getLanePosition=lambda v: pos[v][1]),
                                                  lane=SimpleNamespace(getLength=lambda x: length[x])))
    plain, remap = be.ZonePattern([0, 1, 2, 3, 4], fix=True), be.ZonePattern([0, 1, 2, 3, 4], fix=True, remap=True)
    pos.update({"a": ("3a", 598.0), "b": ("4a", 598.0), "c": ("3", 299.0), "d": ("3", 301.0), "e": ("3a", 10.0), "f": ("4", 299.0), "g": ("4", 301.0), "h": ("2", 450.0)})
    assert remap((list(pos),)) == {"a": 1, "b": 3, "c": 1, "d": 2, "e": 1, "f": 3, "g": 4, "h": 1}
    assert plain((["a", "b"],)) == {"a": 2, "b": 4} # without the remap the last metres of a 600-m lane fall into the next zone
    length.update({"3a_0": 294.72, "4a_0": 294.72}) # on the training net the remap changes nothing
    for p in np.linspace(0.0, 294.72, 50):
        pos.update({"a": ("3a", float(p)), "b": ("4a", float(p))})
        assert remap((["a", "b"],)) == plain((["a", "b"],))
