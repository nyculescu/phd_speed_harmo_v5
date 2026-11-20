"""T1116: the MPC-F re-fit's jobs and steps. No simulation: runs are replaced by made-up rows."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PATH = os.pathsep.join(str(p) for p in (ROOT, ROOT / "analysis" / "t1116", ROOT / "analysis" / "t1108", ROOT / "analysis" / "t1107"))


def on_job_path(name: str):
    """Import a script as the job does; other studies' tests leave their own `study` and scripts in sys.modules."""
    for m in ("study", "bench", "mpcf8", "read16", "read8", "timing", "collisions", "evaluate_slice", "checks"):
        sys.modules.pop(m, None)
    sys.path[:0] = PATH.split(os.pathsep)
    try:
        return __import__(name)
    finally:
        del sys.path[:4]
        for m in ("study", "evaluate_slice", "checks", "read8"):
            sys.modules.pop(m, None)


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
    mpcf8 = on_job_path("mpcf8")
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


def test_benchmark_jobs_scenarios_and_slices(monkeypatch):
    s = study()
    monkeypatch.setattr(s, "mpc_spec", lambda: {"model": "/m.pt", "model_sha256": "cd" * 32})
    arms = s.bench_arms()
    assert len(arms) == 15 and len(s.STRESS) == 12 and len(s.SEEDS_BENCH) == 500
    rows = [x for k in range(s.SLICES) for x in s.slice_rows(k)]
    assert len(rows) == 500 + 12 * 250 and len({x["id"] for x in rows}) == len(rows)
    for k in (0, 5, 27):     # every condition of a seed is in the seed's slice
        seeds = {x["seed"] for x in s.slice_rows(k)}
        assert all((x["seed"] in seeds) == (i % s.SLICES == k) for i, x in enumerate(map(s.bench_scenario, s.SEEDS_BENCH)))
    assert sum(len(s.slice_rows(k)) for k in range(s.SLICES)) * 15 == 52_500
    x = s.bench_scenario(7_526_003)
    assert (x["start"], x["end"], x["share"]) == s.s8.draws(7_526_003, 0.25, 0.5)
    for a in ("nc", "3ex1", "V0c2", "M5c4"):     # nominal is T1108's configuration, key for key
        assert s.bench_cfg(a, x) == s.s8.arm_cfg(a, x["share"], (x["start"], x["end"]))
    mp = s.bench_cfg("MPC-F2", x)
    assert mp["ctrl"]["mpcf"]["model"] == "/m.pt" and [list(a)[0] for a in mp["ctrl"]["mpcf"]["actions"]] == ["local_rule", "zone_own_state", "zone_own_state", "cav_rule"]
    o, f = s.bench_scenario(7_526_003, "overload"), s.bench_scenario(7_526_003, "few_alks")
    assert 6000 <= min(o["start"], o["end"]) and max(o["start"], o["end"]) <= 6500 and (o["start"] > o["end"]) == (x["start"] > x["end"]) and o["share"] == x["share"]
    assert 0.10 <= f["share"] <= 0.20 and (f["start"], f["end"]) == (x["start"], x["end"])
    nom = s.bench_cfg("3ex2", x)
    for cond in s.STRESS:
        y = s.bench_scenario(7_526_003, cond)
        c = s.bench_cfg("3ex2", y)
        spec = s.CONDITIONS[cond]
        diff = {k for k in set(c) | set(nom) if c.get(k) != nom.get(k)}
        p = c["ctrl"]["env"]["perturb"]
        if "plant" in spec:
            assert diff == set(spec["plant"]) and p == {"kind": "random"}
        elif "levels" in spec or "share" in spec:
            assert diff == ({"ramp"} if "levels" in spec else {"share"}) and p == {"kind": "random"}
        elif "replace" in spec:
            assert diff == {"ctrl"} and p["kind"] == "slowdown_draw" and p["limit_kmh"] == 15.0
        else:
            assert diff == {"ctrl"} and p["kind"] == "multi" and p["parts"][0] == {"kind": "random"} and len(p["parts"]) == 2
            assert p["parts"][1]["kind"] == ("surge" if "wave" in spec else spec["add"]["kind"])
        assert {k: v for k, v in c["ctrl"].items() if k != "env"} == {k: v for k, v in nom["ctrl"].items() if k != "env"}
    J = s.jobs(s.slice_rows(0), arms, "rd")
    assert len({j[0] for j in J}) == len(J) and J[0][0] == "nominal|7526000|nc" and J[0][3] == 7_526_000


