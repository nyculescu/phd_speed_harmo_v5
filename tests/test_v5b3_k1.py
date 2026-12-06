"""v5b3 K1: perturbation, step-size rule, jobs and reading. No simulation: runs are replaced by made-up rows."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def k1():
    for m in ("study", "evaluate_slice", "checks"):
        sys.modules.pop(m, None)
    spec = importlib.util.spec_from_file_location("k1_v5b3", ROOT / "analysis" / "v5b3" / "k1.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    yield m
    for p in (ROOT / "analysis" / "t1107", ROOT / "analysis" / "t1116", ROOT):
        while str(p) in sys.path:
            sys.path.remove(str(p))
    for m in ("study", "evaluate_slice", "checks"):
        sys.modules.pop(m, None)


def fake_ck():
    from v5b2.freeway.train_per_cav import Net
    torch.manual_seed(0)
    net = Net(16, 4, False)
    net.lo_mean.copy_(torch.randn(16).double())
    net.lo_var.copy_((torch.rand(16) + 0.5).double())
    return {"net": net.state_dict(), "scale": 1.0, "u": 1, "n_local": 16, "n_act": 4}


def test_directions_and_seeds(k1):
    d = k1.directions()
    assert d.shape == (8, 260) and np.array_equal(d, k1.directions())
    assert (k1.SEEDS_K1[0], k1.SEEDS_K1[-1], len(k1.SEEDS_K1)) == (7_527_000, 7_527_019, 20)
    used = [range(7_521_000, 7_526_500)]     # every block the log names inside V560's held-back range ends below 7,526,500
    assert not any(s in r for s in k1.SEEDS_K1 for r in used) and k1.SEED_CAL in k1.s16.SEEDS_BENCH


def test_perturbation_touches_only_the_last_layer(k1):
    ck = fake_ck()
    d = k1.directions()[0]
    p = k1.perturbed(ck, d, 0.1)
    for k, v in ck["net"].items():
        if k in k1.LAYER:
            continue
        assert torch.equal(v, p["net"][k]), k
    w0, b0 = (ck["net"][k] for k in k1.LAYER)
    w1, b1 = (p["net"][k] for k in k1.LAYER)
    assert np.allclose((w1 - w0).numpy().ravel(), 0.1 * d[:256], atol=1e-6) and np.allclose((b1 - b0).numpy(), 0.1 * d[256:], atol=1e-6)
    z = k1.perturbed(ck, np.zeros(260), 0.5)
    assert all(torch.equal(ck["net"][k], z["net"][k]) for k in ck["net"])
    assert {k: v for k, v in p.items() if k != "net"} == {k: v for k, v in ck.items() if k != "net"}


def test_saved_candidate_runs_through_greedy(k1, tmp_path):
    from v5b2.freeway.train_per_cav import Greedy
    ck = fake_ck()
    torch.save(ck, tmp_path / "base.pt")
    torch.save(k1.perturbed(ck, k1.directions()[0], 0.0), tmp_path / "zero.pt")
    lo = np.random.default_rng(1).standard_normal((50, 16)).astype(np.float32)
    g0, gz = Greedy(str(tmp_path / "base.pt")), Greedy(str(tmp_path / "zero.pt"))
    with torch.no_grad():
        assert torch.equal(g0.net.logits(torch.from_numpy(lo)), gz.net.logits(torch.from_numpy(lo)))
    h = k1.last_hidden(g0.net, lo)
    w, b = (ck["net"][k].double().numpy() for k in k1.LAYER)
    with torch.no_grad():
        assert np.allclose(h @ w.T + b, g0.net.logits(torch.from_numpy(lo)).double().numpy(), atol=1e-5)


def test_flip_fraction_and_sigma_rule(k1):
    ck = fake_ck()
    from v5b2.freeway.train_per_cav import Net
    net = Net(16, 4, False)
    net.load_state_dict(ck["net"])
    h = k1.last_hidden(net, np.random.default_rng(2).standard_normal((4000, 16)).astype(np.float32))
    d = k1.directions()
    assert k1.flip_fraction(ck, h, 0.0, d) == 0.0
    fr = [k1.flip_fraction(ck, h, s, d) for s in k1.SIGMAS]
    assert fr[-1] > fr[0]
    sigma, table = k1.choose_sigma(ck, h, d)
    assert sigma in k1.SIGMAS and abs(table[sigma] - 0.05) == min(abs(v - 0.05) for v in table.values())


def test_jobs(k1):
    files = {t: f"/p/{t}.pt" for t in k1.tags()}
    J = k1.k1_jobs(files, "rd")
    assert len(J) == 340 and len({j[0] for j in J}) == 340
    for name, c, q, seed, rd in J:
        tag = name.rsplit("|", 1)[1]
        x = k1.s16.bench_scenario(seed)
        ref = k1.s16.bench_cfg("V0c0", x)
        assert c["ctrl"]["pt"] == files[tag] and seed in k1.SEEDS_K1 and q == x["start"]
        ref["ctrl"]["pt"] = files[tag]
        assert c == ref
    assert ref["ctrl"]["env"]["perturb"] == {"kind": "random"} and ref["share"] == x["share"]


def test_identity(k1):
    old = {"name": "a", "cfg": {"x": 1}, "all_delay": 1.0, "lv_sum_1": 5.0}
    assert k1.identity({"name": "b", "cfg": {}, "all_delay": 1.0, "lv_sum_1": 5.0, "new_key": 3}, old) == (True, [], ["new_key"])
    assert k1.identity({"all_delay": 1.0, "lv_sum_1": 6.0}, old)[:2] == (True, ["lv_sum_1"])
    assert k1.identity({"all_delay": 1.5, "lv_sum_1": 5.0}, old)[:2] == (False, ["all_delay"])


def test_statistic_null_rate(k1):
    """Under no effect the decision rule passes about 5 % of the time, with light and heavy tails."""
    rng = np.random.default_rng(3)
    for draw in (lambda: rng.standard_normal((8, 20)), lambda: rng.standard_t(3, (8, 20))):
        rate = np.mean([k1.signflip_p(draw(), b=2000, seed=int(rng.integers(1 << 30)))[1] < 0.05 for _ in range(400)])
        assert 0.02 <= rate <= 0.09, rate


def test_statistic_sees_a_shift(k1):
    rng = np.random.default_rng(4)
    D = rng.standard_normal((8, 20)) + np.array([1.0, -1.0, 0, 0, 0, 0, 0, 0])[:, None]
    assert k1.signflip_p(D, b=5000)[1] < 0.01
    assert k1.implied_n(D) < 20 and k1.implied_n(np.zeros((8, 20))) == float("inf")
    assert np.array_equal(k1.tstats(np.ones((8, 20))), np.zeros(8))


def made_up_rows(k1, shift: float, seed: int, drop: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    rows = {}
    for i, s in enumerate(k1.SEEDS_K1):
        if i < drop:
            continue
        base = 300.0 + 50 * rng.standard_normal()
        for t in k1.tags():
            sign = 0.0 if t == "base" else (1.0 if t[-1] == "p" else -1.0)
            k = 0 if t == "base" else int(t[1:-1])
            eff = shift * sign * (1.0 if k == 1 else 0.0)
            rows[f"nominal|{s}|{t}"] = {"ttc_net": base + eff + 10 * rng.standard_normal(), "all_delay": 9e4 + 500 * rng.standard_normal()}
    return rows


def test_reading_decisions(k1):
    assert k1.reading(made_up_rows(k1, 30.0, 5))["decision"] == "PASS"
    assert k1.reading(made_up_rows(k1, 0.0, 6))["decision"] in ("KILL", "PASS")
    assert k1.reading(made_up_rows(k1, 30.0, 7, drop=5))["decision"] == "VOID"
    r = k1.reading(made_up_rows(k1, 30.0, 8, drop=4))
    assert r["close-following"]["n"] == 16 and r["decision"] == "PASS"
    assert json.loads(json.dumps(r)) == r
