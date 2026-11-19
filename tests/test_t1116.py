"""T1116: the MPC-F re-fit's jobs and steps. No simulation: runs are replaced by made-up rows."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PATH = os.pathsep.join(str(p) for p in (ROOT, ROOT / "analysis" / "t1116", ROOT / "analysis" / "t1107"))


def study():
    spec = importlib.util.spec_from_file_location("study_t1116", ROOT / "analysis" / "t1116" / "study.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_seeds_scenarios_and_jobs():
    s = study()
    assert (s.SEEDS_FIT[0], s.SEEDS_FIT[-1], s.SEEDS_GATE[0], s.SEEDS_GATE[-1]) == (7_525_000, 7_525_039, 7_525_040, 7_525_069)
    x = s.scenario(7_525_003)
    assert (x["start"], x["end"], x["share"]) == s.s8.draws(7_525_003, 0.25, 0.5) and 0.25 <= x["share"] <= 0.5
    D, F, G = s.data_jobs("rd"), s.fixed_jobs(s.SEEDS_FIT, "rd"), s.gate_jobs("/m.pt", "ab" * 32, "rd")
    assert (len(D), len(F), len(G)) == (160, 160, 150) and len({j[0] for j in D + F + G}) == 470
    assert len({j[1]["ctrl"]["mpcf"]["data"] for j in D}) == 160     # every schedule has its own rng seed
    name, c, q, seed, _ = D[0]
    old = s.s8.arm_cfg("MPC-F", x["share"], (x["start"], x["end"]))
    assert {k: v for k, v in c.items() if k not in ("ctrl", "share", "ramp")} == {k: v for k, v in old.items() if k not in ("ctrl", "share", "ramp")}
    assert c["ctrl"]["env"] == old["ctrl"]["env"] and "model" not in c["ctrl"]["mpcf"]
    acts = c["ctrl"]["mpcf"]["actions"]
    assert [list(a) for a in acts] == [["local_rule"], ["zone_own_state"], ["zone_own_state"], ["cav_rule"]]
    assert all(a == {k: v for k, v in s.s8.ARMS["rules"][n]["ctrl"].items() if k != "env"} for a, n in zip(acts, s.ACTIONS))
    fx = {j[0]: j for j in F}[f"R|{seed}|3ex1"]
    y = s.scenario(seed)
    assert fx[1] == s.s8.arm_cfg("3ex1", y["share"], (y["start"], y["end"])) and (fx[2], fx[3]) == (y["start"], seed)
    g = G[0][1]["ctrl"]["mpcf"]
    assert g["model"] == "/m.pt" and g["model_sha256"] == "ab" * 32 and "data" not in g and G[0][0].endswith("|mpcf_" + "ab" * 6)


def test_scripts_load_on_the_job_path():
    code = "import mpcf8, evaluate_slice, study; print(mpcf8.SPLIT_SEED, mpcf8.W_CF, study.RUNS.name)"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=os.environ | {"PYTHONPATH": PATH}, cwd=ROOT)
    assert r.returncode == 0 and r.stdout.split() == ["20261108", "10.0", "t1116"], r.stderr[-600:]


def test_all_steps_on_made_up_rows(tmp_path, monkeypatch):
    sys.path[:0] = PATH.split(os.pathsep)
    try:
        import mpcf8
    finally:
        del sys.path[:3]
    calls = []

    def fake(todo, f, w):
        """Action 1 is cheap when the first input is high, action 2 when it is low; MPC-F's cost follows its model's first pick."""
        have = mpcf8.rows(f)
        calls.append((f.name, sum(j[0] not in have for j in todo)))
        with f.open("a") as o:
            for name, c, q, seed, _ in todo:
                if name in have:
                    continue
                rng = np.random.default_rng(seed)
                m = c["ctrl"].get("mpcf")
                row = {"name": name, "delay_s": 1000.0, "ttc_net": 0.0}
                if m and "data" in m:
                    row["ctrl_log"] = [{"x": [float(v), 1.0], "a": int(a), "y": float(100.0 + 50.0 * (a != (1 if v > 0 else 2)) + rng.normal(0, 1)), "t": 0}
                                       for v, a in zip(rng.normal(0, 1, 5), rng.integers(0, 4, 5))]
                elif m:
                    row["ctrl_log"] = [(300, 1), (600, 2)]
                    row["delay_s"] = 900.0
                else:
                    row["delay_s"] = 1000.0 + 10.0 * mpcf8.ACTIONS.index(name.rsplit("|", 1)[1])
                o.write(json.dumps(row) + "\n")

    monkeypatch.setattr(mpcf8, "execute", fake)
    r = mpcf8.all_steps(tmp_path, 2)
    assert r["n_samples"] == 800 and sum(r["samples_per_action"]) == 800 and r["best_fixed"] == "lr400_16_1"
    assert r["gate_passed"] and r["gate"]["MPC-F2"] == 900.0 and r["gate_picks"] == {"lr400_16_1": 0, "3ex1": 30, "3ex2": 30, "p333": 0}
    assert r["fit_full"]["test_r2"] > 0.8 and r["fit_full"]["n_train"] > r["fit_half"]["n_train"]
    arm = json.loads((tmp_path / "arm.json").read_text())["MPC-F2"]
    assert arm["ctrl"]["mpcf"]["model_sha256"] == r["model_sha256"] and arm["tau_rise"] == 0.2 and "share" not in arm
    sha = r["model_sha256"]
    again = mpcf8.all_steps(tmp_path, 2)     # a second call runs nothing and keeps the model
    assert again["model_sha256"] == sha and [n for _, n in calls[3:]] == [0, 0, 0]
    (tmp_path / "mpcf_model.pt").write_bytes(b"x")
    try:
        mpcf8.all_steps(tmp_path, 2)
        raise AssertionError("a changed model must stop the study")
    except SystemExit:
        pass


def test_split_and_fit_are_the_earlier_study_s_word_for_word():
    import ast
    a, b = ((ROOT / "analysis" / p).read_text() for p in ("planb/mpcf.py", "t1116/mpcf8.py"))
    fn = lambda src: {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in ("split", "fit")}
    assert fn(a) == fn(b) and len(fn(a)) == 2
    const = lambda src: [l for l in src.splitlines() if l.startswith(("SPLIT_SEED, N_TEST", "EPOCHS, PATIENCE"))]
    assert const(a) == const(b) and len(const(a)) == 2
    pb = (ROOT / "analysis" / "planb" / "pb.py").read_text()
    assert 'return row["delay_s"] + W_CF * row["ttc_net"]' in pb and 'return row["delay_s"] + W_CF * row["ttc_net"]' in b
