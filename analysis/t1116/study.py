"""T1116 (V668): the benchmark's arms and the re-fit of MPC-F. Scenarios are drawn as T1108's, on seeds 7,525,000-069."""
import copy
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("study_t1108", HERE.parent / "t1108" / "study.py")
s8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s8)

# T1107's scripts import T1108's names from here; the names below override
globals().update({k: v for k, v in vars(s8).items() if not k.startswith("_") and k not in ("HERE", "Path") and not isinstance(v, type(copy))})
RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1116")
ACTIONS = ("lr400_16_1", "3ex1", "3ex2", "p333")     # the three best rules (V667) and the constant shortest gap
SEEDS_FIT = range(7_525_000, 7_525_040)
SEEDS_GATE = range(7_525_040, 7_525_070)
SHARE_LO, SHARE_HI = 0.25, 0.5
SCHEDULES = 4
OLD_MPC, NEW_MPC = "MPC-F", "MPC-F2"


def scenario(seed: int) -> dict:
    q0, q1, share = s8.draws(seed, SHARE_LO, SHARE_HI)
    return {"id": f"R|{seed}", "seed": seed, "share": share, "start": q0, "end": q1}


def actions() -> list:
    """Each action's controller dict without its environment options, as MPC-F's member rules are written."""
    return [{k: v for k, v in s8.ARMS["rules"][a]["ctrl"].items() if k != "env"} for a in ACTIONS]


def mpc_cfg(spec: dict, x: dict) -> dict:
    """The stored MPC-F arm on scenario x, with its mpcf block replaced: data mode ({"data": rng seed}) or a model."""
    c = s8.arm_cfg(OLD_MPC, x["share"], (x["start"], x["end"]))
    c["ctrl"]["mpcf"] = {"actions": actions(), **spec}
    return c


def job(name: str, c: dict, x: dict, rd: str) -> tuple:
    return (f"{x['id']}|{name}", c, x["start"], x["seed"], rd)


def data_jobs(rd: str) -> list:
    return [job(f"data{r}", mpc_cfg({"data": s * 10 + r}, scenario(s)), scenario(s), rd) for r in range(SCHEDULES) for s in SEEDS_FIT]


def fixed_jobs(seeds, rd: str) -> list:
    return [job(a, s8.arm_cfg(a, x["share"], (x["start"], x["end"])), x, rd) for s in seeds for x in [scenario(s)] for a in ACTIONS]


def gate_jobs(model: str, sha: str, rd: str) -> list:
    spec = {"model": model, "model_sha256": sha}
    return [job(f"mpcf_{sha[:12]}", mpc_cfg(spec, x), x, rd) for s in SEEDS_GATE for x in [scenario(s)]] + fixed_jobs(SEEDS_GATE, rd)


# The benchmark and its stress tests (protocol t1116_bench.md)
SEEDS_BENCH = range(7_526_000, 7_526_500)
N_STRESS = 250     # the first 250 seeds also run every stress condition, so each stressed run has its nominal twin
RULES16 = ("lr400_16_1", "3ex1", "3ex2")
DRL = ("V0", "M5")
SLICES = 28
Q_LO, Q_HI = s8.Q_RANGE
WARM, T_END = 300.0, 1800.0
# one change each: "levels" and "share" re-map the scenario's draws; "plant" adds plant keys; "wave" changes the demand profile;
# "add" runs beside training's slowdown; "replace" runs instead of it
CONDITIONS = {
    "nominal": {},
    "overload": {"levels": (6000.0, 6500.0)},
    "surge": {"wave": {"t0": 720.0, "half": 300.0, "amp": 700.0, "cycles": 1}},
    "oscillation": {"wave": {"t0": 300.0, "half": 180.0, "amp": 500.0, "cycles": 4}},
    "bursts": {"add": {"kind": "burst", "cycle": 120.0}},
    "bold": {"plant": {"hdv_tune": {"lcAssertive": 2.0}}},
    "close": {"plant": {"tau_scale": 0.7}},
    "rain": {"plant": {"weather": "heavy"}},
    "slow_trucks": {"add": {"kind": "truck_fixed", "n": 10, "first": 360.0, "spacing": 80.0, "cap_kmh": 40.0, "route": "main", "lane": 0}},
    "hard_slowdown": {"replace": {"kind": "slowdown_draw", "edge": "4", "limit_kmh": 15.0, "onset": [400.0, 1000.0], "dur": [300.0, 300.0],
                                  "taper": 20.0, "salt": 1_116_000}},
    "phantom": {"add": {"kind": "brake", "target_kmh": 30.0, "hold": 5.0, "period": 120.0}},
    "outage": {"add": {"kind": "outage", "dur": 120.0, "times": [900.0]}},
    "few_alks": {"share": (0.10, 0.20)},
}
STRESS = [c for c in CONDITIONS if c != "nominal"]


def bench_arms() -> list:
    return ["nc", *RULES16, NEW_MPC] + [f"{m}c{i}" for m in DRL for i in range(s8.LEARNERS)]


