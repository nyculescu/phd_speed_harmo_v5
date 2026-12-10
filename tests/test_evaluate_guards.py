"""Guards around evaluation runs (audit 2026-11-26: F2, F4, F5, B3): key validation, the resume check and the health field.
No simulation runs: `matrix` gets an in-process pool and a stand-in for `run_one`, and the environment a stand-in for the runner."""
import dataclasses
import inspect
import json
import re
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

import pytest

from v5b2.freeway import environments as be, evaluate as ps, merge_bind_check as bm, merge_instruments as vm, vehicles as fl
from v5b2.sim import runner

ROOT = Path(__file__).resolve().parent.parent
P333 = {"smooth": True, "lcAssertive": 1.4, "geom": "r2m3", "ctrl": {"cav_rule": [3, 3, 3], "env": {"hold": 10.0}}}


def no_run(monkeypatch):
    """Any attempt to build an environment fails the test, so no test here can start a simulation."""
    def refuse(**kw):
        raise AssertionError("an environment was built")
    monkeypatch.setattr(be, "make", refuse)


# F4: unknown keys

def test_a_misspelt_controller_is_refused_before_the_run(monkeypatch, tmp_path):
    no_run(monkeypatch)
    with pytest.raises(ValueError, match=r"X\|p333: unknown controller key\(s\) \['cav_rul'\]"):
        ps.run_one(("X|p333", {**P333, "ctrl": {"cav_rul": [3, 3, 3]}}, 5300.0, 0, str(tmp_path)))


def test_a_misspelt_plant_key_is_refused_before_the_run(monkeypatch, tmp_path):
    no_run(monkeypatch)
    with pytest.raises(ValueError, match=r"unknown configuration key\(s\) \['lcAssertiv'\]"):
        ps.run_one(("S|nc", {"lcAssertiv": 1.4}, 5300.0, 0, str(tmp_path)))
    with pytest.raises(ValueError, match="unknown configuration key"):
        ps.to_plant({"smooth": True, "tau_rize": 0.2})


def test_matrix_refuses_a_misspelt_arm_before_any_job(monkeypatch, tmp_path):
    pool = inline_pool(monkeypatch, lambda a: {})
    with pytest.raises(ValueError, match="bad: unknown controller key"):
        ps.matrix({"good": P333, "bad": {"ctrl": {"patern": [1, 3, 1, 3, 1]}}}, (5300.0,), [0], tmp_path / "rows.jsonl", 2, str(tmp_path))
    assert pool.submitted == [] and not (tmp_path / "rows.jsonl").exists()


@pytest.mark.parametrize("ctrl, text", [
    ({"cav_rule": [3, 3, 3], "pattern": [1, 3, 1, 3, 1]}, "one controller per run"),
    ({"speed": 2}, "speed is an option of cav_rule"),
    ({"speed": 2, "pattern": [1, 3, 1, 3, 1]}, "speed is an option of cav_rule"),
    ({"zones": [1, 1, 1], "cav_rule": [3, 3, 3]}, "zones would be ignored"),
    ([3, 3, 3], "ctrl must be a dict")])
def test_a_controller_part_that_would_be_ignored_is_refused(ctrl, text):
    with pytest.raises(ValueError, match=text):
        ps.check_cfg({"ctrl": ctrl}, "arm")


@pytest.mark.parametrize("c", [
    {}, {"ctrl": {}}, P333, {"ctrl": {"st": True}}, {"ctrl": {"attrib": True, "cav_rule": [3, 3, 3]}}, {"ctrl": {"cav_rule": [3, 3, 3], "speed": 2, "st": True}},
    {"ctrl": {"zones": [1, 1, 1], "meter": {"setpoint": 20.0}}}, {"ctrl": {"told": {"base": {"cav_rule": [3, 3, 3]}}, "env": {"hold": 10.0}}}])
def test_the_controller_forms_in_use_are_accepted(c):
    ps.check_cfg(c, "arm")


def test_the_key_lists_are_the_keys_the_code_reads():
    assert set(ps.LC) <= ps.PLANT_KEYS and set(vm.FLAGS) <= ps.RUN_KEYS and not ps.PLANT_KEYS & ps.RUN_KEYS
    old = {"cav_rule", "pt", "local_rule", "pattern", "road_levels", "adaptive_4a", "own_state", "zone_own_state", "pts", "switch", "asch", "mpcf", "told", "detect"}
    assert set(ps.RULE_KEYS) == old | {"approach"} # the set that selected the per-CAV environment before the audit, and v5b6's rule
    value = {"model": "IDM", "geom": "r2m3", "hdv_tune": {"lcAssertive": 2.0}}
    for k in sorted(ps.PLANT_KEYS): # every listed plant key changes the plant: none is accepted and then dropped
        assert ps.to_plant({k: value.get(k, 2.0)}) != ps.to_plant({}), k
    src = inspect.getsource(ps.run_one)
    for k in ps.RUN_KEYS | ps.CTRL_KEYS:
        assert f'"{k}"' in src or k in vm.FLAGS, k


