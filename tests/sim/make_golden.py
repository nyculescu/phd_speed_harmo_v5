"""Golden rows of `run_one`: a few stored evaluation runs are repeated and their values written to one JSON file.

It runs simulations (about 5 runs of 1,800 s; a stored run took 70-120 s), so it is for a machine set aside for runs.

    python tests/sim/make_golden.py --out golden.json --work DIR [--code ROOT] [--workers 4] [--policies DIR --arms w0u250]
    python tests/sim/make_golden.py --compare golden_old.json golden_new.json

Made once on the reference code (A) and once on the code under test (B), B must repeat every value and side-file array of A.
A field or array only B holds is a new one, which RULES rule 3 allows: it is listed apart as an addition and fails nothing.
`--code ROOT` names the tree whose `v5b2` package is imported (default: this file's repository), so this one file also runs code
from before the audit fixes. It calls only `v5b2.freeway.evaluate.run_one((name, cfg, q, seed, run_dir))`, and a row without
`health` is fine.

The jobs repeat runs that are already stored, so no new seed is used:
- the no-control, p333 and lr400_16_1 rows of the E30 cell at seed 7489160, with the measurement pack as stored (analysis/vv/data/cf_replay_rows.jsonl);
- E30 no control at seed 7489603, whose stored row has one collision (CF screen);
- H2 (burst) no control at seed 7440203 (confirmatory 3 map), stored on older code, so its stored values are printed only.
`--policies DIR --arms a,b` adds stored policy rows, reading each checkpoint from DIR by its file name.

Nothing is written outside --work: unless V5B1_RUNS is set, the network cache goes there too.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing as mp
import os
import platform
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REPLAY_ROWS = REPO / "analysis" / "vv" / "data" / "cf_replay_rows.jsonl"
REPLAY_ARMS, REPLAY_SEED, Q = ("nc", "p333", "lr400_16_1"), 7489160, 5300.0
COLLISION = {"seed": 7489603, "stored": {
    "collisions": 1, "contact_steps": 281, "passed": 2106, "arrived": 2052, "ttc_net": 1469.0, "N": 642805.0, "all_delay": 212856.89642596466,
    "end_stop": 210.0, "end_stop2": 1015.0, "teleports": 0.0}}
BURST = {
    "name": "H2|nc", "seed": 7440203,
    "cfg": {"smooth": True, "ease": True, "lcAssertive": 1.4, "smooth_s": 8.0, "ease_max": 4.4, "tau_rise": 0.2, "taper_fast": True, "fix_x": True,
        "geom": "r2m3", "ctrl": {"env": {"perturb": {"kind": "burst", "cycle": 120.0}}}},
    "stored": {"collisions": 0, "passed": 2135, "ttc_net": 1124.0, "all_delay": 231139.6176920607}}
SKIP = frozenset({"cfg", "health"}) # cfg holds this run's folders; health is absent before the audit fixes and is written apart
# as analysis/c1/read_c1.py classes them: what a row says about its own making, and diagnostics that differ between machines
PROVENANCE = frozenset({"commit", "name", "cfg", "ctrl_sha256", "files", "m_st_file", "wall_s", "cell", "cell_spec", "arm", "learner"})
DIAGNOSTIC = frozenset({"tau_on_n", "tau_on_match", "tau_mismatch"})
DIAGNOSTIC_PREFIX = ("m_dec_", "lv_sum_", "lv_n_")


def key_of(name: str, q: float, seed: int) -> str:
    return f"{name}|{q:.0f}|{seed}"


def jobs(policies: str | None = None, arms: tuple = ()) -> list:
    """The fixed jobs. `stored` is the stored row (replay), a few stored values (the other two), or None (a policy)."""
    rows = {(r["name"].split("|", 1)[1], r["seed"]): r for r in map(json.loads, REPLAY_ROWS.open())}
    out = []
    for arm in REPLAY_ARMS + tuple(arms):
        r = rows[(arm, REPLAY_SEED)]
        cfg = json.loads(json.dumps(r["cfg"]))
        learner = "pt" in cfg["ctrl"]
        if learner:
            if not policies:
                raise SystemExit(f"{arm} is a policy: give --policies DIR")
            cfg["ctrl"]["pt"] = str(Path(policies) / Path(cfg["ctrl"]["pt"]).name)
            if not Path(cfg["ctrl"]["pt"]).is_file():
                raise SystemExit(f"{arm}: no checkpoint at {cfg['ctrl']['pt']}")
        out.append({"name": r["name"], "cfg": cfg, "q": Q, "seed": REPLAY_SEED, "pack": True, "stored": None if learner else r, "stored_binding": not learner})
    out.append({
        "name": "E30|nc", "cfg": json.loads(json.dumps(rows[("nc", REPLAY_SEED)]["cfg"])), "q": Q, "seed": COLLISION["seed"], "pack": True,
        "stored": COLLISION["stored"], "stored_binding": True})
    out.append({
        "name": BURST["name"], "cfg": json.loads(json.dumps(BURST["cfg"])), "q": Q, "seed": BURST["seed"], "pack": False,
        "stored": BURST["stored"], "stored_binding": False})
    return out


def _one(a: tuple) -> dict:
    """One run in its own process. Returns the row and, with the pack, a hash of each array in its side file."""
    from v5b2.freeway.evaluate import run_one
    name, cfg, q, seed, rd = a
    t0 = time.time()
    row = run_one((name, cfg, q, seed, rd))
    side = {}
    if isinstance(cfg.get("measure"), str) and row.get("m_st_file"):
        import numpy as np
        with np.load(Path(cfg["measure"]) / row["m_st_file"]) as z:
            side = {k: hashlib.sha256(f"{z[k].dtype}{z[k].shape}".encode() + z[k].tobytes()).hexdigest() for k in sorted(z.files)}
    return {"row": row, "side": side, "wall_s": round(time.time() - t0, 1)}


def values(row: dict) -> dict:
    """What is compared: every field but SKIP, after the JSON round trip a stored row went through."""
    return {k: v for k, v in json.loads(json.dumps(row)).items() if k not in SKIP}


def run(job_list: list, work: Path, workers: int) -> dict:
    """Runs the jobs, one process each. The caller has put the code under test first on sys.path; spawned workers inherit it,
    and the environment set here for them is put back afterwards."""
    work = Path(work).resolve()
    (work / "st").mkdir(parents=True, exist_ok=True)
    todo = []
    for j in job_list:
        cfg = {**j["cfg"], "measure": str(work / "st")} if j["pack"] else j["cfg"]
        todo.append((j["name"], cfg, j["q"], j["seed"], str(work / "rd")))
    before = {k: os.environ.get(k) for k in ("SUMO_HOME", "OMP_NUM_THREADS", "V5B1_RUNS")}
    os.environ.pop("SUMO_HOME", None)
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ.setdefault("V5B1_RUNS", str(work / "runs_root"))
    try:
        with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex:
            got = list(ex.map(_one, todo))
    finally:
        for k, v in before.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    out = {"rows": {}, "health": {}, "side": {}, "wall_s": {}}
    for j, g in zip(job_list, got):
        k = key_of(j["name"], j["q"], j["seed"])
        out["rows"][k], out["health"][k], out["side"][k], out["wall_s"][k] = values(g["row"]), g["row"].get("health"), g["side"], g["wall_s"]
    return out


def same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b or (math.isnan(a) and math.isnan(b))
    return type(a) is type(b) and a == b


def differs(a, b, path: str = "") -> list:
    """Every place where two JSON values differ, as 'path: a != b'. Dict keys are matched by name, so their order never matters;
    numbers must be equal exactly."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            p = f"{path}.{k}" if path else k
            if k not in a or k not in b:
                out.append(f"{p}: only in the {'second' if k not in a else 'first'}")
            else:
                out += differs(a[k], b[k], p)
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: {len(a)} != {len(b)} items"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in differs(x, y, f"{path}[{i}]")]
    return [] if same(a, b) else [f"{path}: {a!r} != {b!r}"]


