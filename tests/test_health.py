"""The run's health as a row field (audit 2026-11-26, F2; decision V723). No simulation: libsumo and the process pool are replaced."""
import dataclasses
import hashlib
import inspect
import json
import re
import time
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

import pytest

from v5b2.freeway import disturbances as pt, environments as be, evaluate as ps, merge_bind_check as bm, vehicles as fl
from v5b2.sim import runner

STATS = (
    '<statistics><vehicles loaded="3" inserted="3" running="{running}" waiting="0"/><teleports total="0"/>'
    '<safety collisions="{collisions}" emergencyStops="{stops}" emergencyBraking="{braking}"/></statistics>')
BRAKE = "Warning: Vehicle 'a' performs emergency braking on lane '3_0' with decel=9.00, wished=4.50, severity=1.00, time=400.00.\n"
HEALTH_KEYS = {"status", "codes", "fatal", "first_fail", "identities_end", "sumo_errors", "sumo_stats", "teleports_step", "time_to_teleport", "stuck_max", "stuck_end"}
# the benchmark's first scenario as its stored rows hold it (nominal|7526000 and bursts|7526000)
SEED, SHARE, RAMP = 7_526_000, 0.2983506143979676, (4594.687557294192, 4872.830144235391)
NC = {"ease": True, "geom": "r2m3", "ctrl": {"env": {"perturb": {"kind": "random"}}}, "share": SHARE, "t1107": True, "ramp": list(RAMP)}


class Demand:
    depart_times = [1.0, 2.0, 3.0]
    vehicles = [(1.0, "a", "main", "t.a"), (2.0, "b", "main", "t.b"), (3.0, "c", "main", "t.c")]

    def counts_by_route(self) -> dict:
        return {"main": 3}


def fake_ls(waiting: dict) -> SimpleNamespace:
    """Just enough libsumo for checkpoint() and close(): the running vehicles with their waiting times."""
    return SimpleNamespace(
        vehicle=SimpleNamespace(getIDCount=lambda: len(waiting), getIDList=lambda: list(waiting), getWaitingTime=lambda v: waiting[v]),
        simulation=SimpleNamespace(getPendingVehicles=lambda: [], getOption=lambda name: {"time-to-teleport": "-1"}[name]),
        close=lambda: None)