def test_the_stored_replay_configurations_are_accepted():
    rows = [json.loads(x) for x in (ROOT / "analysis/vv/data/cf_replay_rows.jsonl").open()]
    assert len(rows) == 18
    for r in rows:
        ps.check_cfg(r["cfg"], r["name"])


# F5: resume

class InlinePool:
    """Stands in for the process pool: the job runs at submit, in this process."""

    def __init__(self, fn):
        self.fn, self.submitted = fn, []

    def __call__(self, *a, **kw):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, _, job):
        self.submitted.append(job)
        fut = Future()
        try:
            fut.set_result(self.fn(job))
        except Exception as x:
            fut.set_exception(x)
        return fut


def inline_pool(monkeypatch, fn) -> InlinePool:
    pool = InlinePool(fn)
    monkeypatch.setattr(ps, "ProcessPoolExecutor", pool)
    return pool


def health(fatal=(), codes=None) -> dict:
    return {"status": "FAIL" if fatal or codes else "WARN", "codes": codes or {"H-E1": ["WARN", 1]}, "fatal": list(fatal),
            "first_fail": [["FAIL", c, 300.0, "why"] for c in fatal]}


def row_of(job: tuple, **kw) -> dict:
    name, c, q, seed, _ = job
    return {"name": name, "cfg": c, "q": q, "seed": seed, "passed": 2000 + seed, "health": health(), **kw}


def test_resume_refuses_stored_rows_of_another_configuration(monkeypatch, tmp_path):
    f = tmp_path / "rows.jsonl"
    old = {"name": "X|p333", "cfg": {"ctrl": {"cav_rule": [2, 2, 2]}}, "q": 5300.0, "seed": 1, "passed": 1}
    f.write_text(json.dumps(old) + "\n")
    pool = inline_pool(monkeypatch, row_of)
    with pytest.raises(ValueError, match=r"1 stored row\(s\) were made with another configuration.*\('X\|p333', 5300.0, 1\)"):
        ps.matrix({"X|p333": {"ctrl": {"cav_rule": [3, 3, 3]}}}, (5300.0,), [1, 2], f, 2, str(tmp_path))
    assert pool.submitted == [] and f.read_text() == json.dumps(old) + "\n"


def test_resume_refuses_a_stored_row_without_its_configuration(monkeypatch, tmp_path):
    f = tmp_path / "rows.jsonl"
    f.write_text(json.dumps({"name": "X|p333", "q": 5300.0, "seed": 1}) + "\n")
    inline_pool(monkeypatch, row_of)
    with pytest.raises(ValueError, match="another configuration"):
        ps.matrix({"X|p333": {"ctrl": {"cav_rule": [3, 3, 3]}}}, (5300.0,), [1], f, 2, str(tmp_path))


def test_resume_skips_rows_of_the_same_configuration_and_runs_the_rest(monkeypatch, tmp_path):
    f = tmp_path / "rows.jsonl"
    c = {"smooth": True, "ctrl": {"cav_rule": (3, 3, 3), "env": {"hold": 10.0}}} # a tuple here is a list in the stored row
    f.write_text(json.dumps(row_of(("X|p333", c, 5300.0, 1, ""))) + "\n" + json.dumps(row_of(("other", {"lcAssertive": 1.0}, 5300.0, 1, ""))) + "\n")
    pool = inline_pool(monkeypatch, row_of)
    rows = ps.matrix({"X|p333": {"ctrl": {"env": {"hold": 10.0}, "cav_rule": [3, 3, 3]}, "smooth": True}}, (5300.0,), [1, 2], f, 2, str(tmp_path))
    assert [(j[0], j[3]) for j in pool.submitted] == [("X|p333", 2)]
    assert [(r["name"], r["seed"]) for r in rows] == [("X|p333", 1), ("other", 1), ("X|p333", 2)]


# F2: the health field

def test_matrix_refuses_a_row_with_a_fatal_health_code(monkeypatch, tmp_path, capsys):
    f = tmp_path / "rows.jsonl"

    def run(job):
        return row_of(job, health={**health(["H-R1"]), "log": "/rd/r_7_2.sumo.log"}) if job[3] == 2 else row_of(job)
    pool = inline_pool(monkeypatch, run)
    with pytest.raises(RuntimeError, match="1 of 3 jobs failed, first X"):
        ps.matrix({"X|p333": P333}, (5300.0,), [1, 2, 3], f, 2, str(tmp_path))
    assert sorted(json.loads(x)["seed"] for x in f.read_text().splitlines()) == [1, 3]
    side = tmp_path / "rows.jsonl.health_fail"
    assert [(r["seed"], r["passed"]) for r in map(json.loads, side.read_text().splitlines())] == [(2, 2002)]
    out = capsys.readouterr().out
    assert "HEALTH FAIL X|p333 5300.0 2 ['H-R1']" in out and "/rd/r_7_2.sumo.log" in out
    pool.submitted.clear()
    with pytest.raises(RuntimeError, match="1 of 1 jobs failed"): # the failed job is not taken as done
        ps.matrix({"X|p333": P333}, (5300.0,), [1, 2, 3], f, 2, str(tmp_path))
    assert [j[3] for j in pool.submitted] == [2]