def traffic_key(k: str) -> bool:
    return k not in PROVENANCE and k not in DIAGNOSTIC and not k.startswith(DIAGNOSTIC_PREFIX)


def against_stored(fresh: dict, stored: dict) -> list:
    """The stored traffic values a fresh row does not repeat. Only the stored row's keys are read: a newer row may hold more."""
    return [d for k in sorted(stored) if traffic_key(k) for d in (differs(stored[k], fresh[k], k) if k in fresh else [f"{k}: not in the fresh row"])]


def differs_on(ref: dict, new: dict, path: str) -> list:
    """differs on the keys of ref only; a key of ref that new lacks still differs. Below the top level every key counts."""
    return differs(ref, {k: new[k] for k in ref if k in new}, path)


def compare(a: dict, b: dict) -> list:
    """Golden files compared, a the reference: the job sets, and every row value and side-file hash of a. What only b holds is
    left to additions."""
    out = differs(sorted(a["rows"]), sorted(b["rows"]), "jobs")
    for k in sorted(set(a["rows"]) & set(b["rows"])):
        out += differs_on(a["rows"][k], b["rows"][k], k) + differs_on(a["side"][k], b["side"][k], f"{k} side file")
    return out


def additions(a: dict, b: dict) -> list:
    """The row fields and side-file arrays only b holds, per job both files hold."""
    out = []
    for k in sorted(set(a["rows"]) & set(b["rows"])):
        out += [f"{k}.{x}" for x in sorted(set(b["rows"][k]) - set(a["rows"][k]))]
        out += [f"{k} side file.{x}" for x in sorted(set(b["side"][k]) - set(a["side"][k]))]
    return out


