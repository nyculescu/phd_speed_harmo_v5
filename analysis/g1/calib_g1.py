"""G-B4 (v5b6_g1.md §4.4): the calibration of G1's rule on T's rows, before G is read. G's 320 scenarios are emulated by drawing
T's 40 with replacement, OUTER times from default_rng(CAL_SEED) (scenario indices, then the null's label swaps); each draw is read
with §4.2's rule (read_g1.pooled and read_g1.lines) with INNER resamples, fewer than G's 10,000 to keep the cost down.
- null: LP-F (V0c0) against LP-R (M5c0), labels swapped per scenario; pass rate and §4.3's void rate (ttc3 upper end below 0).
- P-R control: the rows of P-R's pick scaled, one factor per reading found by bisection, to +10 % ttc3, 0 b451 and -0.5 % delay on
  T against the deciding opponent where that statistic is lowest; pass rate against every deciding opponent.
- P-T control: five learners spread in ttc3 and delay as M5c0-c4 in baseline v6's nominal rows, then scaled the same way; pass
  rate (P-T's power), read with the two-level bootstrap.
usage: calib_g1.py OUT SETUP_JSON WORKERS     (SETUP_JSON: t_rows files, deciding, pr_pick, lost on T)
       calib_g1.py setup OUT_JSON G_SETUP_JSON T_OUT PR_OUT S2_MAIN_OUT S2_PICKS_OUT     writes SETUP_JSON from the stored outputs"""
import json
import multiprocessing as mp
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "analysis" / "g1")]
import read_g1 as rg     # noqa: E402

CAL_SEED, OUTER, INNER, N_G = 20261212, 1000, 2000, 320     # 160 failed P-R's control (V906)
KEYS = ("all_delay", "ttc3", "b451")
TARGET = {"ttc3": 10.0, "b451": 0.0, "all_delay": -0.5}
BV6 = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6/eval_all")
LPF, LPR0 = "V0c0", "M5c0"


def spread(rows: list) -> dict:
    """Per learner of M5 and per reading, 1 + its median paired difference from the five's mean over that mean's median, on baseline
    v6's nominal scenarios. The learners' own medians differ by about their standard error, so their ratio would be mostly noise."""
    by = {r["name"]: r for r in rows if r["name"].startswith("nominal|")}
    scen = sorted(s for s in {n.rsplit("|", 1)[0] for n in by} if all(f"{s}|M5c{i}" in by for i in range(5)))
    out = {}
    for k in ("ttc3", "all_delay"):
        X = np.array([[rg.val(by[f"{s}|M5c{i}"], k) for s in scen] for i in range(5)])
        m = X.mean(axis=0)
        out[k] = [float(x) for x in 1.0 + np.median(X - m, axis=1) / np.median(m)]
    return out


def arrays(rows: dict, seeds: list, arms: list) -> dict:
    return {k: [rg.arr(rows, c, seeds, arms, k) for c in rg.CELLS8] for k in KEYS}


def stat(X: dict, Y: dict, k: str) -> float | None:
    return rg.pooled(X[k], Y[k], k)["e"]


def factor(X: dict, opps: list, k: str, target: float) -> float:
    """The factor on X's values of reading k that puts the lowest statistic over the opponents at target; the statistic falls as
    the factor grows (a larger count or delay is worse)."""
    lo, hi = 0.01, 5.0
    f = lambda x: min(stat({k: [a * x for a in X[k]]}, Y, k) for Y in opps) - target
    if f(lo) < 0 or f(hi) > 0:
        raise ValueError(f"{k}: target {target} outside the factors {lo}-{hi}")
    for _ in range(80):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2.0


def scaled(X: dict, f: dict) -> dict:
    return {k: [a * f[k] for a in X[k]] for k in KEYS}


def at(X: dict, idx: np.ndarray) -> dict:
    return {k: [a[:, idx] for a in X[k]] for k in KEYS}


def read(P: dict, Y: dict, n: int) -> dict:
    d = rg.draws(n, P["ttc3"][0].shape[0], Y["ttc3"][0].shape[0], b=INNER)
    return {k: rg.pooled(P[k], Y[k], k, d) for k in KEYS}


def one(job: tuple) -> dict:
    """One emulated G: the null, the P-R control and the P-T control on the same scenario draw."""
    idx, swap, F, R, PR, PT, opps = job
    Fi, Ri = at(F, idx), at(R, idx)
    probe = {k: [np.where(swap, f, r) for f, r in zip(Fi[k], Ri[k])] for k in KEYS}
    opp = {k: [np.where(swap, r, f) for f, r in zip(Fi[k], Ri[k])] for k in KEYS}
    nl = read(probe, opp, len(idx))
    return {"null_pass": not rg.lines(nl), "null_void": nl["ttc3"]["hi"] is not None and nl["ttc3"]["hi"] < 0.0,
            "pr_pass": all(not rg.lines(read(at(PR, idx), at(Y, idx), len(idx))) for Y in opps),
            "pt_pass": all(not rg.lines(read(at(PT, idx), at(Y, idx), len(idx))) for Y in opps)}


