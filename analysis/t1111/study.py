"""T1111 (V650): step-resolution trace of automated braking harder than the service limit. No training, no new seed: 12 of T1108's
evaluation scenarios are replayed with the trace on, for arms whose T1108 rows are stored."""
import copy
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("study_t1108", HERE.parent / "t1108" / "study.py")
s8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s8)

# T1107's scripts import T1108's names from here; the names below override
globals().update({k: v for k, v in vars(s8).items() if not k.startswith("_") and k not in ("HERE", "Path") and not isinstance(v, type(copy))})
RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1111")
STORED = Path("/home/catalin/work/phd/v5b1_runs/t1108/eval")
POLICY = "V0"
ARMS_TRACED = ["nc", "p111", "p333", "3ex2"] + [f"{POLICY}c{i}" for i in range(s8.LEARNERS)]
EVERY = 25     # scenarios 0, 25, ..., 275 of T1108's 300: 4 of part F37, 8 of part W


def load_scenarios() -> list:
    return s8.load_scenarios()[::EVERY]


def jobs(rows: list, arms: list, rd: str) -> list:
    out = []
    for name, c, q, seed, d in s8.jobs(rows, arms, rd):
        out.append((name, c | {"trace_over": True}, q, seed, d))
    return out
