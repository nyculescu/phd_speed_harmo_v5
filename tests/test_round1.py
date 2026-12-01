"""Round 1: the new trainer pieces, the event-file checks with planted faults, the collapse rule on baseline-v3's logs, and the readings."""
import gzip
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "analysis/round1"))
import common1 as c1  # noqa: E402
import decide1 as dc1  # noqa: E402
import tbcheck1 as tb  # noqa: E402
from v5b2.freeway import environments as be, train_per_cav as ct  # noqa: E402

V3_TRAIN = Path("/home/catalin/work/phd/v5b1_runs/baseline_v3/conf3/train")
SIM = pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")


def test_combined_advantage():
    ad, adc = torch.tensor([1.0, 2.0, 3.0, 4.0]), torch.tensor([4.0, 1.0, 1.0, 2.0])
    z = lambda x: (x - x.mean()) / (x.std() + 1e-8)
    assert torch.allclose(ct.combined_advantage(ad, None, 5.0), z(ad))
    assert torch.allclose(ct.combined_advantage(ad, adc, 0.0), z(ad))
    assert torch.allclose(ct.combined_advantage(ad, adc, 3.0), (z(ad) - 3.0 * z(adc)) / 4.0)


def test_dual_step():
    cfg = ct.LAGR
    assert ct.dual_step(1.0, [1.0, 1.0], cfg) == pytest.approx((1.03, 1.0))
    assert ct.dual_step(0.01, [0.9], cfg)[0] == 0.0
    assert ct.dual_step(9.99, [2.0], cfg)[0] == cfg["cap"]


def test_residual_start_is_the_rule():
    n_local, n_act = be.cav_sizes(**c1.CANDIDATES["res"])
    assert (n_local, n_act) == (be.CAV_LOCAL + 1, 3)
    net = ct.Net(n_local, n_act)
    ct.init_residual(net)
    p = net.dist(torch.randn(500, n_local) * 3).probs
    assert torch.allclose(p[:, 1], torch.full((500,), 0.9), atol=1e-6)
    assert float(net.actor[-1].bias[1]) == pytest.approx(np.log(18.0))


def test_episode_delay():
    assert ct.episode_delay({"N": 1000.0, "dist_s": 2777.8}) == pytest.approx(1000.0 - 2777.8 / (100 / 3.6))


def test_cost_critic_only_for_lagr():
    assert ct.Net().critic_c is None and ct.Net(cost=True).critic_c is not None
    torch.manual_seed(5)
    a = ct.Net()
    torch.manual_seed(5)
    b = ct.Net(cost=True)
    assert all(torch.equal(x, y) for (k, x), (_, y) in zip(a.state_dict().items(), b.state_dict().items()))     # 2C starts from the same actor and critic


def test_candidate_envs():
    assert c1.env_for("res")["base_rule"] == {"level": 1, "th": 15, "crowd": 10}
    assert c1.env_for("attr")["reward_mode"] == "attr" and c1.env_for("lagr")["reward_mode"] == "lagr"
    for k in c1.CANDIDATES:
        e = c1.env_for(k)
        first = e["seed0"] + c1.FIRST_WORKER * e["seeds_per_worker"]
        last = e["seed0"] + (c1.FIRST_WORKER + c1.LEARNERS * c1.ENVS) * e["seeds_per_worker"] - 1
        assert first == c1.TRAIN_FIRST and last == c1.TRAIN_LAST
        same = lambda d: {x: y for x, y in d.items() if x not in c1.CANDIDATES[k] and x != "seed0"}
        assert same(e) == same(c1.ENV_V3)     # only the candidate's options and the round's seeds differ from baseline-v3


@pytest.mark.skipif(not V3_TRAIN.exists(), reason="baseline-v3 logs not on this machine")
def test_expected_seeds_match_baseline_v3():
    for i in (0, 4):
        for line in open(V3_TRAIN / f"C{i}_episodes.jsonl"):
            e = json.loads(line)
            env = ((4090.0, 4600.0, 5300.0).index(e["q"]) - 1 - e["u"]) % 3
            assert e["seed"] == tb.expected_seed(i, env, e["u"], seed0=7_451_320), (i, e["u"], e["q"])
            assert e["q"] == tb.expected_level(env, e["u"], (4090.0, 4600.0, 5300.0))


@pytest.mark.skipif(not V3_TRAIN.exists(), reason="baseline-v3 logs not on this machine")
def test_collapse_rule_agrees_with_confirmatory_3_on_baseline_v3():
    sys.path.insert(0, str(ROOT / "analysis/conf3"))
    import collapse as cl
    for i in range(5):
        rows = [json.loads(x) for x in open(V3_TRAIN / f"C{i}_updates.jsonl")]
        r = np.array([x["r"] for x in rows])
        assert tb.collapse(r, "attr", period=1)[3] == (not cl.collapsed(rows)), i