def calibrate(rows: dict, seeds: list, deciding: list, pr_pick: str, sp: dict, w: int = 1, outer: int = OUTER) -> dict:
    opps = [arrays(rows, seeds, [o]) for o in deciding]
    X0 = arrays(rows, seeds, [pr_pick])
    f_pr = {k: factor(X0, opps, k, TARGET[k]) for k in KEYS}
    spread5 = {k: [np.vstack([a[0] * (sp[k][l] if k in sp else 1.0) for l in range(5)]) for a in X0[k]] for k in KEYS}
    f_pt = {k: factor(spread5, opps, k, TARGET[k]) for k in KEYS}
    PR, PT = scaled(X0, f_pr), scaled(spread5, f_pt)
    F, R = arrays(rows, seeds, [LPF]), arrays(rows, seeds, [LPR0])
    r = np.random.default_rng(CAL_SEED)
    idx = r.integers(0, len(seeds), (outer, N_G))
    swap = r.random((outer, N_G)) < 0.5
    jobs = [(idx[i], swap[i], F, R, PR, PT, opps) for i in range(outer)]
    if w > 1:
        with mp.get_context("fork").Pool(w) as p:
            res = p.map(one, jobs)
    else:
        res = [one(j) for j in jobs]
    rate = lambda k: float(np.mean([x[k] for x in res]))
    out = {"outer": outer, "inner": INNER, "factors_pr": f_pr, "factors_pt": f_pt, "spread": sp,
           "null_pass": rate("null_pass"), "null_void": rate("null_void"), "pr_control": rate("pr_pass"), "pt_power": rate("pt_pass")}
    out["ok"] = {"null": out["null_pass"] < 0.05, "void": out["null_void"] < 0.05, "pr_control": out["pr_control"] >= 0.80}
    return out


def make_setup(g: dict, t_out: Path, pr_out: Path, main_out: Path, picks_out: Path) -> dict:
    """The setup file from the stored outputs. §3's candidates are split by the equal-delay rule on T (G1h); O1-L's pick and O2
    carry the name of their rows on T, on the clock g1.py setup gave them (g), and on_g gives each its arm on G."""
    import read2
    on_g = {"O1L~clock" if g["o1l_clock"] else g["o1l"]: "O1L", "O2~clock" if g["o2_clock"] else "O2": "O2"}
    files = [main_out / "s2.jsonl", picks_out / "picks.jsonl", pr_out / "pr.jsonl", t_out / "t.jsonl"]
    drops = [main_out / "drops.json", picks_out / "drops_picks.json", pr_out / "drops_pr.json", t_out / "drops_t.json"]
    lost = sorted(n for f in drops for n in json.loads(f.read_text()).get("lost", []) if n.split("|")[1].isdigit())     # block R is not on T
    rows = {r["name"]: r for f in files[:2] for r in map(json.loads, f.read_text().splitlines())}
    cand = [a for a in rg.s2.O1 if a not in ("na", "nc", read2.REF)] + list(on_g)
    ed = read2.equal_delay(rows, {f"{c}|{s}" for s in rg.dropped(lost) for c in rg.CELLS8}, cand)     # a lost scenario leaves every cell
    return {"t_rows": [str(f) for f in files], "lost": lost, "pr_pick": g["pr_pick"], "deciding": [read2.REF] + [a for a in cand if a not in ed["worse"]],
            "slower": ed["worse"], "on_g": on_g, "kept": ed["kept"], "equal_delay": ed["effects"]}


if __name__ == "__main__":
    if sys.argv[1] == "setup":
        st = make_setup(json.loads(Path(sys.argv[3]).read_text()), *map(Path, sys.argv[4:8]))
        Path(sys.argv[2]).write_text(json.dumps(st, indent=1))
        print(f"deciding {len(st['deciding'])}: {st['deciding']}; slower {len(st['slower'])}: {st['slower']}; lost {len(st['lost'])}", flush=True)
        sys.exit(0)
    out, setup, w = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), int(sys.argv[3])
    rows = {r["name"]: r for f in setup["t_rows"] for r in map(json.loads, Path(f).read_text().splitlines())}
    gone = rg.dropped(setup["lost"])
    seeds = [s for s in rg.s2.SEEDS_T if s not in gone]
    bv6 = [json.loads(x) for f in sorted(BV6.glob("b_*.jsonl")) for x in f.read_text().splitlines()]
    res = calibrate(rows, seeds, setup["deciding"], setup["pr_pick"], spread(bv6), w)
    (out / "calibration_g1.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("null_pass", "null_void", "pr_control", "pt_power", "ok")}), flush=True)
