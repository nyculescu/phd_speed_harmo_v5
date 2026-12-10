"""The merge-coordinator trainer without a simulation: which configurations train and what a run records (audit 2026-11-26: E7, F13)."""
import json

import gymnasium as gym
import numpy as np
import pytest

from v5b2.freeway import train_merge_coordinator as bt, train_per_cav as ct

# nep0, steps, gamma, norm as at 07cb891
TRAINING = {1: (0, 3072, 0.99, False), 2: (200, 304, 0.95, True), 3: (0, 304, 0.95, True), 6: (0, 304, 0.95, True), 7: (0, 304, 0.95, True), 8: (0, 304, 0.95, True)}


class Stop(Exception):
    pass


class Tiny(gym.Env):
    """Stands in for the SUMO environments: random observations, episodes of 20 steps, a fault at a chosen step."""

    def __init__(self, fail_at: int | None = None):
        self.observation_space = gym.spaces.Box(0.0, 1.0, shape=(4,), dtype=np.float32)
        self.action_space = gym.spaces.Discrete(3)
        self.fail_at, self.n = fail_at, 0

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.t = 0
        return self.observation_space.sample(), {}

    def step(self, action):
        self.t += 1
        self.n += 1
        if self.fail_at is not None and self.n >= self.fail_at:
            raise Stop
        return self.observation_space.sample(), 1.0, False, self.t >= 20, {}


@pytest.fixture
def made(monkeypatch):
    """Every environment the trainer asks for, as (worker, options, fault step); set made.fail_at before training."""
    import stable_baselines3.common.vec_env as ve
    asked = []

    def make_env(worker, run_dir, share, levels, kw):
        asked.append((worker, kw))
        return lambda: Tiny(make_env.fail_at)
    make_env.fail_at, make_env.asked = None, asked
    monkeypatch.setattr(bt, "make_env", make_env)
    monkeypatch.setattr(ve, "SubprocVecEnv", lambda fns, start_method=None: ve.DummyVecEnv(fns))
    return make_env


@pytest.mark.parametrize("cfg", [4, 5])
def test_evaluation_only_configurations_are_refused_for_training(cfg, made, tmp_path):
    with pytest.raises(ValueError, match=rf"CFG\[{cfg}\] only defines an evaluation environment.*\['nep0', 'steps', 'gamma', 'norm'\].*\[1, 2, 3, 6, 7, 8\]"):
        bt.train(tmp_path / "x", 0, 1, 2, bt.SHARE, bt.LEVELS, cfg=cfg)
    with pytest.raises(ValueError, match="only defines an evaluation environment"):
        bt.main(["train", "--out", str(tmp_path / "x"), "--cfg", str(cfg)])
    assert made.asked == [] and not (tmp_path / "x").exists()


def test_an_undefined_configuration_is_refused(made, tmp_path):
    with pytest.raises(ValueError, match=r"CFG\[9\] is not defined"):
        bt.train(tmp_path / "x", 0, 1, 2, bt.SHARE, bt.LEVELS, cfg=9)
    with pytest.raises(ValueError, match=r"CFG\[9\] is not defined"):
        bt.main(["train", "--out", str(tmp_path / "x"), "--cfg", "9"])
    assert made.asked == [] and not (tmp_path / "x").exists()


def test_training_and_evaluation_configurations_are_those_of_07cb891():
    assert {k: tuple(bt.train_cfg(k)[x] for x in bt.TRAIN_KEYS) for k in TRAINING} == TRAINING
    assert [k for k in bt.CFG if all(x in bt.CFG[k] for x in bt.TRAIN_KEYS)] == sorted(TRAINING)
    # the headway and v2v phases evaluate with 4 and 5
    assert bt.CFG[4] == {"env": {"shared": True, "decision": 10.0}, "first_val": 60} and bt.CFG[5] == {"env": {"shared": True, "decision": 10.0}, "first_val": 80}


def test_the_config_is_on_disk_before_training_and_marked_finished_after(made, tmp_path):
    made.fail_at = 5
    with pytest.raises(Stop):
        bt.train(tmp_path / "stopped", 1, 1, 2, bt.SHARE, bt.LEVELS, cfg=2)
    cfg = json.loads((tmp_path / "stopped" / "L1_config.json").read_text())
    old_keys = {"learner": 1, "updates": 1, "n_envs": 2, "n_steps": 152, "share": bt.SHARE, "levels": list(bt.LEVELS), "workers": [2, 3], "seed": 20261103}
    assert {k: cfg[k] for k in old_keys} == old_keys and list(cfg)[:len(old_keys)] == list(old_keys)
    assert cfg["cfg"] == 2 and cfg["finished"] is False and cfg["prov"] == ct.provenance()
    assert made.asked == [(2, {"shared": True, "decision": 10.0, "n_ep0": 200}), (3, {"shared": True, "decision": 10.0, "n_ep0": 200})]
    made.fail_at = None
    f = bt.train(tmp_path / "whole", 1, 1, 2, bt.SHARE, bt.LEVELS, cfg=2)
    done = json.loads((tmp_path / "whole" / "L1_config.json").read_text())
    assert f.with_suffix(".zip").exists() and done == {**cfg, "finished": True}
