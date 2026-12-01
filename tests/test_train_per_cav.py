"""The per-vehicle PPO loop without a simulation: update, collect and train on stub environments (audit 2026-11-26: F10, F13)."""
import ast
import copy
import importlib.util
import json
import multiprocessing
import multiprocessing.connection
import os
import socket
import subprocess
import threading
import types
from pathlib import Path

import numpy as np
import pytest
import torch
from torch import nn

from v5b2.freeway import environments as be, train_per_cav as ct

ROOT = Path(__file__).resolve().parent.parent
BASE = "07cb89106d5720184cc9c3fc786b561a0fa07e88"
BENCHMARK = "6df3256" # tag baseline-v6, the trainer of the benchmark
SIM = pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")
# a run that repeats no stored one: V722 does not cover it, so it also waits for the author's yes
SIM_NEW = pytest.mark.skipif(os.environ.get("V5B2_SIM_NEW") != "1", reason="needs a simulation that repeats no stored run (V722)")

# `combined_advantage` and `update` as at 07cb891, word for word: the arithmetic every stored policy was trained with.
REF_ADVANTAGE = '''def combined_advantage(ad: torch.Tensor, adc: torch.Tensor | None, lam_dual: float) -> torch.Tensor:
    """Each advantage normalised over the minibatch; with a cost (2C) they combine as (A_r - lambda A_c) / (1 + lambda)."""
    ad = (ad - ad.mean()) / (ad.std() + 1e-8)
    if adc is None:
        return ad
    adc = (adc - adc.mean()) / (adc.std() + 1e-8)
    return (ad - lam_dual * adc) / (1.0 + lam_dual)'''
REF_UPDATE = '''def update(net: Net, opt, batch: tuple, scale: float, rng: np.random.Generator, lam_dual: float = 0.0, scale_c: float = 1.0) -> dict:
    lo, gl, a, lp, adv, ret = (torch.from_numpy(x) for x in batch[:6])
    ret = ret / scale
    cost = len(batch) > 8 and batch[8] is not None
    if cost:
        advc, retc = torch.from_numpy(batch[8]), torch.from_numpy(batch[9]) / scale_c
    n = len(a)
    ent = vl = vlc = kl = cf = 0.0
    k = 0
    with torch.no_grad():
        ev = 1.0 - float((net.value(lo, gl) - ret).var() / ret.var().clamp_min(1e-8))
        evc = 1.0 - float((net.value_c(lo, gl) - retc).var() / retc.var().clamp_min(1e-8)) if cost else None
    for _ in range(EPOCHS):
        perm = torch.from_numpy(rng.permutation(n))
        for i in range(0, n - BATCH + 1, BATCH):
            b = perm[i:i + BATCH]
            d = net.dist(lo[b])
            ad = combined_advantage(adv[b], advc[b] if cost else None, lam_dual)
            ratio = (d.log_prob(a[b]) - lp[b]).exp()
            pg = -torch.min(ratio * ad, ratio.clamp(1 - CLIP, 1 + CLIP) * ad).mean()
            v = ((net.value(lo[b], gl[b]) - ret[b]) ** 2).mean()
            vc = ((net.value_c(lo[b], gl[b]) - retc[b]) ** 2).mean() if cost else torch.zeros(())
            h = d.entropy().mean()
            loss = pg + VF * (v + vc) - ENT * h
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), GRAD)
            opt.step()
            ent += float(h.detach())
            vl += float(v.detach())
            vlc += float(vc.detach())
            with torch.no_grad():
                kl += float((lp[b] - d.log_prob(a[b])).mean())
                cf += float(((ratio - 1.0).abs() > CLIP).float().mean())
            k += 1
    out = {"entropy": ent / max(k, 1), "value_loss": vl / max(k, 1), "n": n, "kl": kl / max(k, 1), "clipfrac": cf / max(k, 1), "ev": ev}
    if cost:
        out |= {"value_loss_c": vlc / max(k, 1), "ev_c": evc}
    return out'''
REF_CONSTANTS = {"EPOCHS": 10, "BATCH": 4096, "CLIP": 0.2, "ENT": 0.01, "VF": 0.5, "GRAD": 0.5}


def reference_update():
    ns = {"torch": torch, "nn": nn, "np": np, "Net": ct.Net, **REF_CONSTANTS}
    exec("from __future__ import annotations\n" + REF_ADVANTAGE + "\n\n\n" + REF_UPDATE, ns)
    return ns["update"]


def old_source() -> str:
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "show", f"{BASE}:v5b2/freeway/train_per_cav.py"], capture_output=True, text=True)
    except FileNotFoundError:
        pytest.skip("git is not installed")
    if r.returncode:
        pytest.skip(f"commit {BASE[:7]} is not in this copy")
    return r.stdout


def seeded(n: int, seed: int = 1, cost: bool = False) -> tuple:
    """A net with input statistics, its optimiser and a batch laid out as collect returns it."""
    r = np.random.default_rng(seed)
    lo = r.uniform(0.0, 1.0, (n, be.CAV_LOCAL)).astype(np.float32)
    gl = r.uniform(0.0, 0.2, (n, be.CAV_GLOBAL)).astype(np.float32)
    torch.manual_seed(seed)
    net = ct.Net(cost=cost)
    net.observe(lo, gl)
    a = r.integers(0, len(be.HEADWAYS_S), n)
    with torch.no_grad():
        lp = net.dist(torch.from_numpy(lo)).log_prob(torch.from_numpy(a)).numpy()
    adv, ret, rew = (r.normal(size=n).astype(np.float32) for _ in range(3))
    tail = tuple(r.normal(size=n).astype(np.float32) for _ in range(3)) if cost else (None, None, None)
    return net, torch.optim.Adam(net.parameters(), lr=ct.LR, eps=1e-5), (lo, gl, a, lp, adv, ret, rew, [], *tail)


def same_weights(a: dict, b: dict) -> bool:
    return list(a) == list(b) and all(torch.equal(a[k], b[k]) for k in a)


def same_optimiser(a, b) -> bool:
    sa, sb = a.state_dict()["state"], b.state_dict()["state"]
    return list(sa) == list(sb) and all(torch.equal(sa[i][k], sb[i][k]) for i in sa for k in sa[i])


def test_hyperparameter_defaults_are_those_of_07cb891():
    assert {k: getattr(ct, k) for k in REF_CONSTANTS} == REF_CONSTANTS
    assert (ct.GAMMA, ct.LAM, ct.LR, ct.CLIP_INPUT, ct.FIRST_WORKER, ct.NEP0, ct.RESIDUAL_P0) == (0.8, 0.9, 3e-4, 5.0, 9, 0, 0.9)
    assert ct.LAGR == {"start": 1.0, "freeze": 20, "window": 20, "step": 1.0, "cap": 10.0, "target": 0.97}
    assert ct.ENV == {"cav": True, "decision": 5.0, "alks_asl": 0.5, "ref_delay": True} and ct.LEVELS == (4090.0, 4600.0, 5300.0)


