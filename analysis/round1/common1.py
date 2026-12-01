"""Round 1 (protocol docs/local/research/protocols/round_1.md): candidates, seeds, arms and the statistic, in one place.
The plant, conditions, opponents and statistic are confirmatory 3's, imported from analysis/conf3/common.py."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "analysis/conf3"))
from common import COND, PLANT, PRIMARY, Q, H10, check_rows, load, med, paired_median, raw, val, collisions, effect  # noqa: E402,F401

DATA = ROOT / "analysis/data" # tracked byte copies of the files the code loads, listed in DATA/SHA256SUMS
BASE = DATA / "research/baseline_v3"
OPPONENTS = json.load(open(BASE / "opponents.json"))
ENV_V3 = json.load(open(BASE / "env.json"))
INCUMBENT = Path("/home/catalin/work/phd/v5b1_runs/baseline_v3/conf3/train")     # read-only copy, checkpoints u50-u500 and final
RULE = "os1_15_10"

SEEDS_SMOKE = 7_419_899
SEEDS_STAGE0A = range(7_440_300, 7_440_320)
SEEDS_STAGE0B = range(7_440_340, 7_440_360)
SEEDS_STAGE0C = range(7_440_370, 7_440_390)     # reward references at the training levels, no control, steady traffic
SEEDS_VAL = range(7_440_400, 7_440_440)
SEEDS_TEST = range(7_440_500, 7_440_540)
SEEDS_BAND = range(7_440_540, 7_440_560)     # test of the band, used once
PER_WORKER, FIRST_WORKER, LEARNERS, ENVS, UPDATES, NET_SEED = 520, 9, 5, 3, 500, 20261205
SEED0 = 7_464_000 - FIRST_WORKER * PER_WORKER     # worker 9 starts at 7,464,000
TRAIN_FIRST, TRAIN_LAST = 7_464_000, 7_471_799
GAMMA, LAM = 0.933, 0.967
LEVELS = tuple(float(x) for x in range(4500, 6001, 250))     # V420: training range, 3 environments cycle through the 7 levels
BAND, EDGES = (5000.0, 5250.0, 5500.0), (4500.0, 6000.0)
BAND_EVAL = (4500.0, 5000.0, 5250.0, 5500.0, 6000.0)
CHECKPOINTS = tuple(range(50, 501, 50))

# What each candidate changes on top of baseline-v3's env.json; 2C also passes --lagr with d_ref from stage 0b.
CANDIDATES = {"v3w": {},     # control arm (V420): baseline-v3's recipe on the new range
              "res": {"base_rule": dict(OPPONENTS["ctrl"][RULE]["own_state"])},
              "attr": {"reward_mode": "attr", "w_flow": 0.0},
              "lagr": {"reward_mode": "lagr"}}
ORDER = ("v3w", "res", "attr", "lagr")
PREFIX = {"v3w": "w", "res": "r", "attr": "a", "lagr": "l", "inc": "d"}


def env_for(kind: str, refs: dict | None = None) -> dict:
    """Training environment of a candidate: baseline-v3's, with this round's seeds, the reward references at the training levels
    (stage 0c) and the candidate's options."""
    plant = {**ENV_V3["plant"], "ref": refs} if refs is not None else ENV_V3["plant"]
    return {**ENV_V3, "seed0": SEED0, "seeds_per_worker": PER_WORKER, "plant": plant, **CANDIDATES[kind]}


def pt_cfg(path: str, cond: str, perturb: dict | None = None) -> dict:
    """A policy arm. The policy's own environment options travel inside its checkpoint (train_per_cav.act_env)."""
    x = perturb if perturb is not None else COND[cond]
    return {**PLANT, "ctrl": {"pt": str(path), "env": {**H10, **({"perturb": x} if x else {})}}}


TRAINING_SLOWDOWNS = {"kind": "random"}


def rule_cfg(ctrl: dict, cond: str, perturb: dict | None = None) -> dict:
    """A rule or no-control arm; perturb overrides the condition (stage 0b uses training's random slowdowns)."""
    x = perturb if perturb is not None else COND[cond]
    if not ctrl:
        return {**PLANT, **({"ctrl": {"env": {"perturb": x}}} if x else {})}
    return {**PLANT, "ctrl": {**ctrl, "env": {**H10, **({"perturb": x} if x else {})}}}


def incumbent(i: int, ck: str) -> Path:
    return INCUMBENT / f"C{i}_{ck}.pt"


def arm_mean(T: dict, names: list, q: float = Q) -> dict:
    """Per seed, the mean over the learners of every numeric key: one arm of 5 learners."""
    rows = [T[(n, q)] for n in names]
    seeds = sorted(set.intersection(*(set(r) for r in rows)))
    keys = {k for r in rows for s in seeds for k, v in r[s].items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return {s: {"seed": s, **{k: sum(val(r[s], k) for r in rows) / len(rows) for k in keys}} for s in seeds}


def healthy(row: dict) -> dict:
    """A row from a run_one call outside evaluate.matrix: a fatal health code (evaluate.health_fatal) stops the caller as matrix
    stops. A row from before rows carried the runner's health has none and passes."""
    from v5b2.freeway.evaluate import health_fatal # here, so that readers of this module do not load the simulator
    if bad := health_fatal(row):
        h = row["health"]
        raise RuntimeError(f"HEALTH FAIL {row['name']} {row['q']} {row['seed']}: {bad}, first failures {h['first_fail']}, SUMO log {h.get('log')}")
    return row
