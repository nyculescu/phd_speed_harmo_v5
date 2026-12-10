"""G-B1 smoke (v5b6_g1.md §6), on a rental only (V483). An untrained policy with inputs "priv", the move action and stage 1's clock
drives plant-c4 episodes through evaluate.run_one, on R295 and R445. It passes if every row is finite and 52 wide, no input stays
constant over all episodes (V387), traced samples agree with reads that do not use the code under test (the merge distances
from the network's coordinates, the side neighbours from the adjacent lanes' vehicle lists), and stage 2's B6 rows are
repeated exactly, so the stored arms' path is unchanged.
usage: inputs_smoke.py OUT WORKERS"""
import json
import multiprocessing as mp
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis" / "c4"), str(ROOT / "analysis" / "g1")]
import s01     # noqa: E402
import s2     # noqa: E402

SEEDS = (7_528_921, 7_528_925)     # the smoke block; 7,528,925 has a slowdown
CELLS = (s2.TUNE[0], s2.R445)
TRACE_S = 30.0
MERGE_TOL_M = 5.0     # junction lengths separate the lane-length frame from the coordinates
CLEAR_M = 10.0     # neighbours compared only when no candidate is beside the car
EDGE_M = 100.0     # and the car is this far from both ends of its road, so its neighbours within GAP_NORM are on it
GAP_TOL_M = 5.0     # SUMO's gap subtracts the minimum gap, which the lane-list gap does not
ACT = {"inputs": "priv", "move_action": True, "event_clock": dict(s01.EVENT_CLOCK), "decision": s01.CLOCK_STEP}


def checkpoint(path: Path) -> None:
    import torch
    from v5b2.freeway import environments as be, train_per_cav as tp
    torch.manual_seed(20261210)
    sizes = be.cav_sizes(**ACT)
    torch.save({"net": tp.Net(*sizes).state_dict(), "scale": 1.0, "u": 0, "n_local": sizes[0], "n_act": sizes[1],
                "act_env": tp.acts_through(ACT)}, path)


def cfg(ce: dict, seed: int, pt: str) -> dict:
    import g1
    return g1.policy_cfg(pt, ce, s01.scenario(seed))


def lane_x(ls, lane: str, end: bool = False) -> float:
    return ls.lane.getShape(lane)[-1 if end else 0][0]


def trace(ls, env, v: str, row: dict) -> dict:
    """The row against reads of the scene that do not use _n_rows: positions from coordinates, side neighbours from the adjacent
    lanes' vehicle lists (lane index + 1 is the left)."""
    out = {"t": env.sim.t, "v": v}
    road, lane = ls.vehicle.getRoadID(v), ls.vehicle.getLaneID(v)
    if road.startswith(":") or road in ("r", "rj", "r2", "rj2") or lane in ("3a_0", "4a_0"):
        return out
    vx = ls.vehicle.getPosition(v)[0]
    merges = [(lane_x(ls, a), lane_x(ls, a, True)) for a in ("3a_0", "4a_0")]
    nxt = next((m for m in merges if m[1] > vx), None)
    if nxt and abs(row["merge_to_start"]) < 3.4:
        out["merge_err_m"] = abs(row["merge_to_start"] * 1000.0 - (nxt[0] - vx))
    i, n, p = ls.vehicle.getLaneIndex(v), ls.edge.getLaneNumber(road), ls.vehicle.getLanePosition(v)
    if p < EDGE_M or ls.lane.getLength(lane) - p < EDGE_M:
        return out
    s = ls.vehicle.getSpeed(v)
    for side, j in (("left", i + 1), ("right", i - 1)):
        if not 0 <= j < n:
            continue
        cars = [(ls.vehicle.getLanePosition(w), w) for w in ls.lane.getLastStepVehicleIDs(f"{road}_{j}")]
        if any(abs(q - p) < CLEAR_M for q, _ in cars):
            continue
        ahead = min((x for x in cars if x[0] > p), default=None)
        behind = max((x for x in cars if x[0] < p), default=None)
        for where, mine, gap in (("ahead", ahead, lambda q, w: q - ls.vehicle.getLength(w) - p),
                                 ("behind", behind, lambda q, w: p - ls.vehicle.getLength(v) - q)):
            if mine is None or gap(*mine) > 90.0:
                continue
            g, dv = row[f"{side}_{where}_gap"] * 100.0, row[f"{side}_{where}_dv"]
            want = min(max((ls.vehicle.getSpeed(mine[1]) - s) / 10.0, -1.0), 1.0)
            out[f"{side}_{where}"] = abs(g - gap(*mine)) <= GAP_TOL_M and abs(dv - want) <= 1e-6
    return out