def _fake_log(d: Path, kind: str, updates: int = 25, fault: str | None = None) -> None:
    """Event files as the trainer writes them, for learner 0, with one planted fault."""
    from torch.utils.tensorboard import SummaryWriter
    w = SummaryWriter(str(d))
    for u in range(updates):
        if fault == "skip" and u == 7:
            continue
        put = lambda t, x: w.add_scalar(t, np.float32(x), u)
        for t in tb.BASE_TAGS:
            put(t, 0.5 if t != "ppo/scale" else (3.0 if not (fault == "scale" and u > 10) else 3.1))
        if kind == "lagr":
            for t in tb.LAGR_TAGS:
                put(t, 1.0 if not (fault == "freeze" and t == "lagr/lambda" and u == 5) else 1.2)
            if u >= ct.LAGR["freeze"] and fault != "nojump":     # as the trainer: J only once lambda moves
                put("lagr/J", 1.0)
        for e in range(c1.ENVS):
            for k in (*ct.EP_KEYS, "delay_s"):
                v = tb.expected_seed(0, e, u) if k == "seed" else 1.0
                put(f"ep/e{e}/{k}", v + (1 if fault == "seed" and k == "seed" and u == 3 and e == 1 else 0))
            put(f"ep/e{e}/q", tb.expected_level(e, u) + (250.0 if fault == "level" and u == 4 and e == 2 else 0.0))
            if kind == "res":
                put(f"ep/e{e}/offset_moves", float("nan") if fault == "nan" and u == 2 else 1.0)
    w.close()


@pytest.mark.parametrize("kind,fault,expect", [("attr", None, None), ("lagr", None, None), ("res", None, None), ("attr", "skip", "once each"), ("attr", "seed", "seed differs"), ("attr", "level", "q differs"),
                                               ("attr", "scale", "not constant"), ("res", "nan", "non-finite"), ("lagr", "freeze", "freeze"), ("lagr", "nojump", "missing tag lagr/J")])
def test_event_file_checks_fire_on_planted_faults(tmp_path, kind, fault, expect):
    _fake_log(tmp_path, kind, fault=fault)
    faults = tb.log_faults(tb.read(tmp_path), kind, 0, updates=25)
    if expect is None:
        assert faults == []
    else:
        assert any(expect in f for f in faults), faults


def test_trainer_scalars_read_back_exactly(tmp_path):
    from torch.utils.tensorboard import SummaryWriter
    rng = np.random.default_rng(1)
    eps = [{**{k: float(rng.integers(1, 10**6)) for k in ct.EP_KEYS}, "q": q, "lv": list(rng.integers(0, 999, 12)), "offset_moves": 7} for q in c1.LEVELS]
    batch = (None,) * 6 + (rng.normal(size=100).astype(np.float32), eps, None, None, rng.normal(size=100).astype(np.float32))
    st = {"entropy": 1.1, "value_loss": 2.2, "kl": 0.003, "clipfrac": 0.01, "ev": 0.6, "n": 76000, "value_loss_c": 0.4, "ev_c": 0.5}
    w = SummaryWriter(str(tmp_path))
    ct.tb_scalars(w, 0, st, batch, 3.3, 12.5, 1.7, 0.98, 0.8)
    w.close()
    S = tb.read(tmp_path)
    assert S["ppo/value_loss"] == [(0, np.float32(2.2))] and S["lagr/lambda"] == [(0, np.float32(1.7))] and S["lagr/J"] == [(0, np.float32(0.98))]
    assert S["ppo/reward_per_decision"][0][1] == np.float32(batch[6].mean())
    for k_, e in enumerate(eps):
        q = f"ep/e{k_}"
        assert S[f"{q}/q"] == [(0, np.float32(e["q"]))]
        assert all(S[f"{q}/{k}"] == [(0, np.float32(e[k]))] for k in ct.EP_KEYS)
        assert S[f"{q}/delay_s"] == [(0, np.float32(ct.episode_delay(e)))] and S[f"{q}/lv11"] == [(0, np.float32(e["lv"][11]))]


def test_bonferroni():
    assert dc1.bonferroni(2) == pytest.approx((1.25, 98.75)) and dc1.bonferroni(4) == pytest.approx((0.625, 99.375))


def test_tuned_reading_reproduces_confirmatory_3():
    T = c1.load(c1.BASE / "rows/conf3_eval_primary.jsonl.gz")
    sys.path.insert(0, str(ROOT / "analysis/conf3"))
    import decide3 as d3
    for cell in c1.PRIMARY:
        r = d3.read_cell(T, cell, c1.OPPONENTS)
        m = dc1.tuned(T, cell, c1.OPPONENTS, [f"d{i}" for i in range(5)], (1.25, 98.75))
        assert (m["tuned"], m["counts"]) == (r["tuned"], r["counts"]), cell
    assert dc1.tuned(T, "X2", c1.OPPONENTS, [f"d{i}" for i in range(5)], (1.25, 98.75))["tuned"] == 4     # V395