def test_collisions_alone_do_not_fail_a_row(monkeypatch, tmp_path):
    f = tmp_path / "rows.jsonl"
    inline_pool(monkeypatch, lambda job: row_of(job, collisions=1, health=health(codes={"H-R4": ["FAIL", 5]})))
    rows = ps.matrix({"X|p333": P333}, (5300.0,), [1], f, 1, str(tmp_path))
    assert rows[0]["collisions"] == 1 and rows[0]["health"]["status"] == "FAIL" and not (tmp_path / "rows.jsonl.health_fail").exists()


def test_a_row_stored_before_the_health_field_has_no_fatal_code():
    assert ps.health_fatal({"name": "a"}) == [] and ps.health_fatal({"health": health(["H-E4", "H-R1"])}) == ["H-E4", "H-R1"]


def test_run_one_returns_the_row_with_the_health_and_asks_for_failed_logs():
    row = ps.with_health({"name": "a", "seed": 1, "passed": 3}, SimpleNamespace(health=health()))
    assert list(row) == ["name", "seed", "passed", "health"] and row["health"] == health()
    with pytest.raises(RuntimeError, match="without a health result"):
        ps.with_health({"name": "a", "seed": 1}, SimpleNamespace(health=None))
    src = inspect.getsource(ps.run_one)
    assert src.rstrip().endswith("return with_health(row, env)") and "env.keep_failed_log = True" in src
    assert "env.log_tag = log_tag(name, q)" in src
    assert src.index("env.close()") < src.index("return with_health(row, env)")


def close_result(*fail_codes) -> dict:
    """A result shaped as SumoSim.close() returns it, with one FAIL issue per given code."""
    h = runner.Health()
    h.add("WARN", "H-E1", 1800.0, "not drained: running 2, pending 0")
    for c in fail_codes:
        h.add("FAIL", c, 600.0, "why")
    return {"health": h.summary(), "identities_end": {"I1": 0, "I2_plain": 0, "I2_minus_teleporting": 0, "teleporting": 0}, "sumo_errors": 0,
            "sumo_stats": {"teleports": 0}, "teleports": 0, "time_to_teleport": "-1", "stuck_max": 3, "stuck_end": 1, "wall_s": 80.0}


def closing_env(tmp_path, res: dict, keep: bool):
    env = be.MergeEnv(run_dir=str(tmp_path))
    env.rou = tmp_path / "r_7_2.rou.xml"
    log, stat = tmp_path / "sumo_pid7.log", tmp_path / "stats_pid7.xml"
    for p, text in ((env.rou, "<routes/>"), (log, "Warning: the log\n"), (stat, "<statistics/>")):
        p.write_text(text)
    env.sim = SimpleNamespace(close=lambda drained: res, log_file=log, stat_file=stat)
    env.keep_failed_log = keep
    return env, log, stat


def test_closing_a_run_stores_its_health_and_removes_its_files(tmp_path):
    assert be.MergeEnv.health is None and be.CavEnv.health_outcome == ("H-R4",) and be.ZoneEnv.keep_failed_log is False
    res = close_result("H-R4")
    env, log, stat = closing_env(tmp_path, res, keep=True)
    env.close()
    assert env.health == runner.row_health(res, ("H-R4",)) and env.health["fatal"] == [] and env.health["codes"]["H-R4"] == ["FAIL", 1]
    assert (env.health["stuck_max"], env.health["stuck_end"], env.health["time_to_teleport"]) == (3, 1, "-1") and "log" not in env.health
    assert env.sim is None and not any(p.exists() for p in (env.rou, log, stat)) and list(tmp_path.iterdir()) == []


def test_an_evaluation_keeps_the_log_of_a_run_with_a_fatal_code(tmp_path):
    env, log, stat = closing_env(tmp_path, close_result("H-R1", "H-R4"), keep=True)
    env.close()
    kept = tmp_path / "r_7_2.sumo.log"
    assert env.health["fatal"] == ["H-R1"] and env.health["log"] == str(kept) and kept.read_text() == "Warning: the log\n"
    assert [p.name for p in tmp_path.iterdir()] == ["r_7_2.sumo.log"]