def test_wave_profiles_keep_the_mean_and_the_grid():
    s = study()
    from v5b2.freeway.environments import ramp_profile
    base = ramp_profile((5000.0, 5600.0), 300.0, 1800.0)
    for cond, n_up in (("surge", 5), ("oscillation", 12)):
        w = s.CONDITIONS[cond]["wave"]
        p = s.wave_profile(5000.0, 5600.0, w)
        assert [(a, b) for a, b, _ in p] == [(a, b) for a, b, _ in base] and p[0][0] == 0.0 and p[-1][1] == 1800.0
        d = [round(x[2] - y[2], 6) for x, y in zip(p, base)]
        assert d.count(w["amp"]) == n_up and d.count(-w["amp"]) == n_up and abs(sum(d)) < 1e-9 and d[0] == 0.0
        first = next(a for (a, _, _), k in zip(p, d) if k)
        assert first == w["t0"]


def test_multi_runs_its_parts_and_shows_the_first():
    from types import SimpleNamespace
    from v5b2.freeway import disturbances as pt
    env = SimpleNamespace(warm=300.0, plant={}, v2v_down=False)
    m = pt.Multi(env, {"kind": "multi", "parts": [{"kind": "random"}, {"kind": "outage", "dur": 120.0, "times": [900.0]}]}, 7_526_001)
    one = pt.Perturb(env, {"kind": "random"}, 7_526_001)
    assert (m.kind, m.s) == (one.kind, one.s) and m.oracle_now is None and m.hw_now is None
    for t, want in ((899.0, False), (900.0, True), (1019.0, True), (1020.0, False)):
        m.parts[1].step(t)
        assert env.v2v_down is want
    assert m.log[1] == ["outage", [(900, True), (1020, False)]] and m.log[0][0] == one.kind
    try:
        pt.Multi(env, {"parts": [{"kind": "slowdown", "limit_kmh": 30.0, "dur": 60.0, "times": [500.0]}] * 2}, 1)
        raise AssertionError("two slowdowns must be refused")
    except ValueError:
        pass


def test_smoke_checks_read_the_condition_from_the_row():
    bench = on_job_path("bench")
    nom = {"all_delay": 100.0, "dem_per_min": [80, 90, 100], "ramp": [5000.0, 5500.0], "share": 0.4, "pert_log": [], "passed": 2000,
           "rb_n_alks": 800.0, "rb_n_hdv_car": 1000.0, "rb_n_truck": 100.0, "rb_tau_hdv_car": 920.0, "rb_lc_hdv_car": 1400.0, "rb_lc_truck": 140.0, "rb_lc_alks": 1120.0,
           "rb_bad_tau": 0.0}
    ok = lambda cond, arm, r: all(x for x, _ in bench.smoke_checks(cond, arm, nom | r, nom))
    two = lambda kind, part: [["slowdown", []], [kind, part]]
    assert ok("outage", "nc", {"pert_log": two("outage", [[900, True], [1020, False]])})
    assert not ok("outage", "nc", {"pert_log": two("outage", [[900, True], [1020, False]]), "passed": 1999})     # the combination changed the run
    assert ok("outage", "3ex2", {"all_delay": 101.0, "pert_log": two("outage", [[900, True], [1020, False]])})
    assert not ok("outage", "3ex2", {"all_delay": 101.0, "pert_log": two("outage", [[900, True]])})
    assert ok("overload", "nc", {"all_delay": 300.0, "ramp": [6100.0, 6400.0], "dem_per_min": [100, 110, 120]})
    assert not ok("overload", "nc", {"all_delay": 300.0, "ramp": [6100.0, 6400.0]})     # the demand did not rise
    assert ok("few_alks", "nc", {"all_delay": 90.0, "share": 0.15, "rb_n_alks": 300.0}) and not ok("few_alks", "nc", {"all_delay": 90.0, "share": 0.4})
    assert ok("surge", "nc", {"all_delay": 120.0, "dem_per_min": [80, 100, 90], "pert_log": two("surge", [["profile", []]])})
    assert not ok("surge", "nc", {"all_delay": 120.0, "dem_per_min": [80, 100, 90], "pert_log": []})
    assert ok("slow_trucks", "nc", {"all_delay": 120.0, "pert_log": two("truck_fixed", [[k, "t", 1.0] for k in range(10)])})
    assert ok("phantom", "nc", {"all_delay": 120.0, "pert_log": two("brake", [[1, "v", 1.0, 1.0]] * 6)}) and not ok("phantom", "nc", {"all_delay": 120.0, "pert_log": two("brake", [])})
    assert ok("hard_slowdown", "nc", {"all_delay": 150.0, "pert_log": [["drawn", 612.0, 300.0], [612, True]]})
    assert ok("bold", "nc", {"all_delay": 110.0, "rb_lc_hdv_car": 2000.0}) and not ok("bold", "nc", {"all_delay": 110.0})
    assert ok("close", "nc", {"all_delay": 110.0, "rb_tau_hdv_car": 805.0}) and not ok("close", "nc", {"all_delay": 110.0})
    assert ok("rain", "nc", {"all_delay": 110.0, "rb_tau_hdv_car": 1131.6, "rb_capped_hdv_car": 1000.0}) and not ok("rain", "nc", {"all_delay": 110.0, "rb_tau_hdv_car": 1131.6})
    assert ok("bursts", "nc", {"all_delay": 110.0, "pert_log": two("burst", [])}) and not ok("bursts", "nc", {"all_delay": 110.0, "pert_log": []})