def test_checkpoint_choice_and_advance():
    rng = np.random.default_rng(3)
    T = {}
    for c in c1.PRIMARY:
        base = {s: {"seed": s, "all_delay": 1000.0 + rng.normal(0, 5), "ttc_net": 1000.0 + rng.normal(0, 5)} for s in range(40)}
        T[(f"{c}|{c1.RULE}", c1.Q)] = base
        T[(f"{c}|p333", c1.Q)] = {s: {**r, "ttc_net": r["ttc_net"] * 1.3} for s, r in base.items()}
        T[(f"{c}|nc", c1.Q)] = {s: {**r, "all_delay": r["all_delay"] * 1.2} for s, r in base.items()}
        for i in range(5):
            for ck, dly, ttc in ((250, 1.05, 0.7), (500, 1.00, 0.75)):
                T[(f"{c}|d{i}u{ck}", c1.Q)] = {s: {**r, "all_delay": r["all_delay"] * dly, "ttc_net": r["ttc_net"] * ttc} for s, r in base.items()}
                T[(f"{c}|a{i}u{ck}", c1.Q)] = {s: {**r, "all_delay": r["all_delay"] * 0.95, "ttc_net": r["ttc_net"] * ttc} for s, r in base.items()}
    assert dc1.choose(T, "d", 0) == 500     # u250 is over the 2 % delay limit in both cells
    assert dc1.choose(T, "a", 0) == 250     # both within the limit: fewer TTC seconds wins
    inc = {i: dc1.choose(T, "d", i) for i in range(5)}
    res = dc1.advance(T, "a", {i: dc1.choose(T, "a", i) for i in range(5)}, inc)
    assert res["advances"] and not res["floor_kill"] and not res["harm"]
    assert res["cells"]["X2"]["delay_vs_incumbent"][0] == pytest.approx(5.0, abs=0.01)
    assert dc1.finalists({"x": res, "y": {**res, "advances": False}}) == ["x"]


def _rows(rng, n, scale_delay=1.0, scale_ttc=1.0):
    out = {}
    for s in range(n):
        base = 1.0 + rng.normal(0, 0.01)
        out[s] = {"seed": s, "all_delay": 2.0e5 * base * scale_delay, "ttc_net": 2000.0 * base * scale_ttc, "passed": 7000.0, "b3_step": 100.0, "alks_full_moving": 1.0,
                  "collisions": 0, "sev3": 50.0 * scale_ttc, "dist_step": 1.0e7, "ttc_half": 2000.0 * base * scale_ttc, "delay_s": 2.0e5 * base * scale_delay, "N": 6.0e5}
    return out


def test_readers_run_end_to_end_on_synthetic_rows():
    import stage0 as s0
    import validate1 as v1
    import test1 as t1
    rng = np.random.default_rng(7)
    q = c1.Q
    A = {(n, q): _rows(rng, 20, 1.0, 0.8 if "|d" in n else 1.0) for n in s0.arms_0a()}
    a = s0.read_0a(A)
    assert set(a["chosen"]) == {f"d{i}" for i in range(5)} and set(a["rank_vs_u500"]) == {100, 150, 250}
    B = {(n, lv): _rows(rng, 30, 0.95 if n.startswith("T|d") else (1.0 if "p333" in n else 1.02)) for n in s0.arms_0b() for lv in c1.LEVELS}
    b = s0.read_0b(B)
    assert all(b["lower_rule"][str(lv)] == "p333" for lv in c1.LEVELS) and b["stop_2c"]
    trained = {"res": "/x/res", "attr": "/x/attr"}
    V = {(n, q): _rows(rng, 40, 0.95 if "|a" in n else 1.0, 0.75 if ("|a" in n or "|r" in n or "|d" in n) else 1.0) for n in v1.arms(trained)}
    v = json.loads(json.dumps(v1.read(V, trained)))
    assert v["finalists"] == ["attr"] and v["results"]["res"]["advances"] is False
    Tt = {(n, q): _rows(rng, 40, 0.95 if "|a" in n else 1.0, 0.75 if n.split("|")[1][0] in "adf" and n.split("|")[1] not in c1.OPPONENTS["ctrl"] else 1.0) for n in t1.arms(trained, v)}
    r = t1.read(Tt, v)
    assert r["pct"] == pytest.approx((1.25, 98.75)) and set(r["finalists"]["attr"]) == set(c1.PRIMARY)
    assert all(r["finalists"]["attr"][c]["T1"]["better"] for c in c1.PRIMARY)


def test_sweep_range_rule():
    import sweep1 as sw
    rng = np.random.default_rng(11)
    T = {}
    for q in sw.LEVELS:
        effect = 0.85 if q >= 4000 else 0.99     # control matters from 4,000
        served = 0.97 if q <= 6500 else 0.85     # best arm saturates above 6,500
        for n in sw.RULES:
            T[(f"T|{n}", q)] = {s: {"seed": s, "q": q, "steps": 1500, "all_delay": 1e5 * (1 + rng.normal(0, 0.005)) * (1.0 if n == "nc" else effect), "ttc_net": 1e3,
                                    "passed": served * q * 1500 / 3600, "teleports": 0, "collisions": 0} for s in sw.SEEDS}
    r = sw.read(T, list(sw.RULES))
    assert (r["L"], r["U"], r["range"]) == (4000.0, 6500.0, [4000.0, 6500.0])
    assert len(sw.arms()) == 8 and len(sw.arms(False)) == 3 and len(sw.LEVELS) == 21
    assert r["band"] == [4000.0, 6500.0] and r["edges"] == [3500.0, 3750.0] and r["training_range"] == [3500.0, 6500.0]     # no clean level above the band


