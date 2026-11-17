"""T1108 study module: trainings, seeds, scenarios and arms. No simulation."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def st(monkeypatch):
    """T1108's study in place of T1107's for one test; both are called `study`."""
    for m in ("study", "tbcheck", "checks", "checks8"):
        monkeypatch.delitem(sys.modules, m, raising=False)
    monkeypatch.syspath_prepend(str(ROOT / "analysis" / "t1107"))
    monkeypatch.syspath_prepend(str(ROOT / "analysis" / "t1108"))
    import study
    yield study
    for m in ("study", "tbcheck", "checks", "checks8"):
        sys.modules.pop(m, None)


def test_each_training_differs_from_its_control_by_one_change(st):
    refs = {"0.375": {}}
    plain = st.env_for("V0", refs)
    assert st.env_for("M5", refs) == {**{k: v for k, v in plain.items() if k != "share"}, "share_range": [0.25, 0.5]}
    for m, extra in (("Cf", {"w_emerg": 2.0}), ("Hf", {"base_rule": st.BASE_RULE})):
        assert st.env_for(m, refs) == {**plain, **extra}
    for m, extra in (("Cr", {"w_emerg": 2.0}), ("Hr", {"base_rule": st.BASE_RULE})):
        assert st.env_for(m, refs) == {**st.env_for("M5", refs), **extra}
    assert "w_jerk" not in json.dumps([st.env_for(m, refs) for m in st.NEW])
    assert st.BASE_RULE["zones"] == st.ARMS["rules"]["3ex2"]["ctrl"]["zone_own_state"]["zones"] and len(st.BASE_RULE["zones"]) == 5


def test_training_stream_is_t1107s(st):
    last = st.SEED0 + (st.FIRST_WORKER + (st.LEARNERS - 1) * st.ENVS + st.ENVS - 1) * st.PER_WORKER + st.PER_WORKER - 1
    assert (st.SEED0 + st.FIRST_WORKER * st.PER_WORKER, last) == (7_510_000, 7_517_799) == (st.TRAIN_FIRST, st.TRAIN_LAST)


def test_seed_ranges_are_disjoint_and_unused_by_t1107(st):
    used_t1107 = [range(7_510_000, 7_517_800), range(7_518_000, 7_518_020), range(7_518_100, 7_518_120), range(7_519_000, 7_519_040), range(7_520_000, 7_520_800)]
    mine = [st.SEEDS_SMOKE, st.SEEDS_TUNE, st.SEEDS_FIXED, range(7_523_200, 7_523_400), range(7_524_000, 7_524_600)]
    for i, a in enumerate(mine):
        assert 7_510_000 <= a[0] and a[-1] <= 7_549_999
        assert all(not set(a) & set(b) for b in mine[i + 1:] + used_t1107)


def test_scenarios(st):
    rows = st.load_scenarios()
    assert len(rows) == 300 and len({x["id"] for x in rows}) == 300
    fixed = [x for x in rows if x["part"] == "F37"]
    assert len(fixed) == 100 and {x["share"] for x in fixed} == {0.375} and [x["seed"] for x in fixed] == list(st.SEEDS_FIXED)
    win = [x for x in rows if x["part"] == "W"]
    assert len(win) == 200 and all(0.25 <= x["share"] <= 0.5 for x in win) and win[0]["seed"] == 7_523_200
    assert all(4500.0 <= x["start"] <= 6000.0 and 4500.0 <= x["end"] <= 6000.0 for x in rows)


def test_arms(st):
    names = st.arm_names()
    assert len(names) == 67 and len(set(names)) == 67 and "nc" in names and "3ex2" in names and len(st.ARMS["rules"]) == 27
    c = st.arm_cfg("Hrc3", 0.4, (5000.0, 5500.0))
    assert c["ctrl"]["pt"].endswith("t1108/train_Hr/C3_final.pt") and c["share"] == 0.4 and c["ramp"] == [5000.0, 5500.0] and c["t1107"]
    assert "base_rule" not in json.dumps(c)     # a hybrid policy carries its base rule in its own file
    assert st.arm_cfg("3ex2", 0.4, None)["ctrl"]["zone_own_state"]["zones"] == st.BASE_RULE["zones"]


def test_retuned_rule_is_the_search_pick(st):
    import tune8
    assert st.EL["name"] == "g014i11" and len(st.EL["zones"]) == 5 and st.EL["zones"] != st.BASE_RULE["zones"]
    assert st.arm_cfg("3E-L", 0.375, None) == tune8.cfg_for({"own_state": {"zones": st.EL["zones"]}})     # the config the search scored
    a, b = st.arm_cfg("3E-L", 0.4, None), st.arm_cfg("3ex2", 0.4, None)
    a["ctrl"].pop("zone_own_state"), b["ctrl"].pop("zone_own_state")
    assert a == b     # only the zone parameters differ from 3ex2


def test_tier_share_and_zero_offset_policy(st, tmp_path):
    import checks8
    import torch
    assert checks8.tier_share(10.0, 180.0) == pytest.approx(20.0 / 200.0)
    ck = torch.load(checks8.zero_offset_policy(tmp_path / "z.pt"), map_location="cpu")
    assert ck["act_env"] == {"base_rule": st.BASE_RULE} and ck["n_act"] == 3
    from v5b2.freeway import train_per_cav as ct
    g = ct.Greedy(str(tmp_path / "z.pt"))
    import numpy as np
    lo = np.random.default_rng(0).random((7, ck["n_local"])).astype(np.float32)
    assert set(g((list("abcdefg"), lo, None, np.ones(7, bool))).values()) == {1}     # action 1 is offset 0


def test_stage_t_search_runs_on_tuning_scenarios(st, tmp_path, monkeypatch):
    monkeypatch.delitem(sys.modules, "tune8", raising=False)
    import tune8
    x = tune8.scenario(st.SEEDS_TUNE[0])
    assert 0.25 <= x["share"] <= 0.5 and x["group"] in (0.0, 1.0, 2.0) and (x["start"], x["end"], x["share"]) == st.draws(st.SEEDS_TUNE[0], 0.25, 0.5)
    ref, cand = tune8.cfg_for(st.ARMS["rules"]["os1_15_10"]["ctrl"]), tune8.cfg_for({"own_state": {"zones": tune8.decode(tune8.start())}})
    assert ref["ctrl"]["own_state"] == st.ARMS["rules"]["os1_15_10"]["ctrl"]["own_state"] and ref["ctrl"]["env"]["perturb"] == {"kind": "random"}
    assert len(cand["ctrl"]["zone_own_state"]["zones"]) == 5 and "own_state" not in cand["ctrl"] and cand["t1107"]
    seen = []

    def runner(jobs, workers):     # stands in for the simulations: the reference is worse on close-following than every candidate
        for name, cfg, q, seed, rd in jobs:
            seen.append((name, q, seed))
            assert q == tune8.scenario(seed)["group"]
            yield (name, q, seed), {"q": q, "seed": seed, **{k: 0.0 for k in tune8.KEYS}, "all_delay": 1000.0, "ttc_net": 100.0 if name == "ref" else 80.0}

    a = tune8.argparse.Namespace(out=str(tmp_path / "t"), workers=1, pop=4, gens=2, seeds_per_gen=6, sigma=0.25, cma_seed=1, cap=2.0, w_delay=5.0, w_coll=5.0)
    tune8.search(a, runner)
    best = json.loads((tmp_path / "t" / "best.json").read_text())
    assert best["generations"] == 2 and best["evaluated"] == 8 and best["best_seen"]["loss"] == pytest.approx(-20.0)
    assert {s for _, _, s in seen} == set(st.SEEDS_TUNE[:12]) and len(seen) == 2 * 6 * 5
    n = len(seen)
    tune8.search(a, runner)     # a restart replays and runs nothing
    assert len(seen) == n


def test_a_t1107_script_started_as_a_file_runs_on_this_study(tmp_path):
    """B1 of the design review: without PYTHONSAFEPATH the script's own folder comes first and T1107's study is imported."""
    import os
    import subprocess
    env = {**os.environ, "PYTHONSAFEPATH": "1", "PYTHONPATH": os.pathsep.join(str(ROOT / d) for d in ("", "analysis/t1108", "analysis/t1107"))}
    r = subprocess.run([sys.executable, str(ROOT / "analysis/t1107/policy_manifest.py"), str(tmp_path)], env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "train_Cr/C0_final.pt" in r.stderr and "train_M6" not in r.stderr
    env.pop("PYTHONSAFEPATH")
    r = subprocess.run([sys.executable, str(ROOT / "analysis/t1107/policy_manifest.py"), str(tmp_path)], env=env, capture_output=True, text=True)
    assert "train_M6" in r.stderr     # the fault itself: T1107's trainings


def test_pinned_finals_and_mean_gap(st, tmp_path, monkeypatch):
    import checks8
    assert len(st.OLD_SHA256) == 15 and {k[:8] for k in st.OLD_SHA256} == {"train_M1", "train_M2", "train_M5"}
    monkeypatch.setattr(checks8, "RUNS", tmp_path)
    assert checks8.pinned()     # nothing mirrored yet: every file reports
    row = {"lv_sum_1": 30.0, "lv_n_1": 10.0, "lv_sum_4a": 10.0, "lv_n_4a": 10.0}     # levels 3 and 1: mean 2, which is 1.0 s
    assert checks8.mean_gap(row) == pytest.approx(1.0)


def planted(st, rng, effects: dict) -> tuple:
    """Rows for every scenario and arm: all arms alike up to noise, except the planted relative changes {training: {row key: factor}}."""
    sc = st.load_scenarios()
    opp = sorted(st.ARMS["rules"])
    base = {"all_delay": 100000.0, "delay_p95": 100.0, "passed": 2000.0, "ttc_net": 400.0, "ttc2": 80.0, "brake_net": 2400.0, "b449": 900.0, "b451": 60.0,
            "jerk": 190000.0, "vs": 500000.0, "a2": 200000.0, "fuel_km": 78000.0, "b45_net": 160.0, "alks_b449_step": 700.0, "collisions": 0.0, "stuck300": 0.0}
    rows = {}
    for x in sc:
        level = 1.0 + (x["start"] + x["end"] - 9000.0) / 6000.0     # every arm shares the scenario's level, so differences are paired
        for a in [f"{t}c{i}" for t in st.TRAININGS for i in range(st.LEARNERS)] + opp:
            r = {k: v * level * (1.0 + 0.01 * rng.standard_normal()) if k != "vs" else v for k, v in base.items()}
            for k, f in effects.get(a[:2] if a[2:3] == "c" else a, {}).items():
                r[k] *= f
            rows[f"{x['id']}|{a}"] = {"name": f"{x['id']}|{a}", **r}
    return rows, sc, opp


def test_reader_on_planted_rows(st, monkeypatch):
    import numpy as np
    monkeypatch.delitem(sys.modules, "read8", raising=False)
    import read8
    rows, sc, opp = planted(st, np.random.default_rng(3), {"Cr": {"ttc_net": 0.8}, "Hr": {"ttc_net": 0.8, "all_delay": 1.05}, "V0": {"all_delay": 1.05}})
    res = read8.reading(rows, set(), sc, opp, b=300)
    c = res["counts"]["all"]
    assert c["Cr"]["clean win"] == 27 and res["confirmatory"]["Cr"]
    assert c["Hr"]["trade-off"] == 27 and not res["confirmatory"]["Hr"]
    assert c["V0"]["loss"] == 27 and not res["confirmatory"]["V0"]
    assert c["M5"]["tie"] >= 24 and not res["confirmatory"]["M5"]     # noise alone: no win; a stray "clear" cell is possible, the rule says so
    b = res["between"]["all"]["Cr"]["M5"]
    assert b["TTC < 3 s"]["clear"] == 1 and b["TTC < 3 s"]["agree"] == 5 and b["TTC < 3 s"]["n_splits"] == 15 and 18.0 < b["TTC < 3 s"]["e"] < 22.0
    assert b["delay"]["clear"] == 0 and abs(b["delay"]["e"]) < 1.0
    assert res["between"]["all"]["M5"]["V0"]["delay"]["clear"] == 1     # V0 has 5 % more delay, so M5 reads better
    assert set(res["sets"]) >= {"all", "part F37", "part W", "rising", "falling", "slowdown", "no slowdown"} and res["sets"]["all"] == 300
    assert "| Cr | 27 | 0 | 0 | 0 | yes |" in read8.table(res)


def test_reader_stops_on_missing_runs_and_too_many_drops(st, monkeypatch):
    import numpy as np
    monkeypatch.delitem(sys.modules, "read8", raising=False)
    import read8
    rows, sc, opp = planted(st, np.random.default_rng(4), {})
    with pytest.raises(SystemExit, match="above the limit"):
        read8.reading(rows, {x["id"] for x in sc[:7]}, sc, opp, b=50)
    gone = dict(rows)
    del gone[f"{sc[5]['id']}|Hfc2"]
    with pytest.raises(SystemExit, match="1 runs missing"):
        read8.reading(gone, set(), sc, opp, b=50)
    assert read8.reading(gone, {sc[5]["id"]}, sc, opp, b=50)["n"] == 299     # a dropped scenario leaves every arm
