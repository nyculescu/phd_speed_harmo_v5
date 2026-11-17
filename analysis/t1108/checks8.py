"""T1108 §9 checks that T1107's checks.py does not hold (data, T3, compare and identity are run from checks.py on this study).
Exit status 1 on any failure.
usage: checks8.py MODE OUT [ARG]
  smoke OUT          the five recipes in training mode on the smoke seeds: tags, shares, the emergency tier present and its size
  hzero OUT          the hybrid with every offset at 0 gives the stored 3ex2's rows
  timing OUT PRICE   seconds per update of Cr and Hr, evaluation runs per hour, and the projected cost against the cap (U-D8)"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch

import checks as c7
from study import BASE_RULE, GAMMA, LAM, LEARNERS, LEVELS, NET_SEED, NEW, REFS_SHA256, RUNS, SEEDS_SMOKE, SHARE_RANGE, TRAININGS, W_EMERG, arm_cfg, arm_names, env_for, load_scenarios
from tbcheck import expected_share
from v5b2.freeway import environments as be, train_per_cav as ct

CAP = 20.0
BAND = (0.05, 0.50)     # the emergency tier's share of the safety bracket (§9.1)


def refs() -> dict:
    import hashlib
    f = RUNS / "stage_r" / "refs.json"
    if hashlib.sha256(f.read_bytes()).hexdigest() != REFS_SHA256:
        raise SystemExit(f"{f} is not T1107's stage R file")
    return json.loads(f.read_text())["refs"]


def tier_share(emerg: float, safe: float, w: float = W_EMERG) -> float:
    return w * emerg / (safe + w * emerg) if safe + emerg > 0 else float("nan")


def smoke(out: Path) -> list:
    bad, R = [], refs()
    for m in NEW:
        d = out / f"smoke_{m}"
        shutil.rmtree(d, ignore_errors=True)
        ct.train(d, 0, 2, 3, {**env_for(m, R), "seeds": list(SEEDS_SMOKE[5:8])}, None, GAMMA, LAM, LEVELS, NET_SEED, None)     # full episodes
        S = c7.tb_read(d / "tb" / "C0")
        need = ["ppo/reward_per_decision", "ppo/entropy", "ppo/n"] + [f"ep/e{e}/{k}" for e in range(3) for k in ("delay_s", "q", "seed", "share")]
        tier = [f"ep/e{e}/{k}" for e in range(3) for k in ("r_emerg", "r_safe")]
        moves = [f"ep/e{e}/offset_moves" for e in range(3)]
        need += tier * (m[0] == "C") + moves * (m[0] == "H")
        miss = [t for t in need if t not in S]
        extra = [t for t in S if t.rsplit("/", 1)[-1] in ("r_emerg", "r_safe", "r_jerk", "offset_moves") and t not in need]
        pairs = [(sd, sh) for e in range(3) for (_, sd), (_, sh) in zip(S.get(f"ep/e{e}/seed", []), S.get(f"ep/e{e}/share", []))]
        sh_ok = len(pairs) == 6 and all(abs(sh - expected_share(m, int(round(sd)))) < 1e-6 for sd, sh in pairs)
        if m in SHARE_RANGE:
            sh_ok = sh_ok and len({sh for _, sh in pairs}) > 1
        rew = [v for _, v in S.get("ppo/reward_per_decision", [])]
        finite = all(np.isfinite(v) for t in S for _, v in S[t])
        bad += c7.say(not miss and not extra and sh_ok and finite and len(set(rew)) > 1,
                      f"smoke {m}: missing {miss}, unexpected {extra}, shares {[round(sh, 3) for _, sh in pairs]} as drawn {sh_ok}, finite {finite}, rewards {rew}")
        if m[0] == "C" and not miss:
            em = [v for e in range(3) for _, v in S[f"ep/e{e}/r_emerg"]]
            sf = [v for e in range(3) for _, v in S[f"ep/e{e}/r_safe"]]
            share = tier_share(sum(em), sum(sf))
            bad += c7.say(min(em) > 0 and BAND[0] <= share <= BAND[1],
                          f"emergency tier {m}: per-episode sums {[round(x, 1) for x in em]}, bracket sums {[round(x, 1) for x in sf]}, tier share {share:.3f} (band {BAND})")
    return bad


def zero_offset_policy(path: Path) -> Path:
    """A hybrid policy whose most likely action is offset 0 for every input."""
    sizes = be.cav_sizes(base_rule=BASE_RULE)
    net = ct.Net(*sizes)
    ct.init_residual(net)
    with torch.no_grad():
        net.actor[-1].bias.copy_(torch.tensor([-1e9, 0.0, -1e9]))
    torch.save({"net": net.state_dict(), "scale": 1.0, "u": 0, "n_local": sizes[0], "n_act": sizes[1], "act_env": {"base_rule": BASE_RULE}}, path)
    return path


def hzero(out: Path, w: int = 4) -> list:
    stub, rd, jobs = zero_offset_policy(out / "zero.pt"), str(out / "rd"), []
    for tag, share, ramp, seed in (("a", 0.375, (4700.0, 5800.0), SEEDS_SMOKE[2]), ("b", 0.3, (5900.0, 4800.0), SEEDS_SMOKE[3])):
        h = arm_cfg("Hrc0", share, ramp)
        h["ctrl"]["pt"] = str(stub)
        jobs += [(f"HZ|{tag}|3ex2", arm_cfg("3ex2", share, ramp), ramp[0], seed, rd), (f"HZ|{tag}|zero", h, ramp[0], seed, rd)]
    got = {r["name"]: r for r in c7.pool(jobs, w)}
    bad = []
    for tag in ("a", "b"):
        rule, zero = got[f"HZ|{tag}|3ex2"], got[f"HZ|{tag}|zero"]
        diff = c7.compare(zero, json.loads(json.dumps(rule)))
        bad += c7.say(not diff, f"hybrid at offset 0, scenario {tag}: {len(rule) - len(c7.SKIP)} keys of 3ex2's row, differing {diff[:10]}")
    return bad


def timing(out: Path, price: float, w: int) -> list:
    R, per = refs(), {}
    for m in ("Cr", "Hr"):
        d = out / f"timing_{m}"
        shutil.rmtree(d, ignore_errors=True)
        env = {**env_for(m, R), "seeds": list(SEEDS_SMOKE)}     # smoke seeds, never the training stream
        t = time.time()
        procs = [subprocess.Popen([c7.PY, "-m", "v5b2.freeway.train_per_cav", "train", "--out", str(d), "--learner", str(i), "--updates", "2", "--n-envs", "3",
                                   "--env", json.dumps(env), "--levels", json.dumps(list(LEVELS)), "--gamma", str(GAMMA), "--lam", str(LAM), "--net-seed", str(NET_SEED)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(LEARNERS)]
        if any(p.wait() for p in procs):
            return c7.say(False, f"timing: a {m} learner failed")
        per[m] = (time.time() - t) / 3.0     # the pilot episode and 2 updates
    plain, zero, rd = c7.stub_policy(out / "stub.pt"), zero_offset_policy(out / "zero.pt"), str(out / "rd")
    x = load_scenarios()[0]
    jobs = []
    for a in arm_names():
        c = arm_cfg(a, x["share"], (x["start"], x["end"]))
        if a[:2] in TRAININGS and a[2] == "c":
            c["ctrl"]["pt"] = str(zero if a[0] == "H" else plain)
        jobs.append((f"timing|{a}", c, x["start"], SEEDS_SMOKE[9], rd))
    t = time.time()
    c7.pool(jobs, w)
    per_hour = len(jobs) / (time.time() - t) * 3600.0
    train_h = max(per.values()) * 500 / 3600.0 * 1.3
    eval_h = (300 * (len(jobs) + 1) + 8000) / per_hour * 1.3     # the evaluation with 3E-L, and stage T's runs
    cost = price * (len(NEW) * train_h + eval_h + 2.0)
    print(f"timing: {per} s per update -> training about {train_h:.1f} h per machine; {per_hour:.0f} evaluation runs per hour on {w} workers "
          f"-> evaluation and stage T about {eval_h:.1f} machine-hours; projected cost about ${cost:.1f} at ${price}/h (x1.3 margin)", flush=True)
    (out / "timing.json").write_text(json.dumps({"per_update_s": per, "runs_per_hour": per_hour, "train_h": train_h, "eval_h": eval_h, "cost": cost}))
    return c7.say(cost <= CAP, f"projected cost ${cost:.1f} within the ${CAP:.0f} cap (U-D8)")


if __name__ == "__main__":
    torch.set_num_threads(1)
    mode, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    w = int(os.environ.get("WORKERS", "30"))
    bad = {"smoke": lambda: smoke(out), "hzero": lambda: hzero(out), "timing": lambda: timing(out, float(sys.argv[3]), w)}[mode]()
    print("ALL PASS" if not bad else f"FAILED: {bad}", flush=True)
    sys.exit(1 if bad else 0)
