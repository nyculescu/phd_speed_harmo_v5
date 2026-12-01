"""Post hoc, audit 2026-11-26, report-only (V768, V772, V775): the false rate of the registered bootstrap under a true null at n = 20
and 40 (pre-run note C5_computations.md, part a). A null dataset is the stored paired differences of one comparison with random
signs; the bootstrap is the registered one, on its one index matrix per n. No stored verdict is read against these rates.

usage: calib_null.py extract [--out DIR]
       calib_null.py run [--flips 2000] [--n 20 40] [--inputs FILE] [--out DIR]
  extract reads the run folder and writes the tracked inputs file; run reads only that file."""
import argparse
import hashlib
import json
import re
import sys
import time
from fractions import Fraction
from math import comb
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from audit1 import infer as I # noqa: E402

RESULTS = HERE / "results"
INPUTS, OUT = "calib_null_inputs.json", "calib_null.json"
SIGN_SEED = 20271201
MEASURES = ("ttc_net", "all_delay")
SOURCES = {20: "conf3/eval_primary.jsonl", 40: "round2/test/rows_6c49e7e.jsonl"}
POLICIES = {20: ("d0", "d1", "d2", "d3", "d4"), 40: I.V3W}
RULES13 = ("a4400_10_1", "copy", "lr1000_10_1", "lr1000_16_2", "lr400_13_2", "lr400_16_1", "nc", "os0_10_10", "os1_10_0", "os1_15_10", "p333", "r4a1", "z33133")
OPPONENTS = {20: {"X1": RULES13, "X2": RULES13}, 40: {"X1": (*RULES13, "3e", "3ex1"), "X2": (*RULES13, "3e", "3ex2")}}
LEARNER = re.compile(r"[dstw]\d(u\d+)?")
TAILS = (2.5 / 6, 0.625, 1.25, 2.5) # % per tail
LEVELS = ("0.4167", "0.625", "1.25", "2.5")
PCT = (*TAILS, *(100.0 - t for t in reversed(TAILS)))
HEAD = "1.25"
KINDS = ("lower_above_0", "upper_below_0", "both")
NOMINAL, BAR = Fraction("0.0125"), Fraction("0.01875")
THREAD3 = {20: (Fraction("0.013"), Fraction("0.018")), 40: (Fraction("0.011"), Fraction("0.015"))}
BRACKET_K = {20: 15, 40: 27} # the note's brackets 0.59-2.07 % and 0.83-1.92 % are the binomial tails at k + 1 and k positive signs
CONDITIONAL = ("These rates are for the procedure as registered: one fixed index matrix per n (`default_rng(20261104)`), the stored sizes |d_s|, "
               "random signs. They are not the rate of a bootstrap that draws a new matrix for each dataset, nor a rate for other data.")
NULL = ("The null is exchangeability of the two arms within a seed. A null with median 0 and unequal sizes of gains and losses is not "
        "covered; there the false rate of one tail can lie anywhere in the printed bracket.")
READ1 = "For these stored comparisons and the registered index matrix, the mean false rate is"
CAVEAT3 = "Its method is unknown, so a difference says nothing about which is right."
SAID_BEFORE = ('Said before the numbers: reading 3 is expected "within"; the count of positive signs alone caps a one-tail rate at 1.92 % for '
               "n = 40 and 2.07 % for n = 20.")
NO_READING = ("The levels 0.4167, 0.625 and 2.5 % per tail and the splits carry no reading; 0.625 % and 0.4167 % are the levels round 2's "
              "test used. No stored verdict is read against any of these rates.")
NOISE = "the range is mostly Monte Carlo noise"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def extract(runs: Path = I.RUNS) -> dict:
    """The inputs file: per n the source, its hash, the seeds, and per cell and arm the two measures of the arms the comparisons use."""
    out = {"label": I.LABEL, "q": I.Q, "measures": list(MEASURES), "n": {}}
    for n, src in SOURCES.items():
        T = I.table([runs / src], MEASURES, n, keep=lambda r: r["q"] == I.Q and r["name"].split("|", 1)[0] in I.PRIMARY)
        arms = {}
        for cell, opp in OPPONENTS[n].items():
            have = {k[0].split("|", 1)[1] for k in T if k != "_seeds" and k[0].startswith(cell + "|")}
            if sorted(a for a in have if not LEARNER.fullmatch(a)) != sorted(opp) or not set(POLICIES[n]) <= have:
                raise ValueError(f"n = {n}, cell {cell}: the arms are not the policies and the {len(opp)} opponents named")
            arms[cell] = {a: {m: T[(f"{cell}|{a}", I.Q)][m].tolist() for m in MEASURES} for a in sorted((*POLICIES[n], *opp))}
        out["n"][str(n)] = {"source": src, "sha256": sha(runs / src), "seeds": T["_seeds"], "policies": list(POLICIES[n]),
                            "opponents": {c: sorted(o) for c, o in OPPONENTS[n].items()}, "arms": arms}
    return out