def test_pinned_policies_are_the_stored_files():
    s = study()
    assert len(s.PINNED) == 10 and all(s.PINNED[f"train_M5/C{i}_final.pt"] == s.s8.OLD_SHA256[f"train_M5/C{i}_final.pt"] for i in range(5))
    code = "import bench, evaluate_slice, study; assert evaluate_slice.jobs is study.jobs; print(len(study.bench_arms()))"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=os.environ | {"PYTHONPATH": PATH}, cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip() == "15", r.stderr[-600:]


def bench_row(name: str, delay: float, ttc: float, over: float = 30.0, a2: float = 0.40, coll: int = 0) -> dict:
    return {"name": name, "all_delay": delay, "delay_p95": delay / 1000.0, "passed": 2100.0, "ttc_net": ttc, "ttc2": ttc / 5.0, "brake_net": 2000.0, "b449": 1000.0,
            "b451": over, "jerk": 0.37, "vs": 1.0, "a2": a2, "fuel_km": 60.0, "b45_net": 900.0, "alks_b449_step": 90.0, "alks_b451_step": 30.0, "collisions": coll, "teleports": 0}


def test_the_deciding_rule_on_made_up_rows(monkeypatch):
    read16 = on_job_path("read16")
    rng = np.random.default_rng(3)
    n = 60
    o = rng.normal(120_000.0, 5_000.0, n)
    idx = read16.draw(n, 5, 400, rng)
    same = read16.effect(np.repeat(o[:, None], 5, 1) + rng.normal(0, 200.0, (n, 5)), o, -1, idx, False)
    assert abs(same["e"]) < 0.5 and same["lo"] < 0 < same["hi"] and same["lo"] > -1.0
    better = read16.effect(np.repeat(0.9 * o[:, None], 5, 1), o, -1, idx, False)
    assert 9.0 < better["e"] < 11.0 and better["lo"] > 5.0
    few = rng.integers(0, 4, n).astype(float)     # a count with a median near 1: read on totals
    tot = read16.effect(np.repeat(few[:, None] + 1.0, 5, 1), few, -1, idx, True)
    assert tot["totals"] and abs(tot["e"] + 100.0 * n / few.sum()) < 1e-6
    per = {m: {"e": 0.0, "lo": -0.5, "hi": 0.5} for m in read16.RULE} | {"TTC < 3 s": {"e": 8.0, "lo": 2.0, "hi": 14.0}}
    assert read16.decide(per, 0.0, 0.0) == {"verdict": "win", "failed": []}
    assert read16.decide(per, 1.0, 0.0)["failed"] == ["collisions"]
    assert read16.decide(per | {"squared acceleration": {"e": -1.2, "lo": -1.9, "hi": -0.5}}, 0, 0)["verdict"] == "win"     # inside the 2 % comfort margin
    assert read16.decide(per | {"squared acceleration": {"e": -1.2, "lo": -2.1, "hi": -0.5}}, 0, 0)["failed"] == ["squared acceleration"]
    assert read16.decide(per | {"TTC < 3 s": {"e": 4.0, "lo": 1.0, "hi": 7.0}}, 0, 0)["failed"] == ["TTC < 3 s"]     # under the 5 % smallest effect
    assert read16.decide(per | {"delay": {"e": -2.0, "lo": -3.0, "hi": -1.2}}, 0, 0)["verdict"] == "loss"
    assert read16.decide(per | {"delay": {"e": -0.8, "lo": -1.4, "hi": -0.2}}, 0, 0) == {"verdict": "no win", "failed": ["delay"]}
    nc0, nc1 = o * 1.25, o * 1.25
    i1 = read16.draw(n, 1, 400, rng)
    assert read16.hold((o * 1.02)[:, None], nc1, o[:, None], nc0, i1, 0, 0)["verdict"] == "holds"
    assert read16.hold((o * 1.20)[:, None], nc1, o[:, None], nc0, i1, 0, 0)["verdict"] == "breaks"
    assert read16.hold((o * 1.02)[:, None], nc1, o[:, None], nc0, i1, 1, 0)["verdict"] == "breaks"     # more collisions than no control
    e = lambda c, t: {"collisions": {"nc": np.array([c])}, "teleports": {"nc": np.array([t])}}
    assert read16.void(e(2, 0), e(0, 0), 250, 250) == [] and len(read16.void(e(3, 0), e(0, 0), 250, 250)) == 1 and len(read16.void(e(0, 3), e(0, 0), 236, 250)) == 2
    # end to end: the trainings are 10 % better on close-following and equal elsewhere; under one condition every arm loses its gain
    R, arms = {}, read16.bench_arms()
    for s in list(read16.SEEDS_BENCH)[:40]:
        r = np.random.default_rng(s)
        d = float(r.normal(120_000.0, 5_000.0))
        for cond in ("nominal", "overload"):
            for a in arms:
                drl, nc = a[:2] in ("V0", "M5"), a == "nc"
                gain = 1.25 if nc else 1.0 if cond == "nominal" else 1.24
                R[f"{cond}|{s}|{a}"] = bench_row(f"{cond}|{s}|{a}", d * gain + r.normal(0, 100.0), 400.0 * (0.9 if drl else 1.0) + r.normal(0, 2.0))
    try:
        read16.reading(R, b=50, b8=50, b8_small=50, b_hold=50)
        raise AssertionError("missing runs must stop the reading")
    except SystemExit:
        pass
    gone = {f"{c}|{s}" for c in read16.STRESS if c != "overload" for s in read16.SEEDS_BENCH[:250]} | {f"overload|{s}" for s in read16.SEEDS_BENCH[40:250]} | {f"nominal|{s}" for s in read16.SEEDS_BENCH[40:]}
    text, res = read16.reading(R, drops=gone, gate=False, b=300, b8=200, b8_small=200, b_hold=200)
    assert "failed its gate" in text and "Dropped scenarios" in text
    assert res["nominal"]["V0 vs 3ex1"]["verdict"] == "win" and res["nominal"]["M5 vs nc"]["verdict"] == "win" and res["nominal"]["MPC-F2 vs 3ex2"]["verdict"] == "no win"
    assert res["nominal"]["MPC-F2 vs 3ex2"]["failed"] == ["TTC < 3 s"] and len(res["nominal"]) == 14
    assert set(res["stress"]) == {"overload"} and res["stress"]["overload"]["holds"]["3ex1"]["verdict"] == "breaks" and res["stress"]["overload"]["n"] == 40
    assert "bursts: 0 complete scenarios, not read" in text and "| V0 vs 3ex1 | **win** |" in text and res["regimes"]