def test_sweep_impact_band_with_edges():
    import sweep1 as sw
    rng = np.random.default_rng(12)
    T = {}
    for q in sw.LEVELS:
        hit = 4500 <= q <= 5500     # impact only inside 4,500-5,500, everything clean
        for n in [*sw.RULES, *(f"d{i}" for i in range(5))]:
            T[(f"T|{n}", q)] = {s: {"seed": s, "q": q, "steps": 1500, "all_delay": 1e5 * (1 + rng.normal(0, 0.005)) * (0.8 if hit and n != "nc" else 1.0), "ttc_net": 1e3,
                                    "passed": 0.97 * q * 1500 / 3600, "teleports": 0, "collisions": 0} for s in sw.SEEDS}
    r = sw.read(T, [*sw.RULES, *(f"d{i}" for i in range(5))])
    assert r["band"] == [4500.0, 5500.0] and r["edges"] == [4000.0, 4250.0, 5750.0, 6000.0] and r["training_range"] == [4000.0, 6000.0]
    assert r["impact"]["5000.0"]["policies"] == 5 and r["impact"]["3000.0"]["impact"] is False


def test_levels_cycle_through_three_environments():
    assert c1.LEVELS == (4500.0, 4750.0, 5000.0, 5250.0, 5500.0, 5750.0, 6000.0)
    seen = [tb.expected_level(e, u) for u in range(7) for e in range(3)]
    assert all(seen.count(q) == 3 for q in c1.LEVELS)     # every level 3 times per 7 updates
    assert len({tb.expected_level(e, 0) for e in range(3)}) == 3


def test_band_reading_on_synthetic_rows():
    import test1 as t1
    rng = np.random.default_rng(9)
    trained = {"v3w": "/x/v3w", "attr": "/x/attr"}
    v = {"finalists": ["attr"], "incumbent_chosen": {str(i): 500 for i in range(5)}, "chosen": {k: {str(i): 500 for i in range(5)} for k in trained}}
    arms_b = t1.band_arms(trained, v)
    assert {k.split("|")[1] for k in arms_b} >= {"nc", "p333", c1.RULE, "a0", "w4", "d2"}
    TB = {(n, q): _rows(rng, 20, 1.0, 0.7 if (n.split("|")[1][0] == "a" and q in c1.BAND) else 1.0) for n in arms_b for q in c1.BAND_EVAL}
    pb = dc1.bonferroni(2)
    assert dc1.band(TB, [f"a{i}" for i in range(5)], pb)["shown"] and not dc1.band(TB, [f"w{i}" for i in range(5)], pb)["shown"]


def test_collapse_takes_out_the_level_cycle():
    rng = np.random.default_rng(4)
    u = np.arange(500)
    noise = rng.normal(0, 0.05, 500)
    cyc = 0.3 * np.sin(2 * np.pi * u / 7)
    a0, b0, s0, _ = tb.collapse(noise, "attr", period=1)
    a1, b1, s1, ok = tb.collapse(noise + cyc, "attr")
    assert abs(s1 - s0) < 0.01 and ok == tb.collapse(noise, "attr")[3]     # the cycle no longer widens sigma
    drift = noise + cyc + np.where(u >= 400, 0.1, 0.0)
    assert not tb.collapse(drift, "attr")[3]     # a late shift of 2 sigma still fails


CONF3 = ROOT / "analysis/conf3"
V3_TRAINLOG = V3_TRAIN.parent / "trainlog.json"


def test_smoke_norm_wraps_update_with_the_trainers_own_arguments():
    """train at 07cb891 calls update with 7 arguments (2C added lam_dual and scale_c); the smoke's wrapper took 5. It now passes on
    whatever follows the batch, so it takes that call and any later one."""
    import inspect
    sys.path.insert(0, str(CONF3))
    import smoke_norm as sn
    seen, rows, last, log = [], [], {}, []
    stats = {"entropy": 1.0, "value_loss": 0.5, "n": 64, "kl": 0.01, "clipfrac": 0.0, "ev": 0.2}

    def up0(*a, **kw):
        seen.append((a, kw))
        return stats

    w = sn.wrap_update(up0, rows, last, log)
    assert list(inspect.signature(ct.update).parameters)[:7] == ["net", "opt", "batch", "scale", "rng", "lam_dual", "scale_c"]
    torch.manual_seed(2)
    net = ct.Net()
    rng = np.random.default_rng(2)
    lo, gl = rng.random((64, be.CAV_LOCAL)).astype(np.float32), rng.random((64, be.CAV_GLOBAL)).astype(np.float32)
    net.observe(lo, gl)
    a = torch.zeros(64, dtype=torch.long)
    with torch.no_grad():
        lp = net.dist(torch.from_numpy(lo)).log_prob(a)
    batch = (lo, gl, a.numpy(), lp.numpy(), np.zeros(64, np.float32), np.zeros(64, np.float32), rng.random(64).astype(np.float32))
    assert w(net, "opt", batch, 2.0, "rng", 0.5, 3.0) is stats # the 7-argument call
    assert seen == [((net, "opt", batch, 2.0, "rng", 0.5, 3.0), {})]
    assert rows[0]["ratio_err"] < 1e-4 and rows[0]["n"] == 64 and rows[0]["n_seen_before"] == rows[0]["n_seen_after"] == 64.0
    assert log == [stats] and last["lo"] is lo and last["gl"] is gl
    w(net, "opt", batch, 2.0, "rng", 0.5, 3.0, True, more=1) # an argument added to update later still arrives
    assert seen[1] == ((net, "opt", batch, 2.0, "rng", 0.5, 3.0, True), {"more": 1}) and len(rows) == len(log) == 2
    assert "_updates.jsonl" not in (CONF3 / "smoke_norm.py").read_text() # the trainer no longer writes it (V394)


