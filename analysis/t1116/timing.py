"""T1116 B8: time per controller call on the laptop (protocol t1116_bench.md §8).
usage: timing.py run OUT | check OUT STORED | read OUT"""
import json
import sys
from pathlib import Path

import numpy as np

from study import NEW_MPC, bench_scenario, jobs

ARMS = ["lr400_16_1", "3ex1", "3ex2", NEW_MPC, "V0c0", "M5c0"]
SEEDS = [7_526_004, 7_526_025, 7_526_026, 7_526_027, 7_526_032]     # the lowest benchmark seeds whose rows the laptop ran
SKIP = {"name", "cfg", "rule_ns"}
DECISION_S = 5.0


def timed_jobs(rd: str) -> list:
    return [(n, c | {"time_rule": True}, q, s, d) for n, c, q, s, d in jobs([bench_scenario(s) for s in SEEDS], ARMS, rd)]


def rows(out: Path) -> dict:
    f = out / "timing.jsonl"
    return {r["name"]: r for r in map(json.loads, f.read_text().splitlines())} if f.exists() else {}


def differing(new: dict, old: dict) -> list:
    return [k for k in old if k not in SKIP and new.get(k) != old[k]]


def check(out: Path, stored: Path) -> int:
    """The timer must not change the run (V386): every timed row equals its stored benchmark row on every stored key."""
    R, want = rows(out), {j[0] for j in timed_jobs("")}
    S = {}
    for f in sorted(stored.glob("b_*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            if r["name"] in want:
                S[r["name"]] = r
    bad = 0
    for n in sorted(want):
        d = ["no timed row"] if n not in R else ["no stored row"] if n not in S else differing(R[n], S[n])
        ok = not d and len(R[n]["rule_ns"]) > 0
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {n}: {len(S.get(n, {}))} stored keys, differing {d[:6]}, {len(R.get(n, {}).get('rule_ns', []))} calls", flush=True)
    print(f"{len(want)} runs; " + ("ALL PASS" if not bad else f"{bad} FAILED"), flush=True)
    return bad


def stats(calls: list) -> dict:
    """calls: (ns, vehicles decided) per controller call."""
    ms = np.array([c[0] for c in calls], float) / 1e6
    per = np.array([c[0] / c[1] for c in calls if c[1] > 0], float) / 1e3
    return {"calls": len(ms), "mean_ms": float(ms.mean()), "median_ms": float(np.median(ms)), "p99_ms": float(np.percentile(ms, 99)), "max_ms": float(ms.max()),
            "per_vehicle_us": float(np.median(per)) if len(per) else float("nan"), "max_share_pct": float(100.0 * ms.max() / 1e3 / DECISION_S)}


def read(out: Path) -> None:
    R = rows(out)
    print("| arm | calls | mean, ms | median, ms | 99th percentile, ms | maximum, ms | median per vehicle decided, µs | maximum, % of the 5-s interval |")
    print("|---|---|---|---|---|---|---|---|")
    res = {}
    for a in ARMS:
        calls = [c for s in SEEDS for c in R[f"nominal|{s}|{a}"]["rule_ns"]]
        x = res[a] = stats(calls)
        print(f"| {a} | {x['calls']} | {x['mean_ms']:.3f} | {x['median_ms']:.3f} | {x['p99_ms']:.3f} | {x['max_ms']:.3f} | {x['per_vehicle_us']:.1f} | {x['max_share_pct']:.3f} |")
    (out / "timing.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    mode, out = sys.argv[1], Path(sys.argv[2])
    if mode == "run":
        from evaluate_slice import done_names, run
        out.mkdir(parents=True, exist_ok=True)
        f = out / "timing.jsonl"
        done = done_names(f)
        failed = run([j for j in timed_jobs(str(out / "rd")) if j[0] not in done], f, 1)
        sys.exit(1 if failed else 0)
    elif mode == "check":
        sys.exit(1 if check(out, Path(sys.argv[3])) else 0)
    elif mode == "read":
        read(out)
    else:
        sys.exit(__doc__)
