"""Compute guard (author rule 2026-10-05; v5b2/ops/cpu_guard.py). No SUMO, no hardware reads.

Run: python -m pytest tests/test_cpu_guard.py (from the repo root)
"""
from __future__ import annotations

import json

import pytest

from v5b2.ops.cpu_guard import DEFAULTS, ComputeGuard, load_cfg


def run(g, seq, n_paused=0):
    """seq: list of (t, util, temp) -> list of decisions."""
    return [g.update(t, u, c, n_paused=n_paused) for t, u, c in seq]


def test_launch_blocked_above_cpu_limit_but_no_pause_before_two_minutes():
    g = ComputeGuard()
    d = run(g, [(t, 0.95, 80.0) for t in range(0, 119)])
    assert not any(x.allow_launch for x in d)
    assert not any(x.pause_one for x in d)


def test_cpu_over_limit_two_minutes_pauses_one_job_per_30s():
    g = ComputeGuard()
    d = run(g, [(t, 0.95, 80.0) for t in range(0, 200)])
    pauses = [t for t, x in zip(range(0, 200), d) if x.pause_one]
    assert pauses == [120, 150, 180]


def test_resume_one_per_step_after_cooling():
    g = ComputeGuard()
    run(g, [(t, 0.95, 80.0) for t in range(0, 121)]) # paused one at t = 120
    d = [g.update(t, 0.50, 80.0, n_paused=1) for t in range(121, 200)]
    resumes = [t for t, x in zip(range(121, 200), d) if x.resume_one]
    assert resumes and resumes[0] == 151 # cool for step_s (30 s) and step spacing
    assert all(b - a >= 30 for a, b in zip(resumes, resumes[1:]))


def test_cpu_at_or_below_limit_allows_launch():
    g = ComputeGuard()
    assert g.update(0, 0.90, 80.0).allow_launch
    assert not g.update(1, 0.901, 80.0).allow_launch


def test_thermal_hysteresis():
    g = ComputeGuard()
    d = run(g, [(t, 0.5, 98.0) for t in range(0, 151)])
    assert d[149].allow_launch and not d[150].allow_launch # >= 98 C for 150 s
    assert not any(x.pause_one for x in d) # thermal pause stops launches only
    d = run(g, [(t, 0.5, 94.0) for t in range(151, 400)]) # between 92 and 98: stays paused
    assert not any(x.allow_launch for x in d)
    d = run(g, [(t, 0.5, 92.0) for t in range(400, 551)])
    assert not d[149].allow_launch and d[150].allow_launch # <= 92 C for 150 s


def test_emergency_pauses_at_once_and_pauses_jobs():
    g = ComputeGuard()
    d = g.update(0, 0.5, 99.0)
    assert not d.allow_launch and d.pause_one and d.reason == "emergency"


def test_missing_sensor_disables_thermal_only():
    g = ComputeGuard()
    assert g.update(0, 0.5, float("nan")).allow_launch


def test_live_config_override(tmp_path):
    f = tmp_path / "thermal.json"
    f.write_text(json.dumps({"cpu_limit": 0.5}))
    g = ComputeGuard(cfg_path=f)
    assert not g.update(0, 0.6, 80.0).allow_launch
    f.write_text(json.dumps({"cpu_limit": 0.9}))
    assert g.update(1, 0.6, 80.0).allow_launch


def test_in_code_override_sets_overnight_cpu_limit():
    """v5.B.1 addition: ComputeGuard(overrides={"cpu_limit": 0.70}) (V89 overnight rule)."""
    g = ComputeGuard(overrides={"cpu_limit": 0.70})
    assert g.update(0, 0.70, float("nan")).allow_launch
    assert not g.update(1, 0.71, float("nan")).allow_launch
    d = [g.update(t, 0.75, float("nan")) for t in range(2, 200)]
    assert [t for t, x in zip(range(2, 200), d) if x.pause_one] == [121, 151, 181]
    d = [g.update(t, 0.68, float("nan"), n_paused=1) for t in range(200, 260)]
    assert not any(x.resume_one for x in d) # 0.68 > 0.70 - 0.03: no resume


def test_missing_config_file_means_defaults(tmp_path):
    assert load_cfg(tmp_path / "absent.json") == DEFAULTS


@pytest.mark.parametrize("text", ['{"cpu_limit": 0.5', "", "[0.5]", '{"cpu_limit": "ninety"}', '{"cpu_limit": null}', '{"cpu_limit": NaN}',
                                  '{"cpu_limt": 0.5}', '{"cpu_limit": 50}', '{"cpu_limit": 0}', '{"step_s": -1}'])
def test_broken_config_file_raises(tmp_path, text):
    """A typing fault in the live file must not leave the guard on the defaults without a word."""
    f = tmp_path / "thermal.json"
    f.write_text(text)
    with pytest.raises(ValueError, match="thermal.json"):
        load_cfg(f)
    with pytest.raises(ValueError, match="thermal.json"):
        ComputeGuard(cfg_path=f)


def test_config_file_that_breaks_while_the_guard_runs_raises(tmp_path):
    f = tmp_path / "thermal.json"
    f.write_text(json.dumps({"cpu_limit": 0.5}))
    g = ComputeGuard(cfg_path=f)
    assert g.cfg["cpu_limit"] == 0.5 # read when the guard is made, not only at its first update
    f.write_text('{"cpu_limit": 0.5')
    with pytest.raises(ValueError, match="thermal.json"):
        g.update(0, 0.6, 80.0)


def test_unreadable_config_file_raises(tmp_path):
    with pytest.raises(ValueError, match=tmp_path.name):
        load_cfg(tmp_path) # a directory


@pytest.mark.parametrize("overrides", [{"cpu_limt": 0.7}, {"cpu_limit": 70}, {"cpu_limit": "x"}, {"cpu_limit": 0}])
def test_broken_override_raises_when_the_guard_is_made(overrides):
    """Before the first reading, so a caller with a mistyped limit never starts watching."""
    with pytest.raises(ValueError, match="override"):
        ComputeGuard(overrides=overrides)


def test_valid_override_is_in_force_from_the_start():
    assert ComputeGuard(overrides={"cpu_limit": 0.4}).cfg == {**DEFAULTS, "cpu_limit": 0.4}
    assert ComputeGuard().cfg == DEFAULTS


def test_valid_config_file_and_override_apply_in_that_order(tmp_path):
    f = tmp_path / "thermal.json"
    f.write_text(json.dumps({"cpu_limit": 0.5, "step_s": 10}))
    assert load_cfg(f, {"cpu_limit": 0.7}) == {**DEFAULTS, "cpu_limit": 0.7, "step_s": 10.0}
