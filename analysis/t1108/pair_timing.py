"""T1108: seconds per update of one training alone against two trainings side by side on this machine (smoke seeds, 2 updates each).
Timing only: nothing here is a result. usage: pair_timing.py OUT"""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import checks as c7
from checks8 import refs
from study import GAMMA, LAM, LEARNERS, LEVELS, NET_SEED, SEEDS_SMOKE, env_for


def start(m: str, d: Path, R: dict) -> list:
    shutil.rmtree(d, ignore_errors=True)
    env = json.dumps({**env_for(m, R), "seeds": list(SEEDS_SMOKE)})
    return [subprocess.Popen([c7.PY, "-m", "v5b2.freeway.train_per_cav", "train", "--out", str(d), "--learner", str(i), "--updates", "2", "--n-envs", "3", "--env", env,
                              "--levels", json.dumps(list(LEVELS)), "--gamma", str(GAMMA), "--lam", str(LAM), "--net-seed", str(NET_SEED)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(LEARNERS)]


def timed(groups: dict, out: Path, R: dict) -> dict:
    t, procs = time.time(), {m: start(m, out / f"pair_{tag}_{m}", R) for m, tag in groups.items()}
    done = {}
    for m, ps in procs.items():
        if any(p.wait() for p in ps):
            raise SystemExit(f"a {m} learner failed")
        done[m] = (time.time() - t) / 3.0     # the pilot episode and 2 updates
    return done


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    R = refs()
    alone = timed({"Cr": "alone"}, out, R)["Cr"]
    both = timed({"Cr": "both", "V0": "both"}, out, R)
    slow = max(both.values()) / alone
    res = {"alone_s_per_update": alone, "together_s_per_update": both, "slowdown": slow, "pair_against_one_after_another": slow / 2.0}
    (out / "pair_timing.json").write_text(json.dumps(res))
    print(f"one training alone {alone:.1f} s per update; two together {both}; each {slow:.2f} times slower; "
          f"the pair takes {slow / 2.0:.2f} of the time of one after another", flush=True)
