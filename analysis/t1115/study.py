"""T1115 (V662): screen of the gap command's return rate (`tau_rise`). No training, no new seed: T1111's 12 scenarios are replayed
with the trace on at slower rates. An arm of this study is "ARM@RATE"."""
import copy
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("study_t1111", HERE.parent / "t1111" / "study.py")
s11 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s11)

# T1107's scripts import T1108's names from here; the names below override
globals().update({k: v for k, v in vars(s11).items() if not k.startswith("_") and k not in ("HERE", "Path") and not isinstance(v, type(copy))})
RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1115")
BASE = Path("/home/catalin/work/phd/v5b1_runs/t1111/eval")     # T1111's traced rows at the plant's rate
BASE_RATE = 0.2
RATES = (0.1, 0.05, 0.02)
LEARNER_ARMS = [f"{s11.POLICY}c{i}" for i in range(s11.LEARNERS)]
RULES = ["p111", "p333", "3ex2", "3ex1"]
CHECK_ARMS = ["3ex1@0.2", "nc@0.02"]     # 3ex1 has no traced row at 0.2; no control has no command, so the rate must change nothing
RUN_ARMS = [f"{a}@{r}" for r in RATES for a in RULES + LEARNER_ARMS] + CHECK_ARMS


def split(arm: str) -> tuple:
    a, r = arm.split("@")
    return a, float(r)


def jobs(rows: list, arms: list, rd: str) -> list:
    out = []
    for x in rows:
        for arm in arms:
            a, r = split(arm)
            c = s11.arm_cfg(a, x["share"], (x["start"], x["end"])) | {"trace_over": True, "tau_rise": r}
            out.append((f"{x['id']}|{arm}", c, x["start"], x["seed"], rd))
    return out