def test_two_arms_with_the_same_seed_keep_separate_logs(tmp_path):
    names = set()
    for name in ("X|p333", "X|g003i02"):
        env, log, stat = closing_env(tmp_path, close_result("H-R1"), keep=True)
        env.log_tag = ps.log_tag(name, 5300.0)
        env.close()
        names.add(Path(env.health["log"]).name)
    assert names == {"r_7_2_X-p333_5300.sumo.log", "r_7_2_X-g003i02_5300.sumo.log"}
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(names)


def test_training_never_keeps_a_log(tmp_path):
    env, log, stat = closing_env(tmp_path, close_result("H-R1"), keep=False)
    env.close()
    assert env.health["fatal"] == ["H-R1"] and "log" not in env.health and list(tmp_path.iterdir()) == []


# B3: the teleports key

def test_the_teleports_key_stays_and_its_meaning_is_written_down():
    assert 'S["teleports"] += ls.simulation.getStartingTeleportNumber()' in inspect.getsource(ps.run_one)
    doc = " ".join(ps.__doc__.split())
    assert "`teleports`" in doc and "Teleporting is off on this plant" in doc and "tests nothing" in doc
    assert "`health.stuck_max`" in doc and "`health.time_to_teleport`" in doc


# F2: the runner's departure list on the burst cell

@pytest.fixture
def plant_settings(monkeypatch):
    """The plant set-up writes module settings of `vehicles`; they are put back after the test."""
    for k in ("HDV_TAU_SCALE", "HDV_ASL_SCALE", "INCIDENT_TAU_FACTOR", "B_ALKS_SHARE", "ALKS_EXPLICIT"):
        monkeypatch.setattr(fl, k, getattr(fl, k))
    monkeypatch.setattr(fl, "CAV_MODELS", dict(fl.CAV_MODELS))


def burst_demand(q: float, seed: int = 7_440_203):
    """The stored H2 job's demand (confirmatory 3 map, seed 7440203), after the burst moved its ramp departures."""
    from v5b2.freeway import disturbances as pt
    cfg = dataclasses.replace(bm.setup(0.5, 0.1), geom="r2m3")
    env = SimpleNamespace(cfg=cfg, t_end=1800.0, warm=300.0, plant={}, dem=fl.FleetDemand(seed, [(0.0, 1800.0, q)], cfg))
    before = [v.depart for v in env.dem.veh]
    pt.Perturb(env, {"kind": "burst", "cycle": 120.0}, seed).demand()
    now = [v.depart for v in env.dem.veh]
    assert now != before and now == sorted(now) # the burst moved departures
    return env.dem


def route_departures(path: Path) -> list:
    return sorted(float(m) for m in re.findall(r'<vehicle id="[^"]+" type="[^"]+" route="[^"]+" depart="([^"]+)"', path.read_text()))


@pytest.mark.parametrize("q", [4600.0, 5300.0])
def test_the_runner_counts_a_burst_run_from_the_departures_sumo_is_given(plant_settings, tmp_path, q):
    """A burst moves ramp departures after the demand's `vehicles` list was built. The runner counts the vehicles due from the
    route file's times, so the conservation check (H-R1) holds on the burst cell and `matrix` accepts its rows."""
    dem = burst_demand(q)
    dem.write(tmp_path / "r.rou.xml")
    written = route_departures(tmp_path / "r.rou.xml")
    sim = runner.SumoSim(tmp_path / "net.xml", tmp_path / "r.rou.xml", tmp_path, dem)
    assert sim._total == len(written) == len(dem.veh)
    for t in range(0, 1801, 5):
        assert sim.due(float(t)) == sum(d < t - 1e-9 for d in written), t
    sim.t = 1800.0
    tis = sim.time_in_system_by_route()
    for r in set(dem.route_of):
        deps = [v.depart for v, rr in zip(dem.veh, dem.route_of) if rr == r]
        assert tis[r]["n"] == len(deps) and tis[r]["mean_s"] == pytest.approx(1800.0 - sum(deps) / len(deps), rel=1e-12)


def test_the_runner_list_is_unchanged_where_nothing_re_times_the_vehicles(plant_settings, tmp_path):
    """Control: without a burst the runner's list is the demand's list, value for value and in order."""
    from v5b2.bottleneck import calibrate as cal
    cfg = dataclasses.replace(bm.setup(0.5, 0.1), geom="r2m3")
    for dem in (fl.FleetDemand(7_440_203, [(0.0, 1800.0, 5300.0)], cfg), fl.FleetDemand(7_440_203, cal.profile("bn4"), bm.setup(0.5, 0.1))):
        assert runner.SumoSim(tmp_path / "net.xml", tmp_path / "r.rou.xml", tmp_path, dem)._dep_times == dem.depart_times