def comparisons(inputs: dict, n: int) -> list:
    """The base comparisons of one n with their paired % differences; c counts from 0 in the order of the tuples (cell, P, O, measure)."""
    X = inputs["n"][str(n)]
    keys = sorted((cell, p, o, m) for cell, opp in X["opponents"].items() for p in X["policies"] for o in opp for m in inputs["measures"])
    out = []
    for c, (cell, p, o, m) in enumerate(keys):
        P, O = (np.array(X["arms"][cell][a][m], float) for a in (p, o))
        if len(P) != n or len(O) != n:
            raise ValueError(f"{cell} {p} {o} {m}: not {n} seeds")
        out.append({"c": c, "cell": cell, "P": p, "O": o, "measure": m, "d": -(P - O) / I.den_of(O) * 100.0})
    return out


def signs(n: int, c: int, m: int) -> np.ndarray:
    """m sign vectors for comparison c at n, from one call of the generator seeded [SIGN_SEED, n, c]."""
    return np.random.default_rng([SIGN_SEED, n, c]).choice((-1.0, 1.0), (m, n))


def bounds(bt: I.Boot, x: np.ndarray) -> np.ndarray:
    """The registered percentile bounds of the median of x: the lower bound of each level, then the upper bounds in reverse order."""
    return np.percentile(bt.median(x), PCT)


def rates(d: np.ndarray, bt: I.Boot, m: int, n: int, c: int) -> dict:
    """Per level, the share of m flipped datasets with the lower bound above 0, with the upper bound below 0, the mean of the two, and
    the two event counts."""
    lo, hi = np.zeros(len(TAILS), int), np.zeros(len(TAILS), int)
    for s in signs(n, c, m):
        q = bounds(bt, s * d)
        lo += q[:len(TAILS)] > 0
        hi += q[:len(TAILS) - 1:-1] < 0
    return {lv: {"lower_above_0": float(lo[i] / m), "upper_below_0": float(hi[i] / m), "both": float((lo[i] / m + hi[i] / m) / 2),
                 "events": [int(lo[i]), int(hi[i])]} for i, lv in enumerate(LEVELS)}


def se_one(p: float, N: int) -> float:
    return float(np.sqrt(p * (1 - p) / N))


def se_both(p: float, N: int) -> float:
    """SE of the mean of the two tails' rates: the two events exclude each other."""
    return float(np.sqrt(p * (1 - 2 * p) / (2 * N)))


def spread(v: np.ndarray, m: int, kind: str) -> dict:
    """The per-comparison range beside what m flips alone give: the binomial standard deviation, and the excess of the observed one."""
    var = float(np.mean(v * (1 - 2 * v) / (2 * m) if kind == "both" else v * (1 - v) / m))
    sd = float(np.sqrt(var))
    ex = float(np.sqrt(max(0.0, float(np.var(v, ddof=1)) - var))) if len(v) > 1 else 0.0
    out = {"min": float(v.min()), "median": float(np.median(v)), "max": float(v.max()), "sd_binomial": sd, "sd_excess": ex}
    return out | ({"note": NOISE} if ex < sd else {})


def pooled(rows: list, lv: str, m: int, ranges: bool = False) -> dict:
    """The rates of one level pooled over rows: the events over the datasets, a float made once from the exact fraction, its Monte
    Carlo SE (pool and index matrix fixed) and the SE over the (cell, opponent) group means; with ranges, the per-comparison range."""
    N = len(rows) * m
    out = {"comparisons": len(rows), "N": N}
    if not rows:
        return out
    for j, k in enumerate(KINDS):
        v = np.array([r["rates"][lv][k] for r in rows])
        ev = sum(sum(r["rates"][lv]["events"]) if k == "both" else r["rates"][lv]["events"][j] for r in rows)
        p = float(Fraction(ev, 2 * N if k == "both" else N))
        g = {}
        for r, x in zip(rows, v):
            g.setdefault((r["cell"], r["O"]), []).append(x)
        gm = np.array([np.mean(x) for x in g.values()])
        out[k] = {"rate": p, "events": ev, "se_mc": se_both(p, N) if k == "both" else se_one(p, N),
                  "se_groups": float(np.std(gm, ddof=1) / np.sqrt(len(gm))) if len(gm) > 1 else None, "groups": len(gm)}
        if ranges:
            out[k]["per_comparison"] = spread(v, m, k)
    return out


def summarise(rows: list, m: int) -> dict:
    """Per level: the pooled rates with the per-comparison range, and the two fixed splits beside them."""
    return {lv: pooled(rows, lv, m, True) | {
        "by_measure": {k: pooled([r for r in rows if r["measure"] == k], lv, m) for k in MEASURES},
        "by_interval_computed_here": {"contains_0": pooled([r for r in rows if r["contains_0"]], lv, m),
                                      "excludes_0": pooled([r for r in rows if not r["contains_0"]], lv, m)}} for lv in LEVELS}


