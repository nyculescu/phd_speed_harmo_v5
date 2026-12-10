"""Post hoc, audit 2026-11-26: inference re-analysis of the stored rows (spec_infer.md). Report-only; no registered verdict is replaced.
Step 0 recomputes each closed study's registered reading with this file's own code (no registered reader is imported); then each
reading is recomputed under the variants C1-C5 and D4 of the spec.

usage: infer.py STUDY [--out DIR] [--workers N] [--part all|fast]
  STUDY: conf3 | conf3b | round1 | round2 | s2 | s6 | c1 | cf | t1116 | cf_nulls | all
  --part fast skips the sign-flip nulls at 20,000 resamples (C1, CF)."""
import argparse
import gzip
import json
import multiprocessing as mp
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

RUNS = Path("/home/catalin/work/phd/v5b1_runs")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LABEL = "post hoc, audit 2026-11-26"
L975, L95 = (1.25, 98.75), (2.5, 97.5)
SEEDS_C5 = tuple(range(20270101, 20270111))
LEARNER_SALT = 1_000_003


@dataclass(frozen=True)
class Var:
    """One variant of a reading; the defaults are the registered reading."""
    kind: str = "mpd" # C4: mpd (median of paired differences), mean, dom (difference of medians)
    seed: int | None = None # C5: bootstrap seed in place of the study's
    b: int | None = None # C5: resample count in place of the study's
    two_way: bool = False # C3: learners resampled too (T1116: False = registered two-way, True = seeds only)
    events: str = "reg" # C2: reg, a (means in the registered form), b (upper bound of the mean difference)
    counting: str = "reg" # D4: reg, none, tune, tune+3e, val
    bonf: int = 1 # C5: divide the per-test level by this


REG = Var()


# estimators

class Boot:
    """Seed resamples as multiplicities, built in chunks from the registered generator call rng.integers(0, n, (b, n)); a chunked
    call gives the same stream as one call. The index matrix is not kept: chunks() draws it again."""
    CHUNK = 2000

    def __init__(self, n: int, b: int, seed: int):
        self.n, self.b, self.seed = n, b, seed
        self.C = np.empty((b, n), np.int16)
        for s, idx in self.chunks():
            flat = (np.arange(len(idx))[:, None] * n + idx).ravel()
            self.C[s] = np.bincount(flat, minlength=len(idx) * n).reshape(len(idx), n)
        self._F = None

    def chunks(self):
        rng = np.random.default_rng(self.seed)
        for lo in range(0, self.b, self.CHUNK):
            hi = min(lo + self.CHUNK, self.b)
            yield slice(lo, hi), rng.integers(0, self.n, (hi - lo, self.n))

    def median(self, x: np.ndarray) -> np.ndarray:
        """Median of every resample of x; equal to np.median(x[idx], axis=1) to the last bit."""
        x = np.asarray(x, float)
        n = self.n
        o = np.argsort(x, kind="stable")
        xs = x[o]
        k1, k2 = (n - 1) // 2, n // 2
        if self.b <= 4000:
            cs = np.cumsum(self.C[:, o], axis=1, dtype=np.int32)
            i1, i2 = (cs <= k1).sum(1), (cs <= k2).sum(1)
        else:
            if self._F is None:
                self._F = np.asfortranarray(self.C)
            run = np.zeros(self.b, np.int32)
            i1, i2 = np.zeros(self.b, np.int64), np.zeros(self.b, np.int64)
            for j, c in enumerate(o):
                run += self._F[:, c]
                i1 += run <= k1
                i2 += run <= k2
                if j % 16 == 0 and j > k2 // 2 and run.min() > k2:
                    break
        return (xs[i1] + xs[i2]) / 2

    def mean(self, x: np.ndarray) -> np.ndarray:
        """np.mean(x[idx], axis=1), in the registered order of summation."""
        x = np.asarray(x, float)
        out = np.empty(self.b)
        for s, idx in self.chunks():
            out[s] = np.mean(x[idx], axis=1)
        return out


@lru_cache(maxsize=3)
def boot(n: int, b: int, seed: int) -> Boot:
    return Boot(n, b, seed)


def pool(workers: int) -> ProcessPoolExecutor:
    """Forked workers: they only compute on arrays handed to them."""
    return ProcessPoolExecutor(workers, mp_context=mp.get_context("fork"))


def learner_draws(k: int, b: int, seed: int) -> np.ndarray:
    """(b, k) weights: the share of each of k learners in a resample of k with replacement."""
    li = np.random.default_rng(seed + LEARNER_SALT).integers(0, k, (b, k))
    return np.stack([(li == j).sum(1) for j in range(k)], 1) / k


def ci(draws: np.ndarray, pct: tuple) -> tuple:
    lo, hi = np.percentile(draws, pct)
    return float(lo), float(hi)


def level(pct: tuple, bonf: int = 1) -> tuple:
    """The two-sided percentile pair with its tail divided by bonf."""
    return pct if bonf == 1 else (pct[0] / bonf, 100.0 - pct[0] / bonf)


def den_of(O: np.ndarray) -> float:
    return max(float(np.median(O)), 1e-9)


def point(P: np.ndarray, O: np.ndarray, sign: int = -1, kind: str = "mpd") -> float:
    """Effect of P against O in % of O's median, positive = better. mpd is the registered form."""
    if kind == "mpd":
        return float(np.median(sign * (P - O) / den_of(O) * 100.0))
    if kind == "mean":
        return float(np.mean(sign * (P - O) / den_of(O) * 100.0))
    if kind == "dom":
        return float(sign * (np.median(P) - np.median(O)) / den_of(O) * 100.0)
    raise ValueError(kind)


def draws(P: np.ndarray, O: np.ndarray, bt: Boot, sign: int = -1, kind: str = "mpd") -> np.ndarray:
    """Bootstrap draws of point(); the denominator stays the full sample's."""
    den = den_of(O)
    if kind == "mpd":
        return bt.median(sign * (P - O) / den * 100.0)
    if kind == "mean":
        return bt.mean(sign * (P - O) / den * 100.0)
    if kind == "dom":
        return sign * (bt.median(P) - bt.median(O)) / den * 100.0
    raise ValueError(kind)


def row_stat(d: np.ndarray, kind: str) -> np.ndarray:
    return np.median(d, axis=1) if kind in ("mpd", "dom") else np.mean(d, axis=1)


def draws_two_way(PL: np.ndarray, OL: np.ndarray, bt: Boot, seed: int, sign: int = -1, kind: str = "mpd", den: float | None = None) -> np.ndarray:
    """Draws with the learners resampled too. PL, OL: learners x seeds (one row for a rule); each side's learners are drawn
    independently, the seeds jointly. The arm is the mean over its drawn learners. den 100 with kind mean gives mean(P - O)."""
    den = den_of(OL.mean(0)) if den is None else den
    out = np.empty(bt.b)
    wp = learner_draws(len(PL), bt.b, seed) if len(PL) > 1 else np.ones((bt.b, 1))
    wo = learner_draws(len(OL), bt.b, seed + 1) if len(OL) > 1 else np.ones((bt.b, 1))
    for s, idx in bt.chunks():
        Pb = np.take_along_axis(wp[s] @ PL, idx, 1)
        Ob = np.take_along_axis(wo[s] @ OL, idx, 1)
        if kind == "dom":
            out[s] = sign * (np.median(Pb, axis=1) - np.median(Ob, axis=1)) / den * 100.0
        else:
            out[s] = row_stat(sign * (Pb - Ob) / den * 100.0, kind)
    return out


def per_run(O: np.ndarray, P: np.ndarray, kind: str = "mpd") -> float:
    """O minus P per run, in the metric's units: the registered floor reads the median of paired differences."""
    if kind == "mpd":
        return float(np.median(O - P))
    return float(np.mean(O - P)) if kind == "mean" else float(np.median(O) - np.median(P))


def three_points(P: np.ndarray, O: np.ndarray, sign: int = -1) -> dict:
    """C4: the registered point, the two variants, their gaps to the registered point and whether a sign differs."""
    r, m, d = (point(P, O, sign, k) for k in ("mpd", "mean", "dom"))
    return {"mpd": r, "mean": m, "dom": d, "gap_mean": m - r, "gap_dom": d - r, "sign_differs_mean": bool(np.sign(m) != np.sign(r)),
            "sign_differs_dom": bool(np.sign(d) != np.sign(r))}


def flip_null(D: list, test, swaps: int, seed: int, per_seed: bool) -> np.ndarray:
    """Sign-flip null of test(F) over `swaps` flipped copies F of the learners' paired differences D. Registered form
    (per_seed False): each learner gets its own signs, drawn in learner order; the variant draws one sign vector per swap,
    shared by the learners. test returns an array of 0/1 hits; the mean over swaps is returned."""
    rng = np.random.default_rng(seed)
    n = len(D[0])
    hits = None
    for _ in range(swaps):
        if per_seed:
            s = rng.choice((-1.0, 1.0), n)
            F = [d * s for d in D]
        else:
            F = [d * rng.choice((-1.0, 1.0), n) for d in D]
        h = np.asarray(test(F), float)
        hits = h if hits is None else hits + h
    return hits / swaps


def events_limit(P: np.ndarray, O: np.ndarray, form: str = "reg", bt: Boot | None = None) -> bool:
    """The "events" side limit on moving full-emergency events. reg: median(d) >= -5 % or median(P - O) <= 5 per run;
    a: the same with means; b: the one-sided 95 % upper bound of mean(P - O) at most 0.10 per run."""
    if form == "reg":
        return bool(point(P, O) >= -5.0 or float(np.median(P - O)) <= 5.0)
    if form == "a":
        return bool(-float(np.mean(P - O)) / max(float(np.mean(O)), 1e-9) * 100.0 >= -5.0 or float(np.mean(P - O)) <= 5.0)
    if form == "b":
        return bool(np.percentile(bt.mean(P - O), 95.0) <= 0.10)
    raise ValueError(form)


def events_can_fail(P: np.ndarray) -> bool:
    """The registered limit fails only if median(P - O) > 5; with O >= 0 that needs median(P) > 5."""
    return bool(np.median(P) > 5.0)


def family(m: int, alpha: float) -> dict:
    """Family-wise bounds of m uncorrected tests at per-test level alpha (the interval condition alone)."""
    return {"m": m, "alpha": alpha, "union_bound": min(1.0, m * alpha), "independent": 1.0 - (1.0 - alpha) ** m, "bonferroni_alpha": alpha / m}


# rows

def val(row: dict, key: str) -> float:
    v = row.get(key)
    return 0.0 if v is None else float(v)


def read_jsonl(path, keep=None, prefix: str | None = None):
    """Rows of a JSON-lines file; prefix skips lines whose name does not start with it, before parsing."""
    tag = None if prefix is None else '{"name": "' + prefix
    with (gzip.open(path, "rt") if str(path).endswith(".gz") else open(path)) as h:
        for line in h:
            if tag is not None and not line.startswith(tag):
                continue
            r = json.loads(line)
            if keep is None or keep(r):
                yield r


def table(files, keys: tuple, n: int | None = None, keep=None) -> dict:
    """(name, q) -> key -> values over the sorted seeds. Every arm must hold the same n seeds once each."""
    T = {}
    for f in files:
        for r in read_jsonl(f, keep):
            A = T.setdefault((r["name"], r["q"]), {})
            if r["seed"] in A:
                raise ValueError(f"duplicate row {r['name']} {r['seed']} in {f}")
            A[r["seed"]] = [val(r, k) for k in keys]
    seeds = sorted(next(iter(T.values())))
    out = {}
    for k, A in T.items():
        if sorted(A) != seeds or (n is not None and len(A) != n):
            raise ValueError(f"arm {k}: {len(A)} seeds, expected {n or len(seeds)} equal to the first arm's")
        M = np.array([A[s] for s in seeds])
        out[k] = {key: M[:, j] for j, key in enumerate(keys)}
    out["_seeds"] = seeds
    return out


def arm_mean(arms: list) -> dict:
    """Per seed, the mean over the learners of every key, summed in learner order as the registered arm_mean."""
    out = {}
    for k in arms[0]:
        s = arms[0][k].copy()
        for a in arms[1:]:
            s = s + a[k]
        out[k] = s / len(arms)
    return out


