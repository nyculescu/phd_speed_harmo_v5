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
