"""T1115: the return-rate study and its calls. No simulation."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PATH = os.pathsep.join(str(p) for p in (ROOT, ROOT / "analysis" / "t1115", ROOT / "analysis" / "t1107"))


def study(name: str):
    spec = importlib.util.spec_from_file_location(f"study_{name}", ROOT / "analysis" / name / "study.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_jobs_change_only_the_rate():
    s, s11 = study("t1115"), study("t1111")
    sc = s.load_scenarios()
    J = {j[0]: j for j in s.jobs(sc, s.RUN_ARMS, "rd")}
    assert len(sc) == 12 and len(J) == 348 and s.RUNS.name == "t1115"
    base = {j[0]: j for j in s11.jobs(sc, ["p333", "V0c2", "nc"], "rd")}
    for arm, rate in (("p333", 0.05), ("V0c2", 0.02), ("nc", 0.02)):
        n = f"{sc[3]['id']}|{arm}"
        new, old = J[f"{n}@{rate}"], base[n]
        assert new[1]["tau_rise"] == rate and old[1]["tau_rise"] == 0.2 and new[2:] == old[2:]
        assert {k: v for k, v in new[1].items() if k != "tau_rise"} == {k: v for k, v in old[1].items() if k != "tau_rise"}
    assert J[f"{sc[0]['id']}|3ex1@0.2"][1]["tau_rise"] == 0.2


def test_scripts_load_on_the_job_path():
    code = "import screen, evaluate_slice, study; assert evaluate_slice.jobs is study.jobs; print(len(study.RUN_ARMS))"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=os.environ | {"PYTHONPATH": PATH}, cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip() == "29", r.stderr[-500:]


def test_grid_and_calls():
    sys.path[:0] = PATH.split(os.pathsep)
    try:
        import screen
    finally:
        del sys.path[:3]
    assert screen.on_grid(1.25, 0.05) and not screen.on_grid(1.25, 0.1) and screen.on_grid(0.86, 0.02) and not screen.on_grid(0.9, 0.2)
    idx = np.random.default_rng(0).integers(0, 12, (500, 12))
    base = np.linspace(10.0, 21.0, 12)
    c = screen.calls(base, 0.4 * base, idx)
    assert screen.cause(c) and not screen.cost(c, 1.0) and abs(c["pct"] + 60.0) < 1e-9
    assert not screen.cause(screen.calls(base, 0.6 * base, idx))     # less than half is required
    up = screen.calls(base, 1.02 * base, idx)
    assert screen.cost(up, 1.0) and not screen.cost(up, 5.0)
    noisy = screen.calls(base, base + np.tile([3.0, -2.6], 6), idx)
    assert not screen.cost(noisy, 1.0)     # the interval includes zero


def test_check_reads_names_whose_scenario_id_has_a_bar(tmp_path, monkeypatch):
    import json
    sys.path[:0] = PATH.split(os.pathsep)
    try:
        import screen
    finally:
        del sys.path[:3]
    row = {"name": "F37|7523050|3ex2@0.05", "alks_b451_step": 0.2, "over_trace": [[0] * 26, [0] * 26]}
    row["over_trace"][0][screen.TAU], row["over_trace"][1][screen.TAU] = 0.85, 1.0
    (tmp_path / "rate_0.jsonl").write_text(json.dumps(row) + "\n")
    monkeypatch.setattr(screen, "stored", lambda names: {})
    assert screen.check(tmp_path) == 0
    row["over_trace"][0][screen.TAU] = 0.87
    (tmp_path / "rate_0.jsonl").write_text(json.dumps(row) + "\n")
    assert screen.check(tmp_path) == 1