def episode(job: tuple) -> dict:
    """One run with the rows recorded: per input min, max and clip count; traced samples every TRACE_S s."""
    name, c, q, seed, rd = job
    import libsumo as ls
    from v5b2.freeway import environments as be, evaluate as ev
    spec = be.INPUTS["priv"]
    lo, hi = np.array([s[1] for s in spec.values()]), np.array([s[2] for s in spec.values()])
    acc = {"n": 0, "min": np.full(len(spec), np.inf), "max": np.full(len(spec), -np.inf), "clip": np.zeros(len(spec)), "bad": 0, "trace": []}
    orig, nxt_t = be.CavEnv._n_rows, [0.0]

    def rec(self, ids, glob):
        rows = orig(self, ids, glob)
        if rows:
            a = np.array(rows, dtype=np.float64)
            acc["bad"] += int(a.shape[1] != len(spec) or not np.isfinite(a).all())
            acc["n"] += len(a)
            acc["min"], acc["max"] = np.minimum(acc["min"], a.min(0)), np.maximum(acc["max"], a.max(0))
            acc["clip"] += ((a <= lo) | (a >= hi)).sum(0)
            if self.sim.t >= nxt_t[0]:
                nxt_t[0] = self.sim.t + TRACE_S
                for v, r in list(zip(ids, rows))[:3]:
                    acc["trace"].append(trace(ls, self, v, dict(zip(spec, r))))
        return rows

    be.CavEnv._n_rows = rec
    try:
        row = ev.run_one(job)
    finally:
        be.CavEnv._n_rows = orig
    return {"name": name, "collisions": row.get("collisions"), "N": row.get("N"), **{k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in acc.items()}}


def main(out: Path, w: int) -> int:
    out.mkdir(parents=True, exist_ok=True)
    pt = out / "untrained_priv.pt"
    checkpoint(pt)
    jobs = [(f"G1|{ce['id']}|{s}", cfg(ce, s, str(pt)), s01.scenario(s)["start"], s, str(out / "rd")) for ce in CELLS for s in SEEDS]
    with mp.get_context("spawn").Pool(min(w, len(jobs))) as p:
        eps = p.map(episode, jobs)
    from v5b2.freeway import environments as be, evaluate as ps
    spec = list(be.INPUTS["priv"])
    n = sum(e["n"] for e in eps)
    lo, hi = np.min([e["min"] for e in eps], 0), np.max([e["max"] for e in eps], 0)
    clip = np.sum([e["clip"] for e in eps], 0) / max(n, 1)
    dead = [k for k, a, b in zip(spec, lo, hi) if a == b]
    tr = [t for e in eps for t in e["trace"]]
    merge = [t["merge_err_m"] for t in tr if "merge_err_m" in t]
    sides = {f"{s}_{w}": [t[f"{s}_{w}"] for t in tr if f"{s}_{w}" in t] for s in ("left", "right") for w in ("ahead", "behind")}
    s2.s01.run_jobs(s2.b6_jobs(str(out / "rd")), out / "b6.jsonl", w, ps.run_one, out / "runs_b6.json")
    b6 = s2.b6_identity({r["name"]: r for r in map(json.loads, (out / "b6.jsonl").read_text().splitlines())})
    verdict = {"rows": n, "bad_rows": sum(e["bad"] for e in eps), "dead": dead,
               "clipped": {k: round(float(c), 4) for k, c in zip(spec, clip)}, "range": {k: [float(a), float(b)] for k, a, b in zip(spec, lo, hi)},
               "merge": {"n": len(merge), "max_err_m": max(merge, default=None)},
               "sides": {k: {"n": len(v), "agree": sum(v)} for k, v in sides.items()}, "b6": b6,
               "episodes": [{k: e[k] for k in ("name", "collisions", "N", "n")} for e in eps]}
    verdict["pass"] = bool(n and not verdict["bad_rows"] and not dead and merge and max(merge) <= MERGE_TOL_M
                           and all(v and all(v) for v in sides.values()) and b6["pass"])
    (out / "inputs_smoke.json").write_text(json.dumps(verdict, indent=1))
    print(f"inputs smoke {'PASS' if verdict['pass'] else 'FAIL'}: rows {n}, bad {verdict['bad_rows']}, dead {dead}, merge {verdict['merge']}, "
          f"sides {verdict['sides']}, B6 {b6['pass']}", flush=True)
    return 0 if verdict["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), int(sys.argv[2])))