def close(a, b, tol: float = 1e-9) -> bool:
    """Nested equality with a relative tolerance on numbers; None equals None and NaN equals NaN."""
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(close(a[k], b[k], tol) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(close(x, y, tol) for x, y in zip(a, b))
    flag = lambda x: isinstance(x, (bool, np.bool_))
    if flag(a) or flag(b):
        return flag(a) and flag(b) and bool(a) == bool(b)
    if a is None or b is None or isinstance(a, str) or isinstance(b, str):
        return a == b
    a, b = float(a), float(b)
    return bool((np.isnan(a) and np.isnan(b)) or abs(a - b) <= tol * max(abs(a), abs(b), 1.0))


def differs(mine: dict, stored: dict, fields, tol: float = 1e-9) -> list:
    """The fields of `fields` on which mine and stored differ."""
    return [k for k in fields if not close(mine.get(k), stored.get(k), tol)]


# confirmatory 3's reading (conf3, conf3b, the T2 readings of rounds 1 and 2)

KEYS3 = ("all_delay", "ttc_net", "passed", "b3_step", "alks_full_moving", "collisions", "sev3")
SEED3, B3 = 20261104, 20_000
Q = 5300.0
PRIMARY = ("X1", "X2")
CONF3_CELLS = ("S", "X1", "X2", "H1", "H2")


def bt3(P: dict, v: Var) -> Boot:
    return boot(len(P["all_delay"]), v.b or B3, v.seed or SEED3)


def eff3(P: dict, O: dict, key: str, sign: int = -1, pct: tuple = L975, v: Var = REG) -> tuple:
    """(point, lo, hi) of P against O on key; the registered raw() when v is REG."""
    bt = bt3(P, v)
    return (point(P[key], O[key], sign, v.kind), *ci(draws(P[key], O[key], bt, sign, v.kind), level(pct, v.bonf)))


def pt3(P: dict, O: dict, key: str, sign: int = -1, v: Var = REG) -> float:
    return point(P[key], O[key], sign, v.kind)


def limits3(P: dict, O: dict, v: Var = REG) -> dict:
    ev = events_limit(P["alks_full_moving"], O["alks_full_moving"], v.events, bt3(P, v))
    return {"delay": pt3(P, O, "all_delay", v=v) >= -2.0, "flow": pt3(P, O, "passed", 1, v) >= -0.5, "brake": pt3(P, O, "b3_step", v=v) >= -5.0,
            "events": ev, "coll": float(P["collisions"].sum()) <= float(O["collisions"].sum()) + 1}


def fails3(P: dict, O: dict, margin: float, pct: tuple = L975, v: Var = REG) -> list:
    """What stops a policy against one opponent; empty if it clears."""
    e = eff3(P, O, "ttc_net", -1, pct, v)
    out = [] if e[0] >= margin else ["margin"]
    out += [] if e[1] > 0 else ["ci"]
    out += [] if per_run(O["ttc_net"], P["ttc_net"], v.kind) >= 20.0 else ["per run"]
    return out + [k for k, ok in limits3(P, O, v).items() if not ok]


def anchored3(P: dict, p333: dict, v: Var = REG) -> bool:
    return pt3(P, p333, "all_delay", v=v) >= -5.0 and pt3(P, p333, "passed", 1, v) >= -1.0


def delay_clears3(P: dict, O: dict, v: Var = REG) -> bool:
    d = eff3(P, O, "all_delay", v=v)
    return (d[0] >= 5.0 and d[1] > 0 and pt3(P, O, "passed", 1, v) >= -0.5 and pt3(P, O, "ttc_net", v=v) >= -10.0 and pt3(P, O, "b3_step", v=v) >= -10.0
            and float(P["collisions"].sum()) <= float(O["collisions"].sum()) + 1)


def counting3(names: list, A, cell: str, v: Var, ctx: dict | None) -> list:
    """The opponents that count (D4). reg: delay within 2 % of p333 on the evaluation rows; none: all; tune, val: the same filter on
    other rows (ctx[v.counting][cell]: name -> counts, None where no such row exists; tune+3e counts those, tune does not)."""
    if v.counting == "none":
        return list(names)
    if v.counting == "reg":
        return [r for r in names if pt3(A(r), A("p333"), "all_delay", v=v) >= -2.0]
    known = ctx["val" if v.counting == "val" else "tune"][cell]
    return [r for r in names if (known[r] if known.get(r) is not None else v.counting == "tune+3e")]


def cell3(X: dict, cell: str, o: dict, v: Var = REG, ctx: dict | None = None, n: int = 5, q: float = Q, rule: str = "07cb891") -> dict:
    """decide3.read_cell as registered at 07cb891, the code that wrote the chain.log and log.txt step 0 compares: the tuned reading and
    the readings beside it, for policies d0..d(n-1). rule "current" follows today's read_cell (D9): the copy rule counts whenever it
    meets the counting filter, form or not, and the adaptation share is given when its interval excludes 0 on either side."""
    if rule not in ("07cb891", "current"):
        raise ValueError(f"rule {rule!r}: 07cb891 or current")
    A = lambda name: X[(f"{cell}|{name}", q)]
    pol = [A(f"d{i}") for i in range(n)]
    p333, nc = A("p333"), A("nc")
    c = o["cells"][cell]
    names = list(dict.fromkeys(["p333", *c["forms"].values()]))
    counts = counting3(names, A, cell, v, ctx)
    copy_arm = (f"{cell}|copy", q) in X
    if rule == "current" and copy_arm and "copy" not in counts and counting3(["copy"], A, cell, v, ctx):
        counts.append("copy")
    blocked = [{r: f for r in counts if (f := fails3(P, A(r), 10.0, v=v))} for P in pol]
    tuned = [not b and anchored3(P, p333, v) for b, P in zip(blocked, pol)]
    repl = [not fails3(P, p333, 30.0, v=v) for P in pol]
    med = lambda r, k: float(np.median(A(r)[k]))
    dop = min((c["delay_opponent"], "p333"), key=lambda r: med(r, "all_delay"))
    delay = [delay_clears3(P, A(dop), v) for P in pol]
    severe = [all(float(np.median(P["sev3"] - A(r)["sev3"])) <= 0.0 for r in counts) for P in pol]
    single = [not fails3(P, A(o["single_rule"]), 10.0, v=v) and anchored3(P, p333, v) for P in pol]
    strongest = min(counts, key=lambda r: med(r, "ttc_net"))
    gain = [[round(x, 1) for x in eff3(P, A(strongest), "ttc_net", v=v)] for P in pol]
    cond_rule = [round(x, 1) for x in eff3(A(strongest), A(o["single_rule"]), "ttc_net", v=v)]
    drl = sorted(pt3(P, A(o["single_rule"]), "ttc_net", v=v) for P in pol)[n // 2]
    excludes_0 = cond_rule[1] > 0 or (rule == "current" and cond_rule[2] < 0)
    return {"cell": cell, "counts": counts, "excluded": [r for r in names if r not in counts], "only_p333": counts == ["p333"],
            "tuned": sum(tuned), "tuned_won": sum(tuned) >= 4, "replication": sum(repl), "replication_met": sum(repl) >= 4,
            "delay_opponent": dop, "delay": sum(delay), "delay_won": sum(delay) >= 4, "severe_ok": sum(t and s for t, s in zip(tuned, severe)) >= 4,
            "single": o["single_rule"], "single_cleared": sum(single), "single_won": sum(single) >= 4,
            "copy_counts": bool(copy_arm and pt3(A("copy"), p333, "all_delay", v=v) >= -2.0),
            "copy_cleared": sum(not fails3(P, A("copy"), 10.0, v=v) for P in pol) if copy_arm else None,
            "worse_than_nc_on_ttc": sum(eff3(P, nc, "ttc_net", v=v)[2] < 0 for P in pol),
            "nc_delay_more_pct": round(sorted(pt3(nc, P, "all_delay", 1, v) for P in pol)[n // 2], 1),
            "strongest": strongest, "ttc_gain_on_strongest": gain, "blocked": blocked,
            "adaptation": {"per_condition_vs_single": cond_rule, "drl_vs_single_median": round(drl, 1),
                           "share_closed": round(drl / cond_rule[0], 2) if excludes_0 and cond_rule[0] else None}}


def harm3(X: dict, o: dict, v: Var = REG, n: int = 5) -> list:
    """decide3.harm: map cells where at least 4 of 5 policies are clearly worse than a reference."""
    out = []
    for cell in CONF3_CELLS:
        for q in (4600.0, Q):
            if cell in PRIMARY and q == Q:
                continue
            for ref in dict.fromkeys(("p333", o["single_rule"])):
                k = 0
                for i in range(n):
                    P, R = X[(f"{cell}|d{i}", q)], X[(f"{cell}|{ref}", q)]
                    d, t = eff3(P, R, "all_delay", pct=L95, v=v), eff3(P, R, "ttc_net", pct=L95, v=v)
                    k += (d[0] < -2.0 and d[2] < 0) or (t[0] < -10.0 and t[2] < 0)
                if k >= 4:
                    out.append([cell, q, ref, int(k)])
    return out


def tuned3(X: dict, cell: str, o: dict, names: list, pct: tuple, v: Var = REG, ctx: dict | None = None, q: float = Q) -> dict:
    """decide1.tuned (T2): confirmatory 3's tuned reading for the named policies at the level pct."""
    A = lambda name: X[(f"{cell}|{name}", q)]
    opp = list(dict.fromkeys(["p333", *o["cells"][cell]["forms"].values()]))
    counts = counting3(opp, A, cell, v, ctx)
    blocked = [{r: f for r in counts if (f := fails3(A(nm), A(r), 10.0, pct, v))} for nm in names]
    ok = [not b and anchored3(A(nm), A("p333"), v) for b, nm in zip(blocked, names)]
    return {"cell": cell, "counts": counts, "tuned": sum(ok), "won": sum(ok) >= 4, "blocked": blocked, "pct": list(level(pct, v.bonf))}


def events_audit(X: dict, pairs: list) -> dict:
    """C2 for one study: every application (policy, opponent) of the events limit, in its three forms, and whether it could fail."""
    rows, could = [], 0
    for label, P, O in pairs:
        p, o_ = P["alks_full_moving"], O["alks_full_moving"]
        bt = boot(len(p), B3, SEED3)
        can = events_can_fail(p)
        could += can
        rows.append({"pair": label, "reg": events_limit(p, o_), "a": events_limit(p, o_, "a"), "b": events_limit(p, o_, "b", bt),
                     "could_fail": can, "median_P": float(np.median(p)), "median_O": float(np.median(o_)), "mean_diff": float(np.mean(p - o_)),
                     "mean_diff_ub95": float(np.percentile(bt.mean(p - o_), 95.0)), "share_nonzero_P": float(np.mean(p > 0)),
                     "share_nonzero_O": float(np.mean(o_ > 0)), "max_P": float(p.max())})
    return {"applications": len(rows), "could_fail": could, "reg_fail": sum(not r["reg"] for r in rows), "a_fail": sum(not r["a"] for r in rows),
            "b_fail": sum(not r["b"] for r in rows), "b_fail_with_mean_diff_at_or_under_0": sum(not r["b"] and r["mean_diff"] <= 0 for r in rows),
            "n_seeds": len(pairs[0][1]["alks_full_moving"]) if pairs else 0, "rows": rows}


def arm_two_way(PL: list, OL: list, key: str, sign: int, pct: tuple, v: Var = REG) -> dict:
    """C3: the arm (per-seed mean of its learners) against an arm or a rule, with the seed-only and the two-way interval."""
    Pm, Om = np.array([p[key] for p in PL]), np.array([o_[key] for o_ in OL])
    P, O = arm_mean(PL)[key], arm_mean(OL)[key]
    bt = boot(len(P), v.b or B3, v.seed or SEED3)
    d1, d2 = draws(P, O, bt, sign, v.kind), draws_two_way(Pm, Om, bt, v.seed or SEED3, sign, v.kind)
    return {"point": point(P, O, sign, v.kind), "seed_only": ci(d1, pct), "two_way": ci(d2, pct), "se_seed_only": float(np.std(d1)),
            "se_two_way": float(np.std(d2)), "se_ratio": float(np.std(d2) / np.std(d1)) if np.std(d1) > 0 else None}


# variants and the verdict table

def variant_set(c2: bool = False, c3: bool = False, d4: tuple = (), b_grid: tuple = (5_000, 80_000)) -> dict:
    out = {"C4 mean": Var(kind="mean"), "C4 dom": Var(kind="dom")}
    if c2:
        out |= {"C2a means": Var(events="a"), "C2b upper bound": Var(events="b")}
    if c3:
        out["C3 two-way"] = Var(two_way=True)
    out |= {f"D4 {d}": Var(counting=d) for d in d4}
    out |= {f"C5 seed {s}": Var(seed=s) for s in SEEDS_C5}
    out |= {f"C5 B {b}": Var(b=b) for b in b_grid}
    return out


def sensitivity(read, variants: dict) -> dict:
    """read(v) -> {"verdict": {...}, "numbers": {...}, "bounds": {...}}. Each variant beside the registered reading, with the verdict
    fields that differ. C5's draws keep their numbers only where the verdict changes; their deciding bounds are given as ranges."""
    reg = read(REG)
    rb = reg.pop("bounds", {})
    out = {"registered": reg, "variants": {}}
    by_seed, by_b = {}, {}
    for label, v in variants.items():
        r = read(v)
        b = r.pop("bounds", {})
        r["changed"] = sorted(k for k in reg["verdict"] if r["verdict"].get(k) != reg["verdict"][k])
        if label.startswith("C5 seed"):
            by_seed[label] = b
        if label.startswith("C5 B"):
            by_b[label] = b
        if label.startswith(("C5 seed", "C5 B")) and not r["changed"]:
            r.pop("numbers", None)
        out["variants"][label] = r
    out["changed_under"] = {k: x["changed"] for k, x in out["variants"].items() if x["changed"]}
    if by_seed:
        out["C5_bounds_over_seeds"] = {k: {"registered": x, "min": min(b[k] for b in by_seed.values() if k in b), "max": max(b[k] for b in by_seed.values() if k in b)}
                                       for k, x in rb.items() if any(k in b for b in by_seed.values())}
    if by_b:
        out["C5_bounds_by_resamples"] = {k: {"registered": x} | {lab[5:]: b[k] for lab, b in by_b.items() if k in b} for k, x in rb.items()}
    return out


def c4_table(pairs: list) -> list:
    """C4 beside each deciding comparison: (label, P, O, sign)."""
    return [{"pair": lab, **three_points(P, O, sg)} for lab, P, O, sg in pairs]


# confirmatory 3 and 3b

def load_conf3() -> tuple:
    d = RUNS / "conf3"
    return table([d / "eval_primary.jsonl", d / "eval_map_x.jsonl", d / "eval_map.jsonl"], KEYS3, 20), json.loads((d / "opponents.json").read_text())


def load_conf3b() -> dict:
    return table([RUNS / "conf3b" / "eval_x2.jsonl"], KEYS3, 20)


def stored_conf3() -> dict:
    out = {}
    for line in (RUNS / "conf3" / "chain.log").read_text().splitlines():
        if line.startswith('{"cell"'):
            r = json.loads(line)
            out[r["cell"]] = r
        if line.startswith("harm cells:"):
            out["harm"] = json.loads(line.split(":", 1)[1].replace("(", "[").replace(")", "]").replace("'", '"'))
    return out


def stored_conf3b() -> dict:
    out = {}
    for line in (RUNS / "conf3b" / "log.txt").read_text().splitlines():
        if line.startswith('{"cell"'):
            out["X2"] = json.loads(line)
        if line.startswith("pooled 40 seeds"):
            out["pooled"] = line
        if line.startswith(("REPLICATES", "DOES NOT REPLICATE")):
            out["line"] = line
    return out


def tune_ctx(o: dict) -> dict:
    """D4b: each grid opponent's delay against p333 on conf3's tuning seeds, and whether it counts there."""
    Xt = table([RUNS / "conf3" / "tune.jsonl", RUNS / "conf3" / "tune_copy.jsonl"], ("all_delay",), 20,
               keep=lambda r: r["q"] == Q and r["name"].split("|")[0] in PRIMARY)
    counts, effect = {}, {}
    for cell in PRIMARY:
        p = Xt[(f"{cell}|p333", Q)]["all_delay"]
        names = [n.split("|")[1] for n, q in (k for k in Xt if k != "_seeds") if n.startswith(cell + "|")]
        effect[cell] = {r: point(Xt[(f"{cell}|{r}", Q)]["all_delay"], p) for r in names}
        counts[cell] = {r: e >= -2.0 for r, e in effect[cell].items()}
    return {"tune": counts, "tune_effect": effect, "tune_seeds": [Xt["_seeds"][0], Xt["_seeds"][-1]]}


CELL3_FIELDS = ("counts", "excluded", "only_p333", "tuned", "tuned_won", "replication", "replication_met", "delay_opponent", "delay", "delay_won",
                "severe_ok", "single", "single_cleared", "single_won", "copy_counts", "copy_cleared", "worse_than_nc_on_ttc", "nc_delay_more_pct",
                "strongest", "ttc_gain_on_strongest", "blocked", "adaptation")


def bounds3(X: dict, cell: str, pol: list, counts: list, pct: tuple, v: Var) -> dict:
    """The deciding bounds of a tuned reading: per policy and counting opponent, the lower bound of close-following."""
    A = lambda name: X[(f"{cell}|{name}", Q)]
    return {f"{cell} {p} vs {c} cf_lo": eff3(A(p), A(c), "ttc_net", -1, pct, v)[1] for p in pol for c in counts}


def read_conf3(X: dict, o: dict, v: Var = REG, ctx: dict | None = None, harm: bool = True) -> dict:
    cells = {c: cell3(X, c, o, v, ctx) for c in PRIMARY if (f"{c}|d0", Q) in X}
    vd = {f"{c}.tuned_won": r["tuned_won"] for c, r in cells.items()}
    bounds = {k: x for c, r in cells.items() for k, x in bounds3(X, c, [f"d{i}" for i in range(5)], r["counts"], L975, v).items()}
    out = {"verdict": vd, "numbers": {c: {"tuned": r["tuned"], "counts": r["counts"], "blocked": r["blocked"]} for c, r in cells.items()}, "bounds": bounds, "cells": cells}
    if harm:
        out["harm"] = harm3(X, o, v)
        vd["harm_any"] = bool(out["harm"])
    return out


def run_conf3(which: str = "conf3") -> dict:
    X, o = load_conf3()
    if which == "conf3b":
        X = load_conf3b()
    stored = stored_conf3() if which == "conf3" else stored_conf3b()
    mine = read_conf3(X, o, harm=which == "conf3")
    diff = {c: differs(mine["cells"][c], stored[c], CELL3_FIELDS) for c in mine["cells"]}
    if which == "conf3":
        diff["harm"] = [] if mine["harm"] == stored["harm"] else ["harm"]
    res = {"study": which, "label": LABEL, "seeds": [X["_seeds"][0], X["_seeds"][-1]], "reproduction": {"differs": diff, "ok": not any(diff.values())}}
    if which == "conf3b":
        P = table([RUNS / "conf3b" / "eval_x2.jsonl", RUNS / "conf3" / "eval_primary.jsonl"], KEYS3, 40, keep=lambda r: r["name"].startswith("X2|"))
        p = cell3(P, "X2", o)
        line = f"pooled 40 seeds, report-only, not the test: {p['tuned']} of 5; counts {p['counts']}"
        res["reproduction"]["pooled"] = {"mine": line, "ok": line == stored["pooled"]}
        res["reproduction"]["ok"] &= line == stored["pooled"]
    if not res["reproduction"]["ok"]:
        return res
    ctx = tune_ctx(o)
    read = lambda v: {k: x for k, x in read_conf3(X, o, v, ctx, harm=which == "conf3").items() if k != "cells"}
    res["sensitivity"] = sensitivity(read, variant_set(c2=True, d4=("none", "tune")))
    res["D4_tuning_seed_filter"] = {"seeds": ctx["tune_seeds"], "delay_vs_p333": {c: {r: ctx["tune_effect"][c][r] for r in mine["cells"][c]["counts"] + mine["cells"][c]["excluded"]}
                                                                              for c in mine["cells"]}}
    pol = [f"d{i}" for i in range(5)]
    A = lambda c, name: X[(f"{c}|{name}", Q)]
    cells = list(mine["cells"])
    opp = lambda c: list(dict.fromkeys(["p333", *o["cells"][c]["forms"].values(), o["single_rule"], "copy"]))
    res["C2_events"] = events_audit(X, [(f"{c} {p} vs {r}", A(c, p), A(c, r)) for c in cells for p in pol for r in opp(c)])
    res["C4_points"] = c4_table([(f"{c} {p} vs {r} {k}", A(c, p)[k], A(c, r)[k], sg) for c in cells for p in pol for r in mine["cells"][c]["counts"]
                                 for k, sg in (("ttc_net", -1), ("all_delay", -1), ("passed", 1), ("b3_step", -1))])
    res["C3_arm_report_only"] = {f"{c} arm vs {r} {k}": arm_two_way([A(c, p) for p in pol], [A(c, r)], k, -1, L975) for c in cells for r in mine["cells"][c]["counts"]
                                 for k in ("ttc_net", "all_delay")}
    return res


# rounds 1 and 2

RULE = "os1_15_10"
BAND, BAND_EVAL = (5000.0, 5250.0, 5500.0), (4500.0, 5000.0, 5250.0, 5500.0, 6000.0)
R1 = RUNS / "round1_remote" / "out"
R2 = RUNS / "round2"
OPPONENTS = ROOT / "analysis/data/research/baseline_v3/opponents.json" # the tracked byte copy of baseline-v3's opponents
PREFIX1 = {"v3w": "w", "res": "r", "attr": "a", "lagr": "l", "inc": "d"}
ORDER2 = ("2b", "1b", "1d", "ahead", "rep", "tail", "sw")
PREFIX2 = {"2b": "b", "1b": "g", "1d": "k", "ahead": "h", "rep": "p", "tail": "t", "sw": "s", "v3w": "w", "inc": "d"}


def bonferroni(m: int) -> tuple:
    a = 100.0 * 0.05 / m / 2.0
    return (a, 100.0 - a)


def eff_arm(PL: list, OL: list, key: str, sign: int, pct: tuple, v: Var = REG) -> tuple:
    """An arm (per-seed mean of its learners) against an arm or a rule; C3 resamples each side's learners too."""
    P, O = arm_mean(PL), arm_mean(OL)
    bt = bt3(P, v)
    if v.two_way:
        d = draws_two_way(np.array([p[key] for p in PL]), np.array([x[key] for x in OL]), bt, v.seed or SEED3, sign, v.kind)
    else:
        d = draws(P[key], O[key], bt, sign, v.kind)
    return (point(P[key], O[key], sign, v.kind), *ci(d, level(pct, v.bonf)))


def choose1(X: dict, prefix: str, i: int, cks: tuple = (250, 500), v: Var = REG) -> int:
    """decide1.choose: the checkpoint within 2 % of os1_15_10's delay in more cells, then fewer TTC seconds, then the later one."""
    def score(ck):
        n = sum(pt3(X[(f"{c}|{prefix}{i}u{ck}", Q)], X[(f"{c}|{RULE}", Q)], "all_delay", v=v) >= -2.0 for c in PRIMARY)
        return (n, -sum(float(np.median(X[(f"{c}|{prefix}{i}u{ck}", Q)]["ttc_net"])) for c in PRIMARY), ck)
    return max(cks, key=score)


def advance1(X: dict, prefix: str, chosen: dict, inc: dict, v: Var = REG) -> dict:
    """decide1.advance: the validation rule of one candidate against the incumbent arm, 95 % intervals."""
    cells, harm, floor = {}, [], []
    L = lambda c, p, ch: [X[(f"{c}|{p}{i}u{ch[i]}", Q)] for i in range(5)]
    for c in PRIMARY:
        d = eff_arm(L(c, prefix, chosen), L(c, "d", inc), "all_delay", -1, L95, v)
        t = eff_arm(L(c, prefix, chosen), [X[(f"{c}|{RULE}", Q)]], "ttc_net", -1, L95, v)
        K500 = L(c, prefix, {i: 500 for i in range(5)})
        tp = eff_arm(K500, [X[(f"{c}|p333", Q)]], "ttc_net", -1, L95, v)
        dn = eff_arm(K500, [X[(f"{c}|nc", Q)]], "all_delay", -1, L95, v)
        cells[c] = {"delay_vs_incumbent": d, "ttc_vs_rule": t, "qualifies": d[1] > 0 and t[0] >= 10.0, "u500_ttc_vs_p333": tp, "u500_delay_vs_nc": dn}
        harm += [c] if d[2] < 0 else []
        floor += [c] if tp[0] < 10.0 or dn[2] < 0 else []
    ok = any(x["qualifies"] for x in cells.values()) and not harm and not floor
    best = max((x["delay_vs_incumbent"][0] for x in cells.values() if x["qualifies"]), default=None)
    return {"cells": cells, "harm": harm, "floor_kill": floor, "advances": ok, "rank_key": best}


def validation1(X: dict, trained: list) -> dict:
    inc = {i: choose1(X, "d", i) for i in range(5)}
    chosen = {k: {i: choose1(X, PREFIX1[k], i) for i in range(5)} for k in trained}
    res = {k: advance1(X, PREFIX1[k], chosen[k], inc) for k in trained}
    ok = [n for n, r in res.items() if r["advances"]]
    return {"incumbent_chosen": inc, "chosen": chosen, "results": res, "finalists": sorted(ok, key=lambda n: -res[n]["rank_key"])[:2]}


def better1(X: dict, cell: str, names: list, inc: list, pct: tuple, v: Var = REG) -> dict:
    """decide1.better (T1): the finalist's arm against the incumbent's."""
    K, I = [X[(f"{cell}|{n}", Q)] for n in names], [X[(f"{cell}|{n}", Q)] for n in inc]
    d, t = eff_arm(K, I, "all_delay", -1, pct, v), eff_arm(K, I, "ttc_net", -1, pct, v)
    return {"cell": cell, "delay_vs_incumbent": d, "ttc_vs_incumbent": t, "better": d[1] > 0 and t[0] >= -10.0}


def band1(XB: dict, names: list, pct: tuple, v: Var = REG) -> dict:
    """decide1.band: close-following against no control under training slowdowns at each band level."""
    out = {}
    for q in BAND_EVAL:
        K, nc = [XB[(f"B|{n}", q)] for n in names], XB[("B|nc", q)]
        t, d = eff_arm(K, [nc], "ttc_net", -1, pct, v), eff_arm(K, [nc], "all_delay", -1, pct, v)
        out[str(q)] = {"ttc_vs_nc": t, "delay_vs_nc": d,
                       "ttc_benefit": t[0] >= 10.0 and t[1] > 0 and per_run(nc["ttc_net"], arm_mean(K)["ttc_net"], v.kind) >= 20.0}
    return {"levels": out, "shown": all(out[str(q)]["ttc_benefit"] for q in BAND), "pct": list(pct)}


def load_round1() -> dict:
    o = json.loads(OPPONENTS.read_text())
    return {"val": table([R1 / "val" / "validation.jsonl"], KEYS3, 40), "test": table([R1 / "test" / "test.jsonl"], KEYS3, 40),
            "band": table([R1 / "test" / "band.jsonl"], KEYS3, 20), "o": o}


def read_round1(D: dict, v: Var = REG, ctx: dict | None = None) -> dict:
    """test1.read for the finalist v3w: T1, T2 and the band's shown flag."""
    X, o = D["test"], D["o"]
    pct = bonferroni(1 * len(PRIMARY))
    w, d = [f"w{i}" for i in range(5)], [f"d{i}" for i in range(5)]
    cells = {c: {"T1": better1(X, c, w, d, pct, v), "T2": tuned3(X, c, o, w, pct, v, ctx), "T2_incumbent_chosen": tuned3(X, c, o, d, pct, v, ctx)} for c in PRIMARY}
    band = band1(D["band"], w, bonferroni(1), v)
    vd = {f"{c}.T1_better": x["T1"]["better"] for c, x in cells.items()} | {f"{c}.T2_won": x["T2"]["won"] for c, x in cells.items()}
    vd["band_shown"] = band["shown"]
    num = {c: {"T1_delay": x["T1"]["delay_vs_incumbent"], "T1_ttc": x["T1"]["ttc_vs_incumbent"], "T2_tuned": x["T2"]["tuned"], "T2_counts": x["T2"]["counts"],
               "T2_blocked": x["T2"]["blocked"]} for c, x in cells.items()}
    num["band_ttc"] = {q: x["ttc_vs_nc"] for q, x in band["levels"].items()}
    bounds = {f"{c} T1 delay_lo": x["T1"]["delay_vs_incumbent"][1] for c, x in cells.items()}
    bounds |= {k: b for c, x in cells.items() for k, b in bounds3(X, c, w, x["T2"]["counts"], pct, v).items()}
    bounds |= {f"band {q} ttc_lo": x["ttc_vs_nc"][1] for q, x in band["levels"].items()}
    return {"verdict": vd, "numbers": num, "bounds": bounds, "cells": cells, "band": band, "pct": list(pct)}


def run_round1() -> dict:
    D = load_round1()
    sv, st = json.loads((R1 / "val" / "validation.json").read_text()), json.loads((R1 / "test" / "test_result.json").read_text())
    mv = json.loads(json.dumps(validation1(D["val"], list(sv["chosen"]))))
    mine = read_round1(D)
    diff = {"validation": differs(mv, sv, ("incumbent_chosen", "chosen", "results", "finalists")), "pct": [] if close(mine["pct"], st["pct"]) else ["pct"]}
    for c in PRIMARY:
        s = st["finalists"]["v3w"][c]
        diff[c] = [k for k in ("T1", "T2", "T2_incumbent_chosen") if not close(json.loads(json.dumps(mine["cells"][c][k])), s[k])]
    diff["band"] = [] if close(json.loads(json.dumps(mine["band"])), st["band"]["v3w"]) else ["band"]
    res = {"study": "round1", "label": LABEL, "seeds": {k: [D[k]["_seeds"][0], D[k]["_seeds"][-1]] for k in ("val", "test", "band")},
           "reproduction": {"differs": diff, "ok": not any(diff.values())}}
    if not res["reproduction"]["ok"]:
        return res
    ctx = tune_ctx(D["o"])
    read = lambda v: {k: x for k, x in read_round1(D, v, ctx).items() if k in ("verdict", "numbers", "bounds")}
    res["sensitivity"] = sensitivity(read, variant_set(c2=True, c3=True, d4=("none", "tune")))
    X = D["test"]
    A = lambda c, name: X[(f"{c}|{name}", Q)]
    opp = lambda c: list(dict.fromkeys(["p333", *D["o"]["cells"][c]["forms"].values()]))
    res["D4_tuning_seed_filter"] = {"seeds": ctx["tune_seeds"], "delay_vs_p333": {c: {r: ctx["tune_effect"][c][r] for r in opp(c)} for c in PRIMARY}}
    res["C2_events"] = events_audit(X, [(f"{c} {p}{i} vs {r}", A(c, f"{p}{i}"), A(c, r)) for c in PRIMARY for p in "wd" for i in range(5) for r in opp(c)])
    W, I = lambda c: [A(c, f"w{i}") for i in range(5)], lambda c: [A(c, f"d{i}") for i in range(5)]
    res["C4_points"] = c4_table([(f"{c} T1 {k}", arm_mean(W(c))[k], arm_mean(I(c))[k], -1) for c in PRIMARY for k in ("all_delay", "ttc_net")]
                                + [(f"{c} w{i} vs {r} {k}", A(c, f"w{i}")[k], A(c, r)[k], -1) for c in PRIMARY for i in range(5) for r in mine["cells"][c]["T2"]["counts"]
                                   for k in ("ttc_net", "all_delay")])
    res["C3_T1"] = {f"{c} {k}": arm_two_way(W(c), I(c), k, -1, tuple(mine["pct"])) for c in PRIMARY for k in ("all_delay", "ttc_net")}
    res["C3_arm_report_only"] = {f"{c} arm vs {r} ttc_net": arm_two_way(W(c), [A(c, r)], "ttc_net", -1, tuple(mine["pct"])) for c in PRIMARY
                                 for r in mine["cells"][c]["T2"]["counts"]}
    return res


def e3_names(cell: str) -> list:
    return ["3e", f"3ex{cell[1]}"]


def opponents2(o: dict) -> dict:
    """common2e.opponents2: the 3E rules added to each cell's forms."""
    o2 = json.loads(json.dumps(o))
    for c in PRIMARY:
        for n in e3_names(c):
            o2["cells"][c]["forms"][n] = n
    return o2


def names2(kind: str, chosen: dict | None) -> list:
    p = PREFIX2[kind]
    return [f"{p}{i}" for i in range(5)] if kind == "tail" else [f"{p}{i}u{chosen[i]}" for i in range(5)]


def paths2(K: list, W: list, pct: tuple, v: Var = REG) -> dict:
    """decide2.paths: path (a), path (b) and harm of arm K against the incumbent arm W; harm always at 95 %."""
    d, t = eff_arm(K, W, "all_delay", -1, pct, v), eff_arm(K, W, "ttc_net", -1, pct, v)
    d95, t95 = eff_arm(K, W, "all_delay", -1, L95, v), eff_arm(K, W, "ttc_net", -1, L95, v)
    a = d[1] > 0 and t[0] >= -10.0
    b = t[1] > 0 and t[0] >= 10.0 and d[0] >= -2.0
    harm = (d95[0] < -2.0 and d95[2] < 0) or (t95[0] < -10.0 and t95[2] < 0)
    return {"delay": d, "ttc": t, "a": a, "b": b, "better": a or b, "harm": harm, "score": max(d[0] / 2.0, t[0] / 10.0)}


def validation2(X: dict, o2: dict, killed: bool, v: Var = REG, ctx: dict | None = None) -> dict:
    """validate2's decide step: checkpoints, advance, ranking. The count, the first ranking key, reads the counting set of v (D4)."""
    ch = {k: {i: choose1(X, PREFIX2[k], i, v=v) for i in range(5)} for k in ("2b", "1b", "1d", "ahead", "rep", "v3w", "sw")}
    L = lambda c, nm: [X[(f"{c}|{n}", Q)] for n in nm]
    res = {}
    for k in ORDER2:
        nm, cells, harm, floor = names2(k, ch.get(k)), {}, [], []
        for c in PRIMARY:
            r = paths2(L(c, nm), L(c, names2("v3w", ch["v3w"])), L95, v)
            K500 = L(c, names2(k, {i: 500 for i in range(5)}))
            tp = eff_arm(K500, [X[(f"{c}|p333", Q)]], "ttc_net", -1, L95, v)
            dn = eff_arm(K500, [X[(f"{c}|nc", Q)]], "all_delay", -1, L95, v)
            r |= {"u500_ttc_vs_p333": tp, "u500_delay_vs_nc": dn, "tuned": tuned3(X, c, o2, nm, L95, v, ctx)["tuned"]}
            cells[c] = r
            harm += [c] if r["harm"] else []
            floor += [c] if tp[0] < 10.0 or dn[2] < 0 else []
        better = [c for c, r in cells.items() if r["better"]]
        dead = k == "ahead" and killed
        res[k] = {"cells": cells, "better": better, "harm": harm, "floor_kill": floor, "killed": dead, "advances": bool(better) and not harm and not floor and not dead,
                  "count": sum(r["tuned"] for r in cells.values()), "score": max((cells[c]["score"] for c in better), default=None)}
    ok = [n for n, r in res.items() if r["advances"]]
    fin = sorted(ok, key=lambda n: (-res[n]["count"], -res[n]["score"], ORDER2.index(n)))[:2]
    return {"chosen": {k: {str(i): c for i, c in x.items()} for k, x in ch.items()}, "results": res, "finalists": fin}


def load_round2() -> dict:
    o = json.loads(OPPONENTS.read_text())
    return {"val": table(sorted((R2 / "val").glob("rows_*.jsonl")), KEYS3, 40), "test": table([R2 / "test" / "rows_6c49e7e.jsonl"], KEYS3, 40), "o": o,
            "o2": opponents2(o)}


def read_round2(D: dict, sv: dict, v: Var = REG, ctx: dict | None = None) -> dict:
    """test2.read: T2 for the finalists and v3w, T1 for the finalists, the closing rule and what follows."""
    X, o2 = D["test"], D["o2"]
    fin = sv["finalists"]
    ch = lambda k: None if k == "tail" else {int(i): c for i, c in sv["chosen"][k].items()}
    tested = [(k, ch(k)) for k in fin] + [("v3w", ch("v3w"))]
    p1, p2 = bonferroni(max(len(fin), 1) * 2), bonferroni((len(fin) + 1) * 2)
    L = lambda c, nm: [X[(f"{c}|{n}", Q)] for n in nm]
    w_nm = names2("v3w", tested[-1][1])
    arms, e3 = {}, {}
    for c in PRIMARY:
        p333 = X[(f"{c}|p333", Q)]
        e3[c] = {n: {"counts": (d := eff3(X[(f"{c}|{n}", Q)], p333, "all_delay", pct=L95, v=v))[0] >= -2.0, "delay_vs_p333": d} for n in e3_names(c)}
    for kind, chosen in tested:
        nm = names2(kind, chosen)
        r = {"T2": {c: tuned3(X, c, o2, nm, p2, v, ctx) for c in PRIMARY}, "T2_old_grid": {c: tuned3(X, c, D["o"], nm, p2, v, ctx) for c in PRIMARY}}
        r["t2_cells"] = sum(x["won"] for x in r["T2"].values())
        if kind != "v3w":
            r["T1"] = {c: paths2(L(c, nm), L(c, w_nm), p1, v) for c in PRIMARY}
            h = any(x["harm"] for x in r["T1"].values())
            for x in r["T1"].values():
                x["t1_better"] = x["better"] and not h
        arms[kind] = r
    closing = {c: {"counting_3e": any(n in arms["v3w"]["T2"][c]["counts"] for n in e3[c]), "won": any(r["T2"][c]["won"] for r in arms.values())} for c in PRIMARY}
    for x in closing.values():
        x["closes"] = x["counting_3e"] and not x["won"]
    ok = [k for k, r in arms.items() if k != "v3w" and any(x["t1_better"] for x in r["T1"].values()) and not any(x["harm"] for x in r["T1"].values())
          and r["t2_cells"] >= arms["v3w"]["t2_cells"]]
    vd = {f"{k}.{c}.T2_won": r["T2"][c]["won"] for k, r in arms.items() for c in PRIMARY}
    vd |= {f"{k}.{c}.t1_better": r["T1"][c]["t1_better"] for k, r in arms.items() if k != "v3w" for c in PRIMARY}
    vd |= {f"{c}.closes": x["closes"] for c, x in closing.items()} | {"follows_v3w": not ok}
    num = {k: {c: {"T2_tuned": r["T2"][c]["tuned"], "T2_counts": r["T2"][c]["counts"], "T2_blocked": r["T2"][c]["blocked"]}
               | ({"T1_delay": r["T1"][c]["delay"], "T1_ttc": r["T1"][c]["ttc"]} if "T1" in r else {}) for c in PRIMARY} for k, r in arms.items()}
    bounds = {f"{c} {k} T1 {m}_lo": r["T1"][c][m][1] for k, r in arms.items() if "T1" in r for c in PRIMARY for m in ("delay", "ttc")}
    bounds |= {b: x for k, ch_ in tested for c in PRIMARY for b, x in bounds3(X, c, names2(k, ch_), arms[k]["T2"][c]["counts"], p2, v).items()}
    return {"verdict": vd, "numbers": num, "bounds": bounds, "arms": arms, "e3_status": e3, "closing": closing, "pct_T1": list(p1), "pct_T2": list(p2)}


def val_ctx(D: dict, tune: dict) -> dict:
    """D4 for round 2: tuning-seed counts (grid rules from conf3's tuning rows, the 3E-X picks from their search's final rows, 3E-T
    unknown) and validation-seed counts for every opponent."""
    Xv, o2 = D["val"], D["o2"]
    out = {"tune": {c: dict(tune["tune"][c]) for c in PRIMARY}, "tune_effect": {c: dict(tune["tune_effect"][c]) for c in PRIMARY}, "val": {}, "val_effect": {}}
    for c in PRIMARY:
        f = R2 / f"cma3e_{c.lower()}"
        pick = json.loads((f / "final.json").read_text())["pick"]["name"]
        Xf = table([f / "final_runs.jsonl"], ("all_delay",), 40, keep=lambda r: r["name"] in (pick, "ref"))
        e = point(Xf[(pick, Q)]["all_delay"], Xf[("ref", Q)]["all_delay"])
        out["tune"][c] |= {f"3ex{c[1]}": e >= -2.0, "3e": None}
        out["tune_effect"][c] |= {f"3ex{c[1]}": e, "3e": None}
        names = list(dict.fromkeys(["p333", *o2["cells"][c]["forms"].values()]))
        out["val_effect"][c] = {r: pt3(Xv[(f"{c}|{r}", Q)], Xv[(f"{c}|p333", Q)], "all_delay") for r in names}
        out["val"][c] = {r: e_ >= -2.0 for r, e_ in out["val_effect"][c].items()}
    return out


def run_round2() -> dict:
    D = load_round2()
    sv, st = json.loads((R2 / "val" / "validation.json").read_text()), json.loads((R2 / "test_result.json").read_text())
    mv = json.loads(json.dumps(validation2(D["val"], D["o2"], sv["importance"]["killed"])))
    mine = json.loads(json.dumps(read_round2(D, sv)))
    diff = {"validation": differs(mv, sv, ("chosen", "finalists")) + [f"results.{k}" for k in ORDER2 if not close(mv["results"][k], sv["results"][k])],
            "pct": differs(mine, st, ("pct_T1", "pct_T2")), "closing": differs(mine, st, ("closing",)),
            "follows": [] if mine["verdict"]["follows_v3w"] == (st["follows"]["incumbent"] == "v3w") else ["follows"]}
    for k, r in mine["arms"].items():
        diff[k] = [f for f in ("T2", "T2_old_grid", "t2_cells") if not close(r[f], st["arms"][k][f])]
        if "T1" in r:
            diff[k] += [f"T1.{c}" for c in PRIMARY if not close(r["T1"][c], st["arms"][k]["T1"][c])]
    diff["e3_status"] = [f"{c}.{n}" for c in PRIMARY for n, x in mine["e3_status"][c].items()
                         if not close(x, {f: st["e3_status"][c][n][f] for f in ("counts", "delay_vs_p333")})]
    res = {"study": "round2", "label": LABEL, "seeds": {k: [D[k]["_seeds"][0], D[k]["_seeds"][-1]] for k in ("val", "test")},
           "reproduction": {"differs": diff, "ok": not any(diff.values())}}
    if not res["reproduction"]["ok"]:
        return res
    ctx = val_ctx(D, tune_ctx(D["o"]))
    read = lambda v: {k: x for k, x in read_round2(D, sv, v, ctx).items() if k in ("verdict", "numbers", "bounds")}
    res["sensitivity"] = sensitivity(read, variant_set(c2=True, c3=True, d4=("none", "tune", "tune+3e", "val")))
    X, o2 = D["test"], D["o2"]
    A = lambda c, name: X[(f"{c}|{name}", Q)]
    opp = lambda c: list(dict.fromkeys(["p333", *o2["cells"][c]["forms"].values()]))
    res["D4_filters"] = {"tuning_seeds_delay_vs_p333": {c: {r: ctx["tune_effect"][c].get(r) for r in opp(c)} for c in PRIMARY},
                         "validation_seeds_delay_vs_p333": ctx["val_effect"], "validation_seeds": [D["val"]["_seeds"][0], D["val"]["_seeds"][-1]]}
    nm = {k: names2(k, None if k == "tail" else {int(i): c for i, c in sv["chosen"][k].items()}) for k in [*sv["finalists"], "v3w"]}
    res["C2_events"] = events_audit(X, [(f"{c} {p} vs {r}", A(c, p), A(c, r)) for c in PRIMARY for k in nm for p in nm[k] for r in opp(c)])
    L = lambda c, k: [A(c, n) for n in nm[k]]
    res["C4_points"] = c4_table([(f"{c} T1 {k} vs v3w {key}", arm_mean(L(c, k))[key], arm_mean(L(c, "v3w"))[key], -1) for c in PRIMARY for k in sv["finalists"]
                                 for key in ("all_delay", "ttc_net")]
                                + [(f"{c} {p} vs {r} {key}", A(c, p)[key], A(c, r)[key], -1) for c in PRIMARY for k in nm for p in nm[k]
                                   for r in mine["arms"][k]["T2"][c]["counts"] for key in ("ttc_net", "all_delay")])
    res["C3_T1"] = {f"{c} {k} vs v3w {key}": arm_two_way(L(c, k), L(c, "v3w"), key, -1, tuple(mine["pct_T1"])) for c in PRIMARY for k in sv["finalists"]
                    for key in ("all_delay", "ttc_net")}
    res["C3_arm_report_only"] = {f"{c} {k} arm vs {r} ttc_net": arm_two_way(L(c, k), [A(c, r)], "ttc_net", -1, tuple(mine["pct_T2"])) for c in PRIMARY for k in nm
                                 for r in mine["arms"][k]["T2"][c]["counts"]}
    return res


# Plan B S2 (gates2.read): G1, G2 and the collision gate

S2_DIR = RUNS / "planb_remote" / "s2"
SEED6, B6 = 20261108, 20_000
S2_FALLBACK = 13 # the carried rules that run in a cell when p333 and 3E-T both fail G2


def load_s2() -> dict:
    T = {}
    for r in sorted(read_jsonl(S2_DIR / "s2_runs.jsonl"), key=lambda r: r["seed"]):
        T.setdefault(r["name"], []).append(r)
    keys = ("all_delay", "m_cong_vs", "m_cong_run_s", "m_cong_vs_nc", "m_cong_run_s_nc", "collisions", "contact_steps")
    out = {name: {k: np.array([float(r[k] or 0.0) for r in rows]) for k in keys} for name, rows in T.items()}
    seeds = {name: [r["seed"] for r in rows] for name, rows in T.items()}
    if len({tuple(x) for x in seeds.values()}) != 1:
        raise ValueError("S2 arms hold different seeds")
    out["_seeds"] = next(iter(seeds.values()))
    return out


def eff_s2(A: np.ndarray, Bv: np.ndarray, sign: int, v: Var = REG) -> tuple:
    bt = boot(len(A), v.b or B6, v.seed or SEED6)
    return (point(A, Bv, sign, v.kind), *ci(draws(A, Bv, bt, sign, v.kind), level(L95, v.bonf)))


def g1_s2(C: dict, S: dict, ck: str, rk: str, v: Var = REG) -> dict:
    a, b = eff_s2(C["all_delay"], S["all_delay"], 1, v), eff_s2(C[ck], S[ck], 1, v)
    run_med = float(np.median(C[rk]))
    return {"G1a": a, "G1a_pass": a[0] >= 10.0 and a[1] > 0, "G1b_cong": b, "G1b_run_s_median": run_med, "G1b_pass": b[0] >= 10.0 and b[1] > 0 and run_med >= 300.0}


def collision_gate(C: dict, S: dict, form: str = "reg", bt: Boot | None = None) -> bool:
    """reg: median(cell) <= median(S) + 1 for collisions and contact steps; a: with means; b: the 95 % upper bound of the mean
    collision difference at most 0.02 per run."""
    if form == "b":
        return bool(np.percentile(bt.mean(C["collisions"] - S["collisions"]), 95.0) <= 0.02)
    f = np.median if form == "reg" else np.mean
    return bool(f(C["collisions"]) <= f(S["collisions"]) + 1 and f(C["contact_steps"]) <= f(S["contact_steps"]) + 1)


def read_s2(T: dict, v: Var = REG) -> dict:
    placebo = {a: g1_s2(T[f"PLACEBO|{a}"], T[f"S|{a}"], "m_cong_vs", "m_cong_run_s", v) for a in ("nc", "p333")}
    res = {"placebo": placebo, "null_broken": any(g["G1a_pass"] or g["G1b_pass"] for g in placebo.values()), "cells": {}}
    bt = boot(len(T["_seeds"]), v.b or B6, v.seed or SEED6)
    for c in ("SURGE", "TRUCK"):
        ck, rk = ("m_cong_vs_nc", "m_cong_run_s_nc") if c == "TRUCK" else ("m_cong_vs", "m_cong_run_s")
        G1 = {a: g1_s2(T[f"{c}|{a}"], T[f"S|{a}"], ck, rk, v) for a in ("nc", "p333")}
        g2 = {a: eff_s2(T[f"{c}|{a}"]["all_delay"], T[f"{c}|nc"]["all_delay"], -1, v) for a in ("p333", "3e")}
        res["cells"][c] = {"G1": G1, "G1_pass": all(G1[a]["G1a_pass"] and G1[a]["G1b_pass"] for a in G1), "G2": g2,
                           "G2_pass": any(e[0] >= 10.0 and e[1] > 0 for e in g2.values()),
                           "collisions_pass": collision_gate(T[f"{c}|p333"], T["S|p333"], v.events, bt)}
    vd = {"null_broken": res["null_broken"]} | {f"{c}.{k}": x[k] for c, x in res["cells"].items() for k in ("G1_pass", "G2_pass", "collisions_pass")}
    num = {c: {"G2": x["G2"], "G1a": {a: g["G1a"] for a, g in x["G1"].items()}, "G1b": {a: g["G1b_cong"] for a, g in x["G1"].items()}} for c, x in res["cells"].items()}
    bounds = {f"{c} G2 {a} lo": e[1] for c, x in res["cells"].items() for a, e in x["G2"].items()}
    bounds |= {f"{c} {g} {a} lo": x["G1"][a][f][1] for c, x in res["cells"].items() for a in ("nc", "p333") for g, f in (("G1a", "G1a"), ("G1b", "G1b_cong"))}
    return {"verdict": vd, "numbers": num, "bounds": bounds, **res}


def run_s2() -> dict:
    T = load_s2()
    mine = json.loads(json.dumps(read_s2(T)))
    diff = {}
    for f in ("s2.json", "s2_v486.json"):
        st = json.loads((S2_DIR / f).read_text())
        d = differs(mine, st, ("placebo", "null_broken"))
        for c, x in mine["cells"].items():
            d += [f"{c}.{k}" for k in ("G1", "G1_pass", "G2", "G2_pass") if not close(x[k], st["cells"][c][k])]
            d += [] if x["collisions_pass"] == st["cells"][c]["G4"]["collisions_pass"] else [f"{c}.collisions_pass"]
        diff[f] = d
    res = {"study": "s2", "label": LABEL, "seeds": [T["_seeds"][0], T["_seeds"][-1]], "reproduction": {"differs": diff, "ok": not any(diff.values())},
           "not_recomputed": "G4's drain test (V486), the 1-Hz braking ratio, stuck rows and the trace gate are read from the stored file",
           "stored": {f: {c: {"passes": x["passes"], "passes_registered": x.get("passes_registered")} for c, x in json.loads((S2_DIR / f).read_text())["cells"].items()}
                      for f in ("s2.json", "s2_v486.json")}}
    if not res["reproduction"]["ok"]:
        return res
    vs = variant_set() | {"C2a means": Var(events="a"), "C2b upper bound": Var(events="b"), "C5 G2 Bonferroni 2": Var(bonf=2), f"C5 G2 Bonferroni {2 + S2_FALLBACK}": Var(bonf=2 + S2_FALLBACK)}
    res["sensitivity"] = sensitivity(lambda v: {k: x for k, x in read_s2(T, v).items() if k in ("verdict", "numbers", "bounds")}, vs)
    bt = boot(len(T["_seeds"]), B6, SEED6)
    res["C2_collision_gate"] = {}
    for c in ("SURGE", "TRUCK"):
        C, S = T[f"{c}|p333"], T["S|p333"]
        g = {}
        for k in ("collisions", "contact_steps"):
            g[k] = {"median_cell": float(np.median(C[k])), "median_S": float(np.median(S[k])), "mean_cell": float(np.mean(C[k])), "mean_S": float(np.mean(S[k])),
                    "runs_nonzero_cell": int((C[k] > 0).sum()), "runs_nonzero_S": int((S[k] > 0).sum()), "runs_2_or_more_cell": int((C[k] >= 2).sum()),
                    "max_cell": float(C[k].max()), "mean_diff": float(np.mean(C[k] - S[k])), "mean_diff_ub95": float(np.percentile(bt.mean(C[k] - S[k]), 95.0)),
                    "could_fail": bool(np.median(C[k]) >= 2)}
        res["C2_collision_gate"][c] = g | {"reg": collision_gate(C, S), "a": collision_gate(C, S, "a"), "b": collision_gate(C, S, "b", bt)}
    res["C5_family_G2"] = {"two_arms": family(2, 0.025), "with_fallback": family(2 + S2_FALLBACK, 0.025)}
    res["C4_points"] = c4_table([(f"{c} G2 {a} vs nc", T[f"{c}|{a}"]["all_delay"], T[f"{c}|nc"]["all_delay"], -1) for c in ("SURGE", "TRUCK") for a in ("p333", "3e")]
                                + [(f"{c} G1a {a}", T[f"{c}|{a}"]["all_delay"], T[f"S|{a}"]["all_delay"], 1) for c in ("SURGE", "TRUCK") for a in ("nc", "p333")])
    return res


# Plan B S6 (read6.py): the cell outcome

S6_ROWS = RUNS / "planb_s56_remote" / "s6" / "s6_rows.jsonl"
S6_CFG = RUNS / "planb_s56_remote" / "jobs" / "read6_config.json"
KEYS6 = ("all_delay", "ttc_net", "passed", "collisions", "alks_full_moving", "robust_rate", "stuck_n", "pending_end", "b3_step")
ROBUST_BIN = {"car": 2, "alks": 2, "truck": 1}


def derive6(r: dict) -> list:
    """read6.derive's deciding values of one row, in KEYS6 order."""
    ev = sum(sum(r[f"m_peak_{c}"][b:]) for c, b in ROBUST_BIN.items())
    km = sum(r[f"m_dist_m_{c}"] for c in ROBUST_BIN) / 1000.0
    return [float(r["all_delay"]), float(r["ttc_net"]), float(r["passed"]), float(r["collisions"]), float(r.get("alks_full_moving") or 0.0),
            1000.0 * ev / km if km > 0 else 0.0, float(r["m_stuck_n"]), float(r["m_pending_end"]), float(r.get("b3_step") or 0.0)]


def load_cell(path, cell: str, derive, keys: tuple, seeds: list | None = None) -> dict:
    """arm -> key -> values over the sorted seeds, for the rows named 'cell|arm'. Every arm must hold the same seeds once each."""
    T = {}
    for r in read_jsonl(path, prefix=cell + "|"):
        A = T.setdefault(r["name"].split("|", 1)[1], {})
        if r["seed"] in A:
            raise ValueError(f"duplicate row {r['name']} {r['seed']}")
        A[r["seed"]] = derive(r)
    want = sorted(next(iter(T.values()))) if seeds is None else list(seeds)
    out = {}
    for a, A in T.items():
        if sorted(A) != want:
            raise ValueError(f"{cell}|{a}: {len(A)} seeds, not the {len(want)} expected")
        M = np.array([A[s] for s in want])
        out[a] = {k: M[:, j] for j, k in enumerate(keys)}
    out["_seeds"] = want
    return out


def load_s6() -> tuple:
    cfg = json.loads(S6_CFG.read_text())
    return load_cell(S6_ROWS, "TRUCK", derive6, KEYS6, list(range(cfg["seed_range"][0], cfg["seed_range"][1] + 1))), cfg


def stat6(PL: list, O: dict, key: str, sign: int, bt: Boot, v: Var) -> tuple:
    """Point and draws of the arm (mean of PL) against O; the registered Stat.eff when v is REG."""
    P = np.mean([x[key] for x in PL], axis=0)
    if v.two_way:
        return point(P, O[key], sign, v.kind), draws_two_way(np.array([x[key] for x in PL]), O[key][None], bt, bt.seed, sign, v.kind)
    return point(P, O[key], sign, v.kind), draws(P, O[key], bt, sign, v.kind)


def mean_diff6(PL: list, O: dict, key: str, bt: Boot, v: Var) -> tuple:
    P = np.mean([x[key] for x in PL], axis=0)
    if v.two_way:
        return float(np.mean(P - O[key])), draws_two_way(np.array([x[key] for x in PL]), O[key][None], bt, bt.seed, 1, "mean", den=100.0)
    return float(np.mean(P - O[key])), bt.mean(P - O[key])


def comparison6(PL: list, O: dict, pct: tuple, bt: Boot, v: Var = REG) -> dict:
    """read6.comparison: every quantity the cell rules read against one opponent."""
    d, db = stat6(PL, O, "all_delay", -1, bt, v)
    c, cb = stat6(PL, O, "ttc_net", -1, bt, v)
    f, fb = stat6(PL, O, "passed", 1, bt, v)
    x, xb = stat6(PL, O, "robust_rate", 1, bt, v)
    col, colb = mean_diff6(PL, O, "collisions", bt, v)
    fu, fub = mean_diff6(PL, O, "alks_full_moving", bt, v)
    P = np.mean([p["ttc_net"] for p in PL], axis=0)
    h95 = level(L95, v.bonf)
    return {"delay": (d, *ci(db, pct)), "delay95": (d, *ci(db, h95)), "cf": (c, *ci(cb, pct)), "cf95": (c, *ci(cb, h95)),
            "cf_per_run": per_run(O["ttc_net"], P, v.kind), "flow": (f, *ci(fb, pct)), "flow95": (f, *ci(fb, L95)), "brake_excess": (x, *ci(xb, L95)),
            "coll_ub": float(np.percentile(colb, 95.0)), "coll_mean": col, "full_ub": float(np.percentile(fub, 95.0)), "full_mean": fu}


def outcome6(comps: dict, n_signs: int, drain: bool) -> tuple:
    """read6.cell_outcome's ladder: L, the metric-win variants, W, W-b or T."""
    harmed = {}
    for o, c in comps.items():
        h = (["delay"] if c["delay95"][0] < -2.0 and c["delay95"][2] < 0 else []) + (["close-following"] if c["cf95"][0] < -10.0 and c["cf95"][2] < 0 else [])
        if h:
            harmed[o] = h
    metric = all(c["delay"][1] > 0 and c["cf"][1] > 0 and c["cf_per_run"] >= 20.0 for c in comps.values())
    gate = {o: {"flow": c["flow"][0] >= -0.5, "collisions": c["coll_ub"] <= 0.02, "full_emergency": c["full_ub"] <= 0.10} for o, c in comps.items()}
    gate_ok = all(all(g.values()) for g in gate.values())
    brake_failed = [o for o, c in comps.items() if c["brake_excess"][1] > 10.0]
    brake_point = [o for o, c in comps.items() if c["brake_excess"][0] > 10.0]
    if harmed:
        out = "L"
    elif metric and brake_failed:
        out = "metric win, braking constraint failed"
    elif metric and (not gate_ok or drain):
        out = "metric win, gate failure"
    elif metric and n_signs < 4:
        out = "arm win, learners inconsistent"
    elif metric:
        out = "W-b" if brake_point else "W"
    else:
        out = "T"
    return out, harmed, gate, brake_failed, brake_point


def t2_policy6(P: dict, opp: dict, p333: dict, pct: tuple, bt: Boot) -> bool:
    """read6.t2_policy: round 2's per-policy bar against every opponent in opp."""
    for O in opp.values():
        c = point(P["ttc_net"], O["ttc_net"])
        if not (c >= 10.0 and ci(draws(P["ttc_net"], O["ttc_net"], bt), pct)[0] > 0 and per_run(O["ttc_net"], P["ttc_net"]) >= 20.0
                and point(P["all_delay"], O["all_delay"]) >= -2.0 and point(P["passed"], O["passed"], 1) >= -0.5 and point(P["b3_step"], O["b3_step"]) >= -5.0
                and events_limit(P["alks_full_moving"], O["alks_full_moving"]) and P["collisions"].sum() <= O["collisions"].sum() + 1):
            return False
    return point(P["all_delay"], p333["all_delay"]) >= -5.0 and point(P["passed"], p333["passed"], 1) >= -1.0


def read_s6(D: dict, cfg: dict, v: Var = REG, cell: str = "TRUCK") -> dict:
    pct = (2.5 / cfg["m"], 100.0 - 2.5 / cfg["m"])
    learners, opp = cfg["learners"], cfg["opponents"][cell]
    PL = [D[n] for n in learners]
    bt = boot(len(D["_seeds"]), v.b or B6, v.seed or SEED6)
    comps = {o: comparison6(PL, D[o], pct, bt, v) for o in opp}
    signs = {n: all(point(D[n]["all_delay"], D[o]["all_delay"], -1, v.kind) > 0 and point(D[n]["ttc_net"], D[o]["ttc_net"], -1, v.kind) > 0 for o in opp)
             for n in learners}
    drain = any((D[n]["stuck_n"] > 0).any() or (D[n]["pending_end"] > cfg["drain_cap"][cell]).any() for n in learners)
    out, harmed, gate, bf, bp = outcome6(comps, sum(signs.values()), drain)
    nc = D[cfg["nc"]]
    d, db = stat6(PL, nc, "all_delay", -1, bt, v)
    c, cb = stat6(PL, nc, "ttc_net", -1, bt, v)
    c95 = (c, *ci(cb, L95))
    low = lambda m: min(comps, key=lambda o: comps[o][m][1])
    num = {"pct": list(pct), "lowest_delay_bound": {"opponent": low("delay"), "delay": comps[low("delay")]["delay"]},
           "lowest_cf_bound": {"opponent": low("cf"), "cf": comps[low("cf")]["cf"]},
           "opponents_with_delay_bound_at_or_under_0": sorted(o for o in opp if not comps[o]["delay"][1] > 0),
           "opponents_with_cf_bound_at_or_under_0": sorted(o for o in opp if not comps[o]["cf"][1] > 0),
           "harm_delay_candidates": {o: comps[o]["delay95"] for o in opp if comps[o]["delay95"][0] < 0}}
    bounds = {f"{o} {m}_lo": comps[o][m][1] for o in opp for m in ("delay", "cf")} | {f"{o} delay95_hi": comps[o]["delay95"][2] for o in opp}
    return {"verdict": {"outcome": out, "study": "PASS" if out in ("W", "W-b") else "NULL"}, "numbers": num, "bounds": bounds, "cell": cell, "outcome": out, "harm": harmed,
            "learner_signs": signs, "n_learner_signs": sum(signs.values()), "drain_fail": bool(drain), "brake_failed": bf, "brake_point_over": bp, "gate": gate,
            "pct": list(pct), "comparisons": comps, "no_control": {"delay": (d, *ci(db, pct)), "cf95": c95, "cf_shown_higher": c95[0] < -10.0 and c95[2] < 0}}


def harm_family_null(D: dict, cfg: dict, cell: str = "TRUCK", swaps: int = 2000, nb: int = 2000, seed: int = 20270201) -> dict:
    """C5: empirical family-wise rate of harm's interval condition. One sign per seed, shared by all opponents and both measures;
    the share of swaps in which at least one upper 95 % bound is under 0, and the same for a single comparison (mean over the 46)."""
    P = {k: np.mean([D[n][k] for n in cfg["learners"]], axis=0) for k in ("all_delay", "ttc_net")}
    ds = [-(P[k] - D[o][k]) / den_of(D[o][k]) * 100.0 for o in cfg["opponents"][cell] for k in ("all_delay", "ttc_net")]
    bt, rng = Boot(len(ds[0]), nb, seed + 1), np.random.default_rng(seed)
    any_hit, single = 0, 0.0
    for _ in range(swaps):
        s = rng.choice((-1.0, 1.0), len(ds[0]))
        h = [np.percentile(bt.median(d * s), 97.5) < 0 for d in ds]
        any_hit += any(h)
        single += float(np.mean(h))
    return {"comparisons": len(ds), "swaps": swaps, "null_resamples": nb, "family_rate": any_hit / swaps, "single_rate": single / swaps, "nominal_single": 0.025}


S6_FIELDS = ("outcome", "harm", "learner_signs", "n_learner_signs", "drain_fail", "brake_failed", "brake_point_over", "gate", "pct", "comparisons", "no_control")


def run_s6() -> dict:
    D, cfg = load_s6()
    mine = json.loads(json.dumps(read_s6(D, cfg)))
    bt = boot(len(D["_seeds"]), B6, SEED6)
    opp = {o: D[o] for o in cfg["opponents"]["TRUCK"]}
    p333 = D[cfg["p333"]]
    counted = {o: O for o, O in opp.items() if point(O["all_delay"], p333["all_delay"]) >= -2.0}
    t2 = lambda f: sum(t2_policy6(D[n], f, p333, tuple(mine["pct"]), bt) for n in cfg["learners"])
    filt = {"counted": sorted(counted), "policies": t2(counted)}
    diff = {}
    for f, key in (("planb_s6_read/read6.json", None), ("planb_s6_read_v23/read6_v23.json", "v1_value")):
        st = json.loads((RUNS / f).read_text())
        cell = st["cells"]["TRUCK"]
        sf = cell["t2_counting_filter"] if key is None else cell["t2_counting_filter"][key]
        diff[f] = differs(mine, cell, S6_FIELDS) + ([] if st["study"] == mine["verdict"]["study"] else ["study"]) + ([] if close(filt, sf) else ["t2_counting_filter"])
    res = {"study": "s6", "label": LABEL, "seeds": [D["_seeds"][0], D["_seeds"][-1]], "n": len(D["_seeds"]), "reproduction": {"differs": diff, "ok": not any(diff.values())}}
    if not res["reproduction"]["ok"]:
        return res
    vs = variant_set(c3=True) | {"C5 harm Bonferroni 46": Var(bonf=46)}
    res["sensitivity"] = sensitivity(lambda v: {k: x for k, x in read_s6(D, cfg, v).items() if k in ("verdict", "numbers", "bounds", "harm", "n_learner_signs")}, vs)
    res["D4_report_only"] = {"registered_filter": filt, "no_filter": {"counted": sorted(opp), "policies": t2(opp)}}
    res["C2_events"] = events_audit(D, [(f"{n} vs {o}", D[n], D[o]) for n in cfg["learners"] for o in opp])
    PL = [D[n] for n in cfg["learners"]]
    P = {k: np.mean([x[k] for x in PL], axis=0) for k in ("all_delay", "ttc_net")}
    res["C4_points"] = c4_table([(f"arm vs {o} {k}", P[k], D[o][k], -1) for o in opp for k in ("all_delay", "ttc_net")])
    res["C3_intervals"] = {}
    for o in opp:
        for k, lab in (("all_delay", "delay"), ("ttc_net", "cf")):
            d1 = stat6(PL, D[o], k, -1, bt, REG)[1]
            d2 = stat6(PL, D[o], k, -1, bt, Var(two_way=True))[1]
            res["C3_intervals"][f"{o} {lab}"] = {"seed_only": ci(d1, tuple(mine["pct"])), "two_way": ci(d2, tuple(mine["pct"])), "se_ratio": float(np.std(d2) / np.std(d1))}
    res["C5_family_harm"] = family(2 * len(opp), 0.025) | {"empirical": harm_family_null(D, cfg)}
    res["C1_null"] = "not run in the registered reading (TRUCK = T; read6 runs its swap null only in a W cell); the arm is averaged per seed, so its flips are one sign per seed"
    return res


# C1 (read_c1.screen) and its confirmation CF (read_cf.screen): the mean over the five learners of each learner's median

V3W = ("w0u250", "w1u500", "w2u250", "w3u500", "w4u500")
C1_DIR, CF_DIR = RUNS / "c1_remote", RUNS / "cf_remote"
KEYS_C = ("all_delay", "ttc_net", "b45_step", "events_ge45", "ttc_away", "passed", "N", "collisions", "stuck")
AWAY = ("1", "2", "3", "4", "5")
MEAS_C1 = {"edge": ("3E-C_TRUCK", "ttc_net"), "cost": ("3E-C_TRUCK", "b45_step"), "delay": ("p333", "all_delay"), "else": ("3E-C_TRUCK", "ttc_away"),
           "ev45": ("3E-C_TRUCK", "events_ge45")}
NULL_SEED_C1, NULL_SWAPS, NULL_B = 20261112, 2000, 1000
BAR975, BAR95 = 0.019, 1.5 * 2.5 / 100.0
GATING_C1 = (("edge", "lo>0", BAR975), ("cost", "present", BAR975), ("else", "lo>0", BAR975), ("delay", "delay_worse", BAR95), ("else", "hi95<0", BAR95))
RATES_C1 = ("lo>0", "present", "hi95<0", "delay_worse", "hi95==0")


def derive_c(r: dict) -> list:
    """read_c1.derive's values of one row, in KEYS_C order."""
    ttc = r.get("m_road_ttc3", {})
    away = sum(sum(x.values()) if isinstance(x := ttc.get(g, 0.0), dict) else float(x) for g in AWAY)
    return [float(r["all_delay"]), float(r["ttc_net"]), float(r.get("b45_step") or 0.0), float(sum(sum(r[f"m_peak_{c}"][3:]) for c in ("car", "alks", "truck"))),
            away, float(r["passed"]), float(r["N"]), float(r["collisions"]), float(r.get("m_stuck_n", 0))]


def learner_d(D: dict, opp: str, key: str) -> list:
    """Per learner, the paired % differences against opp, positive = the learner lower."""
    O = D[opp][key]
    m = den_of(O)
    return [-(D[w][key] - O) / m * 100.0 for w in V3W]


def moe(Dl: list, bt: Boot, v: Var = REG, raw: tuple | None = None) -> tuple:
    """Mean over the learners of each learner's statistic: the point and its draws. Dl: per-learner paired % differences. For dom,
    raw = (per-learner values, opponent values, denominator). C3 draws the learners too."""
    if v.kind == "dom":
        P, O, m = raw
        pts = [-(float(np.median(p)) - float(np.median(O))) / m * 100.0 for p in P]
        mo = bt.median(O)
        dr = [-(bt.median(p) - mo) / m * 100.0 for p in P]
    else:
        f = np.median if v.kind == "mpd" else np.mean
        pts = [float(f(d)) for d in Dl]
        dr = [bt.median(d) if v.kind == "mpd" else bt.mean(d) for d in Dl]
    if v.two_way:
        return float(np.mean(pts)), (learner_draws(len(dr), bt.b, bt.seed) * np.array(dr).T).sum(1)
    return float(np.mean(pts)), np.mean(dr, axis=0)


def summary_c(pt: float, b: np.ndarray, pct: tuple = L975) -> dict:
    lo, hi = ci(b, pct)
    lo95, hi95 = ci(b, L95)
    return {"pt": pt, "lo": lo, "hi": hi, "lo95": lo95, "hi95": hi95, "se": float(np.std(b))}


def reading_c(D: dict, opp: str, key: str, bt: Boot, v: Var = REG, pct: tuple = L975) -> dict:
    O = D[opp][key]
    return summary_c(*moe(learner_d(D, opp, key), bt, v, ([D[w][key] for w in V3W], O, den_of(O))), pct)


def r_delay(x: dict) -> str:
    if x["lo"] > -1.0:
        return "KEPT"
    return "WORSE" if x["pt"] <= -1.0 and x["hi95"] < 0 else "not resolvable"


def r_cost(x: dict) -> str:
    if x["hi"] < 0 and x["pt"] <= -3.0:
        return "present"
    return "absent" if x["hi"] >= 0 and x["lo"] > -5.0 else "undecided"


def r_else(x: dict, readable: bool = True) -> str:
    if not readable:
        return "not readable"
    return "SHOWN" if x["lo"] > 0 else "WORSE" if x["hi95"] < 0 else "NOT SHOWN"


def decide_c1(x: dict) -> dict:
    """read_c1.decide, §7's order."""
    if x.get("void"):
        return {"outcome": "VOID", "why": x["void"]}
    if not x["p0"]:
        return {"outcome": "P0 FAILS"}
    e = x["edge"]
    if not e["lo"] > 0:
        return {"outcome": "NOT RESOLVABLE (edge)" if e["hi"] >= 10.0 else "K1 NO ROOM"}
    if x.get("p333_stuck"):
        return {"outcome": "NOT RESOLVABLE (delay)", "why": "p333 failed the stuck part"}
    dl = r_delay(x["delay"])
    if dl == "WORSE":
        return {"outcome": "K2 DELAY", "delay": dl}
    if dl != "KEPT":
        return {"outcome": "NOT RESOLVABLE (delay)", "delay": dl}
    el = r_else(x["else"], x.get("else_readable", True))
    if el == "WORSE":
        return {"outcome": "K3 MERGES ONLY", "else": el}
    co = r_cost(x["cost"])
    if co == "present":
        return {"outcome": "ROOM WITH COST" if el == "SHOWN" else "ROOM WITH COST, merge-weighted", "else": el, "cost": co}
    if co == "absent":
        vetoes = [k for k in ("ev45", "jams") if x[k]["hi95"] < 0]
        return {"outcome": "COST ON ANOTHER MEASURE" if vetoes else "NO COST", "vetoes": vetoes, "else": el, "cost": co}
    return {"outcome": "COST UNDECIDED", "else": el, "cost": co}


def null_test_c1(bt: Boot):
    """The five rates read_c1.swap_rates counts on a flipped copy."""
    def test(F):
        x = summary_c(*moe(F, bt))
        return [x["lo"] > 0, x["hi"] < 0 and x["pt"] <= -3.0, x["hi95"] < 0, x["pt"] <= -1.0 and x["hi95"] < 0, x["hi95"] == 0]
    return test


def null_c1(Dl: list, per_seed: bool, nb: int = NULL_B, swaps: int = NULL_SWAPS, boot_seed: int = SEED6 + 1) -> dict:
    return dict(zip(RATES_C1, flip_null(Dl, null_test_c1(Boot(len(Dl[0]), nb, boot_seed)), swaps, NULL_SEED_C1, per_seed).tolist()))


def load_c1() -> dict:
    a = load_cell(C1_DIR / "c1_pilot" / "s6_rows.jsonl", "E30", derive_c, KEYS_C)
    b = load_cell(C1_DIR / "c1_screen" / "s6_rows.jsonl", "E30", derive_c, KEYS_C)
    seeds = a["_seeds"] + b["_seeds"]
    if seeds != list(range(7_490_000, 7_490_960)) or set(a) != set(b):
        raise ValueError("C1 rows do not hold seeds 7,490,000-959 for the same arms")
    out = {arm: {k: np.concatenate([a[arm][k], b[arm][k]]) for k in KEYS_C} for arm in a if arm != "_seeds"}
    out["_seeds"] = seeds
    return out


def void_nulls_c1(nulls: dict) -> list:
    return [f"{k}:{r}" for k, r, bar in GATING_C1 if nulls[k][r] > bar]


def read_c1(D: dict, stored: dict, v: Var = REG, nulls: dict | None = None) -> dict:
    """The screen's readings and decision. The per-arm queue excess and the jams reading come from the stored file."""
    n = len(D["_seeds"])
    bt = boot(n, v.b or B6, v.seed or SEED6)
    R = {k: reading_c(D, opp, key, bt, v) for k, (opp, key) in MEAS_C1.items()}
    nc = D["nc"]["all_delay"]
    p0 = {}
    for a in ("3E-C_TRUCK", "p333"):
        pt, lo, hi = point(D[a]["all_delay"], nc, -1, v.kind), *ci(draws(D[a]["all_delay"], nc, bt, -1, v.kind), L95)
        p0[a] = {"pt": pt, "ci95": (lo, hi), "pass": pt >= 10.0 and lo > 0}
    p0["pass"] = p0["3E-C_TRUCK"]["pass"] or p0["p333"]["pass"]
    O = D["3E-C_TRUCK"]["ttc_away"]
    ties = [float(np.mean(D[w]["ttc_away"] - O == 0)) for w in V3W]
    meds = [float(np.median(d)) for d in learner_d(D, "3E-C_TRUCK", "ttc_away")]
    er = {"readable": float(np.median(O)) > 0 and all(m != 0 for m in meds) and max(ties) <= 0.10, "opp_median": float(np.median(O)), "tie_share": ties,
          "learner_medians_zero": [m == 0 for m in meds]}
    stuck = {a: float(np.mean([np.mean(D[w]["stuck"] > 0) for w in (V3W if a == "v3w" else (a,))])) > 0.01 for a in ("v3w", "3E-C_TRUCK", "p333", "nc")}
    void = [f"per-arm drain: {a}" for a in ("v3w", "3E-C_TRUCK") if stored["drain"][a]["queue_fail"] or stuck[a]]
    bad = void_nulls_c1(nulls or stored["nulls"])
    void += ["swap null: " + ", ".join(bad)] if bad else []
    x = {"void": void, "p0": p0["pass"], "p333_stuck": stuck["p333"], "else_readable": er["readable"], **R, "jams": stored["readings"]["jams"]}
    dec = decide_c1(x)
    bounds = {"edge lo": R["edge"]["lo"], "delay lo": R["delay"]["lo"], "delay pt": R["delay"]["pt"], "delay hi95": R["delay"]["hi95"]}
    return {"verdict": {"outcome": dec["outcome"]}, "numbers": {"edge": R["edge"], "delay": R["delay"], "delay_reading": r_delay(R["delay"]), "void": void},
            "bounds": bounds, "decision": dec, "readings": R, "p0": p0, "else_readability": er, "stuck_fail": stuck}


def run_c1(part: str = "all", workers: int = 6) -> dict:
    D = load_c1()
    stored = json.loads((C1_DIR / "c1_screen" / "screen.json").read_text())
    mine = json.loads(json.dumps(read_c1(D, stored)))
    diff = {"readings": [k for k in MEAS_C1 if not close(mine["readings"][k], stored["readings"][k])],
            "p0": [a for a in ("3E-C_TRUCK", "p333", "pass") if not close(mine["p0"][a], {k: x for k, x in stored["p0"][a].items()} if a != "pass" else stored["p0"]["pass"])],
            "else_readability": [] if close(mine["else_readability"], stored["else_readability"]) else ["else_readability"],
            "stuck": [a for a in mine["stuck_fail"] if mine["stuck_fail"][a] != stored["drain"][a]["stuck_fail"]],
            "decision": [] if mine["decision"]["outcome"] == stored["decision"]["outcome"] and mine["decision"].get("delay") == stored["decision"].get("delay") else ["decision"]}
    Dl = {k: learner_d(D, opp, key) for k, (opp, key) in MEAS_C1.items()}
    with pool(workers) as ex:
        jobs = {(k, ps, nb): ex.submit(null_c1, Dl[k], ps, nb) for k in MEAS_C1 for ps in (False, True) for nb in ((NULL_B, 20_000) if part == "all" else (NULL_B,))}
        N = {key: f.result() for key, f in jobs.items()}
    reg = {k: N[(k, False, NULL_B)] for k in MEAS_C1}
    diff["nulls"] = [k for k in MEAS_C1 if not close(reg[k], stored["nulls"][k])]
    res = {"study": "c1", "label": LABEL, "seeds": [D["_seeds"][0], D["_seeds"][-1]], "n": len(D["_seeds"]), "reproduction": {"differs": diff, "ok": not any(diff.values())},
           "not_reproduced": {"jams": "the per-run jam count is not in the rows; the stored reading is passed to the decision, which did not reach it",
                              "queue_excess": "the per-arm queue part of the drain check is read from the stored file"}}
    if not res["reproduction"]["ok"]:
        return res
    se = lambda p: float(np.sqrt(p * (1 - p) / NULL_SWAPS))
    c1 = {}
    for nb in sorted({nb for _, _, nb in N}):
        per = {k: N[(k, True, nb)] for k in MEAS_C1}
        lrn = {k: N[(k, False, nb)] for k in MEAS_C1}
        c1[f"null_resamples_{nb}"] = {
            "per_learner": lrn, "per_seed": per, "gating": [{"measure": k, "rate": r, "bar": bar, "per_learner": lrn[k][r], "per_seed": per[k][r], "mc_se_per_seed": se(per[k][r]),
                                                             "per_learner_ok": lrn[k][r] <= bar, "per_seed_ok": per[k][r] <= bar} for k, r, bar in GATING_C1],
            "per_seed_higher": sum(per[k][r] > lrn[k][r] for k in MEAS_C1 for r in ("lo>0", "hi95<0")), "of": 2 * len(MEAS_C1),
            "outcome_per_learner": read_c1(D, stored, nulls=lrn)["verdict"]["outcome"], "outcome_per_seed": read_c1(D, stored, nulls=per)["verdict"]["outcome"]}
    res["C1_null"] = c1
    res["sensitivity"] = sensitivity(lambda v: {k: x for k, x in read_c1(D, stored, v).items() if k in ("verdict", "numbers", "bounds")}, variant_set(c3=True))
    res["C4_points"] = {k: {"mpd": mine["readings"][k]["pt"]} | {kind: reading_c(D, opp, key, boot(len(D["_seeds"]), B6, SEED6), Var(kind=kind))["pt"] for kind in ("mean", "dom")}
                        for k, (opp, key) in MEAS_C1.items()}
    bt = boot(len(D["_seeds"]), B6, SEED6)
    res["C3_intervals"] = {k: {"seed_only": [mine["readings"][k]["lo"], mine["readings"][k]["hi"]],
                               "two_way": [(r := reading_c(D, opp, key, bt, Var(two_way=True)))["lo"], r["hi"]], "se_ratio": r["se"] / mine["readings"][k]["se"]}
                           for k, (opp, key) in MEAS_C1.items()}
    return res


def load_cf() -> dict:
    lo, hi = json.loads((CF_DIR / "cf_screen" / "jobs.json").read_text())["seed_range"]
    return load_cell(CF_DIR / "cf_screen" / "s6_rows.jsonl", "E30", derive_c, KEYS_C, list(range(lo, hi + 1)))


def weight_cf(mq: np.ndarray, mr: np.ndarray) -> np.ndarray:
    s = mq + mr
    return np.clip(np.where(s == 0, 0.5, mq / np.where(s == 0, 1.0, s)), 0.0, 1.0)


def stat_pts(X: list, Y: list, kind: str) -> list:
    """Per learner, the statistic of X_l - Y_l at the points: median or mean of the paired differences, or the difference of medians."""
    if kind == "dom":
        return [float(np.median(x) - np.median(y)) for x, y in zip(X, Y)]
    f = np.median if kind == "mpd" else np.mean
    return [float(f(x - y)) for x, y in zip(X, Y)]


def stat_l(X: list, Y: list, bt: Boot, v: Var) -> tuple:
    """stat_pts and its draws; then the mean over the learners, drawn too under C3."""
    pts = stat_pts(X, Y, v.kind)
    if v.kind == "dom":
        dr = [bt.median(x) - bt.median(y) for x, y in zip(X, Y)]
    else:
        g = bt.median if v.kind == "mpd" else bt.mean
        dr = [g(x - y) for x, y in zip(X, Y)]
    if v.two_way:
        return float(np.mean(pts)), (learner_draws(len(dr), bt.b, bt.seed) * np.array(dr).T).sum(1)
    return float(np.mean(pts)), np.mean(dr, axis=0)


def chord_w0_cf(D: dict, q: str, r: str, kind: str = REG.kind) -> float:
    """The chord's fixed weight, from the points alone (chord_cf's `w`)."""
    P = [D[w]["all_delay"] for w in V3W]
    mq = float(np.mean(stat_pts(P, [D[q]["all_delay"]] * 5, kind)))
    mr = float(np.mean(stat_pts([D[r]["all_delay"]] * 5, P, kind)))
    return float(weight_cf(np.array([mq]), np.array([mr]))[0])


def chord_mix_cf(D: dict, q: str, r: str, w0: float) -> tuple:
    """The fixed-weight mix of q and r on close-following, its scale, and each learner's paired differences against it (chord_cf's
    `_D`, what the chord's null flips)."""
    Qc, Rc = D[q]["ttc_net"], D[r]["ttc_net"]
    M0 = (1 - w0) * Qc + w0 * Rc
    c0 = max((1 - w0) * float(np.median(Qc)) + w0 * float(np.median(Rc)), 1e-9)
    return M0, c0, [-(D[w]["ttc_net"] - M0) / c0 * 100.0 for w in V3W]


def chord_cf(D: dict, q: str, r: str, bt: Boot, v: Var = REG, pct: tuple = L975) -> dict:
    """read_cf.chord: the straight mix of q and r at v3w's delay, weight redrawn on each resample; `_D` is the fixed-weight mix's
    paired differences, which the registered null flips."""
    P = [D[w]["all_delay"] for w in V3W]
    Qd, Rd = D[q]["all_delay"], D[r]["all_delay"]
    _, mqb = stat_l(P, [Qd] * 5, bt, v)
    _, mrb = stat_l([Rd] * 5, P, bt, v)
    w0 = chord_w0_cf(D, q, r, v.kind)
    wb = weight_cf(mqb, mrb)
    Qc, Rc = D[q]["ttc_net"], D[r]["ttc_net"]
    mdq, mdr = float(np.median(Qc)), float(np.median(Rc))
    M0, c0, Dl = chord_mix_cf(D, q, r, w0)
    f = np.median if v.kind != "mean" else np.mean
    pt = float(np.mean([-(np.median(D[w]["ttc_net"]) - np.median(M0)) / c0 * 100.0 for w in V3W])) if v.kind == "dom" else float(np.mean([f(d) for d in Dl]))
    cb = np.maximum((1 - wb) * mdq + wb * mdr, 1e-9)
    dr = np.empty((len(V3W), bt.b))
    for s, idx in bt.chunks():
        Mb = (1 - wb[s])[:, None] * Qc[idx] + wb[s][:, None] * Rc[idx]
        for j, w in enumerate(V3W):
            Pb = D[w]["ttc_net"][idx]
            if v.kind == "dom":
                dr[j, s] = -(np.median(Pb, axis=1) - np.median(Mb, axis=1)) / cb[s] * 100.0
            else:
                dr[j, s] = f(-(Pb - Mb) / cb[s][:, None] * 100.0, axis=1)
    b = (learner_draws(len(V3W), bt.b, bt.seed) * dr.T).sum(1) if v.two_way else np.mean(list(dr), axis=0)
    return summary_c(pt, b, pct) | {"q": q, "r": r, "w": float(w0), "w_ci": ci(wb, pct), "_D": Dl}


def null_rate_cf(Dl: list, seed: int, per_seed: bool, swaps: int = NULL_SWAPS, nb: int = NULL_B, pct: tuple = L975) -> float:
    """read_cf.null_rate: the mean of the false rates of a lower bound above 0 and an upper bound below 0."""
    bt = Boot(len(Dl[0]), nb, seed + 1)

    def test(F):
        lo, hi = ci(moe(F, bt)[1], pct)
        return [lo > 0, hi < 0]
    return float(flip_null(Dl, test, swaps, seed, per_seed).mean())


def null_check_cf(a: tuple) -> dict:
    """One CF null as registered: 2,000 swaps, and once more with 20,000 swaps if the rate is above the bar."""
    name, Dl, seed, per_seed, nb = a
    rate = null_rate_cf(Dl, seed, per_seed, nb=nb)
    out = {"name": name, "seed": seed, "per_seed": per_seed, "nb": nb, "rate": rate, "swaps": NULL_SWAPS}
    if rate > BAR975:
        out["re_rate"] = rate = null_rate_cf(Dl, seed + 7_919, per_seed, 20_000, nb)
        out["re_swaps"] = 20_000
    out["ok"] = rate <= BAR975
    return out


def read_test_cf(t: dict, competitor_D: dict | None = None) -> str:
    if not t["null_ok"]:
        return "UNRESOLVED"
    if t["hi"] < 5.0:
        return "MATCHED AT A DELAY COST" if competitor_D is not None and competitor_D["pt"] > 1.0 else "MATCHED"
    return "BEATEN" if t["lo"] > 0 else "UNRESOLVED"


def decide_cf(x: dict) -> dict:
    """read_cf.decide: KILL if any test is matched, PASS if every test is beaten."""
    if x.get("void"):
        return {"outcome": "VOID", "why": x["void"]}
    if not x["p0"]:
        return {"outcome": "P0 FAILS"}
    reads = {f"competitor {n}": read_test_cf(c["E"], c["D"]) for n, c in x["competitors"].items()}
    reads |= {f"chord {c['q']}~{c['r']}": read_test_cf(c, c.get("end_D")) for c in x["chords"] if not c.get("trade_end")}
    matched = [k for k, v in reads.items() if v == "MATCHED"]
    if matched:
        return {"outcome": "KILL", "matched": matched, "reads": reads}
    if x["competitors"] and all(v == "BEATEN" for v in reads.values()):
        return {"outcome": "PASS", "reads": reads}
    return {"outcome": "UNRESOLVED", "not_beaten": {k: v for k, v in reads.items() if v != "BEATEN"}, "reads": reads}


CF_KEYS = (("D", "all_delay"), ("E", "ttc_net"), ("away", "ttc_away"), ("brake", "b45_step"), ("ev45", "events_ge45"))


def _chord_job(a: tuple) -> dict:
    D, q, r, v, pct = a
    return chord_cf(D, q, r, boot(len(D["_seeds"]), v.b or B6, v.seed or SEED6), v, pct)


CF_PROVISIONAL = ("these tests have no null computed on their own paired differences (a name the registered list lacks, or a chord whose "
                  "fixed weight moved) and were read as passing it; infer_cf_nulls.json, same variant label, reads every test with its own null")


def read_cf(D: dict, stored: dict, v: Var = REG, nulls: dict | None = None, ex=None, keep_d: bool = False, allow_missing: bool = False,
            null_d: dict | None = None) -> dict:
    """The CF screen: readings, competitors, chords and the decision. nulls: test name -> ok. null_d: chord name -> the paired
    differences its null flipped; a chord not in it had its null computed on the registered chord's. A test has no null when its
    name has no entry, or when it is a chord whose paired differences differ from those its null flipped (under C4 the weight
    moves). Such a test raises, unless allow_missing: it is then read as passing its null, counted in `tests_without_null` and named
    under `provisional`. The drain part is the stored one."""
    n = len(D["_seeds"])
    pct = level(L975, v.bonf)
    bt = boot(n, v.b or B6, v.seed or SEED6)
    rules = sorted(a for a in D if a not in V3W and a != "_seeds")
    R = {a: {k: reading_c(D, a, key, bt, v, pct) for k, key in CF_KEYS} for a in rules}
    comp = [a for a in rules if R[a]["D"]["lo"] <= 1.0 or a == "p333"]
    pairs = [(q, r) for q in rules for r in rules if q != r and R[q]["D"]["lo"] < 0 and R[r]["D"]["hi"] > 0]
    pairs = [(q, r) for q, r in pairs if not ((r, q) in pairs and r < q)]
    jobs = [(D, q, r, v, pct) for q, r in pairs]
    chords = list(ex.map(_chord_job, jobs, chunksize=4)) if ex is not None else [_chord_job(j) for j in jobs]
    if nulls is None:
        nulls = {k: x["ok"] for k, x in stored["nulls"].items()} | {f"chord {c['q']}~{c['r']}": c["null"]["ok"] for c in stored["chords"]}
    null_d = null_d or {}

    def own_null(c: dict) -> bool:
        k = f"chord {c['q']}~{c['r']}"
        if k not in nulls:
            return False
        ref = null_d[k] if k in null_d else chord_mix_cf(D, c["q"], c["r"], chord_w0_cf(D, c["q"], c["r"]))[2]
        return len(ref) == len(c["_D"]) and all(np.array_equal(a, b) for a, b in zip(c["_D"], ref))
    no_null = {f"chord {c['q']}~{c['r']}" for c in chords if not own_null(c)}
    moved = sorted(no_null & set(nulls))
    missing = sorted(no_null) + sorted({f"{t} {a}" for a in comp for t in ("E", "brake")} - set(nulls))
    if missing and not allow_missing:
        raise ValueError(f"{len(missing)} CF tests have no null on their own paired differences ({len(moved)} chords whose weight moved; "
                         f"first: {missing[:3]}); compute them with cf_variant_nulls, or pass allow_missing=True")
    for c in chords:
        k = f"chord {c['q']}~{c['r']}"
        c["null_ok"] = True if k in no_null else nulls[k]
        end = c["q"] if c["w"] == 0.0 else c["r"] if c["w"] == 1.0 else None
        if end is not None:
            c |= {"end": end, "end_D": {k: R[end]["D"][k] for k in ("pt", "lo", "hi")}, "trade_end": end not in comp}
        if not keep_d:
            c.pop("_D")
    competitors = {a: {"E": R[a]["E"] | {"null_ok": nulls.get(f"E {a}", True)}, "D": R[a]["D"]} for a in comp}
    nc = D["nc"]["all_delay"]
    p0 = {a: point(D[a]["all_delay"], nc, -1, v.kind) >= 10.0 and ci(draws(D[a]["all_delay"], nc, bt, -1, v.kind), L95)[0] > 0 for a in rules if a != "nc"}
    void = ["v3w per-arm drain fails (C1 §2)"] if stored["drain"]["v3w"]["fail"] else []
    dec = decide_cf({"void": void, "p0": any(p0.values()), "competitors": competitors, "chords": chords})
    braking = {a: {"lo": R[a]["brake"]["lo"], "null_ok": nulls.get(f"brake {a}", True)} for a in comp}
    lows = [competitors[a]["E"]["lo"] for a in comp] + [c["lo"] for c in chords if not c.get("trade_end")]
    his = [competitors[a]["E"]["hi"] for a in comp] + [c["hi"] for c in chords if not c.get("trade_end")]
    shown = bool(comp) and all(x["lo"] > 0 and x["null_ok"] for x in braking.values())
    num = {"tests": len(dec.get("reads", {})), "smallest_lower_bound": min(lows), "smallest_upper_bound": min(his), "tests_with_upper_bound_under_5": sum(h < 5.0 for h in his),
           "competitors": len(comp), "chords": sum(not c.get("trade_end") for c in chords), "tests_without_null": len(missing),
           "not_beaten": dec.get("not_beaten", {}), "matched": dec.get("matched", [])}
    bounds = {"smallest lower bound": min(lows), "smallest upper bound": min(his)} | {f"E {a} lo": competitors[a]["E"]["lo"] for a in comp}
    bounds |= {f"brake {a} lo": x["lo"] for a, x in braking.items()}
    prov = {"provisional": {"tests_without_null": len(missing), "chords_moved": len(moved), "tests": missing, "why": CF_PROVISIONAL}} if missing else {}
    return {"verdict": {"outcome": dec["outcome"], "braking_shown": shown}, "numbers": num, **prov, "bounds": bounds, "decision": dec, "competitors": comp, "trade_points": [a for a in rules if a not in comp],
            "readings": R, "chords": chords, "p0_pass": any(p0.values()), "braking": braking, "smallest_lower_bound": min(lows), "braking_shown": shown}


def cf_null_jobs(D: dict, mine: dict, per_seed: bool, nb: int = NULL_B, only=None) -> list:
    """The 248 null checks in the registered order and seeds: E and brake of each competitor, then each chord."""
    comp = mine["competitors"]
    tests = [(f"E {a}", learner_d(D, a, "ttc_net")) for a in comp] + [(f"brake {a}", learner_d(D, a, "b45_step")) for a in comp]
    jobs = [(name, Dl, 20261100 + 2 * i, per_seed, nb) for i, (name, Dl) in enumerate(tests)]
    jobs += [(f"chord {c['q']}~{c['r']}", c["_D"], 20261200 + 2 * i, per_seed, nb) for i, c in enumerate(mine["chords"])]
    return [j for j in jobs if only is None or j[0] in only]


def run_cf(part: str = "all", workers: int = 6, out_dir: Path | None = None) -> dict:
    D = load_cf()
    stored = json.loads((CF_DIR / "cf_screen" / "screen.json").read_text())
    se = lambda p: float(np.sqrt(p * (1 - p) / (2 * NULL_SWAPS)))
    with pool(workers) as ex:
        mine = read_cf(D, stored, ex=ex, keep_d=True)
        j = lambda x: json.loads(json.dumps(x))
        sc = {f"{c['q']}~{c['r']}": c for c in stored["chords"]}
        diff = {"readings": [f"{a}.{k}" for a in mine["readings"] for k, _ in CF_KEYS if not close(j(mine["readings"][a][k]), stored["readings"][a][k])],
                "competitors": differs({k: mine[k] for k in ("competitors", "trade_points", "smallest_lower_bound", "braking_shown")}, stored,
                                       ("competitors", "trade_points", "smallest_lower_bound", "braking_shown")),
                "chords": [k for c in mine["chords"] if (k := f"{c['q']}~{c['r']}") not in sc
                           or not close(j({f: c[f] for f in ("pt", "lo", "hi", "lo95", "hi95", "se", "w", "w_ci")}), {f: sc[k][f] for f in ("pt", "lo", "hi", "lo95", "hi95", "se", "w", "w_ci")})]
                          + ([] if len(mine["chords"]) == len(stored["chords"]) else ["count"]),
                "decision": [] if mine["decision"]["outcome"] == stored["decision"]["outcome"] and mine["decision"]["reads"] == stored["decision"]["reads"] else ["decision"],
                "p0": [] if mine["p0_pass"] == stored["p0"]["pass"] else ["p0"]}
        res = {"study": "cf", "label": LABEL, "seeds": [D["_seeds"][0], D["_seeds"][-1]], "n": len(D["_seeds"]),
               "not_reproduced": {"drain": "the per-arm drain part of the void check is read from the stored file"}}
        if any(diff.values()):
            return res | {"reproduction": {"differs": diff, "ok": False}}
        st_null = {k: x for k, x in stored["nulls"].items()} | {f"chord {c['q']}~{c['r']}": c["null"] for c in stored["chords"]}
        reg = {r["name"]: r for r in ex.map(null_check_cf, cf_null_jobs(D, mine, False), chunksize=2)}
        diff["nulls"] = [k for k in st_null if k not in reg or not close(reg[k]["rate"], st_null[k]["rate"]) or reg[k]["ok"] != st_null[k]["ok"]]
        res["reproduction"] = {"differs": diff, "ok": not any(diff.values()), "null_checks": len(reg)}
        if not res["reproduction"]["ok"]:
            return res
        per = {r["name"]: r for r in ex.map(null_check_cf, cf_null_jobs(D, mine, True), chunksize=2)}
        top = sorted(per, key=lambda k: -per[k]["rate"])
        res["C1_null"] = {"checks": len(per), "bar": BAR975, "per_seed_higher": sum(per[k]["rate"] > reg[k]["rate"] for k in per),
                          "per_seed_lower": sum(per[k]["rate"] < reg[k]["rate"] for k in per), "mean_per_learner": float(np.mean([reg[k]["rate"] for k in per])),
                          "mean_per_seed": float(np.mean([x["rate"] for x in per.values()])), "max_per_learner": max(reg[k]["rate"] for k in per),
                          "max_per_seed": per[top[0]]["rate"], "max_per_seed_check": top[0], "mc_se_at_max": se(per[top[0]]["rate"]),
                          "above_bar_per_learner": sorted(k for k in per if reg[k]["rate"] > BAR975), "above_bar_per_seed": sorted(k for k in per if per[k]["rate"] > BAR975),
                          "failed_per_seed": sorted(k for k in per if not per[k]["ok"]), "re_estimated_per_seed": {k: per[k] for k in per if "re_rate" in per[k]},
                          "rates": {k: [reg[k]["rate"], per[k]["rate"]] for k in per}}
        vps = read_cf(D, stored, nulls={k: x["ok"] for k, x in per.items()}, ex=ex)
        res["C1_null"]["verdict_per_seed"] = vps["verdict"]
        if part == "all":
            sub = set(sorted(reg, key=lambda k: -reg[k]["rate"])[:8]) | set(top[:16]) | {k for k in reg if not k.startswith("chord ")}
            big = {(r["name"], r["per_seed"]): r for ps in (False, True) for r in ex.map(null_check_cf, cf_null_jobs(D, mine, ps, 20_000, sub))}
            res["C5_null_resamples_20000"] = {"subset_rule": "the 28 competitor checks, the 8 highest registered rates and the 16 highest one-sign-per-seed rates at 1,000 resamples",
                                              "checks": len(sub), "not_recomputed": len(reg) - len(sub),
                                              "rates": {k: {"per_learner_1000": reg[k]["rate"], "per_seed_1000": per[k]["rate"], "per_learner_20000": big[(k, False)]["rate"],
                                                            "per_seed_20000": big[(k, True)]["rate"], "ok_per_seed_20000": big[(k, True)]["ok"]} for k in sorted(sub)},
                                              "max_per_learner_20000": max(big[(k, False)]["rate"] for k in sub), "max_per_seed_20000": max(big[(k, True)]["rate"] for k in sub),
                                              "failed": sorted(f"{k} {'per seed' if ps else 'per learner'}" for (k, ps), x in big.items() if not x["ok"])}
        if out_dir is not None: # the nulls are the long part: keep them if a later step stops
            (out_dir / "infer_cf_partial.json").write_text(json.dumps(res, indent=1))

        res["sensitivity"] = sensitivity(lambda v: cf_sensitivity_read(D, stored, v, ex), cf_variants())
        res["sensitivity"]["variants"]["C1 one sign per seed"] = {"verdict": vps["verdict"], "numbers": vps["numbers"],
                                                                  "changed": sorted(k for k in mine["verdict"] if vps["verdict"][k] != mine["verdict"][k])}
        if res["sensitivity"]["variants"]["C1 one sign per seed"]["changed"]:
            res["sensitivity"]["changed_under"]["C1 one sign per seed"] = res["sensitivity"]["variants"]["C1 one sign per seed"]["changed"]
        res["sensitivity"]["provisional_variants"] = sorted(k for k, x in res["sensitivity"]["variants"].items() if "provisional" in x)
    bt = boot(len(D["_seeds"]), B6, SEED6)
    res["C4_points"] = {a: {k: {"mpd": mine["readings"][a][k]["pt"]} | {kind: reading_c(D, a, key, bt, Var(kind=kind))["pt"] for kind in ("mean", "dom")}
                            for k, key in (("D", "all_delay"), ("E", "ttc_net"))} for a in mine["competitors"]}
    res["C3_intervals"] = {a: {k: {"seed_only": [mine["readings"][a][k]["lo"], mine["readings"][a][k]["hi"]],
                                   "two_way": [(r := reading_c(D, a, key, bt, Var(two_way=True)))["lo"], r["hi"]], "se_ratio": r["se"] / mine["readings"][a][k]["se"]}
                               for k, key in (("D", "all_delay"), ("E", "ttc_net"))} for a in mine["competitors"]}
    res["C5_family_KILL"] = family(len(mine["decision"]["reads"]), 0.0125) | {
        "note": "KILL reads any test with its upper bound under 5 %; PASS needs every test beaten, so PASS needs no correction",
        "smallest_upper_bound": mine["numbers"]["smallest_upper_bound"], "tests_with_upper_bound_under_5": mine["numbers"]["tests_with_upper_bound_under_5"]}
    return res


def cf_variants() -> dict:
    return variant_set(c3=True) | {"C5 KILL Bonferroni 234": Var(bonf=234)}


def cf_sensitivity_read(D: dict, stored: dict, v: Var, ex=None) -> dict:
    """A CF variant read with the stored nulls: a test with no null of its own (a new name, or a chord whose weight moved) is read
    as passing and the reading is marked provisional; cf_variant_nulls gives those tests their null."""
    return {k: x for k, x in read_cf(D, stored, v, ex=ex, allow_missing=True).items() if k in ("verdict", "numbers", "provisional", "bounds")}


def mark_cf_provisional(out_dir: Path, workers: int = 6) -> dict:
    """Re-reads the registered reading and every variant of a written infer_cf.json with the stored nulls, without re-running the
    nulls, and marks each variant that reads a test with no null of its own. Apart from these marks and the counts
    `tests_without_null`, the re-read block must equal the written one."""
    res = json.loads((out_dir / "infer_cf.json").read_text())
    D = load_cf()
    stored = json.loads((CF_DIR / "cf_screen" / "screen.json").read_text())
    old = res["sensitivity"]
    with pool(workers) as ex:
        new = json.loads(json.dumps(sensitivity(lambda v: cf_sensitivity_read(D, stored, v, ex), cf_variants())))
    per = "C1 one sign per seed" # read in run_cf with the per-seed nulls of the registered tests: kept as written
    new["variants"][per] = old["variants"][per]
    if per in old["changed_under"]:
        new["changed_under"][per] = old["changed_under"][per]
    new["provisional_variants"] = sorted(k for k, x in new["variants"].items() if "provisional" in x)

    def strip(s: dict) -> dict:
        s = json.loads(json.dumps(s))
        s.pop("provisional_variants", None)
        for x in s["variants"].values():
            x.pop("provisional", None)
            x.get("numbers", {}).pop("tests_without_null", None)
        return s
    if strip(new) != strip(old):
        raise ValueError("the re-read sensitivity block differs from infer_cf.json beyond the provisional marks; re-run the cf study")
    res["sensitivity"] = new
    return res


def cf_variant_nulls(D: dict, stored: dict, variants: dict, ex=None, base: Var = REG) -> dict:
    """Spec §3 C1, amendment 2: every test a variant reads gets the registered null. A test with a registered name and the same
    paired differences keeps its stored result; any other is computed as registered, with the seed rule applied to the variant's own
    test list; this set must equal the tests read_cf names as having no null. The variant's verdict is then read with these nulls."""
    run = ex.map if ex is not None else map
    st = {k: x["ok"] for k, x in stored["nulls"].items()} | {f"chord {c['q']}~{c['r']}": c["null"]["ok"] for c in stored["chords"]}
    ref = read_cf(D, stored, base, ex=ex, keep_d=True)
    ref_d = {f"chord {c['q']}~{c['r']}": c["_D"] for c in ref["chords"]}

    def same(name: str, Dl: list) -> bool:
        if name not in st:
            return False
        return not name.startswith("chord ") or (name in ref_d and all(np.array_equal(a, b) for a, b in zip(Dl, ref_d[name])))
    out = {}
    for label, v in variants.items():
        m = read_cf(D, stored, v, ex=ex, keep_d=True, allow_missing=True)
        jobs = cf_null_jobs(D, m, False)
        todo = [j for j in jobs if not same(j[0], j[1])]
        if {j[0] for j in todo} != set(m.get("provisional", {}).get("tests", [])):
            raise ValueError(f"{label}: the tests to compute here are not the tests read_cf finds without a null")
        new = {r["name"]: r for r in run(null_check_cf, todo)}
        nulls = {j[0]: new[j[0]]["ok"] if j[0] in new else st[j[0]] for j in jobs}
        r = read_cf(D, stored, v, nulls=nulls, ex=ex, null_d={j[0]: j[1] for j in todo if j[0].startswith("chord ")}) if new else m
        out[label] = {"tests": len(jobs), "kept_stored": len(jobs) - len(todo), "computed": len(todo),
                      "computed_failed": sorted(k for k, x in new.items() if not x["ok"]),
                      "computed_max_rate": max((x.get("re_rate", x["rate"]) for x in new.values()), default=None),
                      "computed_seeds": {k: x["seed"] for k, x in new.items()}, "verdict_without": m["verdict"], "verdict": r["verdict"],
                      "tests_without_null": r["numbers"]["tests_without_null"]}
    return out


def run_cf_nulls(workers: int = 6) -> dict:
    D = load_cf()
    stored = json.loads((CF_DIR / "cf_screen" / "screen.json").read_text())
    vs = cf_variants()
    with pool(workers) as ex:
        reg = cf_variant_nulls(D, stored, {"registered": REG}, ex)["registered"]
        ok = reg["computed"] == 0 and reg["verdict"]["outcome"] == stored["decision"]["outcome"] and reg["tests"] == 248
        res = {"study": "cf_nulls", "label": LABEL, "seeds": [D["_seeds"][0], D["_seeds"][-1]],
               "reproduction": {"differs": {"registered": [] if ok else ["registered tests or verdict"]}, "ok": ok, "registered": reg}}
        if not ok:
            return res
        res["variants"] = cf_variant_nulls(D, stored, vs, ex)
    res["changed_under"] = {k: sorted(f for f in x["verdict"] if x["verdict"][f] != reg["verdict"][f]) for k, x in res["variants"].items()
                            if x["verdict"] != reg["verdict"]}
    return res


# T1116 benchmark (read16.py, protocol §4.1): the nominal block

T16_DIR = RUNS / "baseline_v6"
T16_SEEDS = range(7_526_000, 7_526_500)
T16_RULES, T16_MPC, T16_DRL = ("lr400_16_1", "3ex1", "3ex2"), "MPC-F2", ("V0", "M5")
T16_OPP = [*T16_RULES, T16_MPC, "nc"]
T16_LEVEL = 100.0 * (1.0 - 0.05 / len(T16_OPP))
B16, SEED16, MIN_EVENTS = 10_000, 20261119, 20.0
# measure -> (row value, +1 when higher is better); then §4.1's (kind, margin in %)
T16_MEAS = {"delay": (lambda r: r["all_delay"], -1), "TTC < 3 s": (lambda r: r["ttc_net"], -1), "served": (lambda r: r["passed"], 1),
            "braking harder than the limit": (lambda r: r.get("b451", 0.0), -1), "squared acceleration": (lambda r: r["a2"] / r["vs"], -1),
            "jerk": (lambda r: r["jerk"] / r["vs"], -1)}
T16_RULE = {"delay": ("efficiency", 1.0), "TTC < 3 s": ("safety", 5.0), "served": ("side", 1.0), "braking harder than the limit": ("side", 5.0),
            "squared acceleration": ("side", 2.0), "jerk": ("side", 2.0)}
T16_COUNTS = ("TTC < 3 s", "braking harder than the limit")


def load_t1116() -> dict:
    """arm -> measure -> values over the 500 nominal scenarios, and each arm's collisions."""
    arms = ["nc", *T16_RULES, T16_MPC] + [f"{t}c{i}" for t in T16_DRL for i in range(5)]
    T = {a: {} for a in arms}
    for f in sorted((T16_DIR / "eval_all").glob("b_*.jsonl")):
        for r in read_jsonl(f, prefix="nominal|"):
            _, seed, arm = r["name"].split("|")
            if int(seed) in T[arm]:
                raise ValueError(f"duplicate row {r['name']}")
            T[arm][int(seed)] = [float(f_(r)) for f_, _ in T16_MEAS.values()] + [float(r.get("collisions", 0.0))]
    drops = {x for f in sorted((T16_DIR / "eval_all").glob("drops_b_*.json")) for x in json.loads(f.read_text())["dropped_scenarios"]}
    seeds = [s for s in T16_SEEDS if all(s in T[a] for a in arms)]
    if drops or seeds != list(T16_SEEDS):
        raise ValueError(f"nominal scenarios incomplete or dropped: {len(seeds)} complete, {len(drops)} dropped")
    out = {}
    for a in arms:
        M = np.array([T[a][s] for s in seeds])
        out[a] = {m: M[:, j] for j, m in enumerate([*T16_MEAS, "collisions"])}
    out["_seeds"] = seeds
    return out


def draw16(n: int, learners: int, b: int, rng) -> tuple:
    return rng.integers(0, n, (b, n)), rng.integers(0, learners, (b, learners))


def effect16(P: np.ndarray, o: np.ndarray, sg: int, idx: tuple, totals: bool, v: Var = REG, lvl: float = T16_LEVEL) -> dict:
    """read16.effect. P: scenarios x learners, o: scenarios. % of the opponent's median (or of its sum on totals), + = P better;
    scenarios and learners resampled together, or scenarios only under v.two_way (the variant for this study)."""
    D = P - o[:, None]
    si, li = idx
    if v.two_way:
        li = np.tile(np.arange(P.shape[1]), (len(si), 1))
    k = P.shape[1]
    boot_ = np.empty(len(si))
    med_o = np.empty(len(si)) if v.kind == "dom" and not totals else None
    for lo in range(0, len(si), 500):
        s = slice(lo, lo + 500)
        if totals:
            boot_[s] = np.take_along_axis(D[si[s]], li[s][:, None, :], 2).sum(1).mean(1)
        elif v.kind == "dom":
            boot_[s] = np.median(np.take_along_axis(P[si[s]], li[s][:, None, :], 2).reshape(-1, len(o) * k), axis=1)
            med_o[s] = np.median(o[si[s]], axis=1)
        else:
            x = np.take_along_axis(D[si[s]], li[s][:, None, :], 2).reshape(-1, len(o) * k)
            boot_[s] = np.median(x, axis=1) if v.kind == "mpd" else np.mean(x, axis=1)
    if totals:
        den, stat = float(o.sum()), float(D.sum(0).mean())
    else:
        den = float(np.median(o))
        stat = float(np.median(D)) if v.kind == "mpd" else float(np.mean(D)) if v.kind == "mean" else float(np.median(P) - np.median(o))
        if v.kind == "dom":
            boot_ = boot_ - med_o
    if den <= 0:
        return {"e": float("nan"), "lo": float("nan"), "hi": float("nan"), "totals": totals, "den": den}
    tail = (100.0 - lvl) / 2 / v.bonf
    a, b = np.percentile(sg * boot_ / den * 100.0, [tail, 100.0 - tail])
    return {"e": float(sg * stat / den * 100.0), "lo": float(min(a, b)), "hi": float(max(a, b)), "totals": totals, "den": den}


def decide16(per: dict, coll_p: float, coll_o: float) -> dict:
    """§4.1: win, no win (the failed lines named) or loss."""
    failed = []
    for m, (kind, margin) in T16_RULE.items():
        x = per[m]
        if not ((x["e"] >= margin and x["lo"] > 0) if kind == "safety" else x["lo"] > -margin):
            failed.append(m)
    if coll_p > coll_o:
        failed.append("collisions")
    loss = per["delay"]["hi"] < -T16_RULE["delay"][1] or per["TTC < 3 s"]["hi"] < 0
    return {"verdict": "loss" if loss else "no win" if failed else "win", "failed": failed}


def read_t1116(D: dict, v: Var = REG) -> dict:
    """The nominal block: each training against each opponent, and MPC-F2 against the rules and no control."""
    n = len(D["_seeds"])
    rng = np.random.default_rng(v.seed or SEED16)
    b = v.b or B16
    idx5, idx1 = draw16(n, 5, b, rng), draw16(n, 1, b, rng)
    out = {}
    stack = lambda t, m: np.stack([D[f"{t}c{i}"][m] for i in range(5)], 1)
    for t in T16_DRL:
        for o in T16_OPP:
            per = {m: effect16(stack(t, m), D[o][m], sg, idx5, m in T16_COUNTS and float(np.median(D[o][m])) < MIN_EVENTS, v) for m, (_, sg) in T16_MEAS.items()}
            out[f"{t} vs {o}"] = {"per": per, **decide16(per, float(np.mean([D[f"{t}c{i}"]["collisions"].sum() for i in range(5)])), float(D[o]["collisions"].sum()))}
    for o in T16_OPP:
        if o != T16_MPC:
            per = {m: effect16(D[T16_MPC][m][:, None], D[o][m], sg, idx1, m in T16_COUNTS and float(np.median(D[o][m])) < MIN_EVENTS, v) for m, (_, sg) in T16_MEAS.items()}
            out[f"{T16_MPC} vs {o}"] = {"per": per, **decide16(per, float(D[T16_MPC]["collisions"].sum()), float(D[o]["collisions"].sum()))}
    vd = {k: x["verdict"] for k, x in out.items()}
    num = {k: {"failed": x["failed"], "delay": [x["per"]["delay"][f] for f in ("e", "lo", "hi")], "TTC < 3 s": [x["per"]["TTC < 3 s"][f] for f in ("e", "lo", "hi")]}
           for k, x in out.items()}
    bounds = {f"{k} {m} {f}": x["per"][m][f] for k, x in out.items() for m, f in (("delay", "lo"), ("TTC < 3 s", "lo"), ("TTC < 3 s", "e"))}
    return {"verdict": vd, "numbers": num, "bounds": bounds, "pairs": out}


def run_t1116() -> dict:
    D = load_t1116()
    stored = json.loads((T16_DIR / "reading" / "reading.json").read_text())["nominal"]
    mine = json.loads(json.dumps(read_t1116(D)))
    diff = {k: [m for m in T16_RULE if not close(x["per"][m], stored[k]["per"][m])] + [f for f in ("verdict", "failed") if x[f] != stored[k][f]] for k, x in mine["pairs"].items()}
    diff["pairs"] = sorted(set(stored) ^ set(mine["pairs"]))
    res = {"study": "t1116", "label": LABEL, "seeds": [D["_seeds"][0], D["_seeds"][-1]], "n": len(D["_seeds"]), "reproduction": {"differs": diff, "ok": not any(diff.values())},
           "not_reproduced": "the regime and stress blocks (protocol §4.2-§4.3, beside the rule) and T1108's rule beside §4.1 are outside this re-analysis",
           "note": "the registered interval is already two-way (scenarios and learners); variant C3 here is the seeds-only interval"}
    if not res["reproduction"]["ok"]:
        return res
    vs = variant_set(c3=True, b_grid=(2_500, 40_000))
    vs["C3 seeds only"] = vs.pop("C3 two-way")
    res["sensitivity"] = sensitivity(lambda v: {k: x for k, x in read_t1116(D, v).items() if k in ("verdict", "numbers", "bounds")}, vs)
    stack = lambda t, m: np.stack([D[f"{t}c{i}"][m] for i in range(5)], 1)
    res["C4_points"] = {f"{t} vs {o} {m}": {k: read_t1116_point(stack(t, m), D[o][m], T16_MEAS[m][1], k) for k in ("mpd", "mean", "dom")}
                        for t in T16_DRL for o in T16_OPP for m in ("delay", "TTC < 3 s")}
    res["collisions_totals"] = {a: float(D[a]["collisions"].sum()) for a in D if a != "_seeds"}
    res["C2"] = "the collisions line compares totals (the training's mean total over learners against the opponent's total), not medians: C2 does not apply"
    return res


def read_t1116_point(P: np.ndarray, o: np.ndarray, sg: int, kind: str) -> float:
    D = P - o[:, None]
    stat = float(np.median(D)) if kind == "mpd" else float(np.mean(D)) if kind == "mean" else float(np.median(P) - np.median(o))
    return float(sg * stat / float(np.median(o)) * 100.0)


# command line

RUNNERS = {"conf3": lambda a: run_conf3("conf3"), "conf3b": lambda a: run_conf3("conf3b"), "round1": lambda a: run_round1(), "round2": lambda a: run_round2(),
           "s2": lambda a: run_s2(), "s6": lambda a: run_s6(), "c1": lambda a: run_c1(a.part, a.workers), "cf": lambda a: mark_cf_provisional(Path(a.out), a.workers) if a.part == "mark" else run_cf(a.part, a.workers, Path(a.out)),
           "t1116": lambda a: run_t1116(), "cf_nulls": lambda a: run_cf_nulls(a.workers)}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("study", choices=[*RUNNERS, "all"])
    ap.add_argument("--out", default=str(HERE / "results"))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--part", default="all", choices=("all", "fast", "mark"),
                    help="fast skips the sign-flip nulls at 20,000 resamples; mark (cf only) marks the provisional variants of a written infer_cf.json")
    a = ap.parse_args(argv)
    if a.workers > 6:
        ap.error("at most 6 worker processes (RULES.md)")
    if a.part == "mark" and a.study != "cf":
        ap.error("--part mark applies to the cf study only")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in (list(RUNNERS) if a.study == "all" else [a.study]):
        res = RUNNERS[name](a)
        (out / f"infer_{name}.json").write_text(json.dumps(res, indent=1))
        s = res.get("sensitivity", {})
        print(name, "reproduced" if res["reproduction"]["ok"] else f"NOT reproduced: {res['reproduction']['differs']}", "| registered", s.get("registered", {}).get("verdict"),
              "| changed under", s.get("changed_under"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
