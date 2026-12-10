"""v5b6 slice 1: decisions at events, the move action, timed GAE and the approach rule. No simulation."""
import numpy as np
import pytest

from v5b2.freeway import environments as be, event_clock as ec
from v5b2.freeway import train_per_cav as tp


def test_a_car_is_due_at_first_sight_then_only_after_a_change_or_the_longest_wait():
    c = ec.EventClock(min_s=2.0, max_s=10.0)
    s0 = c.state(True, "lead", 0.0, 1.5, ec.FAR)
    assert c.due("a", 100.0, s0)
    assert not c.due("a", 102.0, s0) and not c.due("a", 108.0, s0)
    assert c.due("a", 110.0, s0)
    assert not c.due("a", 112.0, s0)


def test_a_change_waits_out_the_shortest_interval():
    c = ec.EventClock(min_s=4.0, max_s=10.0)
    s0, s1 = c.state(True, "lead", 0.0, 1.5, ec.FAR), c.state(False, "lead", 0.0, 1.5, ec.FAR)
    assert c.due("a", 100.0, s0)
    assert not c.due("a", 102.0, s1)
    assert c.due("a", 104.0, s1)
    assert not c.due("a", 108.0, s1)     # the state decided on is the new one


def test_each_kind_of_change_is_an_event_and_a_change_inside_a_band_is_not():
    c = ec.EventClock(closing=2.0, gap_s=(1.0, 2.0))
    base = c.state(True, "l", 0.5, 1.5, ec.FAR)
    assert c.state(True, "l", 1.9, 1.9, ec.FAR) == base
    for other in (c.state(False, "l", 0.5, 1.5, ec.FAR), c.state(True, "m", 0.5, 1.5, ec.FAR), c.state(True, "l", 2.0, 1.5, ec.FAR),
                  c.state(True, "l", 0.5, 0.9, ec.FAR), c.state(True, "l", 0.5, 2.0, ec.FAR), c.state(True, "l", 0.5, 1.5, ec.APPROACH)):
        assert other != base
    assert c.state(True, None, 9.0, 0.0, ec.FAR) == c.state(True, "", -3.0, 5.0, ec.FAR)     # no leader: closing and gap do not count


def test_the_clock_forgets_cars_that_left_and_rejects_a_bad_range():
    c = ec.EventClock()
    c.due("a", 0.0, ()), c.due("b", 0.0, ())
    c.keep({"b"})
    assert set(c.asked) == set(c.seen) == {"b"}
    with pytest.raises(ValueError):
        ec.EventClock(min_s=5.0, max_s=2.0)


def test_place_reads_the_road_before_each_merge():
    assert ec.place("3a", 100.0, 400.0) == ec.MERGE and ec.place("4a", 5.0, 400.0) == ec.MERGE
    assert ec.place("2", 400.0, 400.0) == ec.APPROACH and ec.place("2", 401.0, 400.0) == ec.FAR
    assert ec.place("3", 100.0, 400.0) == ec.APPROACH
    assert ec.place("3", 100.0, 400.0, merges=("3a",)) == ec.FAR     # one merge: no approach after it
    assert ec.place("5", 10.0, 400.0) == ec.FAR


def _cav(**kw):
    env = be.CavEnv(run_dir="/tmp", **kw)
    env.sim = type("S", (), {"t": 400.0})()
    env.ep = {"changes": 0, "reversals": 0, "ignored": 0}
    return env


def test_move_action_steps_one_level_and_stops_at_the_ends():
    env = _cav(move_action=True, hold=2.0)
    assert env.n_level == 3 and be.cav_sizes(move_action=True) == (be.CAV_LOCAL, 3)
    env._apply({"a": 2, "b": 1, "c": 0})     # shorter, hold, longer from level 0 (1.6 s)
    assert env.lvl == {"a": 1} and env.ep["changes"] == 1
    for _ in range(4):
        env.sim.t += 2.0
        env._apply({"a": 2})
    assert env.lvl["a"] == len(be.HEADWAYS_S) - 1
    env.sim.t += 2.0
    env._apply({"a": 0})
    assert env.lvl["a"] == len(be.HEADWAYS_S) - 2 and env.ep["reversals"] == 1