@SIM
def test_smoke_norm_runs_with_the_trainer(tmp_path):
    """F11, end to end: the smoke in training mode as learner 0 on its first training seeds (V389), one pilot and 3 updates of 3
    episodes each, with confirmatory 3's training environment."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"} | {"PYTHONPATH": str(ROOT), "OMP_NUM_THREADS": "1"}
    p = subprocess.run([sys.executable, str(CONF3 / "smoke_norm.py"), str(c1.BASE / "env.json"), str(tmp_path / "out")], cwd=ROOT, env=env, capture_output=True, text=True)
    assert p.returncode == 0 and "SMOKE ok" in p.stdout, p.stdout[-1500:] + p.stderr[-1500:]


def test_json_log_readers_stop_at_the_start_when_the_logs_are_absent(tmp_path):
    """collapse.py and trainlog.py read logs the trainer wrote up to tag baseline-v3: without them, one sentence names that tag."""
    import subprocess
    sys.path.insert(0, str(CONF3))
    import collapse as cl
    with pytest.raises(SystemExit) as e:
        cl.need_json_logs(tmp_path)
    msg = str(e.value)
    assert "C0_updates.jsonl" in msg and "10 of 10" in msg and "baseline-v3 (c6ab487)" in msg and "be01900" in msg and msg.count(". ") == 0
    for i in range(5):
        for k in ("updates", "episodes"):
            (tmp_path / f"C{i}_{k}.jsonl").write_text("")
    cl.need_json_logs(tmp_path)
    (tmp_path / "C3_episodes.jsonl").unlink()
    with pytest.raises(SystemExit, match="C3_episodes.jsonl"):
        cl.need_json_logs(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    (tmp_path / "env.json").write_text("{}")
    env = {"PYTHONPATH": f"{ROOT}:{CONF3}", "OMP_NUM_THREADS": "1", "PATH": "/usr/bin:/bin"}
    for cmd in (["collapse.py", str(empty), str(tmp_path / "env.json")], ["trainlog.py", str(empty), str(tmp_path / "out.json")]):
        p = subprocess.run([sys.executable, str(CONF3 / cmd[0]), *cmd[1:]], env=env, capture_output=True, text=True)
        assert p.returncode == 1 and "baseline-v3 (c6ab487)" in p.stderr and "Traceback" not in p.stderr, (cmd[0], p.stderr[-300:])
    assert not (tmp_path / "out.json").exists()


@pytest.mark.skipif(not V3_TRAINLOG.exists(), reason="baseline-v3 logs not on this machine")
def test_json_log_readers_still_read_baseline_v3():
    """The stored logs pass the new stop, and trainlog.py still gives baseline-v3's stored trainlog.json byte for byte."""
    sys.path.insert(0, str(CONF3))
    import collapse as cl
    import trainlog as tl
    cl.need_json_logs(V3_TRAIN)
    assert tl.check(V3_TRAIN) == []
    assert json.dumps(tl.series(V3_TRAIN)) == V3_TRAINLOG.read_text()


CHAIN3_FIRST = 'say "code $(cat "$C/COMMIT")"' # chain.sh's first line after the stop: the watchdog and the steps follow


