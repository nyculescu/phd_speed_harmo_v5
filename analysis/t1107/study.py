"""T1107 (protocol docs/local/research/protocols/t1107.md rev. 2; V554-V560): constants, trainings, scenarios and arms."""
import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = HERE / "data"
sys.path[:0] = [str(ROOT)]
from v5b2.freeway.disturbances import random_slowdown  # noqa: E402

RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1107")
ENV_V3 = json.loads((DATA / "env_v3.json").read_text())
ARMS = json.loads((DATA / "arms.json").read_text())

# §2, §5: the trainings; M1-M4 at a fixed share, M5 and M6 drawing it per episode
SHARE = {"M1": 0.25, "M2": 0.5, "M3": 0.75, "M4": 1.0}
SHARE_RANGE = {"M5": (0.25, 0.5), "M6": (0.5, 1.0)}
TRAININGS = ("M1", "M2", "M3", "M4", "M5", "M6")
LEARNERS, ENVS, UPDATES, NET_SEED, GAMMA, LAM = 5, 3, 500, 20261205, 0.933, 0.967
LEVELS = tuple(float(x) for x in range(4500, 6001, 250))
REF_SHARES = (0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0)     # §4
TRAINING_SLOWDOWNS = {"kind": "random"}

# §7: seeds, inside the approved block 7,510,000-7,549,999 (V554, V560)
PER_WORKER, FIRST_WORKER = 520, 9
TRAIN_FIRST, TRAIN_LAST = 7_510_000, 7_517_799
SEED0 = TRAIN_FIRST - FIRST_WORKER * PER_WORKER     # worker 9 starts at 7,510,000; one stream shared by the six trainings (T-D1)
SEEDS_SMOKE = range(7_518_000, 7_518_020)
SEEDS_R = range(7_518_100, 7_518_120)
SEEDS_FIXED = range(7_519_000, 7_519_040)
PER_WINDOW = 200
# §6: window -> (lowest share, highest share, its fixed-share policy, first seed)
WINDOWS = {"W1": (0.0, 0.5, "M1", 7_520_000), "W2": (0.25, 0.75, "M2", 7_520_200), "W3": (0.5, 1.0, "M3", 7_520_400),
           "W4": (0.75, 1.0, "M4", 7_520_600)}
FIXED = {"F25": (0.25, "M1"), "F50": (0.5, "M2"), "F75": (0.75, "M3"), "F100": (1.0, "M4")}
Q_RANGE = (4500.0, 6000.0)
SCENARIO_KEY = 1107     # §3.4: the scenario draws come from SeedSequence([seed, 1107]), apart from the slowdown's stream


def env_for(m: str, refs: dict) -> dict:
    """Training environment of M1-M6: baseline-v3's with T1107's seeds, the references by share (§4) and the share or its range."""
    plant = {k: v for k, v in ENV_V3["plant"].items() if k != "ref"} | {"ref_share": refs}
    share = {"share": SHARE[m]} if m in SHARE else {"share_range": list(SHARE_RANGE[m])}
    return {**ENV_V3, "seed0": SEED0, "seeds_per_worker": PER_WORKER, "plant": plant, **share}


def draws(seed: int, lo: float, hi: float) -> tuple:
    """§3.4: start level, end level, then the window share, in this order."""
    r = np.random.default_rng(np.random.SeedSequence([seed, SCENARIO_KEY]))
    q0, q1 = (float(r.uniform(*Q_RANGE)) for _ in range(2))
    return q0, q1, float(lo + (hi - lo) * r.random())


def scenarios() -> list:
    """§6: 160 fixed-share and 800 window scenarios; the fixed-share part ignores the share draw, so a seed gets the same demand in both."""
    out = []
    for part, (share, ref) in FIXED.items():
        for s in SEEDS_FIXED:
            q0, q1, _ = draws(s, 0.0, 1.0)
            out.append({"id": f"{part}|{s}", "part": part, "seed": s, "share": share, "start": q0, "end": q1, "ref": ref})
    for part, (lo, hi, ref, first) in WINDOWS.items():
        for s in range(first, first + PER_WINDOW):
            q0, q1, share = draws(s, lo, hi)
            out.append({"id": f"{part}|{s}", "part": part, "seed": s, "share": share, "start": q0, "end": q1, "ref": ref})
    for x in out:
        x["slowdown"] = random_slowdown(x["seed"])
    return out


def table_sha(rows: list) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def load_scenarios() -> list:
    """The committed table, checked against its SHA-256 and against a fresh draw (§3.4)."""
    t = json.loads((DATA / "scenarios.json").read_text())
    if table_sha(t["rows"]) != t["sha256"] or t["rows"] != json.loads(json.dumps(scenarios())):
        raise SystemExit("scenario table does not match its SHA-256 or the draws")
    return t["rows"]


def policy_path(m: str, i: int) -> Path:
    return RUNS / f"train_{m}" / f"C{i}_final.pt"


def arm_names() -> list:
    """§6: 30 policies, 25 rules and no control."""
    return [f"{m}c{i}" for m in TRAININGS for i in range(LEARNERS)] + sorted(ARMS["rules"])


def arm_cfg(arm: str, share: float, ramp: tuple | None, perturb: dict | None = TRAINING_SLOWDOWNS) -> dict:
    """A stored arm with T1107's share, demand ramp, slowdowns and counters; nothing else of its config changes."""
    if arm in ARMS["rules"]:
        c = copy.deepcopy(ARMS["rules"][arm])
    else:
        c = copy.deepcopy(ARMS["policy_template"])
        c["ctrl"]["pt"] = str(policy_path(arm[:2], int(arm[3:])))
    env = c.setdefault("ctrl", {}).setdefault("env", {})
    env.pop("perturb", None)
    if perturb:
        env["perturb"] = perturb
    if not env:
        del c["ctrl"]["env"]
    if not c["ctrl"]:
        del c["ctrl"]
    c |= {"share": share, "t1107": True}
    if ramp is not None:
        c["ramp"] = list(ramp)
    return c


def jobs(rows: list, arms: list, rd: str) -> list:
    """evaluate.run_one jobs: the name carries the scenario id, so rows key uniquely on (name, start level, seed)."""
    return [(f"{x['id']}|{a}", arm_cfg(a, x["share"], (x["start"], x["end"])), x["start"], x["seed"], rd) for x in rows for a in arms]