def test_move_action_excludes_the_other_action_forms():
    for kw in ({"residual": (3, 0, 3)}, {"base_rule": {"level": 1, "th": 10.0}}, {"lane_action": True}):
        with pytest.raises(ValueError):
            be.CavEnv(run_dir="/tmp", move_action=True, **kw)


def test_event_clock_sets_the_hold_and_only_due_cars_act():
    env = _cav(event_clock={"min_s": 2.0, "max_s": 10.0}, decision=2.0)
    assert env.hold == 2.0
    env.due_now = {"a"}
    env._apply({"a": 3, "b": 3})
    assert env.lvl == {"a": 1}
    with pytest.raises(ValueError):
        be.CavEnv(run_dir="/tmp", event_clock={"min_s": 2.0}, decision=5.0)


def test_options_off_leave_the_old_environment():
    env = _cav()
    assert env.clock is None and not env.move_action and env.hold == 30.0 and env.n_level == len(be.HEADWAYS_S)
    env._apply({"a": 3})
    assert env.lvl == {"a": 1}


def test_gae_timed_equals_gae_at_the_reference_interval_and_discounts_by_time():
    r, v = np.array([1.0, 0.5, 2.0]), np.array([0.5, 0.2, 0.1])
    same = tp.gae_timed(r, v, 2.0, np.full(3, 10.0), 0.9, 0.5, 10.0)
    assert same.tolist() == pytest.approx(tp.gae(r, v, 2.0, 0.9, 0.5).tolist())
    g = 0.9 ** 0.5     # a 5-s interval
    d1 = 2.0 + 0.9 * 2.0 - 0.1
    d0 = 0.5 + g * 0.1 - 0.2
    assert tp.gae_timed(r[1:], v[1:], 2.0, np.array([5.0, 10.0]), 0.9, 0.5, 10.0).tolist() == pytest.approx([d0 + g * 0.5 ** 0.5 * d1, d1])
    assert tp.gae_timed(np.array([0.0]), np.array([0.3]), 1.0, np.array([0.0]), 0.9, 0.5, 10.0).tolist() == pytest.approx([0.7])


def test_close_sums_a_timed_interval_once():
    t = {"r": [3.0], "c": [0.0], "k": 3, "dt": []}
    tp._close(t, (2.0, 10.0))
    tp._close(t, (2.0, 10.0))
    assert t["dt"] == [6.0] and t["r"] == [pytest.approx(0.6)] and t["k"] == 0
    old = {"r": [3.0], "c": [6.0], "k": 3, "dt": []}
    tp._close(old)
    assert old["r"] == [1.0] and old["c"] == [2.0] and old["dt"] == []


def test_a_policy_carries_the_options_it_acts_through():
    assert tp.acts_through({}) == {} and tp.acts_through({"move_action": False, "hold": 10.0}) == {}
    a = tp.acts_through({"move_action": True, "event_clock": {}, "decision": 2.0})
    assert a == {"move_action": True, "event_clock": {}, "decision": 2.0}


def test_approach_rule_lengthens_while_closing_fast():
    lo = np.zeros((3, be.CAV_LOCAL), np.float32)
    lo[:, 6] = (0.0, 0.3, 0.3)     # closing speed / 10 m/s
    lo[:, 10] = (1.0, 1.0, 1.0 / 3.0)     # own level / 3
    o = (["a", "b", "c"], lo)
    assert be.ApproachRule(th=2.0)(o) == {"a": 3, "b": 1, "c": 1}
    assert be.ApproachRule(th=2.0, move=True)(o) == {"a": 1, "b": 0, "c": 1}     # hold, longer, hold
