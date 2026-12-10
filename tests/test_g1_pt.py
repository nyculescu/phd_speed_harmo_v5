"""G-B2 (v5b6_g1.md §2.1, §6), offline: P-T's configuration, the family draw, the reference tables and the per-input logs. The smoke in
training mode runs on a rental (analysis/g1/pt.py smoke)."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

from v5b2.freeway import environments as be, train_per_cav as tp

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def pt():
    keep = list(sys.path)
    m = load(ROOT / "analysis" / "g1" / "pt.py", "g1_pt")
    yield m
    sys.path[:] = keep


def fake_tables(pt) -> dict:
    return {ce["id"]: {str(s): {str(q): [0.1, 0.01, 300.0] for q in pt.s2.LEVELS_R} for s in pt.s2.SHARES_R} for ce in pt.CELLS}


def test_family_draw_is_the_benchmark_and_t1107_draw(pt):
    s16 = load(ROOT / "analysis" / "t1116" / "study.py", "t1116_study")
    for seed in (7_530_000, 7_531_234, 7_529_000, 7_523_000):
        assert be.family_draw(seed, pt.t7.Q_RANGE, pt.SHARE_RANGE) == pt.t7.draws(seed, *pt.SHARE_RANGE)
        x = s16.bench_scenario(seed)
        assert be.family_draw(seed, pt.t7.Q_RANGE, (s16.SHARE_LO, s16.SHARE_HI)) == (x["start"], x["end"], x["share"])


def test_family_and_q_follow_are_refused_where_they_cannot_hold():
    fam = {"cells": [], "share": [0.25, 0.5], "q": [4500.0, 6000.0]}
    with pytest.raises(ValueError, match="family draws"):
        be.CavEnv(plant={"fix_x": True, "geom": "r2m3"}, family=fam, share_range=(0.25, 0.5))
    with pytest.raises(ValueError, match="family draws"):
        be.CavEnv(plant={"fix_x": True, "geom": "r2m3", "ramp_shares": [0.1, 0.1]}, family=fam)
    with pytest.raises(ValueError, match="CavEnv option"):
        be.ZoneEnv(q_follow=True)


def test_p_t_keeps_m5s_recipe_and_changes_the_five_things(pt):
    kw = pt.env_kw(fake_tables(pt))
    m5 = pt.t7.env_for("M5", {})
    for k in ("w_flow", "w_safety", "seeds_per_worker"):
        assert kw[k] == m5[k]
    assert "reward_mode" not in kw and "share_range" not in kw and "hold" not in kw
    assert (pt.LEARNERS, pt.ENVS, pt.UPDATES, pt.NET_SEED, pt.GAMMA, pt.LAM) == (5, 3, 500, 20261205, 0.933, 0.967)
    assert kw["inputs"] == "priv" and kw["move_action"] and kw["q_follow"] and kw["event_clock"] == pt.s01.EVENT_CLOCK and kw["decision"] == 2.0
    assert kw["perturb"] == {"kind": "random", "geometry": "built"}
    assert kw["family"]["share"] == [0.25, 0.5] and kw["family"]["q"] == [4500.0, 6000.0]
    assert [c["ramp_shares"] for c in kw["family"]["cells"]] == [[a / 100, b / 100] for a, b in (c["ramp"] for c in pt.CELLS)]
    assert len(pt.CELLS) == 8 and all(c["road"] == "R295" and c["rate"] == 0.05 for c in pt.CELLS)
    assert tp.acts_through(kw) == {"move_action": True, "event_clock": kw["event_clock"], "inputs": "priv", "q_follow": True, "decision": 2.0}
    assert be.cav_sizes(**kw) == (52, 3)


def test_the_training_plant_is_the_evaluations_in_every_cell(pt):
    import g1
    from v5b2.freeway import evaluate as ev
    p = pt.plant()
    assert p["tau_rise"] == 0.05 and p["x_built"] and p["fix_x"] and p["geom"] == "r2m3" and p["fresh_obs"] and "ramp_shares" not in p
    for ce in pt.CELLS:
        for seed in (7_529_000, 7_529_159):
            q = ev.to_plant(g1.policy_cfg("/runs/C3_final.pt", ce, pt.s01.scenario(seed)))
            assert q.pop("ramp_shares") == [ce["ramp"][0] / 100, ce["ramp"][1] / 100] and q == p
            lpr = ev.to_plant(pt.s2.to_c4(pt.s01.old_cfg("LP-R", pt.s01.scenario(seed)), ce))
            assert {k: v for k, v in lpr.items() if k != "ramp_shares"} == {k: v for k, v in p.items() if k != "fresh_obs"}


def test_the_t1107_names_are_t1107s_own(pt):
    assert pt.t7.__file__.endswith("analysis/t1107/study.py") and pt.t7.TRAIN_FIRST == 7_510_000


def test_the_cell_cycle_has_period_8_and_the_smoke_logs_every_cell(pt):
    for e in range(pt.ENVS):
        c = [pt.expected_seed(2, e, u) % 8 for u in range(24)]
        assert c[:16] == c[8:24] and len(set(c[:8])) == 8
    logged = {pt.SMOKE_SEEDS[(e + 1 + u) % len(pt.SMOKE_SEEDS)] % 8 for e in range(pt.ENVS) for u in range(pt.SMOKE_UPDATES)}
    assert logged == set(range(8))


def test_training_seeds_fill_the_approved_stream(pt):
    first = [pt.SEED0 + (pt.FIRST_WORKER + l * pt.ENVS + i) * pt.PER_WORKER + i for l in range(pt.LEARNERS) for i in range(pt.ENVS)]
    last = [s + pt.UPDATES for s in first]     # the pilot and 500 updates: 501 episodes from n_ep0 = i
    assert min(first) == pt.TRAIN_FIRST and max(last) <= pt.TRAIN_LAST
    assert len(first) * (pt.UPDATES + 1) == 7_515


def test_the_environment_builds_with_p_ts_settings(pt, tmp_path):
    kw = pt.env_kw(fake_tables(pt))
    env = be.make(**{**tp.ENV, "share": 0.5, **kw, "levels": pt.LEVELS, "worker": 9, "n_ep0": 0, "run_dir": str(tmp_path)})
    assert (env.n_local, env.n_level, env.inputs, env.q_follow) == (52, 3, "priv", True) and env.clock.min_s == 2.0


def test_reference_tables_are_block_rs_medians_per_second(pt):
    rows = []
    for ce in pt.CELLS:
        for share in pt.s2.SHARES_R:
            for q in pt.s2.LEVELS_R:
                for k, s in enumerate(pt.s2.SEEDS_R):
                    rows.append({"name": f"R|{ce['id']}|{share}|{q:.0f}|{s}", "steps": 1500, "brake3": 3.0 * k, "E30": 1.5 * k, "N": 450000.0 + k})
    t = pt.ref_tables(rows)
    med = float(np.median(np.arange(20)))
    assert t[pt.CELLS[3]["id"]]["0.375"]["5250.0"] == [round(3 * med / 1500, 3), round(1.5 * med / 1500, 3), round((450000 + med) / 1500, 1)]
    with pytest.raises(ValueError, match="block R"):
        pt.ref_tables(rows[1:])


def test_per_input_logs_are_written_only_with_the_option():
    class W:
        def __init__(self):
            self.tags = {}

        def add_scalar(self, tag, x, u):
            self.tags[tag] = float(x)

        def flush(self):
            pass

    spec = be.INPUTS["priv"]
    lo = np.zeros((4, len(spec)), np.float32)
    lo[:, 0] = [0.1, 0.2, 0.3, 0.4]
    ep = {k: 0.0 for k in tp.EP_KEYS} | {"q": 5000.0, "lv": [0, 0], "cell_i": 3}
    batch = (lo, None, None, None, None, None, np.zeros(3), [ep])
    st = {k: 0.0 for k in ("entropy", "value_loss", "kl", "clipfrac", "ev", "n")}
    w = W()
    tp.tb_scalars(w, 0, st, batch, 1.0, 0.0, None, None, None, spec)
    assert w.tags["in/speed/dead"] == 0.0 and w.tags["in/accel/dead"] == 1.0 and w.tags["in/accel/clip"] == 0.0 and w.tags["ep/e0/cell"] == 3.0
    w = W()
    tp.tb_scalars(w, 0, st, batch, 1.0, 0.0, None, None, None)
    assert not [t for t in w.tags if t.startswith("in/")]
