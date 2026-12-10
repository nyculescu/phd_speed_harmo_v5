"""Runs plant_sweep.run_one jobs with the code found under CODE_ROOT, so one job list can run at two commits (C1b, planb.md §7.2).
It imports nothing from Plan B. usage: run_rows.py CODE_ROOT JOBS.json OUT.jsonl WORKERS
JOBS.json: [[name, cfg, q, seed], ...]; each row is written in full, one JSON line, as it finishes. OUT must not exist: rows carry no
commit, so a resume could judge a fixed tree on rows from before the fix (review F6). A row whose health has a fatal code goes to
OUT.health_fail instead, and the call then exits non-zero; code from before rows carried health writes none."""
import json
import multiprocessing as mp
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path


def init(root: str) -> None:
    sys.path.insert(0, root)


def one(a):
    from v5b2.freeway.evaluate import run_one
    return run_one(a)


def fatal(row: dict) -> list:
    """evaluate.health_fatal, written out: the base commit's evaluate has no such function."""
    return list(row["health"]["fatal"]) if "health" in row else []


def main(argv: list) -> int:
    root, jobs, out, workers = argv[0], json.loads(Path(argv[1]).read_text()), Path(argv[2]), int(argv[3])
    if out.exists():
        raise SystemExit(f"{out} exists; write to a new file")
    if not 1 <= workers <= 100:
        raise SystemExit("workers must be 1-100 (planb.md decision 7)")
    rd = str(out.parent / f"rd_{out.stem}")
    todo = [(n, c, q, s, rd) for n, c, q, s in jobs]
    unhealthy = []
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn"), initializer=init, initargs=(root,), max_tasks_per_child=1) as ex, out.open("a") as w:
        futs = [ex.submit(one, j) for j in todo]
        for f in as_completed(futs):
            row = f.result()
            if bad := fatal(row):
                unhealthy.append(f"{row['name']} {row['seed']} {bad}")
                with out.with_name(out.name + ".health_fail").open("a") as h:
                    h.write(json.dumps(row) + "\n")
                continue
            w.write(json.dumps(row) + "\n")
            w.flush()
    if unhealthy:
        raise SystemExit(f"{len(unhealthy)} row(s) with a fatal health code, first {unhealthy[0]}; they are in {out.name}.health_fail")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