def test_the_reference_is_the_code_at_07cb891():
    src = old_source()
    old = {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
    assert old["combined_advantage"] == REF_ADVANTAGE and old["update"] == REF_UPDATE
    consts = {t.id: ast.literal_eval(n.value.elts[i]) for n in ast.parse(src).body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Tuple)
              for i, t in enumerate(n.targets[0].elts)}
    assert {k: consts[k] for k in REF_CONSTANTS} == REF_CONSTANTS


@pytest.mark.parametrize("n, cost", [(4096, False), (10_000, False), (10_000, True)])
def test_update_equals_07cb891_bit_for_bit_from_one_minibatch_up(n, cost):
    ref = reference_update()
    net, opt, batch = seeded(n, cost=cost)
    old = copy.deepcopy(net)
    old_opt = torch.optim.Adam(old.parameters(), lr=ct.LR, eps=1e-5)
    rng, old_rng = np.random.default_rng(7), np.random.default_rng(7)
    for _ in range(2): # the second update also carries Adam's moments
        st = ct.update(net, opt, batch, 0.87, rng, 1.0 if cost else 0.0, 1.3)
        old_st = ref(old, old_opt, batch, 0.87, old_rng, 1.0 if cost else 0.0, 1.3)
        assert {k: st[k] for k in old_st} == old_st and st["minibatches"] == 10 * (n // 4096)
    assert same_weights(net.state_dict(), old.state_dict()) and same_optimiser(opt, old_opt)
    assert rng.bit_generator.state == old_rng.bit_generator.state


def test_update_takes_real_gradient_steps():
    net, opt, batch = seeded(2 * ct.BATCH + 100)
    before = copy.deepcopy(net.state_dict())
    st = ct.update(net, opt, batch, 1.0, np.random.default_rng(2))
    after = net.state_dict()
    assert st["minibatches"] == 2 * ct.EPOCHS and st["n"] == 2 * ct.BATCH + 100
    assert all(not torch.equal(before[k], after[k]) for k in after if k.startswith(("actor.", "critic.")))
    assert all(torch.equal(before[k], after[k]) for k in ct.NORM_KEYS)
    assert st["entropy"] > 0.0 and st["value_loss"] > 0.0 and st["kl"] != 0.0
    assert int(opt.state_dict()["state"][0]["step"]) == 2 * ct.EPOCHS


def test_update_refuses_a_batch_below_one_minibatch():
    net, opt, batch = seeded(ct.BATCH - 1)
    before = copy.deepcopy(net.state_dict())
    rng = np.random.default_rng(2)
    state = rng.bit_generator.state
    with pytest.raises(ValueError, match=f"{ct.BATCH - 1} samples.*{ct.BATCH}.*no gradient step"):
        ct.update(net, opt, batch, 1.0, rng)
    assert same_weights(before, net.state_dict()) and rng.bit_generator.state == state


def test_small_batch_on_request_keeps_the_weights_and_says_so(capsys):
    ref = reference_update()
    net, opt, batch = seeded(1860) # the size of the stored identity run
    old = copy.deepcopy(net)
    before = copy.deepcopy(net.state_dict())
    rng, old_rng = np.random.default_rng(2), np.random.default_rng(2)
    st = ct.update(net, opt, batch, 0.87, rng, small_batch=True)
    old_st = ref(old, torch.optim.Adam(old.parameters(), lr=ct.LR, eps=1e-5), batch, 0.87, old_rng)
    assert st["minibatches"] == 0 and {k: st[k] for k in old_st} == old_st and st["entropy"] == 0.0
    assert same_weights(before, net.state_dict()) and same_weights(net.state_dict(), old.state_dict())
    assert rng.bit_generator.state == old_rng.bit_generator.state
    err = capsys.readouterr().err
    assert "WARNING" in err and "1860 samples" in err and "no gradient step" in err



class Conn:
    """A pipe end whose other side is an environment in this process."""

    def __init__(self, env):
        self.env, self.out = env, None

    def send(self, m: tuple) -> None:
        self.out = self.env.reset()[0] if m[0] == "reset" else self.env.step(m[1])

    def recv(self):
        return self.out


class Script:
    """An environment that plays fixed frames: per observation the vehicles and which are due, per step the reward of each
    vehicle present before it. It records the actions it is sent. The last frame only closes the episode."""

    def __init__(self, frames: list, rewards: list, costs: list | None = None, salt: int = 0):
        self.frames, self.rewards, self.costs, self.salt, self.got = frames, rewards, costs, salt, []

    def lo(self, v: str, t: int) -> np.ndarray:
        return np.random.default_rng([self.salt, ord(v), t]).uniform(0.0, 1.0, be.CAV_LOCAL).astype(np.float32)

    def gl(self, t: int) -> np.ndarray:
        return np.random.default_rng([self.salt, 999, t]).uniform(0.0, 1.0, be.CAV_GLOBAL).astype(np.float32)

    def obs(self) -> tuple:
        ids, due = self.frames[self.t]
        return list(ids), np.array([self.lo(v, self.t) for v in ids], dtype=np.float32).reshape(-1, be.CAV_LOCAL), self.gl(self.t), np.array(due, dtype=bool)

    def reset(self):
        self.t = 0
        return self.obs(), {}

    def step(self, action: dict):
        self.got.append(dict(action))
        rew = self.rewards[self.t]
        info = {"cost": self.costs[self.t]} if self.costs else {}
        self.t += 1
        end = self.t == len(self.frames) - 1
        return self.obs(), rew, False, end, {**info, **({"ep": {"salt": self.salt}} if end else {})}


def value(net: ct.Net, env: Script, v: str, t: int, cost: bool = False) -> float:
    with torch.no_grad():
        f = net.value_c if cost else net.value
        return float(f(torch.from_numpy(env.lo(v, t)[None]), torch.from_numpy(env.gl(t)[None])))


def plain_net(seed: int = 4, cost: bool = False) -> ct.Net:
    torch.manual_seed(seed)
    return ct.Net(cost=cost)


T, F = True, False


def test_collect_averages_the_reward_between_two_decisions_and_bootstraps_from_the_last_observation():
    # "a" decides at observations 0 and 2 and is still there at the end; "p" decides at every observation
    frames = [(["a", "p"], [T, T]), (["a", "p"], [F, T]), (["a", "p"], [T, T]), (["a", "p"], [F, T]), (["a", "p"], [F, F])]
    env = Script(frames, [{"a": 1.0, "p": 0.0}, {"a": 3.0, "p": 0.0}, {"a": 5.0, "p": 0.0}, {"a": 7.0, "p": 0.0}])
    net, scale = plain_net(), 2.5
    lo, gl, a, lp, adv, ret, r, logs, *tail = ct.collect(net, scale, [Conn(env)], 0.9, 0.8)
    assert r.tolist() == [2.0, 6.0, 0.0, 0.0, 0.0, 0.0] and tail == [None, None, None] and logs == [{"salt": 0}]
    assert np.array_equal(lo[:2], np.array([env.lo("a", 0), env.lo("a", 2)])) and np.array_equal(gl[:2], np.array([env.gl(0), env.gl(2)]))
    v = np.array([value(net, env, "a", 0), value(net, env, "a", 2)], dtype=np.float32) * scale
    want = ct.gae(r[:2], v, float(np.float32(value(net, env, "a", 4)) * scale), 0.9, 0.8)
    assert adv[:2] == pytest.approx(want, abs=1e-6) and ret[:2] == pytest.approx(want + v, abs=1e-6)
    assert adv[1] == pytest.approx(6.0 + 0.9 * value(net, env, "a", 4) * scale - v[1], abs=1e-5)
    with torch.no_grad(): # one pass over the batch rounds differently from the passes per step
        assert net.dist(torch.from_numpy(lo)).log_prob(torch.from_numpy(a)).numpy() == pytest.approx(lp, abs=1e-6)
    assert lo.dtype == gl.dtype == lp.dtype == adv.dtype == ret.dtype == r.dtype == np.float32 and a.dtype == np.int64


def test_collect_cuts_a_leaving_vehicle_off_at_its_own_last_value():
    # "b" decides once, is rewarded for the step in which it leaves, then is gone: leaving neither earns nor costs
    env = Script([(["b", "p"], [T, T]), (["b", "p"], [F, T]), (["p"], [T]), (["p"], [F])], [{"b": 4.0, "p": 0.0}, {"b": 6.0, "p": 0.0}, {"p": 0.0}])
    net = plain_net()
    lo, _, _, _, adv, ret, r, *_ = ct.collect(net, 1.0, [Conn(env)], 0.9, 0.8)
    v = value(net, env, "b", 0)
    assert r.tolist() == [5.0, 0.0, 0.0, 0.0] and np.array_equal(lo[0], env.lo("b", 0))
    assert adv[0] == pytest.approx(5.0 + 0.9 * v - v, abs=1e-6) and ret[0] == pytest.approx(5.0 + 0.9 * v, abs=1e-6)


def test_collect_gives_samples_only_to_due_vehicles_and_sends_only_their_actions():
    # "c" arrives at observation 1 and is first due at 2: its reward for step 1 belongs to no decision
    env = Script([(["a"], [T]), (["a", "c"], [T, F]), (["a", "c"], [T, T]), (["a", "c"], [F, F])], [{"a": 1.0}, {"a": 1.0, "c": 50.0}, {"a": 2.0, "c": 3.0}])
    lo, _, a, _, _, _, r, *_ = ct.collect(plain_net(), 1.0, [Conn(env)])
    assert [sorted(g) for g in env.got] == [["a"], ["a"], ["a", "c"]]
    assert all(0 <= x < len(be.HEADWAYS_S) for g in env.got for x in g.values())
    assert r.tolist() == [1.0, 1.0, 2.0, 3.0]
    assert np.array_equal(lo, np.array([env.lo("a", 0), env.lo("a", 1), env.lo("a", 2), env.lo("c", 2)]))
    assert env.got[2] == {"a": int(a[2]), "c": int(a[3])}


def test_collect_keeps_environments_apart():
    one = Script([(["a"], [T]), (["a"], [T]), (["a"], [F])], [{"a": 1.0}, {"a": 2.0}], salt=1)
    two = Script([(["a", "b"], [T, T]), (["b"], [T]), (["b"], [F])], [{"a": 10.0, "b": 20.0}, {"b": 30.0}], salt=2)
    lo, _, _, _, _, _, r, logs, *_ = ct.collect(plain_net(), 1.0, [Conn(one), Conn(two)])
    # order: a vehicle that left first, then those there at the end, environment by environment
    assert r.tolist() == [10.0, 1.0, 2.0, 20.0, 30.0] and logs == [{"salt": 1}, {"salt": 2}]
    assert np.array_equal(lo, np.array([two.lo("a", 0), one.lo("a", 0), one.lo("a", 1), two.lo("b", 0), two.lo("b", 1)]))


def test_collect_with_a_cost_critic_returns_costs_and_refuses_an_environment_without_them():
    frames = [(["a", "p"], [T, T]), (["a", "p"], [F, T]), (["a", "p"], [T, T]), (["a", "p"], [F, F])]
    rew = [{"a": 1.0, "p": 0.0}, {"a": 3.0, "p": 0.0}, {"a": 5.0, "p": 0.0}]
    env = Script(frames, rew, [{"a": 0.5, "p": 0.0}, {"a": 1.5, "p": 0.0}, {"a": 4.0, "p": 0.0}])
    net = plain_net(cost=True)
    *_, r, _, advc, retc, c = ct.collect(net, 1.0, [Conn(env)], 0.9, 0.8, 3.0)
    assert r.tolist() == [2.0, 5.0, 0.0, 0.0, 0.0] and c.tolist() == [1.0, 4.0, 0.0, 0.0, 0.0]
    vc = np.array([value(net, env, "a", 0, True), value(net, env, "a", 2, True)], dtype=np.float32) * 3.0
    want = ct.gae(c[:2], vc, float(np.float32(value(net, env, "a", 3, True)) * 3.0), 0.9, 0.8)
    assert advc[:2] == pytest.approx(want, abs=1e-6) and retc[:2] == pytest.approx(want + vc, abs=1e-6)
    with pytest.raises(RuntimeError, match="reward_mode 'lagr'"):
        ct.collect(net, 1.0, [Conn(Script(frames, rew))])


def test_collect_skips_a_step_in_which_no_vehicle_is_due_in_any_environment():
    """V739, the guard of commit f8ce387 (t1116/core): at 07cb891 the empty forward pass raised."""
    env = Script([(["a"], [T]), (["a"], [F]), (["a"], [T]), (["a"], [F])], [{"a": 1.0}, {"a": 3.0}, {"a": 5.0}])
    lo, _, a, _, _, _, r, logs, *_ = ct.collect(plain_net(), 1.0, [Conn(env)])
    assert env.got == [{"a": int(a[0])}, {}, {"a": int(a[1])}] and logs == [{"salt": 0}]
    assert r.tolist() == [2.0, 5.0] # the skipped step's reward stays with the decision before it
    assert np.array_equal(lo, np.array([env.lo("a", 0), env.lo("a", 2)]))
    two = [Script([(["a"], [T]), (["a"], [F]), (["a"], [F])], [{"a": 1.0}, {"a": 1.0}], salt=k) for k in (1, 2)]
    assert ct.collect(plain_net(), 1.0, [Conn(e) for e in two])[6].tolist() == [1.0, 1.0]
    assert [e.got for e in two] == [[{"a": two[0].got[0]["a"]}, {}], [{"a": two[1].got[0]["a"]}, {}]]


def empty_obs(n_local: int) -> tuple:
    return [], np.zeros((0, n_local), np.float32), np.zeros(be.CAV_GLOBAL, np.float32), np.zeros(0, bool)


@pytest.mark.parametrize("cost", [False, True])
def test_a_step_with_no_vehicle_due_gives_empty_actions_and_draws_no_random_number(cost):
    net = plain_net(cost=cost)
    torch.manual_seed(0)
    before = torch.random.get_rng_state()
    out = ct._act(net, 1.0, [empty_obs(be.CAV_LOCAL) for _ in range(3)])
    assert torch.equal(torch.random.get_rng_state(), before)
    assert len(out) == 3 and all(len(x) == 7 and x[0] == [] for x in out)
    assert all(x[1].dtype == np.int64 and x[1].shape == (0,) and all(x[i].shape == (0,) for i in (2, 3, 6)) for x in out)


def test_a_step_with_a_vehicle_due_in_one_environment_is_not_skipped():
    env = Script([(["a", "b"], [T, T])], [])
    env.reset()
    out = ct._act(plain_net(), 1.0, [empty_obs(be.CAV_LOCAL), env.obs()])
    assert out[0][0] == [] and len(out[0][1]) == 0 and out[1][0] == ["a", "b"] and len(out[1][1]) == 2


LOG = [] # (worker, episode index, level) of every stub episode, in starting order
CLOSED = []


class Traffic:
    """Stands in for CavEnv: vehicles come and go, each decides every `hold` steps on its own clock, and a step pays 1 to a
    vehicle whose level is the one its fifth input asked for at its last decision. An episode depends only on its worker and
    index, never on the episode before."""

    def __init__(self, worker: int, n_ep0: int, levels: tuple, stub: dict, reward_mode: str = "v3", base_rule: dict | None = None, **_):
        self.worker, self.n_ep, self.levels, self.p = worker, n_ep0, levels, stub
        self.cost, self.base_rule = reward_mode == "lagr", base_rule
        self.n_local, self.n_act = be.cav_sizes(base_rule=base_rule)

    def reset(self):
        self.q, self.seed = self.levels[self.n_ep % len(self.levels)], 1000 * self.worker + self.n_ep
        LOG.append((self.worker, self.n_ep, self.q))
        self.n_ep += 1
        self.rng = np.random.default_rng(self.seed)
        n, steps = self.p["n"], self.p["steps"]
        self.enter = np.where(self.rng.random(n) < 0.7, 0, self.rng.integers(0, steps, n))
        self.leave = np.where(self.rng.random(n) < 0.7, 10**9, self.enter + 1 + self.rng.integers(0, steps, n))
        self.enter[0], self.leave[0] = 0, 10**9
        self.t, self.asked, self.level, self.want, self.sent = 0, {}, {}, {}, 0
        return self._obs(), {}

    def _obs(self) -> tuple:
        ids = [f"v{i}" for i in range(self.p["n"]) if self.enter[i] <= self.t < self.leave[i]]
        lo = self.rng.uniform(0.0, 1.0, (len(ids), self.n_local)).astype(np.float32)
        due = np.array([v == "v0" or self.t - self.asked.get(v, -10**9) >= self.p["hold"] for v in ids], dtype=bool) # v0 keeps every step non-empty
        for v, d, x in zip(ids, due, lo):
            if d:
                self.asked[v] = self.t
                self.want[v] = 0 if x[4] < 0.5 else self.n_act - 1
        self.ids = ids
        return ids, lo, self.rng.uniform(0.0, 1.0, be.CAV_GLOBAL).astype(np.float32), due

    def step(self, action: dict):
        before = self.ids
        self.level.update(action)
        self.sent += len(action)
        rew = {v: float(self.level.get(v) == self.want.get(v, -1)) for v in before}
        info = {"cost": {v: 0.25 * self.level.get(v, 0) for v in before}} if self.cost else {}
        self.t += 1
        o = self._obs()
        end = self.t >= self.p["steps"]
        if end:
            info["ep"] = {**{k: float(len(k)) for k in ct.EP_KEYS}, "seed": self.seed, "q": self.q, "N": 1000.0 + self.sent, "dist_s": 100.0, "lv": [0] * 12,
                          **({"offset_moves": 3} if self.base_rule else {})}
        return o, rew, False, end, info

    def close(self) -> None:
        CLOSED.append(self.worker)


class Workers:
    """Stands in for the spawn context: every worker is the trainer's own _worker loop on a thread, on its own copy of the pipe end."""

    def __init__(self):
        self.ends, self.threads = [], []

    def Pipe(self) -> tuple:
        a, b = multiprocessing.Pipe()
        self.ends.append(a)
        return a, b

    def Process(self, target, args: tuple, daemon: bool):
        conn = multiprocessing.connection.Connection(os.dup(args[0].fileno()))

        def run():
            try:
                target(conn, args[1])
            except EOFError:
                pass
            finally:
                conn.close()
        t = threading.Thread(target=run, daemon=True)
        self.threads.append(t)
        return types.SimpleNamespace(start=t.start, join=t.join)

    def stop(self) -> None:
        for a in self.ends:
            a.close()
        for t in self.threads:
            t.join(10)


def use_stub(monkeypatch, module, batch: int | None) -> Workers:
    w = Workers()
    monkeypatch.setattr(module, "mp", types.SimpleNamespace(get_context=lambda method: w))
    monkeypatch.setattr(be, "make", lambda **kw: Traffic(**kw))
    if batch:
        monkeypatch.setattr(module, "BATCH", batch)
    return w


@pytest.fixture
def stub(monkeypatch):
    """train on stub environments with minibatches of 64, so that a few hundred samples take gradient steps."""
    LOG.clear()
    CLOSED.clear()
    w = use_stub(monkeypatch, ct, 64)
    yield w
    w.stop()


@pytest.fixture
def stub_full_batch(monkeypatch):
    LOG.clear()
    CLOSED.clear()
    made = []

    def use(module):
        made.append(use_stub(monkeypatch, module, None))
    use(ct)
    yield use
    for w in made:
        w.stop()


SMALL = {"stub": {"n": 30, "steps": 12, "hold": 2}}
LARGE = {"stub": {"n": 170, "steps": 40, "hold": 2}} # about 5,000 samples from 2 environments: one true minibatch


def scalars(d: Path) -> dict:
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
    acc = EventAccumulator(str(d), size_guidance={"scalars": 0})
    acc.Reload()
    return {t: [(e.step, e.value) for e in acc.Scalars(t)] for t in acc.Tags()["scalars"]}


def load(f) -> dict:
    return torch.load(f, map_location="cpu", weights_only=True)


def by_worker() -> dict:
    out = {}
    for w, n_ep, q in LOG:
        out.setdefault(w, []).append((n_ep, q))
    return out


def test_collect_returns_one_sample_per_action_sent():
    envs = [Traffic(worker=w, n_ep0=0, levels=(1.0,), stub=SMALL["stub"]) for w in (3, 4)]
    lo, gl, a, *_ = ct.collect(plain_net(), 1.0, [Conn(e) for e in envs])
    assert len(a) == sum(e.sent for e in envs) > 100 and lo.shape == (len(a), be.CAV_LOCAL) and gl.shape == (len(a), be.CAV_GLOBAL)


def test_train_layout_of_workers_episodes_levels_and_statistics(stub, tmp_path):
    f = ct.train(tmp_path, 1, 3, 2, SMALL, levels=(10.0, 20.0, 30.0))
    # learner 1 with 2 environments: workers 11 and 12; environment i runs its pilot as episode i, update u as episode i + 1 + u
    assert by_worker() == {11: [(0, 10.0), (1, 20.0), (2, 30.0), (3, 10.0)], 12: [(1, 20.0), (2, 30.0), (3, 10.0), (4, 20.0)]}
    assert sorted(CLOSED) == [11, 12]
    S, ck, pilot = scalars(tmp_path / "tb" / "C1"), load(f), json.loads((tmp_path / "C1_pilot.json").read_text())
    assert all([s for s, _ in v] == [0, 1, 2] for v in S.values())
    n = [v for _, v in S["ppo/n"]]
    assert n == [S["ep/e0/N"][u][1] + S["ep/e1/N"][u][1] - 2000.0 for u in range(3)]
    assert [v for _, v in S["ppo/minibatches"]] == [ct.EPOCHS * (int(x) // 64) for x in n] and min(n) >= 64
    assert pilot["seeds"] == [11000, 12001] and float(ck["net"]["n_seen"]) == pilot["n"] + sum(n)
    assert len({v for _, v in S["ppo/scale"]}) == 1 and S["ppo/scale"][0][1] == np.float32(ck["scale"]) and ck["u"] == 3 and ck["episodes"] == 4
    assert [(s, v) for s, v in S["ep/e1/seed"]] == [(0, 12002.0), (1, 12003.0), (2, 12004.0)]


class Stop(Exception):
    pass


def test_the_config_is_on_disk_before_the_first_update(stub, tmp_path, monkeypatch):
    def stop(*a, **k):
        raise Stop
    monkeypatch.setattr(ct, "update", stop)
    with pytest.raises(Stop):
        ct.train(tmp_path, 2, 7, 2, SMALL, gamma=0.933, lam=0.967, levels=(4090.0, 5300.0), net_seed=20261205)
    cfg = json.loads((tmp_path / "C2_config.json").read_text())
    old_keys = {"learner": 2, "updates": 7, "n_envs": 2, "env": {**ct.ENV, **SMALL}, "gamma": 0.933, "lam": 0.967, "levels": [4090.0, 5300.0], "seed": 20261207,
                "inputs": ct.INPUT_NORM, "workers": [13, 14], "lagr": None, "log": "tensorboard"}
    assert {k: cfg[k] for k in old_keys} == old_keys and list(cfg)[:len(old_keys)] == list(old_keys)
    assert cfg["finished"] is False and cfg["small_batch"] is False and cfg["resume"] is None and cfg["prov"] == ct.provenance()
    assert (tmp_path / "C2_pilot.json").exists() and not list(tmp_path.glob("*.pt"))


def test_the_config_is_marked_finished_after_the_last_checkpoint(stub, tmp_path):
    f = ct.train(tmp_path, 0, 1, 2, SMALL)
    cfg = json.loads((tmp_path / "C0_config.json").read_text())
    assert f.exists() and cfg["finished"] is True and cfg["updates"] == 1 and cfg["prov"] == load(f)["prov"]


def test_provenance_names_the_commit_the_libraries_and_the_machine(tmp_path, monkeypatch):
    p = ct.provenance()
    if (ROOT / ".git").exists():
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    else:
        head = (ROOT / "COMMIT").read_text().strip()
    assert p["commit"] == head and len(head) == 40
    assert (p["torch"], p["numpy"], p["host"]) == (str(torch.__version__), str(np.__version__), socket.gethostname())
    assert set(p) == {"commit", "clean", "torch", "numpy", "python", "host", "cpu"}
    assert all(type(v) in (str, bool, type(None)) for v in p.values()) # a TorchVersion would not load with weights_only
    (tmp_path / "deployed").mkdir()
    (tmp_path / "deployed" / "COMMIT").write_text("0123abcd\n")
    assert ct.provenance(tmp_path / "deployed") | {"commit": None, "clean": True} == p | {"commit": None, "clean": True}
    assert (ct.provenance(tmp_path / "deployed")["commit"], ct.provenance(tmp_path / "deployed")["clean"]) == ("0123abcd", None)
    (tmp_path / "bare").mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    with pytest.raises(RuntimeError, match="commit .* is unknown"):
        ct.provenance(tmp_path / "bare")


def test_checkpoints_carry_provenance_and_old_and_new_files_load_in_every_loader(stub, tmp_path):
    f = ct.train(tmp_path / "run", 0, 2, 2, SMALL)
    ck = load(f)
    assert list(ck)[:5] == ["net", "scale", "u", "n_local", "n_act"] and (ck["u"], ck["n_local"], ck["n_act"]) == (2, be.CAV_LOCAL, len(be.HEADWAYS_S))
    assert ck["prov"] == ct.provenance() and set(ct.RESUME_KEYS) <= set(ck) and type(ck["scale"]) is float
    old = tmp_path / "old.pt" # the keys the trainer wrote at 07cb891
    torch.save({k: ck[k] for k in ("net", "scale", "u", "n_local", "n_act")}, old)
    older = tmp_path / "older.pt" # before V388: no input statistics, no sizes
    torch.save({"net": {k: v for k, v in ck["net"].items() if k not in ct.NORM_KEYS}, "scale": ck["scale"], "u": 2}, older)
    r = np.random.default_rng(3)
    lo, gl = r.uniform(0.0, 1.0, (50, be.CAV_LOCAL)).astype(np.float32), r.uniform(0.0, 1.0, be.CAV_GLOBAL).astype(np.float32)
    o = ([f"v{i}" for i in range(50)], lo, gl, np.ones(50, dtype=bool))
    acts = [ct.Greedy(str(p))(o) for p in (f, old)]
    assert acts[0] == acts[1] and len(acts[0]) == 50 and len(set(acts[0].values())) > 1
    assert ct.Greedy(str(older)).net.n_seen.item() == 0.0 and len(ct.Greedy(str(older))(o)) == 50
    assert [ct.act_env(str(p)) for p in (f, old, older)] == [{}, {}, {}]
    assert ct.TailMean([str(f), str(old)])(o) == acts[0]
    for p in (f, old): # what the fingerprint and the identity check read
        x = torch.load(p, map_location="cpu")
        assert same_weights(x["net"], ck["net"]) and x["scale"] == ck["scale"]


def test_candidate_checkpoints_keep_the_keys_their_checks_read(stub, tmp_path):
    rule = {"x_from": 100.0, "level": 1}
    res = load(ct.train(tmp_path / "res", 0, 1, 2, {**SMALL, "base_rule": rule}))
    assert res["act_env"] == {"base_rule": rule} and (res["n_local"], res["n_act"]) == (be.CAV_LOCAL + 1, 3)
    assert ct.act_env(str(tmp_path / "res" / "C0_final.pt")) == {"base_rule": rule}
    lagr = load(ct.train(tmp_path / "lagr", 0, 1, 2, {**SMALL, "reward_mode": "lagr"}, levels=(10.0, 20.0), lagr={"ref": {"10.0": 900.0, "20.0": 900.0}}))
    assert "critic_c.0.weight" in lagr["net"] and lagr["lambda"] == 1.0 and lagr["scale_c"] > 0.0
    S = scalars(tmp_path / "lagr" / "tb" / "C0")
    assert S["lagr/lambda"] == [(0, 1.0)] and S["cost/per_decision"][0][1] > 0.0


def test_a_resumed_run_ends_exactly_where_the_uninterrupted_run_ends(stub, tmp_path, capsys):
    whole = load(ct.train(tmp_path / "whole", 0, 4, 2, SMALL))
    seen_whole = by_worker()
    LOG.clear()
    first = ct.train(tmp_path / "first", 0, 2, 2, SMALL)
    LOG.clear()
    rest = load(ct.train(tmp_path / "rest", 0, 4, 2, SMALL, resume=str(first)))
    assert same_weights(whole["net"], rest["net"]) and whole["scale"] == rest["scale"] and (whole["u"], rest["u"]) == (4, 4)
    assert all(torch.equal(whole["opt"]["state"][i][k], rest["opt"]["state"][i][k]) for i in whole["opt"]["state"] for k in whole["opt"]["state"][i])
    assert whole["rng"] == rest["rng"] and torch.equal(whole["torch_rng"], rest["torch_rng"]) and whole["episodes"] == rest["episodes"] == 5
    # the second leg runs the uninterrupted run's last two episodes of each environment, not its first two again
    assert by_worker() == {w: eps[-2:] for w, eps in seen_whole.items()} == {9: [(3, 4090.0), (4, 4600.0)], 10: [(4, 4600.0), (5, 5300.0)]}
    S = scalars(tmp_path / "rest" / "tb" / "C0")
    assert all([s for s, _ in v] == [2, 3] for v in S.values())
    cfg = json.loads((tmp_path / "rest" / "C0_config.json").read_text())
    assert cfg["resume"] == {"file": str(first), "u": 2, "lacks": [], "prov": ct.provenance()} and cfg["finished"] is True
    assert not (tmp_path / "rest" / "C0_pilot.json").exists() and "WARNING" not in capsys.readouterr().err


def test_resume_from_a_checkpoint_of_the_old_trainer_restores_weights_and_scale_only_and_says_so(stub, tmp_path, capsys):
    ck = load(ct.train(tmp_path / "first", 0, 2, 2, SMALL))
    old = tmp_path / "old.pt"
    torch.save({k: ck[k] for k in ("net", "scale", "u", "n_local", "n_act")}, old)
    LOG.clear()
    capsys.readouterr()
    rest = load(ct.train(tmp_path / "rest", 0, 2, 2, SMALL, resume=str(old)))
    err = capsys.readouterr().err
    assert "WARNING" in err and "lacks ['opt', 'rng', 'torch_rng', 'episodes', 'run']" in err and "first training seed" in err
    assert by_worker() == {9: [(0, 4090.0), (1, 4600.0)], 10: [(1, 4600.0), (2, 5300.0)]} # as at 07cb891: from the first seeds, no pilot
    assert rest["u"] == 2 and rest["scale"] == ck["scale"] and float(rest["net"]["n_seen"]) > float(ck["net"]["n_seen"])
    assert all([s for s, _ in v] == [0, 1] for v in scalars(tmp_path / "rest" / "tb" / "C0").values())
    cfg = json.loads((tmp_path / "rest" / "C0_config.json").read_text())
    assert cfg["resume"] == {"file": str(old), "u": 2, "lacks": ["opt", "rng", "torch_rng", "episodes", "run"], "prov": None}


def test_resume_refuses_other_settings_and_a_run_that_is_already_there(stub, tmp_path):
    first = str(ct.train(tmp_path / "first", 0, 2, 2, SMALL))
    LOG.clear()
    with pytest.raises(ValueError, match=r"other settings: \['n_envs', 'workers'\]"):
        ct.train(tmp_path / "a", 0, 4, 3, SMALL, resume=first)
    with pytest.raises(ValueError, match=r"other settings: \['gamma'\]"):
        ct.train(tmp_path / "b", 0, 4, 2, SMALL, resume=first, gamma=0.5)
    with pytest.raises(ValueError, match="is at update 2: --updates is the total"):
        ct.train(tmp_path / "c", 0, 2, 2, SMALL, resume=first)
    assert LOG == [] and not any((tmp_path / x / "C0_config.json").exists() for x in "abc") # refused before any environment started


def test_train_refuses_updates_without_a_gradient_step_unless_asked(stub_full_batch, tmp_path, capsys):
    with pytest.raises(ValueError, match="fewer than one minibatch of 4096: no gradient step"):
        ct.train(tmp_path / "refused", 0, 2, 2, SMALL)
    assert json.loads((tmp_path / "refused" / "C0_config.json").read_text())["finished"] is False
    capsys.readouterr()
    f = ct.train(tmp_path / "asked", 0, 2, 2, SMALL, small_batch=True)
    assert capsys.readouterr().err.count("WARNING") == 2
    S, ck = scalars(tmp_path / "asked" / "tb" / "C0"), load(f)
    assert S["ppo/minibatches"] == [(0, 0.0), (1, 0.0)] and all(0 < v < 4096 for _, v in S["ppo/n"])
    torch.manual_seed(20261103)
    first = ct.Net().state_dict()
    assert all(torch.equal(first[k], ck["net"][k]) for k in first if k not in ct.NORM_KEYS) and float(ck["net"]["n_seen"]) > 0.0
    assert ck["run"]["small_batch"] is True and json.loads((tmp_path / "asked" / "C0_config.json").read_text())["small_batch"] is True


def test_training_on_the_stub_raises_its_reward(stub, tmp_path, monkeypatch):
    monkeypatch.setattr(ct, "BATCH", 256)
    ct.train(tmp_path, 0, 30, 2, {"stub": {"n": 60, "steps": 20, "hold": 2}})
    r = [v for _, v in scalars(tmp_path / "tb" / "C0")["ppo/reward_per_decision"]]
    assert r[0] < 0.4 and np.mean(r[-3:]) > 0.8 # two of four levels are ever right, so an untrained policy earns about 0.25


def test_command_line_defaults_and_the_small_batch_switch(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(ct, "train", lambda *a: got.append(a))
    assert ct.main(["train", "--out", str(tmp_path)]) == 0 and ct.main(["train", "--out", str(tmp_path), "--allow-small-batch", "--resume", "x.pt"]) == 0
    assert got[0] == (tmp_path, 0, 250, 3, {}, None, 0.8, 0.9, (4090.0, 4600.0, 5300.0), 20261103, None, False)
    assert got[1][5] == "x.pt" and got[1][-1] is True


@pytest.fixture
def old_trainer(tmp_path):
    """The trainer module as at 07cb891, from git."""
    f = tmp_path / "train_per_cav_07cb891.py"
    f.write_text(old_source())
    spec = importlib.util.spec_from_file_location("train_per_cav_07cb891", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("kind", ["v3", "res", "lagr"])
def test_training_equals_07cb891_bit_for_bit_on_the_stub(kind, old_trainer, stub_full_batch, tmp_path):
    stub_full_batch(old_trainer)
    env = {**LARGE, **{"v3": {}, "res": {"base_rule": {"x_from": 100.0, "level": 1}}, "lagr": {"reward_mode": "lagr"}}[kind]}
    levels = (4090.0, 5300.0)
    args = (0, 3, 2, env, None, 0.933, 0.967, levels, 20261205, {"ref": {str(q): 900.0 for q in levels}} if kind == "lagr" else None)
    old, new = load(old_trainer.train(tmp_path / "old", *args)), load(ct.train(tmp_path / "new", *args))
    assert all(len(eps) == 8 and eps[:4] == eps[4:] for eps in by_worker().values()) # both trainers ran the same episodes
    assert list(new)[:len(old)] == list(old) and same_weights(old["net"], new["net"])
    assert all(old[k] == new[k] for k in old if k != "net")
    assert (tmp_path / "old" / "C0_pilot.json").read_text() == (tmp_path / "new" / "C0_pilot.json").read_text()
    c_old, c_new = (json.loads((tmp_path / x / "C0_config.json").read_text()) for x in ("old", "new"))
    assert {k: c_new[k] for k in c_old} == c_old
    S_old, S_new = scalars(tmp_path / "old" / "tb" / "C0"), scalars(tmp_path / "new" / "tb" / "C0")
    assert set(S_new) - set(S_old) == {"ppo/minibatches"} and all(S_old[t] == S_new[t] for t in S_old if t != "ppo/wall_s")
    assert all(v >= 4096 for _, v in S_new["ppo/n"]) and all(v >= ct.EPOCHS for _, v in S_new["ppo/minibatches"])


def test_batches_without_an_empty_step_equal_07cb891_bit_for_bit(old_trainer, monkeypatch):
    """V739: the guard, the option order and the tags change nothing where every step has a vehicle due. Rollout, actions, log-probs,
    advantages, returns, the generator after the rollout and the update that follows are those of 07cb891."""
    due = []
    act = ct._act
    monkeypatch.setattr(ct, "_act", lambda net, scale, obs, *a: (due.append(sum(int(o[3].sum()) for o in obs)), act(net, scale, obs, *a))[1])
    for cost in (False, True):
        got = {}
        for m in (old_trainer, ct):
            envs = [Traffic(worker=w, n_ep0=0, levels=(1.0,), stub=LARGE["stub"], reward_mode="lagr" if cost else "v3") for w in (3, 4)]
            torch.manual_seed(7)
            net = m.Net(cost=cost)
            batch = m.collect(net, 2.0, [Conn(e) for e in envs], 0.933, 0.967, 3.0)
            state = torch.random.get_rng_state()
            net.observe(batch[0], batch[1])
            opt = torch.optim.Adam(net.parameters(), lr=m.LR, eps=1e-5)
            st = m.update(net, opt, batch, 2.0, np.random.default_rng(5), 0.5, 3.0)
            got[m] = (batch, state, net.state_dict(), {k: v for k, v in st.items() if k != "minibatches"})
        (b0, s0, w0, st0), (b1, s1, w1, st1) = got[old_trainer], got[ct]
        assert len(b0[2]) >= ct.BATCH and all(np.array_equal(x, y) and x.dtype == y.dtype for x, y in zip(b0, b1) if isinstance(x, np.ndarray))
        assert b0[7] == b1[7] and [x is None for x in b0] == [x is None for x in b1]
        assert torch.equal(s0, s1) and same_weights(w0, w1) and st0 == st1
    assert due and min(due) > 0 # the comparison covers no empty step: there the old trainer raises


def test_the_stub_trainings_compared_with_07cb891_hold_no_empty_step(stub_full_batch, tmp_path, monkeypatch):
    """The training of test_training_equals_07cb891_bit_for_bit_on_the_stub (kind v3): a pilot and 3 updates of 40 steps each."""
    due = []
    act = ct._act
    monkeypatch.setattr(ct, "_act", lambda net, scale, obs, *a: (due.append(sum(int(o[3].sum()) for o in obs)), act(net, scale, obs, *a))[1])
    ct.train(tmp_path, 0, 3, 2, LARGE, None, 0.933, 0.967, (4090.0, 5300.0), 20261205)
    assert len(due) == 4 * LARGE["stub"]["steps"] and min(due) > 0


def made_with(monkeypatch) -> list:
    made = []
    monkeypatch.setattr(be, "make", lambda **kw: (made.append(kw), Traffic(**kw))[1])
    return made


def test_a_share_passed_in_the_environment_options_reaches_the_workers(stub, tmp_path, monkeypatch):
    """V739: at 07cb891 the options were {**ENV, **env_kw, "share": 0.5}, so a passed share was replaced by 0.5 without a message."""
    made = made_with(monkeypatch)
    ct.train(tmp_path / "a", 0, 1, 2, {**SMALL, "share": 0.25})
    assert [kw["share"] for kw in made] == [0.25, 0.25]
    assert json.loads((tmp_path / "a" / "C0_config.json").read_text())["env"]["share"] == 0.25
    made.clear()
    ct.train(tmp_path / "b", 0, 1, 2, SMALL)
    assert [kw["share"] for kw in made] == [0.5, 0.5]
    assert "share" not in json.loads((tmp_path / "b" / "C0_config.json").read_text())["env"]


def test_without_a_passed_share_the_workers_get_the_options_of_07cb891(old_trainer, stub_full_batch, tmp_path, monkeypatch):
    stub_full_batch(old_trainer)
    made = made_with(monkeypatch)
    env = {**SMALL, "w_flow": 0.4, "hold": 10.0}
    for m, d in ((old_trainer, "old"), (ct, "new")):
        m.train(tmp_path / d, 1, 1, 2, env, None, 0.933, 0.967, (4090.0, 5300.0), 20261205, None, *([True] if m is ct else []))
    old, new = ([{k: v for k, v in kw.items() if k != "run_dir"} for kw in made[i:i + 2]] for i in (0, 2))
    assert old == new and len(old) == 2 and old[0]["share"] == 0.5 and old[0]["w_flow"] == 0.4


class Tags:
    def __init__(self):
        self.put = {}

    def add_scalar(self, tag: str, x, u: int) -> None:
        self.put[tag] = float(x)

    def flush(self) -> None:
        pass


def test_the_share_and_the_comfort_sums_are_logged_when_the_episode_has_them():
    ep = {**{k: 1.0 for k in ct.EP_KEYS}, "q": 4600.0, "N": 10.0, "dist_s": 5.0, "lv": [0] * 3}
    st = {k: 0.0 for k in ("entropy", "value_loss", "kl", "clipfrac", "ev", "n")}
    batch = (None,) * 6 + (np.ones(4, np.float32), [ep, {**ep, "share": 0.25, "r_emerg": -2.0, "r_jerk": -3.0, "r_safe": -4.0}])
    w = Tags()
    ct.tb_scalars(w, 0, st, batch, 1.0, 0.0, None, None, None)
    new = ("share", "r_emerg", "r_jerk", "r_safe")
    assert not [t for t in w.put if t.startswith("ep/e0/") and t.split("/")[-1] in new]
    assert {t.split("/")[-1]: w.put[t] for t in w.put if t.startswith("ep/e1/") and t.split("/")[-1] in new} == {"share": 0.25, "r_emerg": -2.0, "r_jerk": -3.0, "r_safe": -4.0}
    assert {t.removeprefix("ep/e1/") for t in w.put if t.startswith("ep/e1/")} - set(new) == {t.removeprefix("ep/e0/") for t in w.put if t.startswith("ep/e0/")}


def test_the_trainer_holds_every_line_the_benchmark_trainer_added_to_07cb891():
    """V739: the three differences found as N1 (the empty-step guard, the option order, four tags; 9 lines) are here, comments aside."""
    def lines(ref: str) -> list:
        try:
            r = subprocess.run(["git", "-C", str(ROOT), "show", f"{ref}:v5b2/freeway/train_per_cav.py"], capture_output=True, text=True)
        except FileNotFoundError:
            pytest.skip("git is not installed")
        if r.returncode:
            pytest.skip(f"{ref} is not in this copy")
        return r.stdout.splitlines()
    code = lambda x: x.split(" #")[0].rstrip().replace("NEP0 + i + episodes", "NEP0 + i") # the resume's episode offset is this branch's
    here = {code(x) for x in (ROOT / "v5b2/freeway/train_per_cav.py").read_text().splitlines()}
    old = lines(BASE)
    added = [x for x in lines(BENCHMARK) if x not in old]
    assert len(added) == 9 and all(code(x) in here for x in added)
    assert not [x for x in old if x not in lines(BENCHMARK) and "share" not in x] # and the benchmark's trainer dropped only the old option order


def test_resume_from_an_old_checkpoint_equals_07cb891_bit_for_bit(old_trainer, stub_full_batch, tmp_path):
    stub_full_batch(old_trainer)
    args = (0, 2, 2, LARGE)
    first = old_trainer.train(tmp_path / "first", *args)
    old, new = load(old_trainer.train(tmp_path / "old", *args, str(first))), load(ct.train(tmp_path / "new", *args, str(first)))
    assert same_weights(old["net"], new["net"]) and all(old[k] == new[k] for k in old if k != "net")
    assert not same_weights(old["net"], load(first)["net"])


@SIM
def test_on_the_real_environment_an_update_takes_gradient_steps_and_a_resume_goes_on(tmp_path):
    """9 episodes of 420 simulated seconds on the trainer's smoke seed: 3 environments run a pilot and one update, then one more
    update after a resume."""
    env, levels = {"hold": 10.0, "episode": 300.0, "warm": 120.0, "seeds": [7_419_899]}, (4600.0, 5300.0)
    first = ct.train(tmp_path / "first", 0, 1, 3, env, levels=levels)
    a, b = load(first), load(ct.train(tmp_path / "rest", 0, 2, 3, env, levels=levels, resume=str(first)))
    S1, S2 = scalars(tmp_path / "first" / "tb" / "C0"), scalars(tmp_path / "rest" / "tb" / "C0")
    assert S1["ppo/n"][0][1] >= ct.BATCH and S1["ppo/minibatches"][0][1] >= ct.EPOCHS
    assert [s for s, _ in S2["ppo/n"]] == [1] and S2["ppo/n"][0][1] >= ct.BATCH and S2["ppo/minibatches"][0][1] >= ct.EPOCHS
    # environment i runs update u as its episode i + 1 + u, and the level follows that index across the resume
    assert [S1[f"ep/e{i}/q"][0][1] for i in range(3)] == [levels[(i + 1) % 2] for i in range(3)]
    assert [S2[f"ep/e{i}/q"][0][1] for i in range(3)] == [levels[(i + 2) % 2] for i in range(3)]
    torch.manual_seed(20261103)
    start = ct.Net().state_dict()
    moved = [k for k in start if k.startswith(("actor.", "critic."))]
    assert all(not torch.equal(start[k], a["net"][k]) for k in moved) and all(not torch.equal(a["net"][k], b["net"][k]) for k in moved)
    assert (a["u"], a["episodes"], b["u"], b["episodes"]) == (1, 2, 2, 3) and a["prov"] == ct.provenance()
    assert len(ct.Greedy(str(first)).net.state_dict()) == len(a["net"])


@SIM
@SIM_NEW
def test_on_the_real_environment_a_passed_share_is_the_share_the_episodes_run_at(tmp_path):
    """V739, 4 episodes of 420 simulated seconds on the trainer's smoke seed: a pilot and one update without a gradient step, at the
    default share and at 0.25. Fewer equipped vehicles decide at the lower share."""
    env = {"hold": 10.0, "episode": 300.0, "warm": 120.0, "seeds": [7_419_899]}
    S = {}
    for name, kw in (("default", env), ("quarter", {**env, "share": 0.25})):
        ct.train(tmp_path / name, 0, 1, 1, kw, levels=(4600.0,), small_batch=True)
        S[name] = scalars(tmp_path / name / "tb" / "C0")
    assert S["default"]["ep/e0/share"][0][1] == 0.5 and S["quarter"]["ep/e0/share"][0][1] == 0.25
    assert 0 < S["quarter"]["ppo/n"][0][1] < 0.75 * S["default"]["ppo/n"][0][1]
