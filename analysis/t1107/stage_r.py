"""T1107 §4, stage R: no control in steady traffic at the 7 training levels and 7 shares, 20 seeds (980 runs). Writes refs.json: per share
and level, the median per second of braking at 3 m/s², TTC below 3 s and vehicles in the system, as round 1's stage 0c; and prints the
49-cell table with each cell's second-half against first-half vehicles in the system (non-stationary above +10 %, disclosed).
usage: stage_r.py run|read OUT WORKERS"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from study import LEVELS, REF_SHARES, SEEDS_R, arm_cfg
from v5b2.freeway import evaluate as ps

NONSTATIONARY = 1.10


def name(share: float) -> str:
    return f"R{round(share * 1000)}|nc"


def arms() -> dict:
    return {name(s): arm_cfg("nc", s, None, perturb=None) for s in REF_SHARES}


def load(f: Path) -> dict:
    T = defaultdict(dict)
    for line in f.read_text().splitlines():
        r = json.loads(line)
        T[(r["name"], r["q"])][r["seed"]] = r
    return T


def val(r: dict, k: str) -> float:
    return float(r.get(k) or 0.0)


def refs(T: dict) -> dict:
    out = {}
    for s in REF_SHARES:
        out[str(s)] = {str(q): [round(float(np.median([val(x, k) / x["steps"] for x in T[(name(s), q)].values()])), d) for k, d in (("brake3", 3), ("E30", 3), ("N", 1))]
                       for q in LEVELS}
    return out


def drift(T: dict) -> dict:
    """Per cell: the median over seeds of second-half over first-half vehicles in the system or waiting."""
    return {str(s): {str(q): round(float(np.median([val(x, "n_h2") / max(val(x, "n_h1"), 1.0) for x in T[(name(s), q)].values()])), 3) for q in LEVELS}
            for s in REF_SHARES}


if __name__ == "__main__":
    mode, out, w = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    f = out / "stage_r.jsonl"
    if mode == "run":
        ps.matrix(arms(), LEVELS, SEEDS_R, f, w, str(out / "rd"))
    T = load(f)
    bad = [(k, len(v)) for k, v in T.items() if len(v) != len(SEEDS_R)]
    if len(T) != len(REF_SHARES) * len(LEVELS) or bad:
        raise SystemExit(f"stage R incomplete: {len(T)} cells, short {bad[:5]}")
    R, D = refs(T), drift(T)
    if not all(np.isfinite(x) and x >= 0 for t in R.values() for v in t.values() for x in v) or not all(v[2] > 0 for t in R.values() for v in t.values()):
        raise SystemExit(f"stage R references not finite and positive: {R}")
    labels = [f"{s}|{q}" for s, t in D.items() for q, x in t.items() if x > NONSTATIONARY]
    (out / "refs.json").write_text(json.dumps({"refs": R, "drift": D, "nonstationary": labels}, indent=1))
    print("share \\ level", *(f"{q:.0f}" for q in LEVELS))
    for s in REF_SHARES:
        print(f"{s:<6}", *(f"{R[str(s)][str(q)][2]:7.1f}/{D[str(s)][str(q)]:.2f}" for q in LEVELS))
    print("cells: vehicles in the system per second / second half over first half; non-stationary (> +10 %):", labels or "none", flush=True)
