"""T1113 (V649 #3, V650): rules-only screen of hidden human-driver conditions on T1108's 40 tuning scenarios. No training.
It offers the names evaluate_slice.py and T1107's scripts read from their study module; T1108's study supplies the draws and the arms."""
import copy
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("study_t1108", HERE.parent / "t1108" / "study.py")
s8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s8)

# T1107's scripts (checks.py, tbcheck.py) import T1108's names from here; the names below override
globals().update({k: v for k, v in vars(s8).items() if not k.startswith("_") and k not in ("HERE", "Path") and not isinstance(v, type(copy))})
RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1113")
TRAININGS = ("M5",)     # report rows only; its finals are T1108's pinned copies
SEEDS = s8.SEEDS_TUNE     # 7,522,000-039, as stage T and T1109 used them
SHARES = (0.25, 0.5)
BASE = "3ex2"
RULES = tuple(sorted(s8.ARMS["rules"]))     # 26 controllers and no control
POLICY = tuple(f"M5c{i}" for i in range(s8.LEARNERS))
# condition -> row keys added to every arm; each is one change against the nominal plant (protocol t1113.md §2)
CONDITIONS = {
    "nominal": {},
    "close": {"tau_scale": 0.7},
    "rain": {"weather": "heavy"},
    "bold": {"hdv_tune": {"lcAssertive": 2.0}},
    "shy": {"hdv_tune": {"lcAssertive": 1.0}},
    "trucks": {"truck_share": 0.133},
}
NOMINAL = {"tau_scale": 0.8, "lcAssertive": 1.4, "truck_share": 0.075}     # the plant's own values, for the read-back check
STORED = {"nc", "p333", BASE, "3E-L", *POLICY}     # arms with nominal rows from T1109 on these seeds
# arms that may be picked for a measure other than delay: not shown slower than 3ex2 by more than 1 % in T1108's stored evaluation
# (300 scenarios, nominal plant; t1113.md §4.2). The six left out read 2.6 % to 21 % slower there.
SLOW = ("r4a1", "a4400_10_1", "p222", "copy", "p111", "nc")
FAST = tuple(a for a in RULES if a not in SLOW)


def arm_names() -> list:
    return list(RULES) + list(POLICY)


def load_scenarios(conds=None) -> list:
    out = []
    for c in conds or CONDITIONS:
        for s in SEEDS:
            q0, q1, share = s8.draws(s, *SHARES)
            out.append({"id": f"{c}|{s}", "part": c, "cond": c, "seed": s, "share": share, "start": q0, "end": q1})
    return out


def cond_cfg(arm: str, cond: str, share: float, ramp: tuple | None, readback: bool = False) -> dict:
    c = s8.arm_cfg(arm, share, ramp)
    add = copy.deepcopy(CONDITIONS[cond])
    if set(add) & set(c):
        raise ValueError(f"condition {cond} would overwrite {sorted(set(add) & set(c))} of arm {arm}")
    c |= add
    if readback:
        c["readback"] = True
    return c


def jobs(rows: list, arms: list, rd: str) -> list:
    return [(f"{x['id']}|{a}", cond_cfg(a, x["cond"], x["share"], (x["start"], x["end"]), bool(x.get("readback"))), x["start"], x["seed"], rd)
            for x in rows for a in arms]
