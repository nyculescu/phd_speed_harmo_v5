"""Post hoc, audit 2026-11-26, report-only (V727): braking events that reach the 4.5 m/s² cap, and that go beyond it, per 1,000
vehicle-km and per vehicle class, for every arm of Plan B's cell S in the stored S6 rows. Block "S" of results/metrics_model.json
(no control) is reproduced value by value before any other arm is written. Nothing is simulated, no seed is used and no stored
verdict is read.

usage: model_rates.py [--workers N] [--out PATH]"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from analysis.audit1 import metrics as am # noqa: E402

CELL = "S"
ROWS, SIDE = am.STUDIES["s6"][0]
STORED = am.OUT / "metrics_model.json"
OUT = am.OUT / "metrics_model_arms.json"
MAX_WORKERS = 4
RATES = ("reach45_per_1000_km", "beyond45_per_1000_km", "events_per_1000_km", "at_cap_share_multiple_of_0.5_s")


def block(rs: list) -> dict:
    """One arm's block, by the formula of metrics.model(): sums over its runs, per class."""
    x = {c: np.sum([d["side"]["x32"][c] for d in rs], axis=0) for c in am.CLASSES}
    t = {c: np.sum([d["side"]["tol"][f"{am.TOL:g}"][c] for d in rs], axis=0) for c in am.CLASSES}
    km = {c: sum(d["dist_c"][c] for d in rs) / 1000.0 for c in am.CLASSES}
    return {"runs": len(rs)} | {c: {
        "vehicle_km": km[c], "events": int(x[c][0]), "reach45": int(t[c][0]), "beyond45": int(t[c][1]),
        "events_per_1000_km": 1000.0 * x[c][0] / km[c], "reach45_per_1000_km": 1000.0 * t[c][0] / km[c], "beyond45_per_1000_km": 1000.0 * t[c][1] / km[c],
        "at_cap_events": int(x[c][4]), "at_cap_share_multiple_of_0.5_s": float(x[c][5] / x[c][4]) if x[c][4] else None,
        "all_events_share_multiple_of_0.5_s": float(x[c][7] / x[c][0]) if x[c][0] else None} for c in am.CLASSES}


def by_arm(recs: list, cell: str = CELL) -> dict:
    """arm -> block, in the records' order; a record of another cell stops the reading."""
    by = defaultdict(list)
    for d in recs:
        c, arm = d["name"].split("|", 1)
        if c != cell:
            raise ValueError(f"{d['name']} {d['seed']}: a record of another cell than {cell}")
        by[arm].append(d)
    return {arm: block(rs) for arm, rs in by.items()}


def differences(got: dict, stored: dict, path: str = "") -> list:
    """Every leaf that is not equal in the two blocks, exactly; a key in one only counts."""
    out = []
    for k in sorted(set(got) | set(stored)):
        p = f"{path}{k}"
        if k not in got or k not in stored:
            out.append(p)
        elif isinstance(got[k], dict) and isinstance(stored[k], dict):
            out += differences(got[k], stored[k], p + ".")
        elif got[k] != stored[k]:
            out.append(p)
    return out


def leaves(d: dict) -> int:
    return sum(leaves(v) if isinstance(v, dict) else 1 for v in d.values())


def group(arm: str) -> str:
    if arm == "nc":
        raise ValueError("no control is not a controlled arm")
    return "learned policy" if arm in am.V3W else "selector" if arm.startswith("MPC") else "rule"


def ranges(arms: dict) -> dict:
    """Per class and rate: the lowest and the highest controlled arm, no control's value, and how many controlled arms lie above it."""
    if "nc" not in arms:
        raise ValueError("no control is missing: the ranges are read beside it")
    names = sorted(a for a in arms if a != "nc")
    out = {"arms": len(names), "names": names, "groups": {g: sum(group(a) == g for a in names) for g in ("rule", "selector", "learned policy")}}
    for c in am.CLASSES:
        out[c] = {}
        for k in RATES:
            v = {a: arms[a][c][k] for a in names if arms[a][c][k] is not None}
            nc = arms["nc"][c][k]
            if not v: # no controlled arm has an event at the cap in this class
                out[c][k] = {"no_control": nc, "min": None, "max": None}
                continue
            lo, hi = min(v, key=v.get), max(v, key=v.get)
            out[c][k] = {
                "no_control": nc, "min": v[lo], "min_arm": lo, "max": v[hi], "max_arm": hi,
                "arms_above_no_control": int(sum(x > nc for x in v.values())) if nc is not None else None,
                "by_group": {g: [min(x), max(x)] for g in out["groups"] for x in [[v[a] for a in v if group(a) == g]] if x}}
    return out


def _slim(a: tuple) -> list:
    lines, st = a
    return [am.slim(json.loads(x), Path(st)) for x in lines]


def compute(workers: int = MAX_WORKERS, size: int = 60) -> dict:
    lines = [x for x in (am.RUNS / ROWS).read_text().splitlines() if f'"name": "{CELL}|' in x] # a first cut; the parsed name decides below
    chunks = [(lines[i:i + size], str(am.RUNS / SIDE)) for i in range(0, len(lines), size)]
    if workers <= 1:
        parts = [_slim(c) for c in chunks]
    else:
        with mp.get_context("fork").Pool(min(workers, MAX_WORKERS)) as p:
            parts = p.map(_slim, chunks, chunksize=1)
    recs = [d for part in parts for d in part if d["name"].startswith(CELL + "|")]
    arms = by_arm(recs)
    stored = json.loads(STORED.read_text())[CELL]
    diff = differences(arms["nc"] | {"arm": "no control"}, stored)
    if diff:
        raise SystemExit(f"no control's block is not the stored one: {diff}")
    return {
        "cell": CELL, "rows": ROWS, "side_files": SIDE, "rows_read": len(recs),
        "no_control_reproduced": {"stored": str(STORED.relative_to(ROOT)), "block": CELL, "values_compared": leaves(stored), "differences": diff},
        "arms": arms, "ranges": ranges(arms)}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workers", type=int, default=MAX_WORKERS)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    res = compute(a.workers)
    used = ("analysis/audit1/model_rates.py", "analysis/audit1/metrics.py")
    code = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in used}
    a.out.write_text(json.dumps({"label": am.LABEL, "decision": "V727", "tolerance_m_s2": am.TOL, "runs_root": str(am.RUNS), "code_sha256": code} | res, indent=1) + "\n")
    print("wrote", a.out, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
