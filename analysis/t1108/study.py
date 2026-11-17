"""T1108 (protocol docs/local/research/protocols/t1108.md draft 2; V614-V618): constants, trainings, scenarios and arms. It offers the
names T1107's scripts read from their study module, so checks.py, tbcheck.py, evaluate_slice.py, policy_manifest.py and
remote_machine.sh run on it unchanged (PYTHONPATH: this folder before analysis/t1107)."""
import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "analysis" / "t1107" / "data"     # env_v3.json, arms.json and t3_rows.json are T1107's, unchanged
SCEN = HERE / "data" / "scenarios.json"
sys.path[:0] = [str(ROOT)]
from v5b2.freeway.disturbances import random_slowdown  # noqa: E402

RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1108")
ENV_V3 = json.loads((DATA / "env_v3.json").read_text())
ARMS = json.loads((DATA / "arms.json").read_text())

# §5.1: the five trainings; V0 is the protocol's V0f (two-letter names, as the arm names need)
NEW = ("Cr", "Cf", "Hr", "Hf", "V0")
OLD = ("M1", "M2", "M5")     # T1107's finals, evaluated beside them; M5 is the control of Cr and Hr
TRAININGS = NEW + OLD
SHARE = {"Cf": 0.375, "Hf": 0.375, "V0": 0.375, "M1": 0.25, "M2": 0.5}
SHARE_RANGE = {"Cr": (0.25, 0.5), "Hr": (0.25, 0.5), "M5": (0.25, 0.5)}
W_EMERG = 2.0     # U-D1
BASE_RULE = {"zones": ARMS["rules"]["3ex2"]["ctrl"]["zone_own_state"]["zones"]}     # U-D4: the stored 3ex2
CHANGE = {"Cr": {"w_emerg": W_EMERG}, "Cf": {"w_emerg": W_EMERG}, "Hr": {"base_rule": BASE_RULE}, "Hf": {"base_rule": BASE_RULE}}
CONTROL = {"Cr": "M5", "Hr": "M5", "Cf": "V0", "Hf": "V0"}
LEARNERS, ENVS, UPDATES, NET_SEED, GAMMA, LAM = 5, 3, 500, 20261205, 0.933, 0.967
LEVELS = tuple(float(x) for x in range(4500, 6001, 250))
REF_SHARES = (0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0)
REFS_SHA256 = "4de6e6e2702dd0520f762d3d31299adc2e40d243cc54212e03470972e51ba00a"     # T1107's stage R, reused (§2)
TRAINING_SLOWDOWNS = {"kind": "random"}

# §7: seeds inside the approved block 7,510,000-7,549,999 (V554, V618)
PER_WORKER, FIRST_WORKER = 520, 9
TRAIN_FIRST, TRAIN_LAST = 7_510_000, 7_517_799     # T1107's training stream, reused on purpose (U-D3)
SEED0 = TRAIN_FIRST - FIRST_WORKER * PER_WORKER
SEEDS_SMOKE = range(7_521_000, 7_521_020)
SEEDS_TUNE = range(7_522_000, 7_522_040)
SEEDS_FIXED = range(7_523_000, 7_523_100)
PER_WINDOW = 200
WINDOWS = {"W": (0.25, 0.5, "M5", 7_523_200)}     # part -> (lowest share, highest share, a control, first seed)
FIXED = {"F37": (0.375, "V0")}
Q_RANGE = (4500.0, 6000.0)
SCENARIO_KEY = 1107     # the scenario draws are T1107's (§6), on T1108's seeds


def env_for(m: str, refs: dict) -> dict:
    """Training environment: T1107's (baseline-v3, the shared seed stream, references by share) plus the candidate's one change."""
    plant = {k: v for k, v in ENV_V3["plant"].items() if k != "ref"} | {"ref_share": refs}
    share = {"share": SHARE[m]} if m in SHARE else {"share_range": list(SHARE_RANGE[m])}
    return {**ENV_V3, "seed0": SEED0, "seeds_per_worker": PER_WORKER, "plant": plant, **share, **copy.deepcopy(CHANGE.get(m, {}))}


def draws(seed: int, lo: float, hi: float) -> tuple:
    """Start level, end level, then the window share, in this order (T1107 §3.4)."""
    r = np.random.default_rng(np.random.SeedSequence([seed, SCENARIO_KEY]))
    q0, q1 = (float(r.uniform(*Q_RANGE)) for _ in range(2))
    return q0, q1, float(lo + (hi - lo) * r.random())


def scenarios() -> list:
    """§6: 100 scenarios at 37.5 % and 200 with the share drawn in 25-50 %."""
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
    """The committed table, checked against its SHA-256 and against a fresh draw."""
    t = json.loads(SCEN.read_text())
    if table_sha(t["rows"]) != t["sha256"] or t["rows"] != json.loads(json.dumps(scenarios())):
        raise SystemExit("scenario table does not match its SHA-256 or the draws")
    return t["rows"]


def policy_path(m: str, i: int) -> Path:
    return RUNS / f"train_{m}" / f"C{i}_final.pt"


def arm_names() -> list:
    """§6: 40 policies, 25 non-learning controllers and no control."""
    return [f"{m}c{i}" for m in TRAININGS for i in range(LEARNERS)] + sorted(ARMS["rules"])


def arm_cfg(arm: str, share: float, ramp: tuple | None, perturb: dict | None = TRAINING_SLOWDOWNS) -> dict:
    """A stored arm with the scenario's share, demand ramp and slowdowns, and T1107's counters; nothing else of its config changes.
    A hybrid policy brings its base rule in its own file (act_env), so its arm is the plain policy arm."""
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
    return [(f"{x['id']}|{a}", arm_cfg(a, x["share"], (x["start"], x["end"])), x["start"], x["seed"], rd) for x in rows for a in arms]
