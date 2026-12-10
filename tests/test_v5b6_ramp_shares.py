"""Plant c4: the share of vehicles on each ramp as a plant setting. No simulation."""
import dataclasses

import pytest

from v5b2.freeway import evaluate as ev, merge_bind_check as bm, network as nw, vehicles as fl

SEED = 7_410_000     # a training seed; no run is made


@pytest.fixture(autouse=True)
def _vehicle_settings():
    """bm.setup and fl.tune write the vehicle module's settings; each test gets them back as they were."""
    import copy
    import types
    keep = {k: copy.deepcopy(v) for k, v in vars(fl).items()
            if not k.startswith("__") and not isinstance(v, (types.ModuleType, types.FunctionType, type))}
    yield
    for k, v in keep.items():
        setattr(fl, k, v)


def _demand(plant: dict, share: float = 0.5):
    cfg = bm.setup(share, 0.1)
    fl.tune(plant)
    return fl.FleetDemand(SEED, [(0.0, 1800.0, 5300.0)], dataclasses.replace(cfg, geom=nw.R2M3))


def test_without_the_setting_the_routes_are_the_stored_ones():
    r = nw.routes_of(nw.R2M3)
    assert [r[k][1] for k in ("main", "ramp", "ramp2")] == [1 - 2 * nw.RAMP_SHARE, nw.RAMP_SHARE, nw.RAMP_SHARE]
    same = nw.routes_of(nw.R2M3, (nw.RAMP_SHARE, nw.RAMP_SHARE))
    assert same == r     # the normal cell written out is the stored split, bit for bit


def test_the_mainline_takes_what_the_ramps_leave():
    r = nw.routes_of(nw.R2M3, (0.05, 0.25))
    assert r["ramp"][1] == 0.05 and r["ramp2"][1] == 0.25 and r["main"][1] == pytest.approx(0.70)
    assert sum(x[1] for x in r.values()) == pytest.approx(1.0)


def test_bad_ramp_shares_are_refused():
    for bad in ((-0.1, 0.2), (0.5, 0.5), (0.7, 0.4)):
        with pytest.raises(ValueError):
            nw.routes_of(nw.R2M3, bad)
    with pytest.raises(ValueError):
        nw.routes_of(nw.M32, (0.1, 0.1))


def test_the_setting_reaches_the_plant_and_is_reset_by_the_next_run():
    assert ev.to_plant({"ramp_shares": [0.05, 0.25]})["ramp_shares"] == [0.05, 0.25]
    assert "ramp_shares" not in ev.to_plant({})
    fl.tune({"ramp_shares": [0.05, 0.25]})
    assert fl.RAMP_SHARES == (0.05, 0.25)
    fl.tune({})
    assert fl.RAMP_SHARES is None


def test_the_normal_cell_repeats_the_stored_demand():
    a, b = _demand({"geom": nw.R2M3}), _demand({"geom": nw.R2M3, "ramp_shares": [0.15, 0.15]})
    assert a.route_of == b.route_of and a.vehicles == b.vehicles


def test_a_split_moves_routes_and_nothing_else():
    a, b = _demand({"geom": nw.R2M3}), _demand({"geom": nw.R2M3, "ramp_shares": [0.05, 0.25]})
    assert a.depart_times == b.depart_times
    assert [(v.vid, v.cls, v.tau, v.sf) for v in a.veh] == [(v.vid, v.cls, v.tau, v.sf) for v in b.veh]
    n = len(b.route_of)
    assert b.route_of.count("ramp") / n == pytest.approx(0.05, abs=0.015) and b.route_of.count("ramp2") / n == pytest.approx(0.25, abs=0.025)
    assert a.route_of != b.route_of


def test_ramp_two_vehicles_nest_as_its_share_grows():
    sets = [{i for i, r in enumerate(_demand({"geom": nw.R2M3, "ramp_shares": [0.15, s]}).route_of) if r == "ramp2"} for s in (0.05, 0.15, 0.25)]
    assert sets[0] < sets[1] < sets[2]


def test_no_automated_cars_is_a_valid_demand():
    d = _demand({"geom": nw.R2M3}, share=0.0)
    assert not any(v.cls == "alks" for v in d.veh) and len(d.veh) > 2000