def test_timing_jobs_are_the_laptop_s_benchmark_jobs_with_the_timer(monkeypatch, tmp_path, capsys):
    t = on_job_path("timing")
    g = t.jobs.__globals__
    monkeypatch.setitem(g, "mpc_spec", lambda: {"model": "/m.pt", "model_sha256": "cd" * 32})
    J = t.timed_jobs("rd")
    assert len(J) == 30 and len({j[0] for j in J}) == 30
    laptop = {4, 25, 26, 27}     # the slices the laptop ran (V676)
    assert all((s - g["SEEDS_BENCH"][0]) % g["SLICES"] in laptop for s in t.SEEDS)
    plain = {j[0]: j for j in g["jobs"]([g["bench_scenario"](s) for s in t.SEEDS], t.ARMS, "rd")}
    for n, c, q, s, d in J:     # the benchmark's job, plus the timer
        assert c == plain[n][1] | {"time_rule": True} and (q, s, d) == plain[n][2:]
    x = t.stats([(2_000_000, 4), (1_000_000, 0), (3_000_000, 3)])
    assert x["calls"] == 3 and x["median_ms"] == 2.0 and x["max_ms"] == 3.0 and x["per_vehicle_us"] == 750.0
    assert abs(x["max_share_pct"] - 0.06) < 1e-12
    assert t.differing({"a": 1, "b": 2, "rule_ns": [[1, 1]], "cfg": 0}, {"a": 1, "b": 3, "cfg": 9, "name": "x"}) == ["b"]
    (tmp_path / "timing.jsonl").write_text("".join(json.dumps({"name": j[0], "a": 1, "rule_ns": [[1000, 1]]}) + "\n" for j in J[:-1]))
    (tmp_path / "b_4.jsonl").write_text("".join(json.dumps({"name": j[0], "a": 1}) + "\n" for j in J))
    assert t.check(tmp_path, tmp_path) == 1 and "no timed row" in capsys.readouterr().out     # one run is missing