def make_sim(tmp_path, monkeypatch, waiting=None, log="", stats=None, collisions=0, stops=0):
    """A runner in the state just before close(): three vehicles generated, all departed, those in `waiting` still running."""
    waiting = waiting or {}
    monkeypatch.setattr(runner, "ls", fake_ls(waiting))
    sim = runner.SumoSim(tmp_path / "net.xml", tmp_path / "r.rou.xml", tmp_path, Demand())
    sim.t, sim.loaded, sim.departed, sim.arrived = 1800.0, 3, 3, 3 - len(waiting)
    sim.collisions, sim.estops, sim._wall0 = collisions, stops, time.time()
    sim.log_file, sim.stat_file = tmp_path / "sumo.log", tmp_path / "stats.xml"
    if log is not None:
        sim.log_file.write_text(log)
    sim.stat_file.write_text(stats or STATS.format(running=len(waiting), collisions=collisions // 2, stops=stops, braking=log.count("emergency braking") if log else 0))
    return sim


def codes(res: dict) -> dict:
    return {c: (v["level"], v["n"]) for c, v in res["health"]["by_code"].items()}


def test_a_clean_run_only_warns_that_it_was_not_drained(tmp_path, monkeypatch):
    res = make_sim(tmp_path, monkeypatch).close(drained=False)
    assert codes(res) == {"H-E1": ("WARN", 1)}
    assert res["sumo_errors"] == 0 and res["time_to_teleport"] == "-1" and res["stuck_max"] == res["stuck_end"] == 0


def test_a_missing_log_fails_the_run(tmp_path, monkeypatch):
    """Without the log the error count cannot be read, which must not look like no errors."""
    res = make_sim(tmp_path, monkeypatch, log=None).close(drained=False)
    assert codes(res)["H-E4"] == ("FAIL", 1) and res["health"]["status"] == "FAIL"
    assert res["sumo_warning_categories"] == {"_log_missing": 1}
    assert "H-E3" not in codes(res) # the braking total has no log to be compared with


def test_an_error_line_in_the_log_fails_the_run(tmp_path, monkeypatch):
    res = make_sim(tmp_path, monkeypatch, log="Error: something broke\nWarning: harmless\n").close(drained=False)
    assert codes(res)["H-E4"] == ("FAIL", 1) and res["sumo_errors"] == 1


def test_safety_totals_that_agree_raise_nothing(tmp_path, monkeypatch):
    """SUMO counts one collision where libsumo names two vehicles; stops and braking warnings are counted one for one."""
    res = make_sim(tmp_path, monkeypatch, log=BRAKE * 3, collisions=2, stops=4).close(drained=False)
    assert res["sumo_stats"] == {"loaded": 3, "inserted": 3, "running": 0, "waiting": 0, "teleports": 0, "collisions": 1, "emergencyStops": 4, "emergencyBraking": 3}
    assert "H-E3" not in codes(res)
    assert codes(res)["H-R4"][0] == "FAIL" # the collisions themselves, as before


@pytest.mark.parametrize("stat, text", [
    (dict(collisions=1, stops=0, braking=0), "statistic collisions 1 x 2 != 0"),
    (dict(collisions=0, stops=2, braking=0), "statistic emergencyStops 2 != 0"),
    (dict(collisions=0, stops=0, braking=5), "statistic emergencyBraking 5 != 0 log warnings")])
def test_each_safety_total_is_compared(tmp_path, monkeypatch, stat, text):
    res = make_sim(tmp_path, monkeypatch, stats=STATS.format(running=0, **stat)).close(drained=False)
    assert codes(res)["H-E3"] == ("FAIL", 1)
    assert [i[3] for i in res["health"]["first_fail"]] == [text]


def test_braking_warnings_are_counted_exactly(tmp_path, monkeypatch):
    """The category table keeps 25 entries; the comparison must not depend on which ones."""
    other = "".join(f"Warning: kind {chr(97 + i)} of message\n" * 2 for i in range(26))
    res = make_sim(tmp_path, monkeypatch, log=other + BRAKE, stats=STATS.format(running=0, collisions=0, stops=0, braking=1)).close(drained=False)
    assert len(res["sumo_warning_categories"]) == 25 and not any("emergency braking" in k for k in res["sumo_warning_categories"])
    assert "H-E3" not in codes(res)


def test_stuck_vehicles_are_counted_at_the_checkpoints(tmp_path, monkeypatch):
    waiting = {"a": 500.0, "b": 130.0, "c": 5.0}
    sim = make_sim(tmp_path, monkeypatch, waiting=waiting)
    sim.checkpoint()
    assert (sim.stuck_max, sim.stuck_end) == (2, 2)
    waiting["b"] = 0.0 # b moved on before the end
    res = sim.close(drained=False)
    assert (res["stuck_max"], res["stuck_end"]) == (2, 1)
    assert codes(res)["H-R5"] == ("WARN", 2)


def test_the_close_result_keeps_its_old_keys_and_hash(tmp_path, monkeypatch):
    res = make_sim(tmp_path, monkeypatch).close(drained=False)
    keys = ["generated", "departed", "arrived", "running_end", "pending_end", "teleports", "collisions", "tts_system_vehh", "tts_network_vehh", "arrivals_bins", "sim_time_end"]
    assert res["hash"] == hashlib.sha1(json.dumps({k: res[k] for k in keys}, sort_keys=True).encode()).hexdigest()[:16]
    old = {"sim_time_end", "wall_s", "sim_per_wall", "generated", "loaded", "departed", "arrived", "running_end", "pending_end", "max_pending", "max_insert_delay_s",
           "teleports", "collisions", "emergency_stops", "tts_system_vehh", "tts_network_vehh", "identities_end", "sumo_stats", "sumo_warning_categories", "arrivals_bins",
           "bin_s", "drained", "health", "hash"}
    assert set(res) == old | {"stuck_max", "stuck_end", "sumo_errors", "time_to_teleport"}


def test_the_first_failure_of_each_code_is_kept_behind_many_warnings():
    h = runner.Health()
    for t in range(30):
        h.add("WARN", "H-R2", float(t), "backlog")
    h.add("FAIL", "H-R1", 300.0, "I1 due-departed-pending = 2")
    h.add("FAIL", "H-R1", 600.0, "I1 due-departed-pending = 3")
    s = h.summary()
    assert all(i[1] == "H-R2" for i in s["first_issues"])
    assert s["first_fail"] == [("FAIL", "H-R1", 300.0, "I1 due-departed-pending = 2")]


def test_row_health_names_the_fatal_codes_and_holds_nothing_of_the_machine(tmp_path, monkeypatch):
    """Collisions are a result where the caller says so; every other FAIL code is fatal."""
    sim = make_sim(tmp_path, monkeypatch, waiting={"a": 500.0}, log=BRAKE, collisions=2)
    sim.departed = 2 # one vehicle neither departed nor pending: the conservation identity fails
    res = sim.close(drained=False)
    h = runner.row_health(res, outcome=("H-R4",))
    assert h["status"] == "FAIL" and h["fatal"] == ["H-E3", "H-R1"]
    assert runner.row_health(res)["fatal"] == ["H-E3", "H-R1", "H-R4"]
    assert h["codes"]["H-R4"] == ["FAIL", 1] and h["codes"]["H-R5"] == ["WARN", 1] and list(h["codes"]) == sorted(h["codes"])
    assert h["identities_end"]["I1"] == 1 and h["teleports_step"] == 0 and h["time_to_teleport"] == "-1"
    assert (h["stuck_max"], h["stuck_end"], h["sumo_errors"]) == (1, 1, 0) and h["sumo_stats"]["collisions"] == 1
    assert {i[1] for i in h["first_fail"]} == {"H-E3", "H-R1", "H-R4"}
    assert set(h) == HEALTH_KEYS
    assert json.loads(json.dumps(h)) == h # a row goes through JSON
    res2 = dict(res, wall_s=res["wall_s"] + 60.0, sim_per_wall=1.0)
    assert runner.row_health(res2, outcome=("H-R4",)) == h


# the environment's close path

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
    for name in ("nominal|7526000|nc", "nominal|7526000|MPC-F2"):
        env, log, stat = closing_env(tmp_path, close_result("H-R1"), keep=True)
        env.log_tag = ps.log_tag(name, 4594.687557294192)
        env.close()
        names.add(Path(env.health["log"]).name)
    assert names == {"r_7_2_nominal-7526000-nc_4594.69.sumo.log", "r_7_2_nominal-7526000-MPC-F2_4594.69.sumo.log"}
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(names)


def test_training_never_keeps_a_log(tmp_path):
    env, log, stat = closing_env(tmp_path, close_result("H-R1"), keep=False)
    env.close()
    assert env.health["fatal"] == ["H-R1"] and "log" not in env.health and list(tmp_path.iterdir()) == []


# the row and the batch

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


def test_the_health_is_the_row_s_last_field_and_changes_no_other():
    old = {"name": "nominal|7526000|nc", "cfg": NC, "q": RAMP[0], "seed": SEED, "passed": 2161, "teleports": 0.0, "pert_log": [["drawn", 700.0, 90.0]]}
    row = ps.with_health(json.loads(json.dumps(old)), SimpleNamespace(health=health()))
    assert list(row) == list(old) + ["health"] and {k: row[k] for k in old} == old and row["health"] == health()
    with pytest.raises(RuntimeError, match="without a health result"):
        ps.with_health({"name": "a", "seed": 1}, SimpleNamespace(health=None))


def test_run_one_closes_the_run_then_returns_the_row_with_its_health():
    src = inspect.getsource(ps.run_one)
    assert src.rstrip().endswith("return with_health(row, env)") and "    return row\n" not in src
    assert "env.keep_failed_log = True" in src and "env.log_tag = log_tag(name, q)" in src
    assert src.index("env.close()") < src.index("return with_health(row, env)")


def test_a_row_stored_before_the_health_field_has_no_fatal_code():
    assert ps.health_fatal({"name": "a"}) == [] and ps.health_fatal({"health": health(["H-E4", "H-R1"])}) == ["H-E4", "H-R1"]


def test_matrix_refuses_a_row_with_a_fatal_health_code(monkeypatch, tmp_path, capsys):
    f = tmp_path / "rows.jsonl"

    def run(job):
        return row_of(job, health={**health(["H-R1"]), "log": "/rd/r_7_2.sumo.log"}) if job[3] == 2 else row_of(job)
    pool = inline_pool(monkeypatch, run)
    with pytest.raises(RuntimeError, match="1 of 3 jobs failed, first X"):
        ps.matrix({"X|nc": NC}, (5300.0,), [1, 2, 3], f, 2, str(tmp_path))
    assert sorted(json.loads(x)["seed"] for x in f.read_text().splitlines()) == [1, 3]
    side = tmp_path / "rows.jsonl.health_fail"
    assert [(r["seed"], r["passed"]) for r in map(json.loads, side.read_text().splitlines())] == [(2, 2002)]
    out = capsys.readouterr().out
    assert "HEALTH FAIL X|nc 5300.0 2 ['H-R1']" in out and "/rd/r_7_2.sumo.log" in out
    pool.submitted.clear()
    with pytest.raises(RuntimeError, match="1 of 1 jobs failed"): # the failed job is not taken as done
        ps.matrix({"X|nc": NC}, (5300.0,), [1, 2, 3], f, 2, str(tmp_path))
    assert [j[3] for j in pool.submitted] == [2]


def test_collisions_alone_do_not_fail_a_row(monkeypatch, tmp_path):
    f = tmp_path / "rows.jsonl"
    inline_pool(monkeypatch, lambda job: row_of(job, collisions=1, health=health(codes={"H-R4": ["FAIL", 5]})))
    rows = ps.matrix({"X|nc": NC}, (5300.0,), [1], f, 1, str(tmp_path))
    assert rows[0]["collisions"] == 1 and rows[0]["health"]["status"] == "FAIL" and not (tmp_path / "rows.jsonl.health_fail").exists()


def test_matrix_writes_rows_without_the_field_as_before(monkeypatch, tmp_path):
    f = tmp_path / "rows.jsonl"
    inline_pool(monkeypatch, lambda job: {k: v for k, v in row_of(job).items() if k != "health"})
    rows = ps.matrix({"X|nc": NC}, (5300.0,), [1, 2], f, 1, str(tmp_path))
    assert sorted(r["passed"] for r in rows) == [2001, 2002] and all("health" not in r for r in rows)


# the runner's departure list on the benchmark's scenarios

@pytest.fixture
def plant_settings(monkeypatch):
    """The plant set-up writes module settings of `vehicles`; they are put back after the test."""
    for k in ("HDV_TAU_SCALE", "HDV_ASL_SCALE", "INCIDENT_TAU_FACTOR", "B_ALKS_SHARE", "ALKS_EXPLICIT"):
        monkeypatch.setattr(fl, k, getattr(fl, k))
    monkeypatch.setattr(fl, "CAV_MODELS", dict(fl.CAV_MODELS))


def bench_demand(perturb: dict):
    """The demand of the benchmark's first scenario, built as MergeEnv.reset builds it, after the perturbation's demand step."""
    cfg = dataclasses.replace(bm.setup(SHARE, 0.1), geom="r2m3")
    env = SimpleNamespace(cfg=cfg, t_end=1800.0, warm=300.0, plant={}, dem=fl.FleetDemand(SEED, be.ramp_profile(RAMP, 300.0, 1800.0), cfg))
    (pt.Multi if perturb["kind"] == "multi" else pt.Perturb)(env, perturb, SEED).demand()
    return env.dem


def route_departures(path: Path) -> list:
    return sorted(float(m) for m in re.findall(r'<vehicle id="[^"]+" type="[^"]+" route="[^"]+" depart="([^"]+)"', path.read_text()))


def test_the_runner_counts_a_bursts_run_from_the_departures_sumo_is_given(plant_settings, tmp_path):
    """The bursts condition moves ramp departures after the demand was built. The runner counts the vehicles due from the route
    file's times, so the conservation check (H-R1) holds there. Since the audit line was merged, `vehicles` and `depart_times`
    read the vehicle objects, so the row's dem_per_min holds the moved departures too."""
    plain = bench_demand({"kind": "random"})
    dem = bench_demand({"kind": "multi", "parts": [{"kind": "random"}, {"kind": "burst", "cycle": 120.0}]})
    assert sorted(dem.depart_times) != sorted(plain.depart_times) # the burst moved departures
    dem.write(tmp_path / "r.rou.xml")
    written = route_departures(tmp_path / "r.rou.xml")
    assert sorted(dem.depart_times) == written
    sim = runner.SumoSim(tmp_path / "net.xml", tmp_path / "r.rou.xml", tmp_path, dem)
    assert sim._total == len(written) == len(dem.veh) > 1000
    for t in range(0, 1801, 5):
        assert sim.due(float(t)) == sum(d < t - 1e-9 for d in written), t


def test_the_runner_list_is_unchanged_on_the_nominal_scenario(plant_settings, tmp_path):
    """Control: where nothing re-times the vehicles the runner's list is the demand's list, value for value and in order."""
    dem = bench_demand({"kind": "random"})
    assert runner.SumoSim(tmp_path / "net.xml", tmp_path / "r.rou.xml", tmp_path, dem)._dep_times == dem.depart_times
