"""B DRL training on m32 (V263, V265): PPO on the merge coordinator, CPU, L learners × E envs ≤ 27 workers.

Usage: python -m v5b2.freeway.train_merge_coordinator smoke --out DIR
       python -m v5b2.freeway.train_merge_coordinator train --out DIR --learner 0 [--updates 500] [--n-envs 8]
       python -m v5b2.freeway.train_merge_coordinator eval --out DIR --model FILE [--seeds 20] [--workers 24]
       python -m v5b2.freeway.train_merge_coordinator sweep --out DIR [--seeds 20] [--workers 24]
       python -m v5b2.freeway.train_merge_coordinator headway --out DIR [--seeds 20] [--workers 27]
       python -m v5b2.freeway.train_merge_coordinator v2v --out DIR [--seeds 20] [--workers 27]
       python -m v5b2.freeway.train_merge_coordinator zones --out DIR [--seeds 20] [--workers 27]
       python -m v5b2.freeway.train_merge_coordinator matrix --out DIR --spec FILE [--workers 9]     (per-seed rows, resumes)
       --cfg 2 or 3 on train, eval or sweep selects a later agent (CFG); 4 and 5 are evaluation environments and cannot be trained
Validation and evaluation here are exploratory: a claim needs its own pre-registered evaluation on fresh seeds (V263).
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

SHARE = 0.5
LEVELS = (4090.0, 4300.0, 4600.0)
VAL_SEEDS = list(range(7_419_800, 7_419_900))
N_STEPS_TOTAL = 3072
CFG = {1: {"env": {}, "nep0": 0, "first_val": 0, "steps": N_STEPS_TOTAL, "gamma": 0.99, "norm": False},
       2: {"env": {"shared": True, "decision": 10.0}, "nep0": 200, "first_val": 20, "steps": 304, "gamma": 0.95, "norm": True},
       3: {"env": {"shared": True, "decision": 10.0, "reward": "efficiency"}, "nep0": 0, "first_val": 40, "steps": 304,
           "gamma": 0.95, "norm": True},
       4: {"env": {"shared": True, "decision": 10.0}, "first_val": 60},
       5: {"env": {"shared": True, "decision": 10.0}, "first_val": 80},
       6: {"env": {"zones": True, "decision": 10.0}, "nep0": 0, "steps": 304, "gamma": 0.95, "norm": True,
           "levels": (4090.0, 4600.0, 5300.0), "seeds": list(range(7_419_910, 7_419_930))},
       # V283: trained with the delay. Change cost 0.1 per decision: a useful change held for one 60-s hold earns more.
       7: {"env": {"zones": True, "decision": 10.0, "alks_asl": 0.5, "w_change": 0.1, "ref_delay": True}, "nep0": 0, "steps": 304, "gamma": 0.95, "norm": True,
           "levels": (4090.0, 4600.0, 5300.0), "seeds": list(range(7_419_930, 7_419_950))},
       # V302: as 7, with C's shared reward, so B and C differ only in the actuator.
       8: {"env": {"zones": True, "decision": 10.0, "alks_asl": 0.5, "w_change": 0.1, "ref_delay": True, "shared_reward": True}, "nep0": 0, "steps": 304,
           "gamma": 0.95, "norm": True, "levels": (4090.0, 4600.0, 5300.0), "seeds": list(range(7_419_650, 7_419_670))}}
TRAIN_KEYS = ("nep0", "steps", "gamma", "norm")
HEADWAYS = (1.2, 1.0, 0.8)
HEADWAY_LEVELS = (4090.0, 4300.0, 4600.0, 5300.0)
V2V_ASLS = (None, 0.5)
# Tuned fixed opponents for the zone agent: the same index everywhere, or a short headway in one zone only.
ZONE_ARMS = [(i, i, i) for i in (1, 2, 3)] + [tuple(i if z == k else 0 for z in range(3)) for k in range(3) for i in (1, 2, 3)]


def make_env(worker: int, run_dir: str, share: float, levels: tuple, kw: dict):
    def _f():
        from v5b2.freeway.environments import make
        return make(share=share, levels=levels, worker=worker, run_dir=run_dir, **kw)
    return _f


def train_cfg(cfg: int) -> dict:
    """The configuration to train with. 4 and 5 only define the environments of the headway and v2v evaluations (audit 2026-11-26, E7)."""
    if cfg not in CFG:
        raise ValueError(f"CFG[{cfg}] is not defined: {sorted(CFG)}")
    lacks = [k for k in TRAIN_KEYS if k not in CFG[cfg]]
    if lacks:
        raise ValueError(f"CFG[{cfg}] only defines an evaluation environment (it lacks {lacks}): train with one of {[k for k in CFG if all(x in CFG[k] for x in TRAIN_KEYS)]}")
    return CFG[cfg]


def train(out: Path, learner: int, updates: int, n_envs: int, share: float, levels: tuple, stem: str = "", cfg: int = 1) -> Path:
    c = train_cfg(cfg)
    import torch
    from stable_baselines3 import PPO
    from stable_baselines3.common.callbacks import BaseCallback
    from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor, VecNormalize
    from v5b2.freeway.train_per_cav import provenance
    torch.set_num_threads(1)
    name = f"L{learner}{stem}"
    workers = [learner * n_envs + i for i in range(n_envs)]
    if max(workers) > 23:
        raise ValueError("worker ids above 23 leave the training seeds")
    n_steps = c["steps"] // n_envs
    total = n_steps * n_envs
    record = {"learner": learner, "updates": updates, "n_envs": n_envs, "n_steps": n_steps, "share": share, "levels": levels, "workers": workers,
              "seed": 20261102 + learner, "cfg": cfg, "prov": provenance()}
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}_config.json").write_text(json.dumps({**record, "finished": False})) # before the first step: a run that stops early still says what it was
    kw = {**c["env"], "n_ep0": c["nep0"]}
    env = VecMonitor(SubprocVecEnv([make_env(w, str(out / "rd"), share, levels, kw) for w in workers], start_method="spawn"))
    gamma = c["gamma"]
    if c["norm"]:
        env = VecNormalize(env, norm_obs=False, norm_reward=True, gamma=gamma)
    model = PPO("MlpPolicy", env, n_steps=n_steps, batch_size=total // 4, n_epochs=10, learning_rate=3e-4, gamma=gamma,
                gae_lambda=0.95, ent_coef=0.01, clip_range=0.2, device="cpu", seed=20261102 + learner, verbose=0)
    log = (out / f"{name}_episodes.jsonl").open("a")

    class Cb(BaseCallback):
        def __init__(self):
            super().__init__()
            self.t0 = time.time()

        def _on_step(self) -> bool:
            for i in self.locals["infos"]:
                if "ep" in i:
                    log.write(json.dumps({**i["ep"], "ret": float(i["episode"]["r"]) if "episode" in i else None,
                                          "ts": self.num_timesteps, "wall": round(time.time() - self.t0, 1)}) + "\n")
                    log.flush()
            if self.num_timesteps % (50 * total) < n_envs:
                self.model.save(out / f"{name}_ts{self.num_timesteps}")
            return True
    model.learn(total_timesteps=updates * n_steps * n_envs, callback=Cb(), progress_bar=False)
    f = out / f"{name}_final"
    model.save(f)
    (out / f"{name}_config.json").write_text(json.dumps({**record, "finished": True}))
    env.close()
    log.close()
    return f


def _eval_one(a: tuple) -> dict:
    model_path, share, q, seed, run_dir, kw, is_arm = a
    import torch
    from stable_baselines3 import PPO
    from v5b2.freeway import environments as be
    torch.set_num_threads(1)
    model = PPO.load(model_path, device="cpu") if isinstance(model_path, str) else None
    rule = None
    if isinstance(model_path, dict):
        if "pt" in model_path:
            from v5b2.freeway.train_per_cav import Greedy
            rule = Greedy(model_path["pt"])
        elif "cav_rule" in model_path:
            rule = be.CavRule(model_path["cav_rule"], model_path.get("lane", 0))
        else:
            rule = be.ZoneRule(**model_path)
    env = be.make(share=share, levels=(q,), run_dir=run_dir, seeds=[seed], report_net=True, **kw)
    o, _ = env.reset()
    arm = model_path if isinstance(model_path, int) else 0
    if kw.get("zones"):
        fixed = np.array(model_path if isinstance(model_path, tuple) else (0,) * be.N_ZONES)
    else:
        fixed = arm if kw.get("shared") else np.full(be.K, arm, int)
    while True:
        act = model.predict(o, deterministic=True)[0] if model is not None else rule(o) if rule else fixed
        o, r, _, tr, inf = env.step(act)
        if tr:
            break
    env.close()
    return {"policy": is_arm, **{k: v for k, v in inf["ep"].items()}}


def evaluate(out: Path, model: str, n_seeds: int, workers: int, share: float, levels: tuple, cfg: int = 1, arm_kw: dict | None = None) -> dict:
    seeds = CFG[cfg]["seeds"][:n_seeds] if "seeds" in CFG[cfg] else VAL_SEEDS[CFG[cfg]["first_val"]:CFG[cfg]["first_val"] + n_seeds]
    kw = CFG[cfg]["env"]
    jobs = [j for q in levels for s in seeds for j in ((model, share, q, s, str(out / "rd"), {**kw, **(arm_kw or {})}, True),
                                                       (None, share, q, s, str(out / "rd"), kw, False))]
    ctx = mp.get_context("spawn")
    with ProcessPoolExecutor(workers, mp_context=ctx, max_tasks_per_child=1) as ex:
        rows = list(ex.map(_eval_one, jobs))
    rep = {"model": model, "n": n_seeds}
    for q in levels:
        pol = {r["seed"]: r for r in rows if r["q"] == q and r["policy"]}
        nc = {r["seed"]: r for r in rows if r["q"] == q and not r["policy"]}
        row = {}
        for k in ("E15", "E30", "brake3", "brake45", "N", "out_E30", "out_b3", "arrived", "passed", "mean_v", "gap25"):
            d = np.array([(nc[s][k] - pol[s][k]) for s in seeds])
            base = np.median([nc[s][k] for s in seeds])
            rng = np.random.default_rng(20261102)
            bs = np.median(d[rng.integers(0, len(d), (20000, len(d)))], axis=1)
            row[k] = {"nc_per_s": float(base / pol[seeds[0]]["steps"]), "rel": float(np.median(d) / base) if base else None,
                      "rel_ci": [float(x / base) for x in np.percentile(bs, [2.5, 97.5])] if base else None,
                      "better": int((d > 0).sum())}
        row["collisions"] = {"policy": sum(pol[s]["collisions"] for s in seeds), "nc": sum(nc[s]["collisions"] for s in seeds)}
        row["gap25_sum"] = {"arm": sum(pol[s]["gap25"] for s in seeds), "base": sum(nc[s]["gap25"] for s in seeds)}
        row["v2v_share"] = float(np.median([pol[s]["v2v_s"] / max(pol[s]["alks_s"], 1) for s in seeds]))
        for k in ("changes", "reversals", "ignored"):
            row[k] = float(np.median([pol[s][k] for s in seeds]))
        row["commands"] = float(np.median([pol[s]["commands"] for s in seeds]))
        row["mismatch"] = sum(pol[s]["restore_mismatch"] + pol[s]["lock_mismatch"] for s in seeds)
        rep[f"{q:g}"] = row
    return rep


def _matrix_job(a: tuple) -> dict:
    spec, q, seed, run_dir = a
    m = spec["model"]
    m = tuple(m) if isinstance(m, list) else m
    row = _eval_one((m, spec.get("share", SHARE), q, seed, run_dir, spec["kw"], True))
    row["name"] = spec["name"]
    return row


def matrix(out: Path, spec_file: Path, workers: int) -> None:
    """Per-seed rows for a list of specs {name, model (path, arm or rule), kw, levels, seeds, share}; done rows are skipped."""
    specs = json.loads(spec_file.read_text())
    f = out / "rows.jsonl"
    done = set()
    if f.exists():
        done = {(r["name"], r["q"], r["seed"]) for r in map(json.loads, f.read_text().splitlines())}
    jobs = [(s, float(q), seed, str(out / "rd")) for s in specs for q in s["levels"] for seed in s["seeds"]
            if (s["name"], float(q), seed) not in done]
    print(len(jobs), "jobs", flush=True)
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex, f.open("a") as w:
        for fut in as_completed([ex.submit(_matrix_job, j) for j in jobs]):
            w.write(json.dumps(fut.result()) + "\n")
            w.flush()
    print("done", flush=True)


def smoke(out: Path) -> list:
    """V231 for training: the env echoes its inputs, zero actions repeat exactly and issue no commands, capped vehicles
    reach the cap and are restored, a short PPO run saves a model and logs episodes."""
    import libsumo as ls
    from v5b2.freeway import environments as be
    bad = []
    env = be.MergeEnv(share=SHARE, levels=LEVELS[:1], episode=300.0, warm=120.0, run_dir=str(out / "rd"), seeds=[7419899])
    runs = []
    for act in (np.zeros(be.K, int), np.zeros(be.K, int), np.full(be.K, len(be.OFFSETS_KMH) - 1)):
        o, info = env.reset()
        if info != {"seed": 7419899, "q": LEVELS[0], "share": SHARE}:
            bad.append(f"reset echo {info}")
        track = []
        while True:
            o, r, _, tr, inf = env.step(act)
            if not env.observation_space.contains(o) or not np.isfinite(r):
                bad.append("observation or reward out of bounds")
            for v, h in env.held.items():
                track.append(ls.vehicle.getMaxSpeed(v) - h["cap"])
            if tr:
                break
        runs.append((inf["ep"], track))
    a, b, c = runs[0][0], runs[1][0], runs[2][0]
    if (a["N"], a["E30"], a["brake3"]) != (b["N"], b["E30"], b["brake3"]) or a["commands"] or b["commands"]:
        bad.append(f"zero action not repeatable or issued commands: {a} {b}")
    if not c["commands"] or not runs[2][1] or c["restore_mismatch"] or c["lock_mismatch"]:
        bad.append(f"cap action: {c}")
    if runs[2][1] and min(runs[2][1]) > 1e-6:
        bad.append("no capped vehicle reached its cap")
    if a["N"] == c["N"]:
        bad.append("cap action changed nothing")
    env.close()
    f = train(out / "ppo", 0, 2, 2, SHARE, LEVELS, stem="_smoke")
    if not f.with_suffix(".zip").exists():
        bad.append("no model file")
    return bad


def main(argv: list) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("smoke", "train", "eval", "sweep", "headway", "v2v", "zones", "matrix"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--learner", type=int, default=0)
    ap.add_argument("--updates", type=int, default=500)
    ap.add_argument("--n-envs", type=int, default=8)
    ap.add_argument("--model")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--offsets", default="1,2,3,4,5")
    ap.add_argument("--cfg", type=int, default=1)
    ap.add_argument("--asl", type=float)
    ap.add_argument("--spec")
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.phase == "smoke":
        out.mkdir(parents=True, exist_ok=True)
        bad = smoke(out)
        print("smoke:", "ok" if not bad else bad, flush=True)
        return 1 if bad else 0
    if a.phase == "train":
        print("model:", train(out, a.learner, a.updates, a.n_envs, SHARE, train_cfg(a.cfg).get("levels", LEVELS), cfg=a.cfg), flush=True)
        return 0
    if a.phase == "matrix":
        out.mkdir(parents=True, exist_ok=True)
        matrix(out, Path(a.spec), a.workers)
        return 0
    if a.phase == "zones":
        out.mkdir(parents=True, exist_ok=True)
        lv = CFG[a.cfg]["levels"]
        for arm in ZONE_ARMS:
            rep = evaluate(out, arm, a.seeds, a.workers, SHARE, lv, a.cfg)
            (out / f"eval_zone{''.join(map(str, arm))}.json").write_text(json.dumps(rep, indent=1))
        rep = evaluate(out, (0, 0, 0), a.seeds, a.workers, SHARE, lv, a.cfg, {"alks_asl": 0.5})
        (out / "eval_delay_only.json").write_text(json.dumps(rep, indent=1))
        return 0
    if a.phase == "v2v":
        out.mkdir(parents=True, exist_ok=True)
        for tau in HEADWAYS:
            for asl in V2V_ASLS:
                rep = evaluate(out, None, a.seeds, a.workers, SHARE, HEADWAY_LEVELS, 5, {"v2v_tau": tau, "alks_asl": asl})
                (out / f"eval_v2v{tau:g}_asl{asl or 0.1:g}.json").write_text(json.dumps(rep, indent=1))
        return 0
    if a.phase == "headway":
        out.mkdir(parents=True, exist_ok=True)
        for tau in HEADWAYS:
            rep = evaluate(out, None, a.seeds, a.workers, SHARE, HEADWAY_LEVELS, 4, {"tau": tau})
            (out / f"eval_tau{tau:g}.json").write_text(json.dumps(rep, indent=1))
        return 0
    if a.phase == "sweep":
        from v5b2.freeway import environments as be
        out.mkdir(parents=True, exist_ok=True)
        for i in map(int, a.offsets.split(",")):
            rep = evaluate(out, i, a.seeds, a.workers, SHARE, LEVELS, a.cfg)
            off = (be.SHARED_OFFSETS_KMH if CFG[a.cfg]["env"].get("shared") else be.OFFSETS_KMH)[i]
            (out / f"eval_const{off:g}.json").write_text(json.dumps(rep, indent=1))
        return 0
    lv = CFG[a.cfg].get("levels", LEVELS)
    rep = evaluate(out, a.model, a.seeds, a.workers, SHARE, lv, a.cfg, {"alks_asl": a.asl} if a.asl else None)
    (out / f"eval_{Path(a.model).stem}{f'_asl{a.asl:g}' if a.asl else ''}.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: {m: (v[m]["rel"], v[m]["better"]) for m in ("E15", "E30", "brake3", "N")} for k, v in rep.items()
                      if isinstance(v, dict)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