def bench_scenario(seed: int, cond: str = "nominal") -> dict:
    q0, q1, share = s8.draws(seed, SHARE_LO, SHARE_HI)
    spec = CONDITIONS[cond]
    if "levels" in spec:
        lo, hi = spec["levels"]
        q0, q1 = (lo + (q - Q_LO) / (Q_HI - Q_LO) * (hi - lo) for q in (q0, q1))
    if "share" in spec:
        lo, hi = spec["share"]
        share = lo + (share - SHARE_LO) / (SHARE_HI - SHARE_LO) * (hi - lo)
    return {"id": f"{cond}|{seed}", "cond": cond, "seed": seed, "share": share, "start": q0, "end": q1}


def wave_profile(q0: float, q1: float, w: dict) -> list:
    """The scenario's demand ramp with a square wave added: +amp for `half` s, then -amp for `half` s, `cycles` times from t0.
    The wave's edges lie on the ramp's own 60-s steps, and its mean is zero."""
    from v5b2.freeway.environments import ramp_profile
    out = []
    for a, b, q in ramp_profile((q0, q1), WARM, T_END):
        k = (a - w["t0"]) / w["half"]
        on = a >= w["t0"] and k < 2 * w["cycles"]
        if on and abs(k - round(k)) > 1e-9 and int(k) != int((b - 1e-9 - w["t0"]) / w["half"]):
            raise ValueError("a wave edge inside a demand step")
        out.append([a, b, q + (w["amp"] if int(k + 1e-9) % 2 == 0 else -w["amp"]) if on else q])
    return out


def mpc_spec() -> dict:
    m = __import__("json").loads((RUNS / "mpc" / "arm.json").read_text())[NEW_MPC]["ctrl"]["mpcf"]
    return {"model": m["model"], "model_sha256": m["model_sha256"]}


def bench_cfg(arm: str, x: dict) -> dict:
    """The arm on scenario x under x's condition. Nominal: exactly T1108's arm configuration."""
    spec = CONDITIONS[x["cond"]]
    c = mpc_cfg(mpc_spec(), x) if arm == NEW_MPC else s8.arm_cfg(arm, x["share"], (x["start"], x["end"]))
    env = c["ctrl"]["env"]
    extra = {"kind": "surge", "profile": wave_profile(x["start"], x["end"], spec["wave"])} if "wave" in spec else spec.get("add")
    if "replace" in spec:
        env["perturb"] = copy.deepcopy(spec["replace"])
    elif extra:
        env["perturb"] = {"kind": "multi", "parts": [copy.deepcopy(env["perturb"]), copy.deepcopy(extra)]}
    add = copy.deepcopy(spec.get("plant", {}))
    if set(add) & set(c):
        raise ValueError(f"condition {x['cond']} would overwrite {sorted(set(add) & set(c))} of arm {arm}")
    c |= add
    if x.get("readback"):
        c["readback"] = True
    return c


def slice_rows(k: int) -> list:
    """Every condition of a seed runs in the same slice, so a stressed run and its nominal twin come from one machine."""
    return [bench_scenario(s, c) for i, s in enumerate(SEEDS_BENCH) if i % SLICES == k for c in (CONDITIONS if i < N_STRESS else ["nominal"])]


def jobs(rows: list, arms: list, rd: str) -> list:
    return [(f"{x['id']}|{a}", bench_cfg(a, x), x["start"], x["seed"], rd) for x in rows for a in arms]

# the ten policies of the benchmark, as stored on the laptop under T1108's run folder (V0: T1108's finals; M5: T1107's)
PINNED = {
    "train_V0/C0_final.pt": "b8b2ce0dd8ff3f433ebf72e0e9beae8dcb56ddae9d04671ab9e416438afcc0df",
    "train_V0/C1_final.pt": "ba8f38477d28fb054fa04e72ec064b520fd669632955fd0d15fc76f9153678e4",
    "train_V0/C2_final.pt": "10874f9b0556d6028e2caff57d7a450c620d433b2dc3bae79cedd3cf6af9ffdd",
    "train_V0/C3_final.pt": "93b3edddba332da0a0b854993700ad69025f1696cf16db3fe7123ef733489070",
    "train_V0/C4_final.pt": "14a5e80d6422e6045cfa4f53e0e6b48c1f2c12613c0e9c93ab248ea672984831",
    "train_M5/C0_final.pt": "1ea310379b0374853b8cce1d6a75327ddca1d964db40f9076bd316740d4a464e",
    "train_M5/C1_final.pt": "f2ec8b5a98bbd4effb4ae700f90d8b349c0f58fbbd5e838d74b85c2cde7f7d9d",
    "train_M5/C2_final.pt": "6947dc856b024c27b5c267c0edd766b31c7bab7950d82dd1a92e0c4efb83bcc1",
    "train_M5/C3_final.pt": "980b8a1e3e73f323c1ebff89f0f8da1da636af5b02a6f4bb3bc18cf8db6d1066",
    "train_M5/C4_final.pt": "d04c3f0067f43a73a19f7eb2e66d726960a63e4210d385669898b7818b99571a",
}