def chain_status(tmp_path, train_files, upto_stop=False) -> tuple:
    """Runs conf3/chain.sh on stand-in folders. upto_stop runs the script's own lines up to its first line after the stop, so no step
    starts: the steps would write temporary files under the TMPDIR it exports, in the stored-results tree."""
    import os
    import signal
    import subprocess
    code, out = tmp_path / "code", tmp_path / "out"
    (out / "train").mkdir(parents=True)
    code.mkdir()
    (code / "COMMIT").write_text("abc\n")
    (out / "prerun_passed").write_text("abc\n")
    for f in train_files:
        (out / "train" / f).write_text("")
    script = CONF3 / "chain.sh"
    if upto_stop:
        text = script.read_text()
        assert text.count(CHAIN3_FIRST) == 1
        script = tmp_path / "chain_upto_stop.sh"
        script.write_text(text[:text.index(CHAIN3_FIRST)] + 'say "past the stop"\nexit 0\n')
    # its own session, and no pipes: the chain's watchdog leaves a sleeping child behind, which is ended below
    p = subprocess.Popen(["bash", str(script), str(code), str(out)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        rc = p.wait(timeout=120)
    finally:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    return rc, (out / "status.txt").read_text()


def test_conf3_chain_stops_before_any_step_without_json_logs(tmp_path):
    """A fresh training here would end at the collapse check, which reads logs this trainer does not write: stop first, in one sentence."""
    rc, status = chain_status(tmp_path, [f"C{i}_final.pt" for i in range(5)]) # trained, but no JSON-lines logs
    assert rc == 5 and "baseline-v3 (c6ab487)" in status and "learner 0" in status and "start" not in status


def test_conf3_chain_goes_on_with_a_stored_train_folder(tmp_path):
    """With every learner's policy and logs in place the chain passes the stop; it is run up to the line after it, so no step starts."""
    files = [f"C{i}_{k}" for i in range(5) for k in ("final.pt", "updates.jsonl", "episodes.jsonl")]
    rc, status = chain_status(tmp_path, files, upto_stop=True)
    assert rc == 0 and "past the stop" in status and "STOPPED" not in status and "baseline-v3" not in status
    rc, status = chain_status(tmp_path / "one_log_short", files[:-1], upto_stop=True)
    assert rc == 5 and "learner 4" in status and "past the stop" not in status


SWEEP_OUT = Path("/home/catalin/work/phd/v5b1_runs/round1_sweep/out")


def sweep_rows(health=None, served=0.97, levels=None):
    """Three rule arms on every level, steady and clean; health(arm, level, seed) adds the runner's field to a row."""
    import sweep1 as sw
    rng = np.random.default_rng(21)
    T = {}
    for q in levels or sw.LEVELS:
        for n in sw.RULES:
            T[(f"T|{n}", q)] = {s: {"seed": s, "q": q, "steps": 1500, "all_delay": 1e5 * (1 + rng.normal(0, 0.005)) * (1.0 if n == "nc" else 0.85), "ttc_net": 1e3,
                                    "passed": served * q * 1500 / 3600, "teleports": 0, "collisions": 0, **({"health": health(n, q, s)} if health else {})} for s in sw.SEEDS}
    return T


def test_sweep_clean_rule_fails_on_stuck_vehicles():
    """B3: teleporting is off on this plant, so `teleports` is 0 in every row and its check cannot fail. With --stuck-gate the clean
    rule also reads the runner's count of vehicles waiting beyond its limit (health.stuck_max), which can."""
    import sweep1 as sw
    names = list(sw.RULES)
    ok = sw.read(sweep_rows(lambda n, q, s: {"stuck_max": 0, "stuck_end": 0}), names, stuck_gate=True)
    assert ok["U"] == 7500.0 and ok["stuck_checked"] and ok["stuck_gate"] and ok["levels"]["6000.0"]["arms"]["p333"]["stuck"] == 0
    one = lambda n, q, s: {"stuck_max": int(q == 6000.0 and n == "p333" and s == sw.SEEDS[3]), "stuck_end": 0} # one run, one arm, one level
    r = sw.read(sweep_rows(one), names, stuck_gate=True)
    assert r["levels"]["6000.0"]["clean"] is False and r["levels"]["6000.0"]["stuck_free"] is False and r["levels"]["6000.0"]["arms"]["p333"]["stuck"] == 1
    assert [q for q, x in r["levels"].items() if not x["clean"]] == ["6000.0"] and r["U"] == 7500.0 and r["stuck_in_clean"] == []
    top = lambda n, q, s: {"stuck_max": 2 * int(q >= 6500.0), "stuck_end": 0} # every run from 6,500: U falls below it
    assert sw.read(sweep_rows(top), names, stuck_gate=True)["U"] == 6250.0


def test_sweep_clean_rule_stays_the_registered_one_by_default():
    """Without the switch the clean rule is round 1's protocol rule, so a sweep run again gives the stored kind of reading; a stuck
    vehicle on a clean level is still reported."""
    import sweep1 as sw
    names = list(sw.RULES)
    one = lambda n, q, s: {"stuck_max": int(q == 6000.0 and n == "p333" and s == sw.SEEDS[3]), "stuck_end": 0}
    r = sw.read(sweep_rows(one), names)
    assert r["stuck_gate"] is False and r["levels"]["6000.0"]["clean"] is True and r["levels"]["6000.0"]["stuck_free"] is False
    assert r["stuck_in_clean"] == [6000.0] and r["stuck_checked"] and r["U"] == 7500.0
    plain = sw.read(sweep_rows(), names)
    assert all(plain["levels"][q]["clean"] == r["levels"][q]["clean"] for q in r["levels"]) and (plain["L"], plain["U"]) == (r["L"], r["U"])


def test_sweep_says_when_rows_cannot_be_checked_for_stuck_vehicles():
    """Rows written before rows carried the runner's health hold no stuck count: the reading says so instead of passing in silence,
    the switch refuses them, and rows of both kinds in one sweep stop it."""
    import sweep1 as sw
    names = list(sw.RULES)
    r = sw.read(sweep_rows(), names)
    assert r["stuck_checked"] is False and r["U"] == 7500.0 and r["levels"]["5000.0"]["arms"]["nc"]["stuck"] is None
    assert r["levels"]["5000.0"]["stuck_free"] is None and r["stuck_in_clean"] == []
    with pytest.raises(SystemExit, match="--stuck-gate needs rows that carry the runner's health"):
        sw.read(sweep_rows(), names, stuck_gate=True)
    mixed = sweep_rows(lambda n, q, s: {"stuck_max": 0, "stuck_end": 0})
    del mixed[("T|nc", 5000.0)][sw.SEEDS[0]]["health"]
    with pytest.raises(SystemExit, match="some rows carry the runner's health"):
        sw.read(mixed, names)


@pytest.mark.skipif(not (SWEEP_OUT / "sweep1.jsonl").exists(), reason="round 1's stored sweep not on this machine")
def test_sweep_reading_of_the_stored_rows_is_unchanged():
    """The stored sweep (1,680 rows, no health field) reads as it was stored: every value of sweep1.json, and so L, U, the band and
    the training range. Only the new stuck fields are added."""
    import sweep1 as sw
    T = sw.load(SWEEP_OUT / "sweep1.jsonl")
    sw.check_rows(T, len(sw.SEEDS))
    assert sum(len(a) for a in T.values()) == 1680 and not any("health" in r for a in T.values() for r in a.values())
    new = json.loads(json.dumps(sw.read(T, [k.split("|")[1] for k in sw.arms(True)])))
    old = json.loads((SWEEP_OUT / "sweep1.json").read_text())
    assert (new.pop("stuck_gate"), new.pop("stuck_checked"), new.pop("stuck_in_clean")) == (False, False, [])
    for q, x in new["levels"].items():
        assert x.pop("stuck_free") is None and all(a.pop("stuck") is None for a in x["arms"].values()), q
    assert new == old
    assert (old["L"], old["U"], old["band"], old["training_range"]) == (2500.0, 6250.0, [2500.0, 6250.0], [2500.0, 6250.0])
    assert all(a["teleports"] == 0 for x in old["levels"].values() for a in x["arms"].values()) # the stored check that could not fail


@SIM
def test_sweep_rows_carry_a_stuck_count_and_no_teleport_can_occur(tmp_path):
    """B3 on real rows: the three rule arms at 6,250 veh/h on the sweep's own first seed, run again. Teleporting is off, so the
    teleport counts are 0 by construction, and the rows carry the runner's stuck count, which the clean rule reads only with --stuck-gate."""
    import sweep1 as sw
    q, seed = 6250.0, sw.SEEDS[0]
    arms = sw.arms(False)
    sw.ps.matrix(arms, (q,), [seed], tmp_path / "sweep1.jsonl", 3, str(tmp_path / "rd"))
    T = sw.load(tmp_path / "sweep1.jsonl")
    assert sorted(n for n, _ in T) == sorted(arms)
    for (name, _), a in T.items():
        r = a[seed]
        h = r["health"]
        assert float(h["time_to_teleport"]) <= 0 and r["teleports"] == 0 and h["teleports_step"] == 0, name
        assert isinstance(h["stuck_max"], int) and h["stuck_max"] >= h["stuck_end"] >= 0 and sw.stuck(a) == h["stuck_max"], name


def health(fatal=()):
    """The runner's health field of a row, as much of it as the callers read."""
    return {"status": "FAIL" if fatal else "OK", "fatal": list(fatal), "first_fail": [[c, 600.0, "planted"] for c in fatal]}


def test_a_row_with_a_fatal_health_code_stops_the_caller():
    """Callers of run_one outside matrix stop on a fatal health code as matrix does; rows from before the field pass."""
    r = {"name": "X2|p333", "q": 5300.0, "seed": 7_440_200}
    assert c1.healthy(r) is r and c1.healthy(r | {"health": health()})["health"]["fatal"] == []
    with pytest.raises(RuntimeError, match=r"HEALTH FAIL X2\|p333 5300.0 7440200: \['H-R1'\]"):
        c1.healthy(r | {"health": health(["H-R1"])})


class InProcess:
    """Stands in for a process pool: the jobs run in this process, so a planted run_one reaches them."""
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    map = staticmethod(map)


def test_checks1_rows_stops_on_a_fatal_health_code(tmp_path, monkeypatch):
    import checks1
    monkeypatch.setattr(checks1, "ProcessPoolExecutor", InProcess)
    monkeypatch.setattr(checks1.ps, "run_one", lambda a: {"name": a[0], "q": a[2], "seed": a[3], "health": health(["H-E4"])})
    with pytest.raises(RuntimeError, match="HEALTH FAIL .*H-E4"):
        checks1.rows(tmp_path)


def fake_trainer(seen, rc=0, err=""):
    """Stands in for both trees' training runs: records each command and, if it succeeds, writes what a run leaves."""
    import subprocess

    def run(cmd, cwd=None, **k):
        seen.append((Path(cwd), cmd))
        if rc == 0:
            d = Path(cmd[cmd.index("--out") + 1])
            d.mkdir(parents=True)
            torch.save({"net": {"w": torch.zeros(2)}, "scale": 1.0}, d / "C0_final.pt")
            (d / "C0_pilot.json").write_text("{}")
        return subprocess.CompletedProcess(cmd, rc, None, err)
    return run


def old_tree(tmp_path) -> Path:
    """A code tree in baseline-v3's layout (d2b2ecc), whose trainer has no small-batch option."""
    old = tmp_path / "old"
    (old / "v5b/fleet").mkdir(parents=True)
    (old / "v5b/fleet/c_train.py").write_text("ap.add_argument('--n-envs', type=int, default=3)\n")
    return old


def test_checks1_identity_runs_each_trees_own_trainer_on_three_environments(tmp_path, monkeypatch):
    """F10: with 1 environment the update had 1,860 samples, below one minibatch, so the identity compared no gradient step. Each tree
    runs its own trainer module, so the frozen tree of the old layout still runs."""
    import checks1
    seen = []
    monkeypatch.setattr(checks1.subprocess, "run", fake_trainer(seen))
    old = old_tree(tmp_path)
    assert checks1.identity(tmp_path / "out", old) == []
    (c_old, a), (c_new, b) = seen
    assert (c_old, c_new) == (old, checks1.ROOT)
    assert a[1:3] == ["-m", "v5b.fleet.c_train"] and b[1:3] == ["-m", "v5b2.freeway.train_per_cav"]
    for cmd in (a, b):
        assert cmd[cmd.index("--n-envs") + 1] == "3" and "--allow-small-batch" not in cmd
        assert json.loads(cmd[cmd.index("--env") + 1]) == {**checks1.ENV_V3, **checks1.SHORT}


def test_checks1_identity_with_one_environment_repeats_round_1s_run(tmp_path, monkeypatch):
    """ENVS 1 is round 1's run: today's trainer is told to let its small update pass, a trainer without that option is not."""
    import checks1
    seen = []
    monkeypatch.setattr(checks1.subprocess, "run", fake_trainer(seen))
    assert checks1.identity(tmp_path / "out", old_tree(tmp_path), 1) == []
    (_, a), (_, b) = seen
    assert a[a.index("--n-envs") + 1] == b[b.index("--n-envs") + 1] == "1"
    assert "--allow-small-batch" not in a and b[-1] == "--allow-small-batch"


def test_checks1_identity_shows_why_a_trainer_stopped(tmp_path, monkeypatch, capsys):
    import checks1
    seen = []
    msg = "ValueError: 1860 samples in this update, fewer than one minibatch of 4096"
    monkeypatch.setattr(checks1.subprocess, "run", fake_trainer(seen, 1, msg))
    assert checks1.identity(tmp_path / "out", old_tree(tmp_path)) == ["identity"]
    out = capsys.readouterr().out
    assert len(seen) == 1 and "FAIL identity: the old trainer exited 1" in out and msg in out


R1_REPORT = ROOT / "analysis/round1/report"


def test_report1_keeps_the_manifest_link_of_source_json(tmp_path):
    """report1 rewrote source.json as the folder alone, which dropped the manifest link and the input hashes. It keeps them, after
    checking that the inputs still hash as recorded, and stops on a file that names another folder."""
    import hashlib
    import report1
    out = tmp_path / "out"
    (out / "test").mkdir(parents=True)
    (out / "test/test.jsonl").write_text('{"seed": 1}\n')
    rec = {"source": str(out), "manifest": "analysis/provenance/x.sha256", "inputs": {"test/test.jsonl": hashlib.sha256(b'{"seed": 1}\n').hexdigest()}}
    rep = tmp_path / "rep"
    rep.mkdir()
    (rep / "source.json").write_text(json.dumps(rec, indent=1) + "\n")
    report1.write_source(rep, out)
    assert json.loads((rep / "source.json").read_text()) == rec
    (out / "test/test.jsonl").write_text('{"seed": 2}\n')
    with pytest.raises(SystemExit, match="no longer hash as recorded"):
        report1.write_source(rep, out)
    with pytest.raises(SystemExit, match="names the rows of"):
        report1.write_source(rep, tmp_path / "other")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    report1.write_source(fresh, out)
    assert json.loads((fresh / "source.json").read_text()) == {"source": str(out)}


def test_report1_leaves_the_stored_source_json_byte_for_byte(tmp_path):
    import report1
    stored = (R1_REPORT / "source.json").read_bytes()
    src = Path(json.loads(stored)["source"])
    if not src.is_dir():
        pytest.skip(f"{src} not on this machine")
    (tmp_path / "source.json").write_bytes(stored)
    report1.write_source(tmp_path, src)
    assert (tmp_path / "source.json").read_bytes() == stored


@SIM
def test_checks1_identity_takes_gradient_steps_against_baseline_v3s_trainer(tmp_path):
    """F10 on the real environment: round 1's identity on 3 environments against baseline-v3's frozen trainer (d2b2ecc), the tree
    that chain1.sh passes as OLD. It passes only if both trees give the same weights after an update that took gradient steps."""
    import io
    import subprocess
    import tarfile
    import checks1
    old = tmp_path / "old"
    old.mkdir()
    arc = subprocess.run(["git", "-C", str(ROOT), "archive", "d2b2ecc"], capture_output=True, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(arc)).extractall(old, filter="data")
    assert checks1.identity(tmp_path / "out", old) == []
    S = checks1.tb_read(tmp_path / "out/identity_new/tb/C0")
    assert S["ppo/n"][-1][1] >= ct.BATCH and S["ppo/minibatches"][-1][1] > 0
