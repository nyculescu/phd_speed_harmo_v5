"""Post hoc, audit 2026-11-26, report-only (V768, V772, V775): CF's reading at the Bonferroni level on 2,000,000 resamples of the
registered stream, and CF's sign-flip nulls at 20,000 null resamples for the 201 checks audit 1 left at 1,000 (pre-run note
C5_computations.md, parts b1 and b2). The registered outcome is not replaced.

usage: cf_bonferroni.py reading [--b 2000000] [--chunk 20000] [--tail 4096] [--workers 1] [--scratch DIR] [--out DIR] [--stop-after K]
       cf_bonferroni.py nulls201 [--nb 20000] [--workers 1] [--scratch DIR] [--out DIR]
  Each continues from its file in the scratch folder; --stop-after K ends this start after K chunks."""
import argparse
import hashlib
import json
import multiprocessing as mp
import os
import pickle
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from audit1 import infer as I # noqa: E402

RESULTS = HERE / "results"
SCRATCH = I.RUNS / "audit_v5b2_2026-11-26" / "scratch" / "c5"
MAX_WORKERS = 4
BONF = 234
PCT = I.level(I.L975, BONF)
SERIES = (("D", "all_delay"), ("E", "ttc_net"), ("brake", "b45_step"))
VARIANT = "C5 KILL Bonferroni 234"
STEP0 = {"tests": 261, "smallest_lower_bound": 3.7665024224704293, "smallest_upper_bound": 18.772387693430343}
PREFIX = "at the corrected level, post hoc"
SENTENCES = ("Divisor 234 on {n} tests: union bound {n}/234 x 1.25 %.",
             "The corrected level is required only for KILL's upper bounds; a lower bound at or below 0 at this level is printed as such and is "
             "not a reading of PASS.",
             "More resamples reduce Monte Carlo error only.")
SAID_B1 = "Said before the numbers: this reading cannot give KILL from a registered test; it adds the size of the two smallest bounds, with their half-run values."
SAID_B2 = ("Said before the numbers: the reading is expected to hold (a failure needs a rise of at least 0.003 where the stored 47 rose by at "
           "most 0.0013); it adds the largest null rate and the mean shift.")
FAILS = "Under that null its test reads UNRESOLVED and CF's outcome under that variant reads UNRESOLVED. The registered outcome stays PASS."
NB_STORED = 1000


class BootAt(I.Boot):
    """A Boot whose resamples start at a saved generator state: one chunk of the registered stream, continued."""

    def __init__(self, n: int, b: int, seed: int, state: dict | None = None):
        self.state = state
        super().__init__(n, b, seed)

    def chunks(self):
        rng = np.random.default_rng(self.seed)
        if self.state is not None:
            rng.bit_generator.state = self.state
        for lo in range(0, self.b, self.CHUNK):
            hi = min(lo + self.CHUNK, self.b)
            yield slice(lo, hi), rng.integers(0, self.n, (hi - lo, self.n))


