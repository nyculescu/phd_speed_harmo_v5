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
DATA = ROOT / "analysis" / "t1107" / "data"     # env_v3.json, arms.json and t3_rows.json are T1107's, unchanged; 3E-L is added below
SCEN = HERE / "data" / "scenarios.json"
sys.path[:0] = [str(ROOT)]
from v5b2.freeway.disturbances import random_slowdown  # noqa: E402

RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1108")
ENV_V3 = json.loads((DATA / "env_v3.json").read_text())
ARMS = json.loads((DATA / "arms.json").read_text())
EL = json.loads((HERE / "data" / "3el.json").read_text())     # §5.2: stage T's pick, the per-zone rule re-tuned for 25-50 % share
ARMS["rules"]["3E-L"] = copy.deepcopy(ARMS["rules"]["3ex2"])
ARMS["rules"]["3E-L"]["ctrl"]["zone_own_state"]["zones"] = EL["zones"]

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
# T1107's finals as its policies.sha256 lists them (V600); a mirrored copy must have these
OLD_SHA256 = {
    "train_M1/C0_final.pt": "92e53b083d9d3d2b0d4b050232cc1748afe268b5763ce2f116b62c3340473c91",
    "train_M1/C1_final.pt": "ba4e28f809a96640cc6defa3092994c8b55f2462af1cc97abe78009d5e469a0e",
    "train_M1/C2_final.pt": "ea36e72e6e7feb589a65eb9955214d2553d8a024d1925a2a9703c3d2d7402b38",
    "train_M1/C3_final.pt": "47faed51c753d12f0a51515b52149308002e534c7cfe53ca269fd1f3d521f931",
    "train_M1/C4_final.pt": "67c0061b9a9b2d6bfe5e29442c50c2121070f7dc655ae1896a1cd5c020ee5b78",
    "train_M2/C0_final.pt": "16a93e3a58a2cc8d3493dff0134e5f49bfb99cefd9bcf292f85d880d7fa8fdc3",
    "train_M2/C1_final.pt": "4bf6ab0bd24c6b410737a26b96a5ed9f5ac587749e7b8185324519b241ed820d",
    "train_M2/C2_final.pt": "8415cd22b6e491b849b53ba019603dbc796b257ee53cc4574995e4df6ae055b4",
    "train_M2/C3_final.pt": "b89ba6007cd5974b818040978dc877adcee0c97e6938f6deda45aaa1f62bb457",
    "train_M2/C4_final.pt": "eceeb9936ccf01a7880fb8145047a990dbcc52c1b1445ee02cac199f5c436ba3",
    "train_M5/C0_final.pt": "1ea310379b0374853b8cce1d6a75327ddca1d964db40f9076bd316740d4a464e",
    "train_M5/C1_final.pt": "f2ec8b5a98bbd4effb4ae700f90d8b349c0f58fbbd5e838d74b85c2cde7f7d9d",
    "train_M5/C2_final.pt": "6947dc856b024c27b5c267c0edd766b31c7bab7950d82dd1a92e0c4efb83bcc1",
    "train_M5/C3_final.pt": "980b8a1e3e73f323c1ebff89f0f8da1da636af5b02a6f4bb3bc18cf8db6d1066",
    "train_M5/C4_final.pt": "d04c3f0067f43a73a19f7eb2e66d726960a63e4210d385669898b7818b99571a"
}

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
    """§6: 40 policies, 26 non-learning controllers (3E-L among them) and no control."""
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
