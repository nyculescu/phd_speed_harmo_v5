"""T1107 §6 evaluation of one machine's slice: scenarios with index % 6 == SLICE, for the rule and no-control arms or the policy arms.
A failed run is re-run once; a second failure drops the scenario from every arm (T-D7): drops.json lists it, the reader leaves it out.
Each run has its own one-worker process pool, so a worker that dies without a Python exception fails only its own run.
A restart keeps the earlier failures; the policy slice skips the scenarios the rule slice dropped.
usage: evaluate_slice.py rules|policies SLICE OUT WORKERS"""
import json
import multiprocessing as mp
import os
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path

from study import ARMS, LEARNERS, TRAININGS, jobs, load_scenarios, policy_path
from v5b2.freeway import evaluate as ps

MACHINES = 6


def trainings() -> list:
    """ONLY_TRAININGS="M1 M2" evaluates those trainings' policies now; a later run without it adds the rest (resume skips done rows)."""
    only = os.environ.get("ONLY_TRAININGS", "").split()
    return [m for m in TRAININGS if not only or m in only]


def arms(kind: str) -> list:
    if kind == "rules":
        return sorted(ARMS["rules"])
    missing = [str(policy_path(m, i)) for m in trainings() for i in range(LEARNERS) if not policy_path(m, i).exists()]
    if missing:
        raise SystemExit(f"policies missing: {missing[:3]} and {len(missing) - 3 if len(missing) > 3 else 0} more")
    return [f"{m}c{i}" for m in trainings() for i in range(LEARNERS)]


def isolated(fn, j):
    with ProcessPoolExecutor(1, mp_context=mp.get_context("spawn")) as ex:
        return ex.submit(fn, j).result()


def run(todo: list, f: Path, w: int, fn=ps.run_one) -> list:
    failed = []
    with ThreadPoolExecutor(w) as tx, f.open("a") as out:
        futs = {tx.submit(isolated, fn, j): j for j in todo}
        for fut in as_completed(futs):
            try:
                row = fut.result()
            except Exception as x:     # BrokenProcessPool included: only this run's worker died
                failed.append(futs[fut])
                print("FAILED", futs[fut][0], repr(x)[:300], flush=True)
                continue
            out.write(json.dumps(row) + "\n")
            out.flush()
    return failed


def done_names(f: Path) -> set:
    """Names already written; a last line cut by a kill is removed so that new rows start on a fresh line."""
    if not f.exists():
        return set()
    lines = f.read_text().splitlines()
    try:
        json.loads(lines[-1]) if lines else None
    except json.JSONDecodeError:
        lines = lines[:-1]
        f.write_text("".join(x + "\n" for x in lines))
    return {json.loads(x)["name"] for x in lines}


def slice_run(kind: str, k: int, out: Path, w: int, fn=ps.run_one, rows: list | None = None, arm_list: list | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else [x for i, x in enumerate(load_scenarios()) if i % MACHINES == k]
    f, df = out / f"{kind}_{k}.jsonl", out / f"drops_{kind}_{k}.json"
    prior = json.loads(df.read_text()) if df.exists() else {"failed_once": [], "dropped_scenarios": []}
    skip = set(prior["dropped_scenarios"])
    rf = out / f"drops_rules_{k}.json"
    if kind == "policies" and rf.exists():
        skip |= set(json.loads(rf.read_text())["dropped_scenarios"])
    done = done_names(f)
    todo = [j for j in jobs(rows, arm_list or arms(kind), str(out / "rd")) if j[0] not in done and j[0].rsplit("|", 1)[0] not in skip]
    print(f"slice {k} {kind}: {len(rows)} scenarios, {len(todo)} runs to do, {len(skip)} scenarios skipped as dropped", flush=True)
    once = set(prior["failed_once"])
    first = run(todo, f, w, fn)
    lost = [j for j in first if j[0] in once]
    again = [j for j in first if j[0] not in once]
    once |= {j[0] for j in again}
    df.write_text(json.dumps({"failed_once": sorted(once), "dropped_scenarios": prior["dropped_scenarios"]}))
    lost += run(again, f, w, fn) if again else []
    drops = sorted(set(prior["dropped_scenarios"]) | {j[0].rsplit("|", 1)[0] for j in lost})
    res = {"failed_once": sorted(once), "dropped_scenarios": drops}
    df.write_text(json.dumps(res))
    print(f"slice {k} {kind}: re-run {len(again)}, dropped scenarios {len(drops)} {drops}", flush=True)
    return res


if __name__ == "__main__":
    slice_run(sys.argv[1], int(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]))
