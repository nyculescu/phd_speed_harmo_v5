"""Audit 1, model rates (post hoc, audit 2026-11-26, V727): the per-arm rates of braking events at and beyond the cap on constructed
events, the value-by-value check against the stored no-control block, and the stored result file."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.audit1 import metrics as am # noqa: E402
from analysis.audit1 import model_rates as mr # noqa: E402

RES = ROOT / "analysis/audit1/results"


def rec(name: str, events: list, km: tuple) -> dict:
    """One record as metrics.slim stores it: events are (class index, peak m/s², duration s); km is the distance per class."""
    brk = np.array([(c, p, d, 0.0, 0.0) for c, p, d in events], np.float32).reshape(-1, 5)
    return {"name": name, "seed": 1, "dist_c": {c: 1000.0 * x for c, x in zip(am.CLASSES, km)},
            "side": am.side_record(brk, np.array(["3"] * len(brk)))}


def constructed() -> list:
    # car, over records a and b: two events short of the cap (one lasting 0.5 s), three at it (one lasting 0.5 s), one beyond
    a = rec("S|nc", [(0, -3.0, 0.3), (0, -3.0, 0.5), (0, -4.5, 0.5), (0, -4.5, 0.3), (0, -6.0, 0.2), (1, -4.5, 1.0), (1, -4.5, 0.5)], (2.0, 4.0, 1.0))
    # automated, over records a and b: two at the cap, both multiples of 0.5 s, one short of it lasting 1.0 s, one beyond
    b = rec("S|nc", [(0, -4.5, 0.2), (1, -9.0, 0.4), (1, -3.0, 1.0), (2, -4.0, 0.1)], (2.0, 4.0, 1.0))
    c = rec("S|ruleA", [(0, -4.5, 0.5), (1, -4.5, 0.5), (1, -7.0, 0.3)], (5.0, 5.0, 1.0))
    d = rec("S|ruleB", [(1, -4.5, 0.2)], (5.0, 2.0, 1.0))
    return [a, b, c, d]


def test_block_counts_and_rates_on_constructed_events():
    B = mr.block(constructed()[:2])
    car, alks, truck = B["car"], B["alks"], B["truck"]
    assert B["runs"] == 2
    assert (car["events"], car["reach45"], car["beyond45"], car["at_cap_events"]) == (6, 4, 1, 3)
    assert car["vehicle_km"] == 4.0
    assert car["reach45_per_1000_km"] == 1000.0 and car["beyond45_per_1000_km"] == 250.0 and car["events_per_1000_km"] == 1500.0
    assert (alks["events"], alks["reach45"], alks["beyond45"], alks["at_cap_events"]) == (4, 3, 1, 2)
    assert alks["reach45_per_1000_km"] == 375.0 and alks["beyond45_per_1000_km"] == 125.0
    assert (truck["events"], truck["reach45"], truck["beyond45"]) == (1, 0, 0)
    assert truck["at_cap_share_multiple_of_0.5_s"] is None


def test_share_of_0_5_s_multiples_counts_at_cap_events_apart_from_all_events():
    # an event short of the cap that lasts a multiple of 0.5 s enters the share over all events only
    B = mr.block(constructed()[:2])
    car, alks = B["car"], B["alks"]
    assert car["at_cap_share_multiple_of_0.5_s"] == pytest.approx(1 / 3) and car["all_events_share_multiple_of_0.5_s"] == pytest.approx(2 / 6)
    assert alks["at_cap_share_multiple_of_0.5_s"] == 1.0 and alks["all_events_share_multiple_of_0.5_s"] == 0.75
    assert B["truck"]["all_events_share_multiple_of_0.5_s"] == 0.0


def test_block_is_metrics_model_formula(monkeypatch):
    recs = constructed()
    monkeypatch.setattr(am, "records", lambda study: recs)
    old = am.model()["S"]
    new = mr.block(recs[:2]) | {"arm": "no control"}
    assert mr.differences(new, old) == []


def test_arms_are_split_and_none_is_dropped():
    A = mr.by_arm(constructed(), "S")
    assert sorted(A) == ["nc", "ruleA", "ruleB"]
    assert A["ruleA"]["alks"]["reach45_per_1000_km"] == 400.0 and A["ruleA"]["alks"]["beyond45_per_1000_km"] == 200.0
    assert A["ruleB"]["alks"]["reach45_per_1000_km"] == 500.0 and A["ruleB"]["car"]["reach45_per_1000_km"] == 0.0
    with pytest.raises(ValueError, match="another cell"):
        mr.by_arm(constructed() + [rec("TRUCK|nc", [], (1.0, 1.0, 1.0))], "S")


def test_differences_names_every_changed_value():
    a = mr.block(constructed()[:2])
    b = json.loads(json.dumps(a))
    assert mr.differences(a, b) == []
    b["car"]["reach45"] += 1
    b["alks"]["vehicle_km"] *= 1.0 + 1e-12
    del b["truck"]["events"]
    assert sorted(mr.differences(a, b)) == ["alks.vehicle_km", "car.reach45", "truck.events"]


def test_ranges_cover_the_controlled_arms_only_and_name_the_ends():
    A = mr.by_arm(constructed(), "S")
    R = mr.ranges(A)
    assert R["arms"] == 2 and "nc" not in R["names"]
    x = R["alks"]["reach45_per_1000_km"]
    assert (x["min"], x["min_arm"], x["max"], x["max_arm"]) == (400.0, "ruleA", 500.0, "ruleB")
    assert x["no_control"] == 375.0 and x["arms_above_no_control"] == 2
    y = R["car"]["reach45_per_1000_km"]
    assert (y["min"], y["max"], y["arms_above_no_control"]) == (0.0, 200.0, 0)
    with pytest.raises(ValueError, match="no control"):
        mr.ranges({k: v for k, v in A.items() if k != "nc"})


def test_group_of_every_stored_arm():
    assert mr.group("w3u500") == "learned policy" and mr.group("MPC-F") == "selector" and mr.group("p333") == "rule"
    with pytest.raises(ValueError):
        mr.group("nc")


def test_stored_result_repeats_the_no_control_block_and_holds_its_own_ranges():
    res = json.loads((RES / "metrics_model_arms.json").read_text())
    old = json.loads((RES / "metrics_model.json").read_text())["S"]
    assert res["label"] == am.LABEL and res["cell"] == "S"
    assert res["no_control_reproduced"]["differences"] == [] and res["no_control_reproduced"]["values_compared"] == 32
    assert mr.differences(res["arms"]["nc"] | {"arm": "no control"}, old) == []
    assert len(res["arms"]) == 29 and all(a["runs"] == 240 for a in res["arms"].values())
    assert res["ranges"] == json.loads(json.dumps(mr.ranges(res["arms"])))
    for a in res["arms"].values():
        for c in am.CLASSES:
            assert a[c]["beyond45"] <= a[c]["reach45"] <= a[c]["events"]
            assert a[c]["reach45_per_1000_km"] == pytest.approx(1000.0 * a[c]["reach45"] / a[c]["vehicle_km"], rel=1e-12)


@pytest.mark.skipif(os.environ.get("V5B2_STORED_FULL") != "1", reason="reads 6,960 stored side files")
def test_stored_rows_give_the_stored_result():
    got = mr.compute(workers=1)
    res = json.loads((RES / "metrics_model_arms.json").read_text())
    assert json.loads(json.dumps(got["arms"])) == res["arms"]
