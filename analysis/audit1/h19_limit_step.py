"""Post hoc, audit 2026-11-26, report-only (H19): seconds per run that the automated cars brake at exactly the 4.51 m/s² value
SUMO uses for a lower speed limit ahead, in the stored T1111 trace. Reads one stored file; nothing is simulated.

usage: h19_limit_step.py [--trace PATH] [--depth PATH] [--out PATH]"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
TRACE = RUNS / "t1111/eval/trace_0.jsonl"
DEPTH = RUNS / "t1115_brainstorm/overlimit_depth.txt"
OUT = HERE / "results/h19_limit_step.json"
LABEL = "post hoc, audit 2026-11-26, report-only"
STEP = 0.1
# the trace stores accelerations rounded to 1e-3, so a step braked at the limit-approach value reads -4.51 exactly
AT = -4.51


def arm_of(name: str) -> str:
    arm = name.split("|")[2]
    return "V0" if arm.startswith("V0") else arm


def count(trace: Path) -> dict:
    runs, total, at, band = defaultdict(int), defaultdict(float), defaultdict(float), defaultdict(lambda: defaultdict(float))
    with trace.open() as f:
        for line in f:
            r = json.loads(line)
            over = r["over_trace"]
            if abs(len(over) * STEP - r["alks_b451_step"]) > 0.05:
                raise SystemExit(f"over_trace does not match alks_b451_step in {r['name']}")
            a = arm_of(r["name"])
            runs[a] += 1
            for e in over:
                total[a] += STEP
                at[a] += STEP if e[2] == AT else 0.0
                band[a]["4.51-4.6" if e[2] > -4.6 else "4.6-5" if e[2] > -5.0 else "harder than 5"] += STEP
    return {a: {"runs": runs[a], "over_limit_s_per_run": total[a] / runs[a], "at_limit_s_per_run": at[a] / runs[a],
                "share_at_limit": at[a] / total[a], "bands_s_per_run": {k: v / runs[a] for k, v in band[a].items()}} for a in sorted(runs)}


def depth_totals(depth: Path) -> dict:
    lines = depth.read_text().splitlines()
    head = lines[1].split()
    total = next(ln for ln in lines if ln.startswith("total")).split()[1:]
    return dict(zip(head, map(float, total)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", type=Path, default=TRACE)
    ap.add_argument("--depth", type=Path, default=DEPTH)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    arms = count(a.trace)
    stored = depth_totals(a.depth)
    if set(stored) != set(arms):
        raise SystemExit(f"arms differ from the stored depth split: {sorted(arms)} against {sorted(stored)}")
    for k, v in stored.items():
        if abs(arms[k]["over_limit_s_per_run"] - v) > 0.011:
            raise SystemExit(f"{k}: {arms[k]['over_limit_s_per_run']:.3f} s per run against the stored total {v}")
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    res = {"label": LABEL, "finding": "H19", "command": "analysis/audit1/h19_limit_step.py",
           "trace": str(a.trace), "trace_sha256": sha(a.trace), "code_sha256": sha(Path(__file__)),
           "at_value_m_s2": AT, "step_s": STEP, "cross_check": {"file": str(a.depth), "totals_s_per_run": stored, "tolerance": 0.011},
           "arms": arms}
    a.out.write_text(json.dumps(res, indent=1) + "\n")
    for k, v in arms.items():
        print(f"{k} at -4.510: {v['at_limit_s_per_run']:.2f} s per run of {v['over_limit_s_per_run']:.2f} ({v['share_at_limit']:.3f})")


if __name__ == "__main__":
    main()
