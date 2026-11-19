"""T1113: what the lookup gain reads when conditions do nothing, and how often a planted gain is found, from stored T1108 rule rows.
Pseudo-conditions are random groups of 40 stored scenarios, so no rule suits one group better than another. Reads files only.
usage: null_g.py T1108_EVAL_DIR OUT.json [REPS] [PROCESSES] [CONDITIONS] [SCENARIOS]   default 200, 4, 6, 40"""
import json
import sys
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

import gain
from study import FAST

H, B, SEED = 100, 200, 20261121
PLANT = (1.0, 2.0, 3.0)     # planted gains, in units of the measure's bar
G = {}


def load(ev: Path) -> tuple:
    R = defaultdict(dict)
    for f in sorted(ev.glob("rules_[0-9].jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            part, seed, arm = r["name"].split("|")
            R[(part, seed)][arm] = r
    arms = sorted(set.intersection(*(set(x) for x in R.values())))
    keys = sorted(R)
    return arms, {m: np.array([[fn(R[k][a]) for a in arms] for k in keys], float) for m, (fn, _) in gain.MEASURES.items()}


def one(rep: int) -> dict:
    arms, X, c, n = G["arms"], G["X"], G["c"], G["s"]
    r = np.random.default_rng([SEED, rep, c, n])
    idx = r.permutation(len(X["delay"]))[:c * n].reshape(c, n)
    V = {m: x[idx] for m, x in X.items()}
    ref, every, fast = arms.index("3ex2"), np.arange(n), np.array([a in FAST for a in arms])
    out = {"null": {m: {k: g[k] for k in ("G", "lo", "pass", "differs")} for m, g in gain.verdicts(V, ref, fast, H, B).items()}, "plant": {}}
    for m, (_, bar) in gain.MEASURES.items():
        cand = fast | (m == "delay")
        j = int(np.argsort(np.where(cand, gain.rel(V[m], every, ref).mean(axis=0), np.inf))[1])     # the mix's second-best arm
        for e in PLANT:     # it becomes better in condition 0 and as much worse over the others, so the mix's order stays
            Z, f = V[m].copy(), e * bar / 100.0
            Z[0, :, j] *= 1.0 - f
            Z[1:, :, j] *= 1.0 + f / (c - 1)
            g = gain.gain(Z, Z if m == "delay" else V["delay"], ref, cand, H, B)
            out["plant"][f"{m}|{e}"] = [g["G"][0], g["lo"][0], gain.passes(g, bar, m == "delay")[0]]
    return out


def init(arms, X, c, n):
    G["arms"], G["X"], G["c"], G["s"] = arms, X, c, n


if __name__ == "__main__":
    ev, dst = Path(sys.argv[1]), Path(sys.argv[2])
    reps, procs, C, S = (int(sys.argv[i]) if len(sys.argv) > i else d for i, d in ((3, 200), (4, 4), (5, 6), (6, 40)))
    arms, X = load(ev)
    if C * S > len(X["delay"]):
        raise SystemExit(f"{C} x {S} scenarios wanted, {len(X['delay'])} stored")
    print(f"stored rows: {len(X['delay'])} scenarios, {len(arms)} arms; {reps} draws of {C} pseudo-conditions x {S} scenarios; {H} halvings, {B} resamples")
    with Pool(procs, initializer=init, initargs=(arms, X, C, S)) as p:
        res = p.map(one, range(reps))
    summary = {"reps": reps, "conditions": C, "scenarios": S, "arms": arms, "null": {}, "plant": {}}
    for m, (_, bar) in gain.MEASURES.items():
        g = np.array([r["null"][m]["G"] for r in res])
        ps = np.array([r["null"][m]["pass"] for r in res])
        summary["null"][m] = {"bar": bar, "mean": float(g.mean()), "p2.5": float(np.percentile(g, 2.5)), "p97.5": float(np.percentile(g, 97.5)),
                              "pass_per_condition": float(ps.mean()), "pass_any_condition": float(ps.any(axis=1).mean()),
                              "differs": float(np.mean([r["null"][m]["differs"] for r in res]))}
        n = summary["null"][m]
        print(f"{m:10s} null G mean {n['mean']:+.2f}, 2.5-97.5 % of draws {n['p2.5']:+.2f} to {n['p97.5']:+.2f}; reaches the bar {bar} %: {100 * n['pass_per_condition']:.1f} % of conditions, "
              f"{100 * n['pass_any_condition']:.1f} % of draws in at least one of {C}; pick differs from the single pick in {100 * n['differs']:.0f} % of halvings")
        for e in PLANT:
            x = np.array([r["plant"][f"{m}|{e}"] for r in res], float)
            summary["plant"][f"{m}|{e}"] = {"planted": e * bar, "mean_G": float(x[:, 0].mean()), "found": float(x[:, 2].mean())}
            print(f"{'':10s} planted {e * bar:.0f} % in one condition: mean G {x[:, 0].mean():+.2f}, found in {100 * x[:, 2].mean():.0f} % of draws")
    summary["any_measure_any_condition"] = float(np.mean([any(any(r["null"][m]["pass"]) for m in gain.MEASURES) for r in res]))
    print(f"no-effect draws read SURVIVE (any measure, any condition): {100 * summary['any_measure_any_condition']:.1f} %")
    dst.write_text(json.dumps(summary, indent=1))