def stream_states(n: int, chunk: int, k: int, seed: int) -> list:
    """The generator state at the start of each of k chunks, from one pass over the stream in Boot's own calls."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(k):
        out.append(rng.bit_generator.state)
        for lo in range(0, chunk, I.Boot.CHUNK):
            rng.integers(0, n, (min(lo + I.Boot.CHUNK, chunk) - lo, n))
    return out


class Tails:
    """What is kept of one series of draws: the count, the sum, the sum of squares, the draws at or below 0 and below 5, and per
    half of the run the `tail` smallest and the `tail` largest draws."""

    def __init__(self, tail: int, halves: int):
        self.tail, self.n, self.s, self.ss, self.le0, self.lt5 = tail, 0, 0.0, 0.0, 0, 0
        self.cnt = [0] * halves
        self.small = [np.empty(0) for _ in range(halves)]
        self.large = [np.empty(0) for _ in range(halves)]

    def add(self, x: np.ndarray, half: int = 0) -> None:
        s = np.sort(x)
        self.small[half] = np.sort(np.concatenate([self.small[half], s[:self.tail]]))[:self.tail]
        self.large[half] = np.sort(np.concatenate([self.large[half], s[-self.tail:]]))[-self.tail:]
        self.cnt[half] += len(x)
        self.n += len(x)
        self.s += float(x.sum())
        self.ss += float((x * x).sum())
        self.le0 += int((x <= 0).sum())
        self.lt5 += int((x < 5.0).sum())

    def se(self) -> float:
        return float(np.sqrt(max(self.ss / self.n - (self.s / self.n) ** 2, 0.0)))


def in_tails(count: int, tail: int, pct: tuple) -> bool:
    """Whether the percentiles of `count` draws can be read from `tail` draws kept at each end."""
    pos = [(count - 1) * p / 100.0 for p in pct]
    return count <= 2 * tail or all(np.ceil(x) < tail or np.floor(x) >= count - tail for x in pos)


def tail_percentile(t: Tails, b: int, pct: tuple, half: int | None = None) -> tuple:
    """np.percentile(all b draws, pct) from the kept tails, for the whole run or one half. The linear rule reads only the two order
    statistics around its position, so a filler between the tails leaves the value as it is; with b <= 2 x tail every draw is kept."""
    hs = range(len(t.cnt)) if half is None else (half,)
    if sum(t.cnt[h] for h in hs) != b:
        raise ValueError(f"{sum(t.cnt[h] for h in hs)} draws kept track of, not {b}")
    lo = np.sort(np.concatenate([t.small[h] for h in hs]))[:t.tail]
    hi = np.sort(np.concatenate([t.large[h] for h in hs]))[-t.tail:]
    if not in_tails(b, t.tail, pct):
        raise ValueError(f"a percentile of {pct} on {b} draws lies outside the {t.tail} kept at each end")
    if b <= 2 * t.tail:
        a = np.concatenate([lo, hi[len(hi) - (b - len(lo)):]])
    else:
        a = np.concatenate([lo, np.full(b - 2 * t.tail, lo[-1]), hi])
    return tuple(float(v) for v in np.percentile(a, pct))


def chord_draws_cf(D: dict, q: str, r: str, bt: I.Boot, v: I.Var = I.REG) -> tuple:
    """The body of infer.chord_cf, returning what chord_cf summarises: the point, the draws, the weight draws, the fixed weight and the
    fixed-weight mix's paired differences. The reading calls it in the registered form only."""
    P = [D[w]["all_delay"] for w in I.V3W]
    Qd, Rd = D[q]["all_delay"], D[r]["all_delay"]
    _, mqb = I.stat_l(P, [Qd] * 5, bt, v)
    _, mrb = I.stat_l([Rd] * 5, P, bt, v)
    w0 = I.chord_w0_cf(D, q, r, v.kind)
    wb = I.weight_cf(mqb, mrb)
    Qc, Rc = D[q]["ttc_net"], D[r]["ttc_net"]
    mdq, mdr = float(np.median(Qc)), float(np.median(Rc))
    M0, c0, Dl = I.chord_mix_cf(D, q, r, w0)
    f = np.median if v.kind != "mean" else np.mean
    pt = float(np.mean([-(np.median(D[w]["ttc_net"]) - np.median(M0)) / c0 * 100.0 for w in I.V3W])) if v.kind == "dom" else float(np.mean([f(d) for d in Dl]))
    cb = np.maximum((1 - wb) * mdq + wb * mdr, 1e-9)
    dr = np.empty((len(I.V3W), bt.b))
    for s, idx in bt.chunks():
        Mb = (1 - wb[s])[:, None] * Qc[idx] + wb[s][:, None] * Rc[idx]
        for j, w in enumerate(I.V3W):
            Pb = D[w]["ttc_net"][idx]
            if v.kind == "dom":
                dr[j, s] = -(np.median(Pb, axis=1) - np.median(Mb, axis=1)) / cb[s] * 100.0
            else:
                dr[j, s] = f(-(Pb - Mb) / cb[s][:, None] * 100.0, axis=1)
    b = (I.learner_draws(len(I.V3W), bt.b, bt.seed) * dr.T).sum(1) if v.two_way else np.mean(list(dr), axis=0)
    return pt, b, wb, float(w0), Dl


_W = {} # the arms and one chunk's resamples, set by the parent before its workers are forked


def _rule_job(a: str) -> list:
    return [I.moe(I.learner_d(_W["D"], a, key), _W["bt"]) for _, key in SERIES]


def _pair_job(p: tuple) -> tuple:
    return chord_draws_cf(_W["D"], p[0], p[1], _W["bt"])[:2]


def _null_job(a: tuple) -> dict:
    return I.null_check_cf(a)


def over(fn, items: list, workers: int) -> list:
    """fn of every item, in the items' order; the forked workers read what the parent holds."""
    if workers <= 1 or len(items) < 2:
        return [fn(x) for x in items]
    with mp.get_context("fork").Pool(min(workers, len(items))) as p:
        return p.map(fn, items, chunksize=1)