def test_collision_trace_records_each_new_pair_with_its_last_seconds(monkeypatch):
    from types import SimpleNamespace as NS
    from v5b2.freeway.collision_trace import CollisionTrace
    state = {"A": ["4", 1, 10.0, 20.0, -1.0, 0.8], "B": ["4", 0, 30.0, 5.0, -6.0, 1.6]}
    hits = []
    veh = NS(getIDList=lambda: list(state), getRoadID=lambda v: state[v][0], getLaneIndex=lambda v: state[v][1], getLanePosition=lambda v: state[v][2],
             getSpeed=lambda v: state[v][3], getAcceleration=lambda v: state[v][4], getTau=lambda v: state[v][5], getLength=lambda v: 4.5, getMinGap=lambda v: 2.5)
    ls = NS(vehicle=veh, simulation=NS(getArrivedIDList=lambda: [], getCollisions=lambda: hits), lane=NS(getLength=lambda lane: 500.0))
    env = NS(dem=NS(veh=[NS(vid="A", cls="alks", truck_body=False), NS(vid="B", cls="truck", truck_body=False)]), alks_all={"A"}, lvl={"A": 3}, on={"A"})
    tr = CollisionTrace(ls, env)
    tr.step(1.0, lambda t: "rest")
    state["A"][1] = 0     # A moves to B's lane
    tr.step(1.1, lambda t: "rest")
    hit = NS(collider="A", victim="B", type="collision", lane="4_0", pos=30.0, colliderSpeed=20.0, victimSpeed=5.0, colliderType="alks", victimType="truck")
    hits.append(hit)
    tr.step(1.2, lambda t: "hold")
    tr.step(1.3, lambda t: "hold")     # the same pair still overlapping is not a new collision
    assert len(tr.rows) == 1
    e = tr.rows[0]
    assert (e["t"], e["period"], e["lane"], e["lane_len"]) == (1.2, "hold", "4_0", 500.0)
    assert e["collider"]["kind"] == "alks_car" and e["victim"]["kind"] == "hdv_truck" and e["collider"]["level"] == 3 and e["collider"]["bound"]
    assert abs(e["collider"]["lc_age"] - 0.1) < 1e-9 and e["victim"]["lc_age"] == 999.0 and len(e["collider"]["hist"]) == 3
    k = on_job_path("collisions")
    assert e["victim"]["length"] == 4.5 and k.bumper_gap(e) == 30.0 - 4.5 - 10.0 and e["collider"]["min_gap"] == 2.5
    assert k.classify(e) == "collider changed lane"
    e["collider"]["lc_age"] = 999.0
    assert k.classify(e) == "rear-end, victim braked hard"
    e["victim"]["hist"] = [[1.2, "4", 0, 30.0, 5.0, -1.0, 1.6]]
    assert k.classify(e) == "other" and k.classify(e | {"victim_speed": 2.0}) == "rear-end, victim slow"
    monkeypatch.setitem(k.jobs.__globals__, "mpc_spec", lambda: {"model": "/m.pt", "model_sha256": "cd" * 32})
    J = k.traced_jobs(["rain|7526003|V0c2", "nominal|7526365|3ex2"], "rd")
    g = k.jobs.__globals__
    for (n, c, q, s, d) in J:     # the benchmark's job, plus the trace
        cond, seed, arm = n.split("|")
        (n0, c0, q0, s0, d0), = g["jobs"]([g["bench_scenario"](int(seed), cond)], [arm], "rd")
        assert c == c0 | {"trace_coll": True} and (n, q, s, d) == (n0, q0, s0, d0)