def exact(x: dict) -> Fraction:
    """The pooled mean of both tails of one level as the fraction of its event counts."""
    return Fraction(x["both"]["events"], 2 * x["N"])


def se_star(x: dict) -> float:
    """The larger of the two SE of a pooled rate."""
    return max(x["se_mc"], x["se_groups"] or 0.0)


def bracket(n: int) -> list | None:
    """Where a one-tail rate can lie from the count of positive signs alone."""
    if n not in BRACKET_K:
        return None
    t = lambda k: sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n
    return [t(BRACKET_K[n] + 1), t(BRACKET_K[n])]


def readings(rate20: float | None, se20: float | None, rate40: float | None, se40: float | None) -> dict:
    """The three fixed readings, at 1.25 % per tail on the pooled mean of both tails; se is SE*. A rate is the exact fraction of its
    event counts, and readings 2 and 3 compare fractions, so their inclusive limits hold exactly. An n that did not run is None and
    has no reading."""
    got = {n: (Fraction(r), s) for n, r, s in ((20, rate20, se20), (40, rate40, se40)) if r is not None}
    nom = float(NOMINAL) # reading 1 stays in floats: its SE is one
    one = {str(n): {"rate": float(r), "se_star": s, "reading": f"{READ1} " + ("above nominal" if float(r) - 2 * s > nom else "below nominal" if float(r) + 2 * s < nom
                                                                                else "not told apart from nominal")} for n, (r, s) in got.items()}
    two = None
    if len(got) == 2:
        hold = all(THREAD3[n][0] <= got[n][0] <= THREAD3[n][1] for n in got)
        two = {"reading": "thread 3's figures hold" if hold else "differ", "rates": {str(n): float(got[n][0]) for n in got},
               "ranges": {str(n): [float(v) for v in THREAD3[n]] for n in got}, "caveat": CAVEAT3}
    three = {str(n): {"rate": float(r), "reading": "within" if r <= BAR else "over", "bracket_one_tail": bracket(n)} for n, (r, _) in got.items()}
    return {"level": "1.25 % per tail, pooled mean of both tails", "nominal": nom, "1_against_nominal": one, "2_against_thread_3": two,
            "3_against_the_bar": {"bar": float(BAR), "said_before": SAID_BEFORE} | three}


def run_n(inputs: dict, n: int, flips: int) -> dict:
    bt = I.Boot(n, I.B3, I.SEED3)
    i = LEVELS.index(HEAD)
    rows = []
    for x in comparisons(inputs, n):
        u = bounds(bt, x["d"])
        lo, hi = float(u[i]), float(u[len(PCT) - 1 - i])
        rows.append({k: x[k] for k in ("c", "cell", "P", "O", "measure")} | {
            "point": float(np.median(x["d"])), "lo": lo, "hi": hi, "contains_0": not (lo > 0 or hi < 0), "zeros": int((x["d"] == 0).sum()),
            "rates": rates(x["d"], bt, flips, n, x["c"])})
    X = inputs["n"][str(n)]
    return {"source": X["source"], "source_sha256": X["sha256"], "seeds": [X["seeds"][0], X["seeds"][-1]], "comparisons": len(rows), "N": len(rows) * flips,
            "levels": summarise(rows, flips), "per_comparison": rows}


def run(inputs: dict, ns: list, flips: int) -> dict:
    res = {"label": I.LABEL, "computation": "C5 (a): the registered bootstrap's false rate under a true null", "flips": flips,
           "sign_seed": [SIGN_SEED, "n", "c"], "boot": {"resamples": I.B3, "seed": I.SEED3}, "levels_pct_per_tail": dict(zip(LEVELS, TAILS)),
           "conditional_on": CONDITIONAL, "null": NULL, "no_reading": NO_READING, "n": {}}
    for n in ns:
        t = time.perf_counter()
        res["n"][str(n)] = r = run_n(inputs, n, flips)
        dt = time.perf_counter() - t
        print(f"n = {n}: {r['N']} null datasets in {dt:.1f} s, {1000 * dt / r['N']:.3f} ms each", flush=True)
    head = [(exact(x), se_star(x["both"])) if n in ns and (x := res["n"][str(n)]["levels"][HEAD]) else (None, None) for n in (20, 40)]
    res["readings"] = readings(*head[0], *head[1])
    return res


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--out", type=Path, default=RESULTS)
    r = sub.add_parser("run")
    r.add_argument("--flips", type=int, default=2000)
    r.add_argument("--n", type=int, nargs="+", default=[20, 40], choices=(20, 40))
    r.add_argument("--inputs", type=Path, default=RESULTS / INPUTS)
    r.add_argument("--out", type=Path, default=RESULTS)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "extract":
        (a.out / INPUTS).write_text(json.dumps(extract(), indent=1) + "\n")
        print("wrote", a.out / INPUTS, flush=True)
        return 0
    res = run(json.loads(a.inputs.read_text()), sorted(set(a.n)), a.flips)
    res["inputs_sha256"] = sha(a.inputs)
    (a.out / OUT).write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", a.out / OUT, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