def as_done(fn, items: list, workers: int):
    """fn of every item, each as it finishes."""
    if workers <= 1 or len(items) < 2:
        yield from (fn(x) for x in items)
        return
    with mp.get_context("fork").Pool(min(workers, len(items))) as p:
        yield from p.imap_unordered(fn, items, chunksize=1)


def half_names(b: int) -> tuple:
    return ("first_million", "second_million") if b == 2_000_000 else ("first_half", "second_half")


def summary(x: dict, b: int, halves: bool) -> dict:
    """One series from what was kept: the point, the bounds at the corrected level, the SE, the counts, and each half's bounds."""
    t = x["t"]
    lo, hi = tail_percentile(t, b, PCT)
    out = {"pt": x["pt"], "lo": lo, "hi": hi, "se": t.se(), "draws_le_0": t.le0, "draws_lt_5": t.lt5}
    if halves:
        h = [tail_percentile(t, b // 2, PCT, i) for i in (0, 1)]
        out |= {f"{k}_{name}": h[i][j] for j, k in enumerate(("lo", "hi")) for i, name in enumerate(half_names(b))}
    return out


def select(R: dict) -> tuple:
    """Competitors and chord pairs from the delay bounds, by read_cf's rule."""
    rules = sorted(R)
    comp = [a for a in rules if R[a]["D"]["lo"] <= 1.0 or a == "p333"]
    pairs = [(q, r) for q in rules for r in rules if q != r and R[q]["D"]["lo"] < 0 and R[r]["D"]["hi"] > 0]
    return comp, [(q, r) for q, r in pairs if not ((r, q) in pairs and r < q)]


def readings(S1: dict, b: int, halves: bool) -> dict:
    return {a: {k: summary(S1[(a, k)], b, halves) for k, _ in SERIES} for a in sorted({a for a, _ in S1})}


def build(D: dict, stored: dict, S1: dict, S2: dict, b: int, halves: bool, nulls: dict | None = None) -> dict:
    """The reading from what was kept, by read_cf's rules: competitors, chords with their trade ends, and the decision with the stored
    P0 and drain flags. Without nulls every test is read as passing its null: step 0b compares names and bounds only."""
    R = readings(S1, b, halves)
    comp, pairs = select(R)
    ok = (lambda k: True) if nulls is None else (lambda k: nulls[k])
    chords = []
    for q, r in pairs:
        w = I.chord_w0_cf(D, q, r)
        c = summary(S2[(q, r)], b, halves) | {"q": q, "r": r, "w": w, "null_ok": ok(f"chord {q}~{r}")}
        end = q if w == 0.0 else r if w == 1.0 else None
        if end is not None:
            c |= {"end": end, "end_D": {k: R[end]["D"][k] for k in ("pt", "lo", "hi")}, "trade_end": end not in comp}
        chords.append(c)
    competitors = {a: {"E": R[a]["E"] | {"null_ok": ok(f"E {a}")}, "D": R[a]["D"]} for a in comp}
    void = ["v3w per-arm drain fails (C1 §2)"] if stored["drain"]["v3w"]["fail"] else []
    dec = I.decide_cf({"void": void, "p0": stored["p0"]["pass"], "competitors": competitors, "chords": chords})
    braking = {a: {"lo": R[a]["brake"]["lo"], "null_ok": ok(f"brake {a}")} for a in comp}
    tests = {f"competitor {a}": competitors[a]["E"] for a in comp} | {f"chord {c['q']}~{c['r']}": c for c in chords if not c.get("trade_end")}
    return {"competitors": comp, "pairs": pairs, "chords": chords, "decision": dec, "tests": tests,
            "braking_shown": bool(comp) and all(x["lo"] > 0 and x["null_ok"] for x in braking.values())}


def numbers(x: dict) -> dict:
    """read_cf's `numbers` of a built reading."""
    dec = x["decision"]
    lows, his = [t["lo"] for t in x["tests"].values()], [t["hi"] for t in x["tests"].values()]
    return {"tests": len(dec.get("reads", {})), "smallest_lower_bound": min(lows), "smallest_upper_bound": min(his), "tests_with_upper_bound_under_5": sum(h < 5.0 for h in his),
            "competitors": len(x["competitors"]), "chords": sum(not c.get("trade_end") for c in x["chords"]), "tests_without_null": 0,
            "not_beaten": dec.get("not_beaten", {}), "matched": dec.get("matched", [])}


def reference(ref: dict) -> dict:
    """What step 0b compares of a read_cf output: the lists, each test's bounds and the two smallest bounds."""
    bounds = {f"competitor {a}": [ref["readings"][a]["E"]["lo"], ref["readings"][a]["E"]["hi"]] for a in ref["competitors"]}
    bounds |= {f"chord {c['q']}~{c['r']}": [c["lo"], c["hi"]] for c in ref["chords"] if not c.get("trade_end")}
    return {"competitors": ref["competitors"], "pairs": [(c["q"], c["r"]) for c in ref["chords"]], "names": list(ref["decision"].get("reads", {})), "bounds": bounds,
            "numbers": {k: ref["numbers"][k] for k in STEP0}}


def step0b(x: dict, ref: dict) -> list:
    """Where the reading of chunk 0 is not the reference's, bit for bit; empty if it is."""
    got = {k: [t["lo"], t["hi"]] for k, t in x["tests"].items()}
    out = [k for k in ("competitors", "pairs") if x[k] != ref[k]]
    out += [] if list(x["decision"].get("reads", {})) == ref["names"] else ["names"]
    out += sorted(k for k in set(got) | set(ref["bounds"]) if got.get(k) != ref["bounds"].get(k))
    return out + ([] if x["tests"] and {k: numbers(x)[k] for k in STEP0} == ref["numbers"] else ["numbers"])


def changes(now: list, ref: list) -> dict:
    """Tests added, dropped and reversed against a reference list, by name and by unordered pair: a chord q~r that was r~q is
    reversed, not added and dropped."""
    def flip(k: str):
        if not k.startswith("chord "):
            return None
        q, r = k[6:].split("~", 1)
        return f"chord {r}~{q}"
    a, b = set(now), set(ref)
    return {"tests_added": sorted(k for k in a - b if flip(k) not in b), "tests_dropped": sorted(k for k in b - a if flip(k) not in a),
            "tests_reversed": sorted(k for k in a - b if flip(k) in b)}


def null_plan(D: dict, stored: dict, x: dict) -> tuple:
    """The registered null jobs of a reading's tests, the stored results by name, and the jobs to compute: a test named in the stored
    screen with the same paired differences keeps its stored result."""
    m = {"competitors": x["competitors"], "chords": [{"q": c["q"], "r": c["r"], "_D": I.chord_mix_cf(D, c["q"], c["r"], c["w"])[2]} for c in x["chords"]]}
    jobs = I.cf_null_jobs(D, m, False)
    st = {k: v["ok"] for k, v in stored["nulls"].items()} | {f"chord {c['q']}~{c['r']}": c["null"]["ok"] for c in stored["chords"]}

    def same(name: str, Dl: list) -> bool:
        if name not in st:
            return False
        if not name.startswith("chord "):
            return True
        q, r = name[6:].split("~", 1)
        ref = I.chord_mix_cf(D, q, r, I.chord_w0_cf(D, q, r))[2]
        return len(ref) == len(Dl) and all(np.array_equal(a, b) for a, b in zip(Dl, ref))
    return jobs, st, [j for j in jobs if not same(j[0], j[1])]


def digest(D: dict, *params) -> str:
    h = hashlib.sha256(repr(params).encode())
    for a in sorted(k for k in D if k != "_seeds"):
        h.update(a.encode())
        for k in sorted(D[a]):
            h.update(k.encode() + np.ascontiguousarray(D[a][k]).tobytes())
    return h.hexdigest()


def save(path: Path, st: dict) -> None:
    """The state in one file, under a temporary name first. The accumulators go as plain values, so the file does not name this module."""
    plain = st | {k: {s: {"pt": x["pt"], "t": vars(x["t"])} for s, x in st[k].items()} for k in ("S1", "S2")}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(pickle.dumps(plain, protocol=pickle.HIGHEST_PROTOCOL))
    os.replace(tmp, path)


def load(path: Path) -> dict:
    st = pickle.loads(path.read_bytes())
    for k in ("S1", "S2"):
        for x in st[k].values():
            t = Tails.__new__(Tails)
            vars(t).update(x["t"])
            x["t"] = t
    return st


def note(path: Path, text: str) -> None:
    """Run times go to the log in scratch, never into a result."""
    with open(path, "a") as h:
        h.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    print(text, flush=True)


def reading(D: dict, stored: dict, expect: dict, b: int, chunk: int, tail: int, workers: int, scratch: Path, stop_after: int | None = None,
            expect_nulls: dict | None = None) -> dict | None:
    """b1. Step 0 must give `expect`; step 0b must give step 0's reading from chunk 0; then both passes, the nulls and the decision.
    Returns None when --stop-after ends the start before the result."""
    if b % chunk or b < chunk:
        raise SystemExit("--b must be a multiple of --chunk")
    n, K = len(D["_seeds"]), b // chunk
    groups = 2 if K % 2 == 0 else 1
    half = lambda k: 0 if groups == 1 or k < K // 2 else 1
    short = sorted(c for c in {b, chunk} | ({b // 2} if groups == 2 else set()) if not in_tails(c, tail, PCT))
    if short: # known before step 0, not after the passes
        raise SystemExit(f"--tail {tail} keeps too few draws to read the corrected level on {short} resamples (--b {b}, --chunk {chunk}); nothing was run")
    scratch.mkdir(parents=True, exist_ok=True)
    tag = f"reading_b{b}_c{chunk}_t{tail}"
    sf, log = scratch / f"{tag}.pkl", scratch / f"{tag}.log"
    key = digest(D, b, chunk, tail, BONF, I.SEED6, json.dumps(stored["nulls"], sort_keys=True), [(c["q"], c["r"]) for c in stored["chords"]])
    if sf.exists():
        st = load(sf)
        if st["key"] != key:
            raise SystemExit(f"{sf} is the state of other inputs or counts; use another scratch folder")
        note(log, f"continuing: pass 1 at chunk {st['p1']} of {K}, pass 2 at chunk {st['p2']}")
    else:
        t = time.time()
        ex = I.pool(workers) if workers > 1 else None
        try:
            ref0 = ref = reference(I.read_cf(D, stored, I.Var(bonf=BONF), ex=ex, allow_missing=True))
            got = ref0["numbers"]
            if got != expect:
                raise SystemExit(f"step 0: not reproduced, no number: {got}, expected {expect}")
            if chunk != I.B6: # step 0b compares chunk 0 with the same read at the chunk's size
                ref = reference(I.read_cf(D, stored, I.Var(bonf=BONF, b=chunk), ex=ex, allow_missing=True))
        finally:
            if ex is not None:
                ex.shutdown()
        st = {"key": key, "step0": got | {"ok": True}, "ref0": ref0, "ref": ref, "states": stream_states(n, chunk, K, I.SEED6), "p1": 0, "S1": {}, "step0b": None,
              "pairs": None, "p2": 0, "S2": {}, "nulls": {}}
        save(sf, st)
        note(log, f"step 0 reproduced in {time.time() - t:.1f} s: {got['tests']} tests")
    rules = sorted(a for a in D if a not in I.V3W and a != "_seeds")
    done = 0

    def stop() -> bool:
        return stop_after is not None and done >= stop_after

    def put(S: dict, k, pt: float, dr: np.ndarray, h: int) -> None:
        S.setdefault(k, {"pt": pt, "t": Tails(tail, groups)})["t"].add(dr, h)
    try:
        for k in range(st["p1"], K):
            if stop():
                note(log, f"stopped after {done} chunks; the state is kept")
                return None
            t = time.time()
            _W.update(D=D, bt=BootAt(n, chunk, I.SEED6, st["states"][k]))
            for a, out in zip(rules, over(_rule_job, rules, workers)):
                for (name, _), (pt, dr) in zip(SERIES, out):
                    put(st["S1"], (a, name), pt, dr, half(k))
            t1 = time.time() - t
            if k == 0:
                S = {}
                pairs = select(readings(st["S1"], chunk, False))[1]
                for p, (pt, dr) in zip(pairs, over(_pair_job, pairs, workers)):
                    put(S, p, pt, dr, 0)
                bad = step0b(build(D, stored, st["S1"], S, chunk, False), st["ref"])
                if bad:
                    raise SystemExit(f"step 0b: chunk 0 does not give step 0's reading ({len(bad)} differences, first: {bad[:3]}); no number")
                st["step0b"] = {"ok": True, "tests": len(st["ref"]["names"]), "bounds_compared": 2 * len(st["ref"]["bounds"])}
                note(log, f"step 0b passed in {time.time() - t - t1:.1f} s: {len(pairs)} chords of chunk 0")
            st["p1"] = k + 1
            save(sf, st)
            done += 1
            note(log, f"pass 1 chunk {k}: {t1:.1f} s")
        if st["pairs"] is None:
            st["pairs"] = select(readings(st["S1"], b, False))[1]
            save(sf, st)
        for k in range(st["p2"], K):
            if stop():
                note(log, f"stopped after {done} chunks; the state is kept")
                return None
            t = time.time()
            _W.update(D=D, bt=BootAt(n, chunk, I.SEED6, st["states"][k]))
            for p, (pt, dr) in zip(st["pairs"], over(_pair_job, st["pairs"], workers)):
                put(st["S2"], p, pt, dr, half(k))
            st["p2"] = k + 1
            save(sf, st)
            done += 1
            note(log, f"pass 2 chunk {k}: {time.time() - t:.1f} s, {len(st['pairs'])} chords")
    finally:
        _W.clear()
    x = build(D, stored, st["S1"], st["S2"], b, groups == 2)
    jobs, kept, todo = null_plan(D, stored, x)
    t = time.time()
    for r in as_done(_null_job, [j for j in todo if j[0] not in st["nulls"]], workers):
        st["nulls"][r["name"]] = r
        save(sf, st)
    new = {j[0]: st["nulls"][j[0]] for j in todo}
    note(log, f"nulls: {len(new)} computed, {len(jobs) - len(new)} kept, {time.time() - t:.1f} s")
    rate = max((r.get("re_rate", r["rate"]) for r in new.values()), default=None)
    seeds = {k: r["seed"] for k, r in new.items()}
    same = x["competitors"] == st["ref0"]["competitors"] and x["pairs"] == st["ref0"]["pairs"]
    if expect_nulls is not None and same and (seeds != expect_nulls["computed_seeds"] or rate != expect_nulls["computed_max_rate"]):
        raise SystemExit("the test list is step 0's, but the computed nulls are not the stored variant's (seeds or largest rate); no number")
    x = build(D, stored, st["S1"], st["S2"], b, groups == 2, {j[0]: new[j[0]]["ok"] if j[0] in new else kept[j[0]] for j in jobs})
    return result(x, st, stored, b, chunk, tail, groups == 2, {"checks": len(jobs), "kept": len(jobs) - len(new), "computed": len(new), "largest_computed_rate": rate,
                                                 "computed_seeds": seeds, "failed": sorted([k for k, r in new.items() if not r["ok"]] + [j[0] for j in jobs if j[0] not in new and not kept[j[0]]])},
                  expect_nulls)


def result(x: dict, st: dict, stored: dict, b: int, chunk: int, tail: int, halves: bool, nulls: dict, expect_nulls: dict | None) -> dict:
    """The result file of b1: no 95 % or 97.5 % bound, no weight interval, no clock."""
    dec, num, tests = x["decision"], numbers(x), x["tests"]
    fields = ["pt", "lo", "hi", "se", "draws_le_0", "draws_lt_5", *(f"{k}_{h}" for k in ("lo", "hi") for h in half_names(b) if halves), "null_ok"]
    per = {k: {f: t[f] for f in fields} | {"read": dec.get("reads", {}).get(k)} for k, t in tests.items()}
    outcome = f"{PREFIX}: {dec['outcome']}"
    holds = dec["outcome"] == "PASS" and not num["matched"] and all(t["lo"] > 0 and t["null_ok"] for t in tests.values())
    read = {"reading": "The stored reading holds" if holds else "Differs", "outcome": outcome}
    if dec["outcome"] == "KILL":
        read["matched"] = {k: {f: per[k][f] for f in ("lo", "hi", "draws_lt_5")} for k in dec["matched"]}
    if dec["outcome"] == "UNRESOLVED":
        read["not_beaten"] = dec["not_beaten"]
    low, up = min(tests, key=lambda k: tests[k]["lo"]), min(tests, key=lambda k: tests[k]["hi"])
    s0 = st["step0"]
    return {"label": I.LABEL, "computation": "C5 (b1): CF's reading at the Bonferroni level, the registered stream continued", "b": b, "chunk": chunk, "kept_tail": tail,
            "divisor": BONF, "level_pct": PCT[0], "tail_draws": b * PCT[0] / 100.0, "seed": I.SEED6,
            "sentences": [SENTENCES[0].format(n=num["tests"]), *SENTENCES[1:]], "union_bound_pct": num["tests"] / BONF * I.L975[0], "said_before": SAID_B1,
            "step0": s0, "step0b": st["step0b"], "verdict": {"outcome": outcome, "braking_shown": x["braking_shown"], "braking_shown_stored": stored["braking_shown"]},
            "numbers": num, "reading": read,
            "beside": {"tests": [num["tests"], s0["tests"]], "smallest_lower_bound": [num["smallest_lower_bound"], s0["smallest_lower_bound"]],
                       "smallest_upper_bound": [num["smallest_upper_bound"], s0["smallest_upper_bound"]],
                       "smallest_lower_bound_test": {"name": low} | per[low], "smallest_upper_bound_test": {"name": up} | per[up]},
            "lower_bounds_at_or_below_0": {k: t["lo"] for k, t in tests.items() if t["lo"] <= 0}, **changes(list(tests), st["ref0"]["names"]),
            "chords_at_a_trade_end": [f"chord {c['q']}~{c['r']}" for c in x["chords"] if c.get("trade_end")], "nulls": nulls,
            "stored": {"resamples": I.B6, **{k: s0[k] for k in STEP0}} | ({"nulls": {k: v for k, v in expect_nulls.items() if k != "computed_seeds"}} if expect_nulls else {}),
            "registered": f"The registered outcome at 97.5 % stays {stored['decision']['outcome']}. No new verdict.", "tests": per}


def job_lines(path: Path) -> dict:
    """The finished jobs of a job file by (name, per_seed, nb). A last line that does not parse is dropped from the file, so its job
    runs again; any other line that does not parse stops the run."""
    if not path.exists():
        return {}
    text = path.read_text()
    lines = [x for x in text.split("\n") if x]
    out, keep = {}, []
    for i, line in enumerate(lines):
        try:
            r = json.loads(line)
            out[(r["name"], r["per_seed"], r["nb"])] = r
            keep.append(line)
        except (ValueError, KeyError, TypeError):
            if i < len(lines) - 1:
                raise SystemExit(f"{path}: line {i + 1} does not parse and is not the last")
    if len(keep) < len(lines) or not text.endswith("\n"):
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text("".join(x + "\n" for x in keep))
        os.replace(tmp, path)
    return out


def nulls201(D: dict, stored: dict, cf: dict, nb: int, workers: int, scratch: Path, checks: int | None = 201, only: set | None = None) -> dict:
    """b2. The registered checks that have no stored 20,000-resample null, in both flip modes at nb null resamples. Each is first run
    at the stored 1,000 and must give the stored rate, which ties its seed and its paired differences to the stored check."""
    rates, big = cf["C1_null"]["rates"], cf["C5_null_resamples_20000"]
    ex = I.pool(workers) if workers > 1 else None
    try:
        mine = I.read_cf(D, stored, ex=ex, keep_d=True)
    finally:
        if ex is not None:
            ex.shutdown()
    reg = I.cf_null_jobs(D, mine, False)
    if [j[0] for j in reg] != list(rates):
        raise SystemExit("the null checks are not the stored ones in the registered order, so their seeds are not the stored ones")
    names = [j[0] for j in reg if j[0] not in big["rates"]]
    if (checks is not None and len(names) != checks) or not all(k.startswith("chord ") for k in names):
        raise SystemExit(f"{len(names)} checks without a stored null at 20,000 resamples, expected {checks}, all of them chords")
    names = [k for k in names if only is None or k in only]
    jobs = [j for size in dict.fromkeys((NB_STORED, nb)) for ps in (False, True) for j in I.cf_null_jobs(D, mine, ps, size, set(names))]
    scratch.mkdir(parents=True, exist_ok=True)
    key = digest(D, nb, NB_STORED, I.NULL_SWAPS, I.BAR975, [(k, rates[k]) for k in names])[:16] # a file of other arms, counts or stored rates is not continued
    jf, log = scratch / f"nulls201_nb{nb}_{key}.jsonl", scratch / f"nulls201_nb{nb}_{key}.log"
    seed = {(j[0], j[3], j[4]): j[2] for j in jobs}

    def check(r: dict) -> None:
        k = (r["name"], r["per_seed"], r["nb"])
        if k not in seed:
            raise SystemExit(f"{r['name']} per_seed={r['per_seed']} nb={r['nb']}: in the job file, not a job of this run")
        if r["seed"] != seed[k]:
            raise SystemExit(f"{r['name']}: seed {r['seed']} in the job file, {seed[k]} by the registered rule")
        if r.get("swaps") != I.NULL_SWAPS:
            raise SystemExit(f"{r['name']}: {r.get('swaps')} swaps in the job file, {I.NULL_SWAPS} registered")
        if r["nb"] == NB_STORED and r["rate"] != rates[r["name"]][int(r["per_seed"])]:
            raise SystemExit(f"{r['name']} ({'one sign per seed' if r['per_seed'] else 'registered signs'}): rate {r['rate']} at {NB_STORED} resamples, "
                             f"stored {rates[r['name']][int(r['per_seed'])]}; no number")
    got = job_lines(jf)
    for r in got.values():
        check(r)
    note(log, f"{len(jobs)} jobs, {len(got)} already in {jf.name}")
    t = time.time()
    with open(jf, "a") as h:
        for r in as_done(_null_job, [j for j in jobs if (j[0], j[3], j[4]) not in got], workers):
            check(r)
            h.write(json.dumps(r) + "\n")
            h.flush()
            got[(r["name"], r["per_seed"], r["nb"])] = r
            note(log, f"{r['name']} per_seed={r['per_seed']} nb={r['nb']} done at {time.time() - t:.0f} s")
    modes = (("per_learner", False), ("per_seed", True))
    out = {}
    for k in sorted(names):
        out[k] = {f"{m}_{NB_STORED}": rates[k][int(ps)] for m, ps in modes} | {f"{m}_{nb}": got[(k, ps, nb)]["rate"] for m, ps in modes}
        out[k] |= {f"ok_{m}_{nb}": got[(k, ps, nb)]["ok"] for m, ps in modes} | {f"re_rate_{m}_{nb}": got[(k, ps, nb)]["re_rate"] for m, ps in modes if "re_rate" in got[(k, ps, nb)]}
    failed = sorted(f"{k} {m.replace('_', ' ')}" for k in names for m, _ in modes if not out[k][f"ok_{m}_{nb}"])
    res = {"label": I.LABEL, "computation": "C5 (b2): CF's nulls at more null resamples for the checks left at 1,000", "nb": nb, "swaps": I.NULL_SWAPS, "bar": I.BAR975,
           "level_pct": list(I.L975), "said_before": SAID_B2, "checks": len(names), "reproduced_at_1000": 2 * len(names)}
    res |= {f"max_{m}_{nb}": max(out[k][f"{m}_{nb}"] for k in names) for m, _ in modes}
    res |= {f"mean_shift_{m}": float(np.mean([out[k][f"{m}_{nb}"] - out[k][f"{m}_{NB_STORED}"] for k in names])) for m, _ in modes}
    res["failed"] = failed
    res["reading"] = {"reading": "Differs" if failed else "The stored reading holds"}
    if failed:
        bad = sorted({k for k in names for m, _ in modes if not out[k][f"ok_{m}_{nb}"]})
        res["reading"] |= {"failed": {k: {f: v for f, v in out[k].items() if f.endswith(f"_{nb}")} for k in bad}, "consequence": FAILS}
    if nb == 20_000 and only is None:
        res[f"all_{len(rates)}"] = {f"max_{m}_{nb}": max(res[f"max_{m}_{nb}"], big[f"max_{m}_{nb}"]) for m, _ in modes} | {"failed": sorted(failed + big["failed"])}
    return res | {"rates": out}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("reading")
    r.add_argument("--b", type=int, default=2_000_000)
    r.add_argument("--chunk", type=int, default=20_000)
    r.add_argument("--tail", type=int, default=4096)
    r.add_argument("--stop-after", type=int, default=None)
    n = sub.add_parser("nulls201")
    n.add_argument("--nb", type=int, default=20_000)
    for p in (r, n):
        p.add_argument("--workers", type=int, default=1)
        p.add_argument("--scratch", type=Path, default=SCRATCH)
        p.add_argument("--out", type=Path, default=RESULTS)
    a = ap.parse_args(argv)
    if a.workers > MAX_WORKERS:
        ap.error(f"at most {MAX_WORKERS} worker processes (V775)")
    D = I.load_cf()
    stored = json.loads((I.CF_DIR / "cf_screen" / "screen.json").read_text())
    if a.cmd == "reading":
        en = json.loads((RESULTS / "infer_cf_nulls.json").read_text())["variants"][VARIANT]
        res = reading(D, stored, STEP0, a.b, a.chunk, a.tail, a.workers, a.scratch, a.stop_after, {k: en[k] for k in ("tests", "computed", "computed_max_rate", "computed_seeds")})
        name = "cf_bonferroni.json"
    else:
        res = nulls201(D, stored, json.loads((RESULTS / "infer_cf.json").read_text()), a.nb, a.workers, a.scratch)
        name = "cf_nulls_201.json"
    if res is None:
        return 0
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / name).write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", a.out / name, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
