"""Confirmatory 3 (V378): plant, conditions, seeds, rule families and the statistic, in one place."""
import gzip
import itertools
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PLANT = json.load(open(HERE / "plant_c3.json"))
H10 = {"hold": 10.0}
COND = {"S": None,
        "X1": {"kind": "slowdown", "edge": "4", "limit_kmh": 25, "dur": 120.0, "times": [600.0, 1200.0], "taper": 20.0},
        "X2": {"kind": "slowdown", "edge": "3", "limit_kmh": 30, "dur": 180.0, "times": [700.0], "taper": 20.0},
        "H1": {"kind": "truck", "cap_kmh": 50, "period": 300.0, "first": 360.0},
        "H2": {"kind": "burst", "cycle": 120.0},
        # Plan B cells (planb.md §4.2, V480)
        "SURGE": {"kind": "surge", "profile": [[0.0, 600.0, 5300.0], [600.0, 1200.0, 6000.0], [1200.0, 1800.0, 4600.0]]},
        "TRUCK": {"kind": "truck_fixed", "n": 10, "first": 360.0, "spacing": 80.0, "cap_kmh": 40.0, "route": "main", "lane": 0}}
CONF3_CELLS = ("S", "X1", "X2", "H1", "H2")     # confirmatory 3's own conditions; its loops never reach the Plan B cells above
PRIMARY = ("X1", "X2")
Q = 5300.0
LEVELS = (4090.0, 4600.0, 5300.0)
SEEDS_CHECK = range(7_440_065, 7_440_075)
SEEDS_TUNE = range(7_440_160, 7_440_180)
SEEDS_TRACE = range(7_440_180, 7_440_190)
SEEDS_EVAL = range(7_440_200, 7_440_220)
SEED0, PER_WORKER, FIRST_WORKER, LEARNERS, ENVS, UPDATES, NET_SEED = 7_451_320, 520, 9, 5, 3, 500, 20261205


def families() -> dict:
    """form -> {rule: ctrl}. Levels: 0 = 1.6, 1 = 1.2, 2 = 1.0, 3 = 0.8 s."""
    f = {"uniform": {"p333" if k == 3 else f"u{k}": {"cav_rule": [k, k, k]} for k in range(4)}}
    f["zone"] = {"z" + "".join(map(str, p)): {"pattern": list(p)} for p in itertools.product((1, 3), repeat=5) if len(set(p)) > 1}
    f["on4a"] = {f"r4a{k}": {"road_levels": {"4a": k}} for k in range(3)}
    f["local"] = {f"lr{r}_{th}_{k}": {"local_rule": {"r": r, "th": th, "level": k}} for r in (400, 1000) for th in (10, 13, 16) for k in (1, 2)}
    f["adapt4a"] = {f"a4{r}_{th}_{k}": {"adaptive_4a": {"r": r, "th": th, "level": k, "road_level": k}} for r in (400, 1000) for th in (10, 13, 16) for k in (1, 2)}
    f["own"] = {f"os{k}_{th}_{c}": {"own_state": {"level": k, "th": th, "crowd": c}} for k in (1, 0) for th in (10, 15) for c in (0, 10)}
    return f


def cfg(ctrl: dict, cond: str, plant: dict | None = None) -> dict:
    x = COND[cond]
    if not ctrl:
        return {**(plant or PLANT), **({"ctrl": {"env": {"perturb": x}}} if x else {})}
    return {**(plant or PLANT), "ctrl": {**ctrl, "env": {**H10, **({"perturb": x} if x else {})}}}


def load(*files) -> dict:
    """(name, q) -> seed -> row. Plain or gzipped JSON lines. A row given twice stops the reading."""
    T = defaultdict(dict)
    for f in files:
        with (gzip.open(f, "rt") if str(f).endswith(".gz") else open(f)) as h:
            for line in h:
                r = json.loads(line)
                A = T[(r["name"], r["q"])]
                if r["seed"] in A:
                    raise ValueError(f"duplicate row {r['name']} {r['q']} {r['seed']} in {f}")
                A[r["seed"]] = r
    return T


REQUIRED = ("all_delay", "ttc_net", "passed", "dist_step", "ttc_half")


def check_rows(T: dict, n: int) -> None:
    """Every arm is complete and holds the metrics the reading uses. Only counters may be absent."""
    for (name, q), A in T.items():
        assert len(A) == n, (name, q, len(A))
        for r in A.values():
            for k in REQUIRED:
                assert r.get(k) is not None, (name, q, r["seed"], k)


# evaluate.run_one writes these counts on their first hit only, so an absent one reads 0. end_stop2 exists only on plants with lane 4a,
# and tau_* and lv_* only where the environment has levels (CavEnv): in a no-control row they are not measured, and prerun.py reads
# them there as 0. The split and ramp-2 instrument counts are left out, as absent there can mean the instrument was off.
COUNTERS = ("ttc3", "ttc2", "ttc15", "sev3", "b3_step", "b45_step", "b7_step", "alks_b3_step", "alks_b45_step", "alks_b7_step", "alks_full_events", "alks_full_moving",
            "alks_full_creep", "free_brake_alks", "free_brake_alks_step", "undertakes", "pass_merging", "pass_lane_change", "pass_straight", "pass_side_by_side",
            "end_stop2", "tau_mismatch", "tau_on_n", "tau_on_match")
COUNTER_PREFIXES = ("ttc3_", "ttc2_", "ttc15_", "sev3_", "lv_sum_", "lv_n_")


def val(row: dict, key: str) -> float:
    """A counter that never fired is absent from the row and reads 0. A None, or any other absent key, stops the reading."""
    if key in row:
        if row[key] is None:
            raise ValueError(f"{key} is None in row {row.get('name')} {row.get('q')} {row.get('seed')}")
        return float(row[key])
    if key in COUNTERS or key.startswith(COUNTER_PREFIXES):
        return 0.0
    raise ValueError(f"{key} is absent from row {row.get('name')} {row.get('q')} {row.get('seed')} and is not a first-hit counter")


def raw(A: dict, B: dict, key: str, sign: int = -1, pct=(1.25, 98.75)) -> tuple:
    """Median of paired differences over the reference's median, in %, higher is better; percentile bootstrap, denominator fixed.
    Thresholds read these unrounded values."""
    ds = sorted(set(A) & set(B))
    if not ds:
        raise ValueError("no paired seeds")
    ref = max(float(np.median([val(B[k], key) for k in ds])), 1e-9)
    d = np.array([sign * (val(A[k], key) - val(B[k], key)) / ref * 100 for k in ds])
    rng = np.random.default_rng(20261104)
    lo, hi = np.percentile(np.median(d[rng.integers(0, len(d), (20000, len(d)))], axis=1), pct)
    return float(np.median(d)), float(lo), float(hi)


def effect(A: dict, B: dict, key: str, sign: int = -1, pct=(1.25, 98.75)) -> tuple:
    """The same, rounded for tables."""
    return tuple(round(x, 1) for x in raw(A, B, key, sign, pct))


def med(A: dict, key: str) -> float:
    return float(np.median([val(x, key) for x in A.values()]))


def paired_median(A: dict, B: dict, key: str) -> float:
    """Median of A minus B over paired seeds, in the metric's own units."""
    ds = sorted(set(A) & set(B))
    return float(np.median([val(A[k], key) - val(B[k], key) for k in ds]))


def collisions(A: dict) -> float:
    return float(sum(val(x, "collisions") for x in A.values()))
