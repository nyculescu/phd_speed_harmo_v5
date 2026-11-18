"""T1109: run and read the scripted actuator arms (protocol docs/local/research/protocols/t1109.md). A screen, no claim.
usage: envelope.py null OUT WORKERS   each new actuator switched on but idle must reproduce 3ex2 on every key (2 scenarios)
       envelope.py run OUT WORKERS    every arm on the 40 tuning scenarios; resumable
       envelope.py read OUT           each arm against 3ex2, with the rule of the protocol"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

import study
from study import BASE, LEARNERS, NEW, NULL, arm_names, load_scenarios

# measure: row value, sign (+1 = higher is better), gain needed in %, harm allowed in %
MEASURES = {
    "delay": (lambda r: r["all_delay"], -1, 1.0, 0.5),
    "delay worst 5 %": (lambda r: r["delay_p95"], -1, None, 1.0),
    "served": (lambda r: r["passed"], 1, None, 0.5),
    "TTC<3": (lambda r: r["ttc_net"], -1, 10.0, 5.0),
    "TTC<2": (lambda r: r.get("ttc2", 0.0), -1, None, 5.0),
    "brake>=3": (lambda r: r["brake_net"], -1, None, 5.0),
    "at limit": (lambda r: r.get("b449", 0.0), -1, 5.0, 5.0),
    "over limit": (lambda r: r.get("b451", 0.0), -1, 10.0, 5.0),
    "jerk": (lambda r: r["jerk"] / r["vs"], -1, None, 1.0),
    "sq. accel.": (lambda r: r["a2"] / r["vs"], -1, None, 1.0),
    "fuel": (lambda r: r["fuel_km"], -1, None, 1.0),
}
FAMILY = {"G": "longer unbound gap", "L": "longer longest level", "S": "speed cap before merge 2", "A": "lane advice", "H": "5-s hold"}
B, BOOT_SEED = 4000, 20261109


def rows(out: Path) -> dict:
    S = defaultdict(dict)
    for f in sorted(out.glob("*.jsonl")):
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            part, seed, arm = r["name"].split("|")
            S[(part, seed)][arm] = r
    return S


def null(out: Path, w: int) -> int:
    from checks import compare
    from evaluate_slice import slice_run
    sc = load_scenarios()[:2]
    slice_run("null", 0, out, w, rows=sc, arm_list=[BASE] + sorted(NULL))
    S, bad = rows(out), 0
    for x in sc:
        A = S[("T", str(x["seed"]))]
        for a in sorted(NULL):
            d = compare(A[a], A[BASE])
            bad += bool(d)
            print(f"{'PASS' if not d else 'FAIL'} {a} equals {BASE} on seed {x['seed']}: {len(A[BASE])} keys, differing {d[:8]}", flush=True)
    print("ALL PASS" if not bad else f"{bad} FAILED", flush=True)
    return bad


def effect(P: np.ndarray, O: np.ndarray, sg: int, idx: np.ndarray) -> tuple:
    """Median paired difference in % of the opponent's median, + = better; P is scenarios x replicates."""
    D = P - O[:, None]
    den = np.median(O)
    if den <= 0:
        return float("nan"), float("nan"), float("nan")
    b = np.median(D[idx].reshape(len(idx), -1), axis=1)
    lo, hi = sorted(sg * np.percentile(b, [2.5, 97.5]) / den * 100.0)
    return sg * float(np.median(D)) / den * 100.0, lo, hi


def read(out: Path) -> None:
    S = rows(out)
    pol = [f"M5c{i}" for i in range(LEARNERS)]
    need = [a for a in arm_names()]
    keys = sorted(k for k, A in S.items() if all(a in A for a in need))
    print(f"scenarios with every arm: {len(keys)} of {len(load_scenarios())}")
    idx = np.random.default_rng(BOOT_SEED).integers(0, len(keys), (B, len(keys)))
    res, lines = {}, []
    arms = sorted(NEW) + ["M5", "3E-L", "p333", "nc"]
    print(f"\nagainst {BASE}, median paired difference in % of its median; + = better; * = interval excludes 0")
    print(f"{'arm':10s}" + "".join(f"{m:>16s}" for m in MEASURES) + "   coll.  verdict")
    for a in arms:
        cells, gain, harm = [], [], []
        for m, (fn, sg, g, h) in MEASURES.items():
            O = np.array([fn(S[k][BASE]) for k in keys], float)
            P = np.array([[fn(S[k][x]) for x in (pol if a == "M5" else [a])] for k in keys], float)
            e, lo, hi = effect(P, O, sg, idx)
            res.setdefault(a, {})[m] = [e, lo, hi]
            cells.append(f"{e:+7.1f}{'*' if lo * hi > 0 else ' '}")
            if g is not None and e >= g and lo > 0:
                gain.append(m)
            if e <= -h and hi < 0:
                harm.append(m)
        coll = sum(S[k][x]["collisions"] for k in keys for x in (pol if a == "M5" else [a])) / (LEARNERS if a == "M5" else 1)
        base_coll = sum(S[k][BASE]["collisions"] for k in keys)
        if coll > base_coll + 1:
            harm.append("collisions")
        v = "gain, no harm" if gain and not harm else "gain with harm" if gain else "harm" if harm else "no effect"
        res[a]["verdict"], res[a]["gain"], res[a]["harm"], res[a]["collisions"] = v, gain, harm, coll
        print(f"{a:10s}" + "".join(f"{c:>16s}" for c in cells) + f"  {coll:5.1f}  {v}" + (f" (gain: {', '.join(gain)})" if gain else "") + (f" (harm: {', '.join(harm)})" if harm else ""))
    print(f"\ncollisions under {BASE}: {sum(S[k][BASE]['collisions'] for k in keys):.0f}")
    print("\nactuator families:")
    for f, label in FAMILY.items():
        ok = [a for a in sorted(NEW) if a.startswith(f) and res[a]["verdict"] == "gain, no harm"]
        print(f"  {label}: {'SURVIVES with ' + ', '.join(ok) if ok else 'dropped'}")
    (out / "reading.json").write_text(json.dumps({"n": len(keys), "base": BASE, "arms": res}, indent=1))


if __name__ == "__main__":
    mode, out = sys.argv[1], Path(sys.argv[2])
    if mode == "null":
        sys.exit(1 if null(out, int(sys.argv[3])) else 0)
    if mode == "run":
        from evaluate_slice import slice_run
        slice_run("env", 0, out, int(sys.argv[3]), rows=load_scenarios(), arm_list=arm_names())
    elif mode == "read":
        read(out)
