"""The runner's end-of-run health checks (audit 2026-11-26: F2, F13, B3) on a fake libsumo: no simulation runs."""
import hashlib
import json
import time
from types import SimpleNamespace

import pytest

from v5b2.sim import runner

STATS = (
    '<statistics><vehicles loaded="3" inserted="3" running="{running}" waiting="0"/><teleports total="0"/>'
    '<safety collisions="{collisions}" emergencyStops="{stops}" emergencyBraking="{braking}"/></statistics>')
BRAKE = "Warning: Vehicle 'a' performs emergency braking on lane '3_0' with decel=9.00, wished=4.50, severity=1.00, time=400.00.\n"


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
    """F13: without the log the error count cannot be read, which must not look like no errors."""
    res = make_sim(tmp_path, monkeypatch, log=None).close(drained=False)
    assert codes(res)["H-E4"] == ("FAIL", 1) and res["health"]["status"] == "FAIL"
    assert res["sumo_warning_categories"] == {"_log_missing": 1}
    assert "H-E3" not in codes(res) # the braking total has no log to be compared with


def test_an_error_line_in_the_log_fails_the_run(tmp_path, monkeypatch):
    res = make_sim(tmp_path, monkeypatch, log="Error: something broke\nWarning: harmless\n").close(drained=False)
    assert codes(res)["H-E4"] == ("FAIL", 1) and res["sumo_errors"] == 1


def test_safety_totals_that_agree_raise_nothing(tmp_path, monkeypatch):
    """F13: SUMO counts one collision where libsumo names two vehicles; stops and braking warnings are counted one for one."""
    res = make_sim(tmp_path, monkeypatch, log=BRAKE * 3, collisions=2, stops=4).close(drained=False)
    assert res["sumo_stats"] == {"loaded": 3, "inserted": 3, "running": 0, "waiting": 0, "teleports": 0, "collisions": 1, "emergencyStops": 4, "emergencyBraking": 3}
    assert "H-E3" not in codes(res)
    assert codes(res)["H-R4"][0] == "FAIL" # the collisions themselves, as before


@pytest.mark.parametrize("stat, text", [
    (dict(collisions=1, stops=0, braking=0), "statistic collisions 1 x 2 != 0"),
    (dict(collisions=0, stops=2, braking=0), "statistic emergencyStops 2 != 0"),
    (dict(collisions=0, stops=0, braking=5), "statistic emergencyBraking 5 != 0 log warnings")])
def test_each_safety_total_is_compared(tmp_path, monkeypatch, stat, text):
    """F13: the three safety totals were parsed and never compared."""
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
    """B3: a count that can be non-zero while teleporting is off."""
    waiting = {"a": 500.0, "b": 130.0, "c": 5.0}
    sim = make_sim(tmp_path, monkeypatch, waiting=waiting)
    sim.checkpoint()
    assert (sim.stuck_max, sim.stuck_end) == (2, 2)
    waiting["b"] = 0.0 # b moved on before the end
    res = sim.close(drained=False)
    assert (res["stuck_max"], res["stuck_end"]) == (2, 1)
    assert codes(res)["H-R5"] == ("WARN", 2)


def test_the_result_hash_does_not_read_the_new_keys(tmp_path, monkeypatch):
    res = make_sim(tmp_path, monkeypatch).close(drained=False)
    keys = ["generated", "departed", "arrived", "running_end", "pending_end", "teleports", "collisions", "tts_system_vehh", "tts_network_vehh", "arrivals_bins", "sim_time_end"]
    assert res["hash"] == hashlib.sha1(json.dumps({k: res[k] for k in keys}, sort_keys=True).encode()).hexdigest()[:16]
    assert {"stuck_max", "stuck_end", "sumo_errors", "time_to_teleport"} <= set(res)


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
    """F2: the field a result row carries. Collisions are a result where the caller says so; every other FAIL code is fatal."""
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
    assert set(h) == {"status", "codes", "fatal", "first_fail", "identities_end", "sumo_errors", "sumo_stats", "teleports_step", "time_to_teleport", "stuck_max", "stuck_end"}
    assert json.loads(json.dumps(h)) == h # a row goes through JSON
    res2 = dict(res, wall_s=res["wall_s"] + 60.0, sim_per_wall=1.0)
    assert runner.row_health(res2, outcome=("H-R4",)) == h
