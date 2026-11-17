"""T1107 §6 evaluation of one machine's slice: scenarios with index % 6 == SLICE, for the rule and no-control arms or the policy arms.
A failed run is re-run once; a second failure drops the scenario from every arm (T-D7): drops.json lists it, the reader leaves it out.
usage: evaluate_slice.py rules|policies SLICE OUT WORKERS"""
import json
import multiprocessing as mp
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from study import ARMS, LEARNERS, TRAININGS, jobs, load_scenarios, policy_path
from v5b2.freeway import evaluate as ps

MACHINES = 6


def arms(kind: str) -> list:
    if kind == "rules":
        return sorted(ARMS["rules"])
    missing = [str(policy_path(m, i)) for m in TRAININGS for i in range(LEARNERS) if not policy_path(m, i).exists()]
    if missing:
        raise SystemExit(f"policies missing: {missing[:3]} and {len(missing) - 3 if len(missing) > 3 else 0} more")
    return [f"{m}c{i}" for m in TRAININGS for i in range(LEARNERS)]


def run(todo: list, f: Path, w: int) -> list:
    failed = []
    with ProcessPoolExecutor(w, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex, f.open("a") as out:
        futs = {ex.submit(ps.run_one, j): j for j in todo}
        for fut in as_completed(futs):
            try:
                row = fut.result()
            except Exception as x:
                failed.append(futs[fut])
                print("FAILED", futs[fut][0], repr(x)[:300], flush=True)
                continue
            out.write(json.dumps(row) + "\n")
            out.flush()
    return failed


if __name__ == "__main__":
    kind, k, out, w = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    rows = [x for i, x in enumerate(load_scenarios()) if i % MACHINES == k]
    f = out / f"{kind}_{k}.jsonl"
    done = {json.loads(x)["name"] for x in f.read_text().splitlines()} if f.exists() else set()
    todo = [j for j in jobs(rows, arms(kind), str(out / "rd")) if j[0] not in done]
    print(f"slice {k} {kind}: {len(rows)} scenarios, {len(todo)} runs to do", flush=True)
    again = run(todo, f, w)
    lost = run(again, f, w) if again else []
    drops = sorted({j[0].rsplit("|", 1)[0] for j in lost})
    (out / f"drops_{kind}_{k}.json").write_text(json.dumps({"failed_once": [j[0] for j in again], "dropped_scenarios": drops}))
    print(f"slice {k} {kind}: re-run {len(again)}, dropped scenarios {drops}", flush=True)