def describe(root: Path) -> dict:
    """Where and on what the rows were made. Not compared."""
    commit = None
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        if subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout.strip():
            commit += " + uncommitted changes"
    except (OSError, subprocess.CalledProcessError):
        if (root / "COMMIT").is_file():
            commit = (root / "COMMIT").read_text().strip()
    info = Path("/proc/cpuinfo").read_text().splitlines() if Path("/proc/cpuinfo").exists() else []
    cpu = next((x.split(":", 1)[1].strip() for x in info if x.startswith("model name")), None)
    return {
        "code": str(root), "commit": commit, "python": platform.python_version(), "machine": platform.node(), "cpu": cpu,
        "made": time.strftime("%Y-%m-%d %H:%M:%S %z")}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    ap.add_argument("--work")
    ap.add_argument("--code", default=str(REPO))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--policies")
    ap.add_argument("--arms", default="")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"))
    a = ap.parse_args(argv)
    if a.compare:
        ref, new = (json.loads(Path(p).read_text()) for p in a.compare)
        bad, added = compare(ref, new), additions(ref, new)
        print("\n".join(bad[:50]) or "equal: the same jobs, and every row value and side file of the first repeated")
        print(f"{len(added)} addition(s) only in the second:", *added, sep="\n  ")
        return 1 if bad else 0
    if not (a.out and a.work):
        ap.error("--out and --work are needed to run")
    root = Path(a.code).resolve()
    if not (root / "v5b2" / "freeway" / "evaluate.py").is_file():
        ap.error(f"no v5b2 package under {root}")
    sys.path.insert(0, str(root))
    job_list = jobs(a.policies, tuple(x for x in a.arms.split(",") if x))
    out = {"meta": describe(root)} | run(job_list, Path(a.work), a.workers)
    Path(a.out).write_text(json.dumps(out, sort_keys=True))
    for j in job_list:
        k = key_of(j["name"], j["q"], j["seed"])
        h = out["health"][k]
        vs = "no stored values" if j["stored"] is None else f"{len(against_stored(out['rows'][k], j['stored']))} stored value(s) not repeated"
        print(k, f"{out['wall_s'][k]} s", "collisions", out["rows"][k]["collisions"], "health", None if h is None else (h["status"], h["fatal"]), "|", vs, flush=True)
    print("wrote", a.out, "from", out["meta"]["commit"], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
