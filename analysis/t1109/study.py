"""T1109 (V637): scripted arms that test actuators beyond the bound time gap, on T1108's 40 tuning scenarios. No training.
It offers the names evaluate_slice.py reads from its study module; T1108's study supplies the scenarios' draws and the stored arms."""
import copy
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("study_t1108", HERE.parent / "t1108" / "study.py")
s8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s8)

# T1107's scripts (checks.py, tbcheck.py, used by envelope.py null) import T1108's names from here; the names below override
globals().update({k: v for k, v in vars(s8).items() if not k.startswith("_") and k not in ("HERE", "Path") and not isinstance(v, type(copy))})
RUNS = Path("/home/catalin/work/phd/v5b1_runs/t1109")
ARMS, LEARNERS, policy_path, jobs = s8.ARMS, s8.LEARNERS, s8.policy_path, s8.jobs
TRAININGS = ("M5",)     # the reference policy; its finals are T1108's pinned copies
SEEDS = s8.SEEDS_TUNE     # 7,522,000-039: tuning seeds, as stage T used them
SHARES = (0.25, 0.5)
BASE = "3ex2"
M1, M2 = (0.0, 294.72), (1489.02, 1783.74)     # the two acceleration lanes, metres from the 3a start
UP = 300.0


def _arm(env: dict | None = None, **ctrl) -> dict:
    c = copy.deepcopy(ARMS["rules"][BASE])
    c["ctrl"]["env"] = c["ctrl"].get("env", {}) | (env or {})
    c["ctrl"] |= ctrl
    return c


def _gap(tau: float, *x, side: bool = False) -> dict:
    return _arm({"off_gap": {"tau": tau, "x": [list(s) for s in x]} | ({"merge_side": True} if side else {})})


def _cap(length: float, kmh: int, th: float) -> dict:
    return _arm({"speed_action": True, "speed_caps": [None, 70, 50]},
                cap_ahead={"x": [M2[0] - length, M2[0]], "r": 400.0, "th": th, "cap": 1 if kmh == 70 else 2})


APPROACH2 = (M2[0] - UP, M2[1])
NEW = {
    # a longer gap for ALKS the V2V rule does not bind
    "G4a_20": _gap(2.0, M2), "G4a_24": _gap(2.4, M2),
    "Gap_20": _gap(2.0, APPROACH2), "Gap_24": _gap(2.4, APPROACH2),
    "Gboth_20": _gap(2.0, (M1[0] - UP, M1[1]), APPROACH2),
    "Gside_20": _gap(2.0, APPROACH2, side=True), "Gside_24": _gap(2.4, APPROACH2, side=True),
    # a longer longest level for bound ALKS (level 0 of the rule)
    "L0_20": _arm({"headways": [2.0, 1.2, 1.0, 0.8]}), "L0_24": _arm({"headways": [2.4, 1.2, 1.0, 0.8]}),
    # a speed cap before the second merge while the next 400 m are slow
    "S600_70": _cap(600.0, 70, 15.0), "S600_50": _cap(600.0, 50, 10.0),
    "S1000_70": _cap(1000.0, 70, 15.0), "S1000_50": _cap(1000.0, 50, 10.0),
    # mainline ALKS leave the merge-side lane in the last 500 m before the second merge
    "A500": _arm({"lane_action": True}, keep_left={"x": [M2[0] - 500.0, M2[0]], "lane": 0}),
    # the level may change every 5 s
    "H5": _arm({"hold": 5.0}),
}
# each new actuator switched on but set to do nothing: its row must equal 3ex2's on every key
NULL = {
    "N_gap": _gap(1.6, M2),
    "N_cap": _arm({"speed_action": True, "speed_caps": [None, 70, 50]}, cap_ahead={"x": [M2[0] - 600.0, M2[0]], "r": 400.0, "th": 0.0, "cap": 1}),
    "N_lane": _arm({"lane_action": True}, keep_left={"x": [M2[0], M2[0]], "lane": 0}),
}
ARMS["rules"] |= NEW | NULL
REFERENCE = ("nc", "p333", BASE, "3E-L")


def arm_names() -> list:
    return list(REFERENCE) + sorted(NEW) + [f"M5c{i}" for i in range(LEARNERS)]


def load_scenarios() -> list:
    out = []
    for s in SEEDS:
        q0, q1, share = s8.draws(s, *SHARES)
        out.append({"id": f"T|{s}", "part": "T", "seed": s, "share": share, "start": q0, "end": q1})
    return out
