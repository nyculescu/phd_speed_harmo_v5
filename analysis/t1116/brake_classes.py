"""T1116: braking classes of the benchmark's nominal runs, from the measurement pack's side files and the step trace
(pre-run note B1_benchmark_pack.md; decisions V765, V772, V774). Post hoc and report-only: no verdict of the benchmark changes.
R0: the stored reading reproduced. R1: events peaking at the -4.51 step over events beyond 4.51. R1b: traced steps at -4.510 over
all traced steps, automated cars. R2: event classes per run. R3: the registered braking line's statistic on four classes.
usage:
  brake_classes.py r0 --out DIR [--stored ROWS] [--reading FILE]: R0 on the stored rows alone
  brake_classes.py read RUN --out DIR [--stored ROWS] [--reading FILE]: every reading. RUN holds fresh.jsonl, st/ and the
      replay_health.json written by `replay_health.py compare RUN --pack --scenarios 500`
ROWS is a folder of b_*.jsonl files or one .jsonl file. Both modes write DIR/brake_classes.json and DIR/brake_classes.md."""
import argparse
import hashlib
import json
import math
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE.parent / "t1108") not in sys.path:
    sys.path.append(str(HERE.parent / "t1108")) # read16 imports T1108's reader by name

import read8 as r8 # noqa: E402
import read16 as r16 # noqa: E402
from study import DRL, NEW_MPC, RULES16, SEEDS_BENCH, bench_arms, bench_scenario, s8 # noqa: E402
from v5b2.freeway.brake_trace import FIELDS # noqa: E402
from v5b2.freeway.measures import CLASSES # noqa: E402

LABEL = "post hoc, report-only"
STORED = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6/eval_all")
READING = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6/reading/reading.json")
STEP = 0.1 # s
AT_PEAK = float(np.float32(-4.51)) # the stored float32 peak of an event whose hardest step is the -4.51 step
AT_STEP = -4.51 # the trace rounds accelerations to 0.001
BACKGROUND = range(-4520, -4510) # the ten rounded values -4.520 to -4.511, in 0.001 m/s²
T, A, PERIOD, CAP_AGE = (FIELDS.index(k) for k in ("t", "a", "period", "cap_drop_age"))
ALL, WITH, WITHOUT = "All scenarios", "with a slowdown", "no slowdown"
SETS = (ALL, WITH, WITHOUT)
BRAKING = "braking harder than the limit"
OTHERS = [m for m in r16.RULE if m != BRAKING]
# R3: label -> (run value, unit of the totals rule's threshold)
R3 = {"events beyond 4.55 (the wide class)": ("beyond455", "events per run"), "events beyond 4.51": ("beyond451", "events per run"),
      "events reaching 4.49": ("reach449", "events per run"), "step seconds below -5.0": ("s_below5", "seconds per run")}
R2 = {"reach449": "reaching 4.49", "reach445": "reaching 4.45", "beyond451": "beyond 4.51", "beyond455": "beyond 4.55", "s_below5": "step s below -5.0"}
STORED_BESIDE = ("b449", "b451", "alks_b451_step")
TOL = 1e-9
GROUPS = {a: [a] for a in ("nc", *RULES16, NEW_MPC)} | {t: [f"{t}c{i}" for i in range(s8.LEARNERS)] for t in DRL}
PRINTED = [f"{t} vs {o}" for t in DRL for o in r16.OPPONENTS]
SIDE_ERRORS = (KeyError, OSError, ValueError, EOFError, zipfile.BadZipFile)


def need(row: dict, key: str):
    """The row's value. An absent key is an error, never 0."""
    if key not in row:
        raise KeyError(f"{row.get('name')}: no {key} in the row")
    return row[key]


class Fresh:
    """The rows of a fresh.jsonl by name, read one at a time: a row with its trace is large. The last complete line of a name
    holds. A last line that does not parse, as a killed run leaves it, is no row: `cut` is the name read from it ("" if none),
    or None if the file ends whole."""

    def __init__(self, f: Path):
        self.f, self.at, self.cut = f, {}, None
        if f.exists():
            with f.open("rb") as h:
                k = 0
                while line := h.readline():
                    k += 1
                    if not line.strip():
                        continue
                    if self.cut is not None:
                        raise ValueError(f"{f}: line {k - 1} does not parse and is not the last")
                    try:
                        self.at[json.loads(line)["name"]] = h.tell() - len(line)
                    except ValueError:
                        m = re.match(rb'\{"name": "([^"]*)"', line)
                        self.cut = m.group(1).decode() if m else ""

    def __len__(self) -> int:
        return len(self.at)

    def __contains__(self, name) -> bool:
        return name in self.at

    def __getitem__(self, name: str) -> dict:
        with self.f.open("rb") as h:
            h.seek(self.at[name])
            return json.loads(h.readline())

    def get(self, name: str, default=None):
        return self[name] if name in self.at else default


def stored_rows(src: Path) -> dict:
    """name -> nominal row of a rows folder or file."""
    files = sorted(src.glob("b_*.jsonl")) if src.is_dir() else [src]
    if not files or not all(f.is_file() for f in files):
        raise SystemExit(f"no stored rows at {src}")
    return {r["name"]: r for r in (json.loads(x) for f in files for x in f.read_text().splitlines() if '"nominal|' in x)}


def side(st: Path, row: dict) -> dict:
    """Every array of the run's side file, read from folder `st`. Raises if the row names no file, or it is missing or does not load."""
    name = need(row, "m_st_file")
    if Path(name).name != name:
        raise ValueError(f"{row['name']}: m_st_file {name!r} is not a file name")
    with np.load(st / name) as z:
        return {k: z[k] for k in z.files}


def brk_of(row: dict, arrays: dict) -> tuple:
    """The side file's events (class, peak, duration, peak time, position) and their road groups. An absent `brk` is zero events
    only if the row counts none in every class."""
    if "brk" not in arrays:
        if any(need(row, f"m_events_{c}") for c in CLASSES):
            raise ValueError(f"{row['name']}: the side file has no brk, the row counts events")
        return np.zeros((0, 5), np.float32), np.zeros(0, str)
    brk, roads = arrays["brk"], arrays.get("brk_road", ())
    if brk.ndim != 2 or brk.shape[1] != 5 or len(roads) != len(brk):
        raise ValueError(f"{row['name']}: brk has shape {brk.shape} with {len(roads)} road groups")
    return brk, roads


def peak_classes(peaks) -> dict:
    """Event classes by the peak, compared as float64 values of the stored float32."""
    p = np.asarray(peaks, np.float64)
    return {"reach449": p <= -4.49, "reach445": p <= -4.45, "beyond451": p < -4.51, "beyond455": p < -4.55, "at451": p == AT_PEAK}


def events(brk: np.ndarray) -> dict:
    """class -> events, their seconds, and the events of each peak class. "all" holds the three vehicle classes together."""
    cls, dur = brk[:, 0].astype(int), brk[:, 2].astype(np.float64)
    if len(cls) and not (0 <= cls.min() and cls.max() < len(CLASSES)):
        raise ValueError(f"brk holds a class index outside 0-{len(CLASSES) - 1}")
    P = peak_classes(brk[:, 1])
    out = {}
    for i, c in enumerate((*CLASSES, "all")):
        m = np.ones(len(cls), bool) if c == "all" else cls == i
        out[c] = {"n": int(m.sum()), "s": float(dur[m].sum())} | {k: int((m & v).sum()) for k, v in P.items()}
    return out


def bind(row: dict, ev: dict) -> list:
    """Why a side file is not this row's; empty if it binds. The audit's rule: events and their seconds per class, the row's events
    at or beyond 4.5 between the two classes around the cap, and b45_step inside the acceleration histograms' bounds."""
    bad = []
    for c in CLASSES:
        e, ge, sec = ev[c], sum(need(row, f"m_peak_{c}")[3:]), need(row, f"m_event_s_{c}")
        if e["n"] != need(row, f"m_events_{c}"):
            bad.append(f"{c}: {e['n']} events in the side file, {row[f'm_events_{c}']} in the row")
        if not e["beyond451"] <= ge <= e["reach449"]:
            bad.append(f"{c}: the row counts {ge} events at or beyond 4.5, outside [{e['beyond451']}, {e['reach449']}]")
        if abs(e["s"] - sec) > 1e-3 * max(sec, 1.0):
            bad.append(f"{c}: {e['s']} s of events in the side file, {sec} in the row")
    lt50, lt40 = (STEP * sum(sum(need(row, f"m_ah_{c}")[:n]) for c in CLASSES) for n in (10, 12))
    b45 = need(row, "b45_step")
    if not lt50 - 1e-6 <= b45 <= lt40 + 1e-6:
        bad.append(f"b45_step {b45} outside the histogram bounds [{lt50}, {lt40}]")
    return bad


def event_seconds(row: dict) -> list:
    """Why the pack's event seconds are not the row's step counts of braking at 3 m/s² or more; empty if they are."""
    bad = []
    tot = sum(need(row, f"m_event_s_{c}") for c in CLASSES)
    if not abs(tot - need(row, "b3_step")) < 1e-6:
        bad.append(f"event seconds of all classes {tot}, b3_step {row['b3_step']}")
    if not abs(need(row, "m_event_s_alks") - need(row, "alks_b3_step")) < 1e-6:
        bad.append(f"event seconds of automated cars {row['m_event_s_alks']}, alks_b3_step {row['alks_b3_step']}")
    return bad


def s_below5(row: dict) -> dict:
    """Step seconds with a < -5.0, from the acceleration histograms' bins 0-9 (0.5 wide from -10): all vehicles and automated cars."""
    per = {c: STEP * sum(need(row, f"m_ah_{c}")[:10]) for c in CLASSES}
    return {"all": sum(per.values()), "alks": per["alks"]}


def trace(row: dict) -> dict:
    """Counts from the row's over_trace: steps, steps at -4.510, steps at the ten rounded values below it, records at whole seconds,
    and the -4.510 steps by period, in the slowdown's taper or hold, and within 1 s after a drop of the vehicle's own speed cap.
    A record that is not a trace record raises a ValueError that names the row."""
    recs = need(row, "over_trace")
    real = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    for i, r in enumerate(recs if isinstance(recs, list) else [recs]):
        if not (isinstance(r, list) and len(r) == len(FIELDS) and real(r[T]) and real(r[A]) and real(r[CAP_AGE]) and isinstance(r[PERIOD], str)):
            raise ValueError(f"{row.get('name')}: bad trace, record {i} is {json.dumps(r)[:120]}")
    at = [r for r in recs if r[A] == AT_STEP]
    return {"steps": len(recs), "at": len(at), "background": sum(round(r[A] * 1000) in BACKGROUND for r in recs),
            "whole": sum(float(r[T]).is_integer() for r in recs), "period": dict(Counter(r[PERIOD] for r in at)),
            "in_slowdown": sum(r[PERIOD] in ("taper", "hold") for r in at), "cap_drop": sum(r[CAP_AGE] < 1.0 for r in at)}


def trace_bound(row: dict, steps: int):
    """Why the trace is not the row's alks_b451_step, a repeated float sum of the step length; None if it binds."""
    s = need(row, "alks_b451_step")
    if steps == round(s / STEP) and abs(s - STEP * steps) < 1e-6:
        return None
    return f"{steps} traced steps, alks_b451_step {s}"


def slowdown(seed: int):
    """[t0, t1) of the seed's drawn slowdown; None without one."""
    s = s8.random_slowdown(seed)
    return None if s["kind"] == "none" else (s["times"][0], s["times"][0] + s["dur"])


def first_look(row: dict, arrays) -> dict:
    """check -> why, for every first-look check this run fails. `arrays` is the side file, or None if it did not load."""
    bad = {}

    def check(name: str, f) -> None:
        try:
            why = f()
        except (KeyError, ValueError) as x: # an absent key or a malformed array fails its check
            why = str(x)
        if why:
            bad[name] = why if isinstance(why, str) else "; ".join(why)
    if arrays is None:
        bad["side file"] = "no side file"
    elif "brk" not in arrays:
        bad["brk"] = "the side file has no brk"
    else:
        check("bind", lambda: bind(row, events(brk_of(row, arrays)[0])))
    check("event seconds", lambda: event_seconds(row))
    if "over_trace" not in row:
        bad["trace"] = "no over_trace"
        return bad
    try:
        t = trace(row)
    except ValueError as x:
        bad["trace"] = str(x)
        return bad
    check("binding", lambda: trace_bound(row, t["steps"]))
    check("whole seconds", lambda: None if t["whole"] == need(row, "alks_b451") else f"{t['whole']} trace records at whole seconds, alks_b451 {row['alks_b451']}")
    return bad


def run_values(row: dict, st: Path) -> dict:
    """What the readings take from one run: events per class, step seconds below -5.0, where and when the events at -4.51 peaked,
    the trace's counts, and why the side file or the trace does not bind. A bad trace is a trace that does not bind."""
    brk, roads = brk_of(row, side(st, row))
    ev = events(brk)
    at = peak_classes(brk[:, 1])["at451"]
    cls, tp, w = brk[:, 0].astype(int), brk[:, 3].astype(np.float64), slowdown(need(row, "seed"))
    try:
        tr = trace(row)
        unbound = trace_bound(row, tr["steps"])
    except ValueError as x:
        tr, unbound = None, str(x)
    return {"ev": ev, "s_below5": s_below5(row), "bind": bind(row, ev), "trace": tr, "unbound": unbound,
            "at_place": dict(Counter(f"{CLASSES[c]}|{g}" for c, g in zip(cls[at], roads[at]))),
            "at_in_window": None if w is None else int((at & (tp >= w[0]) & (tp < w[1])).sum())}


def value(x: dict, key: str, cls: str = "all") -> float:
    return x["s_below5"][cls] if key == "s_below5" else x["ev"][cls][key]


def sets_of(seeds: list) -> dict:
    slow = {s for s in seeds if slowdown(s) is not None}
    return {ALL: list(seeds), WITH: [s for s in seeds if s in slow], WITHOUT: [s for s in seeds if s not in slow]}


def pooled(num: list, den: list) -> dict:
    """One entry per learner (or the single arm): the ratio of sums, and for learners the smallest and largest learner's ratio.
    No denominator gives no value, not 0."""
    out = {"num": sum(num), "den": sum(den), "share": sum(num) / sum(den) if sum(den) else None}
    if len(num) > 1:
        each = [a / b for a, b in zip(num, den) if b]
        out["range"] = [min(each), max(each)] if each else None
    return out


def sums(X: dict, seeds: list, arms: list, f) -> list:
    """Per arm, f summed over its runs on `seeds`."""
    return [sum(f(X[f"nominal|{s}|{a}"]) for s in seeds) for a in arms]


def r1(X: dict, S: dict) -> dict:
    """Events peaking at -4.51 over events beyond 4.51, per scenario set, arm and vehicle class; the rule's control and its trace."""
    out = {"share": {k: {g: {c: pooled(sums(X, ss, arms, lambda x: x["ev"][c]["at451"]), sums(X, ss, arms, lambda x: x["ev"][c]["beyond451"]))
                             for c in (*CLASSES, "all")} for g, arms in GROUPS.items()} for k, ss in S.items()}, "control": {}, "trace": {}}
    for g, arms in GROUPS.items():
        per = {k: sum(sums(X, S[k], arms, lambda x: x["ev"]["all"]["at451"])) / (len(S[k]) * len(arms)) if S[k] else None for k in (WITH, WITHOUT)}
        ok = per[WITH] is not None and per[WITHOUT] is not None and per[WITH] > 0 and per[WITHOUT] <= 0.01 * per[WITH]
        out["control"][g] = {"at451_per_run_with": per[WITH], "at451_per_run_without": per[WITHOUT], "supported": bool(ok),
                             "reads": "the share that is the -4.51 step" if ok else "events peaking at -4.51"}
        place = Counter()
        for s in S[WITH]:
            for a in arms:
                place.update(X[f"nominal|{s}|{a}"]["at_place"])
        n, inside = sum(place.values()), sum(X[f"nominal|{s}|{a}"]["at_in_window"] for s in S[WITH] for a in arms)
        out["trace"][g] = {"at451": n, "in_window": inside, "share_in_window": inside / n if n else None, "by_class_and_road": dict(sorted(place.items()))}
    return out


def r1b(X: dict, S: dict) -> dict:
    """Traced steps at -4.510 over all traced steps of automated cars, per scenario set and arm, with the rule's control. Any run
    whose trace does not bind stops the reading."""
    unbound = {n: x["unbound"] for n, x in X.items() if x["unbound"]}
    if unbound:
        return {"stopped": f"the trace is bad or does not bind to alks_b451_step in {len(unbound)} runs", "runs": unbound}
    tr = lambda k: lambda x: x["trace"][k]
    out = {"share": {}, "control": {}}
    for k, ss in S.items():
        out["share"][k] = {}
        for g, arms in GROUPS.items():
            by = Counter()
            for s in ss:
                for a in arms:
                    by.update(X[f"nominal|{s}|{a}"]["trace"]["period"])
            out["share"][k][g] = pooled(sums(X, ss, arms, tr("at")), sums(X, ss, arms, tr("steps"))) | {
                "at_by_period": dict(sorted(by.items())), "at_within_1s_of_cap_drop": sum(sums(X, ss, arms, tr("cap_drop")))}
    for g, arms in GROUPS.items():
        n0, n1 = (sum(sums(X, S[k], arms, tr("at"))) for k in (WITHOUT, WITH))
        b0, b1 = (0.5 * sum(sums(X, S[k], arms, tr("background"))) / len(BACKGROUND) for k in (WITHOUT, WITH))
        steps1 = sum(sums(X, S[WITH], arms, tr("steps")))
        ok = n0 <= 2 * b0 + 10
        out["control"][g] = {"N0": n0, "B0": b0, "supported": bool(ok), "reads": "the share that is the -4.51 step" if ok else "steps at -4.51",
                             "N1": n1, "B1": b1, "steps_with": steps1, "share_with_raw": n1 / steps1 if steps1 else None,
                             "share_with_net": (n1 - b1) / steps1 if steps1 else None}
    return out


def r2(X: dict, S: dict, stored: dict) -> dict:
    """Per arm and run: the event classes and the step seconds below -5.0, all vehicles and automated cars, with the stored medians beside."""
    out = {}
    for k, ss in S.items():
        out[k] = {}
        for g, arms in GROUPS.items():
            names = [f"nominal|{s}|{a}" for s in ss for a in arms]
            x = {"runs": len(names)}
            for q in R2:
                for c in ("all", "alks"):
                    v = [value(X[n], q, c) for n in names]
                    x[f"{q}_{c}"] = {"median": float(np.median(v)), "mean": float(np.mean(v))} if v else None
            x["stored_median"] = {q: float(np.median([need(stored[n], q) for n in names])) if names else None for q in STORED_BESIDE}
            out[k][g] = x
    return out


def scenario_sets(seeds: list) -> dict:
    """The registered reader's scenario sets in its own order, as indices into seeds; it reads no regime under 30 scenarios."""
    sc = [bench_scenario(s) | {"slowdown": slowdown(s) is not None} for s in seeds]
    out = {ALL: list(range(len(seeds)))}
    for name, f in r16.REGIMES.items():
        ids = [i for i, x in enumerate(sc) if f(x)]
        if len(ids) >= 30:
            out[name] = ids
    return out


def registered(variants: dict, seeds: list, b: int, b8: int, b8_small: int):
    """read16.block on All scenarios and the two slowdown regimes, each from the generator state the registered reader has there.
    variants: label -> rows by name. Yields (set, indices into seeds, label -> block, (idx5, idx1) of that block's intervals)."""
    rng = np.random.default_rng(r16.SEED)
    half = np.array([s % 2 for s in seeds])
    arr = {k: r16.arrays(R, "nominal", seeds) for k, R in variants.items()}
    for name, ids in scenario_sets(seeds).items():
        n, bb = len(ids), b8 if name == ALL else b8_small
        state = rng.bit_generator.state
        blocks = {}
        if name in SETS:
            sub = lambda X: {k: {m: v[ids] for m, v in d.items()} for k, d in X.items()}
            for k, (Tr, Op, extra) in arr.items():
                rng.bit_generator.state = state
                blocks[k] = r16.block(sub(Tr), sub(Op), sub(extra), half[ids], b, bb, rng)
            rng.bit_generator.state = state
        # the draws of one block, in its order: the next set starts where the registered reader's does
        idx = r16.draw(n, s8.LEARNERS, b, rng), r16.draw(n, 1, b, rng)
        rng.integers(0, n, (bb, n))
        if name in SETS:
            yield name, ids, blocks, idx


def differs(mine: dict, ref: dict, measures: list) -> list:
    """Every `per` entry of the 14 pairs that is not the reference's within 1e-9, as text."""
    if set(mine) != set(ref):
        return [f"pairs differ: {sorted(set(mine) ^ set(ref))}"]
    bad = []
    for pair in ref:
        for m in measures:
            a, b = mine[pair]["per"][m], ref[pair]["per"][m]
            for k in ("e", "lo", "hi", "den"):
                if not (abs(a[k] - b[k]) <= TOL or (math.isnan(a[k]) and math.isnan(b[k]))):
                    bad.append(f"{pair}, {m}, {k}: {a[k]!r} here, {b[k]!r} in the reference")
            if a["totals"] != b["totals"]:
                bad.append(f"{pair}, {m}: totals {a['totals']} here, {b['totals']} in the reference")
    return bad


def worst(mine: dict, ref: dict, measures: list) -> float:
    """The largest absolute difference among the numbers `differs` compares."""
    d = [abs(mine[p]["per"][m][k] - ref[p]["per"][m][k]) for p in ref for m in measures for k in ("e", "lo", "hi", "den")]
    return float(max(x for x in d if not math.isnan(x)))


def ref_of(reading: dict, name: str) -> dict:
    return reading["nominal"] if name == ALL else reading["regimes"][name]


def mode(x: dict) -> str:
    return "totals" if x["totals"] else "medians"


def line(x: dict) -> dict:
    return {k: x[k] for k in ("e", "lo", "hi", "den")} | {"mode": mode(x)}


def entry(x: dict, P: np.ndarray, o: np.ndarray) -> dict:
    """One R3 entry from the registered statistic's result. P: scenarios x learners of the class, o: the opponent's scenarios."""
    if not x["den"] > 0:
        return {"not_defined": "not defined (opponent total 0)", "mode": mode(x), "totals": {"first": float(P.sum(0).mean()), "opponent": float(o.sum())}}
    return line(x) | {"reads": "above 0" if x["lo"] > 0 else "below 0" if x["hi"] < 0 else "includes 0",
                      "lower_end_above_-5": bool(x["lo"] > -r16.RULE[BRAKING][1])}


def swapped(rows: dict, X: dict, key: str) -> dict:
    """The rows with b451 replaced by the run's class value, and nothing else."""
    return {n: {**r, "b451": float(value(X[n], key))} for n, r in rows.items()}


def r0_r3(rows: dict, stored: dict, X, seeds: list, k: int, reading: dict, b: int, b8: int, b8_small: int) -> tuple:
    """R0 on `rows` if no scenario is left out (k = 0), and R3 if X (name -> run values) is given. With k = 0 every block must
    equal the stored reading; with k > 0 the b451 line and each class come from one generator state on the scenarios left."""
    variants = {"b451": rows} | ({c: swapped(rows, X, key) for c, (key, _) in R3.items()} if X is not None else {})
    Ts, Os, _ = r16.arrays(stored, "nominal", seeds)
    sg = r8.MEASURES[BRAKING][1]
    res0 = {"ran": True, "tolerance": TOL, "sets": {}} if k == 0 else {"ran": False, "why": f"{k} scenarios are left out; R0 is a test on all {len(seeds) + k}"}
    res3, read_sets = {}, []
    for name, ids, blocks, (idx5, _) in registered(variants, seeds, b, b8, b8_small):
        read_sets.append(name)
        ref, base = ref_of(reading, name), blocks["b451"]
        if k == 0:
            if bad := differs(base, ref, list(r16.RULE)):
                raise SystemExit(f"R0, {name}: {len(bad)} entries are not the stored reading's; the reader stops. First: {bad[:5]}")
            res0["sets"][name] = {"scenarios": len(ids), "pairs": len(ref), "entries": len(ref) * len(r16.RULE), "max_abs_difference": worst(base, ref, list(r16.RULE))}
        pair0 = PRINTED[0]
        t0, o0 = pair0.split(" vs ")
        own = r16.effect(Ts[t0][BRAKING][ids], Os[o0][BRAKING][ids], sg, idx5, base[pair0]["per"][BRAKING]["totals"])
        if differs({pair0: {"per": {BRAKING: own}}}, {pair0: base[pair0]}, [BRAKING]):
            raise SystemExit(f"{name}: the reader's own resampling indices are not the block's; the reader stops")
        res3[name] = {"scenarios": len(ids)}
        for c in variants:
            if c == "b451":
                continue
            if bad := differs(blocks[c], ref if k == 0 else base, OTHERS):
                raise SystemExit(f"R3, {name}, {c}: replacing b451 moved {len(bad)} other entries; the reader stops. First: {bad[:5]}")
            Tc, Oc, _ = r16.arrays(variants[c], "nominal", seeds)
            res3[name][c] = {}
            for pair in PRINTED:
                t, o = pair.split(" vs ")
                x = blocks[c][pair]["per"][BRAKING]
                e = entry(x, Tc[t][BRAKING][ids], Oc[o][BRAKING][ids]) | {"unit": R3[c][1], "registered_b451": line(ref[pair]["per"][BRAKING])}
                same = base[pair]["per"][BRAKING]
                if k:
                    e["b451_same_scenarios"] = line(same)
                if x["totals"] != same["totals"]:
                    e["b451_in_class_mode"] = line(r16.effect(Ts[t][BRAKING][ids], Os[o][BRAKING][ids], sg, idx5, x["totals"]))
                res3[name][c][pair] = e
    for name in SETS:
        if name not in read_sets:
            if k == 0:
                raise SystemExit(f"R0: {name} has under 30 scenarios and is not read")
            res3[name] = {"not_read": "under 30 scenarios, as the registered reader"}
    return res0, res3 if X is not None else None


def sha(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as x:
        while chunk := x.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def sha_many(files: list) -> dict:
    """One hash over the files' names and hashes."""
    return {"files": len(files), "sha256": hashlib.sha256("".join(f"{sha(f)}  {f.name}\n" for f in sorted(files)).encode()).hexdigest()}


def provenance(stored_src: Path, reading_f: Path) -> dict:
    files = sorted(stored_src.glob("b_*.jsonl")) if stored_src.is_dir() else [stored_src]
    return {"code_sha256": {f.name: sha(f) for f in (Path(__file__), Path(r16.__file__), Path(r8.__file__))},
            "inputs": {"stored": str(stored_src), "stored_sha256": sha_many(files), "reading": str(reading_f), "reading_sha256": sha(reading_f)}}


def run_r0(stored_src: Path, reading_f: Path, seeds=SEEDS_BENCH, b: int = r16.B, b8: int = r16.B8, b8_small: int = r16.B8_SMALL) -> dict:
    """R0 on the stored rows alone."""
    seeds = list(seeds)
    stored = stored_rows(stored_src)
    res0, _ = r0_r3(stored, stored, None, seeds, 0, json.loads(reading_f.read_text()), b, b8, b8_small)
    return {"label": LABEL, "mode": "R0 on the stored rows"} | provenance(stored_src, reading_f) | {"scenarios": len(seeds), "R0": res0}


def read(run: Path, stored_src: Path, reading_f: Path, seeds=SEEDS_BENCH, b: int = r16.B, b8: int = r16.B8, b8_small: int = r16.B8_SMALL) -> dict:
    """Every reading from the fresh rows of `run` that passed the identity comparison."""
    seeds, arms = list(seeds), bench_arms()
    vf, ff, pf = run / "replay_health.json", run / "fresh.jsonl", run / "pack.json"
    if not vf.exists():
        raise SystemExit(f"no {vf}: run `replay_health.py compare RUN --pack --scenarios {len(seeds)}` first")
    verdict, fresh_sha = json.loads(vf.read_text()), sha(ff)
    both = isinstance(verdict.get("pack"), dict) and verdict["pack"].get("measure") and verdict["pack"].get("trace_over")
    if not both or verdict.get("fresh_sha256") != fresh_sha or verdict["picked"] != len(seeds) * len(arms):
        raise SystemExit(f"{vf} is not the comparison of this fresh.jsonl with the pack and the trace on {len(seeds)} scenarios; run `replay_health.py compare RUN --pack --scenarios {len(seeds)}` again")
    left = sorted(int(s) for s in verdict["left_out"])
    if not set(left) <= set(seeds):
        raise SystemExit(f"left-out scenarios outside the seeds read: {sorted(set(left) - set(seeds))[:5]}")
    keep = [s for s in seeds if s not in set(left)]
    k = len(left)
    stored, fresh = stored_rows(stored_src), Fresh(ff)
    X, rows, sides = {}, {}, []
    for s in keep:
        for a in arms:
            n = f"nominal|{s}|{a}"
            row = fresh[n]
            X[n] = run_values(row, run / "st")
            sides.append(run / "st" / row["m_st_file"])
            rows[n] = {key: v for key, v in row.items() if key != "over_trace" and not key.startswith("m_")}
    unbound = {n: x["bind"] for n, x in X.items() if x["bind"]}
    if unbound:
        raise SystemExit(f"{len(unbound)} side files do not bind to their rows; the reader stops. First: {dict(list(unbound.items())[:3])}")
    S = sets_of(keep)
    res = {"label": LABEL, "mode": "every reading"} | provenance(stored_src, reading_f)
    res["inputs"] |= {"run": str(run), "fresh_sha256": fresh_sha, "replay_health_sha256": sha(vf), "pack_sha256": sha(pf) if pf.exists() else None,
                      "side_files_sha256": sha_many(sides), "cpu": verdict.get("cpu")}
    res["scenarios"] = {"read": len(keep), "left_out": left, "sets": {name: len(ss) for name, ss in S.items()}, "runs": len(X),
                        "label": f"n = {len(seeds)} - {k}; resampling indices are not the registered ones" if k else f"n = {len(seeds)}; resampling indices are the registered ones"}
    res["R1"], res["R1b"], res["R2"] = r1(X, S), r1b(X, S), r2(X, S, stored)
    res["R0"], res["R3"] = r0_r3(rows, stored, X, keep, k, json.loads(reading_f.read_text()), b, b8, b8_small)
    return res


def num(x, d: int = 1) -> str:
    return "-" if x is None else f"{x:.{d}f}"


def pct(x) -> str:
    return "-" if x is None else f"{100.0 * x:.1f} %"


def span(x: dict) -> str:
    return f"{x['e']:+.1f} [{x['lo']:+.1f}, {x['hi']:+.1f}] ({x['mode']})"


def share_cell(x: dict) -> str:
    rng = f" ({pct(x['range'][0])} to {pct(x['range'][1])})" if x.get("range") else ""
    return f"{x['num']} / {x['den']} = {pct(x['share'])}{rng}"


def hashes(res: dict) -> list:
    """The code and input hashes, as the lines that close the Markdown file."""
    flat = lambda x: f"{x['files']} files, {x['sha256']}" if isinstance(x, dict) else x
    return ["", "## Code and inputs", "", "| item | SHA-256 or value |", "|---|---|", *(f"| code {k} | {v} |" for k, v in res["code_sha256"].items()),
            *(f"| {k} | {flat(v)} |" for k, v in res["inputs"].items())]


def markdown(res: dict) -> str:
    md = ["# Braking classes of the T1116 benchmark", "", f"**{LABEL}.** No verdict of the benchmark is formed or changed here; the registered verdicts stand.", ""]
    r0 = res["R0"]
    md += ["## R0: the stored reading reproduced", ""]
    if r0["ran"]:
        md += [f"Every entry equals the stored reading within {r0['tolerance']:g}.", "", "| scenario set | scenarios | pairs | entries compared | largest difference |", "|---|---|---|---|---|"]
        md += [f"| {name} | {x['scenarios']} | {x['pairs']} | {x['entries']} | {x['max_abs_difference']:g} |" for name, x in r0["sets"].items()]
    else:
        md.append(f"Not run: {r0['why']}.")
    if "R1" not in res:
        return "\n".join(md + hashes(res)) + "\n"
    sc = res["scenarios"]
    md += ["", "## Scenarios", "", f"{sc['read']} scenarios read, {sc['runs']} runs ({sc['label']}). Left out under all 15 arms, because a row differs, is missing or lacks its pack or trace: "
           f"{sc['left_out'] or 'none'}. " + ", ".join(f"{name}: {n}" for name, n in sc["sets"].items()) + ".", "",
           "V0 and M5 are pooled over their five learners as the ratio of sums; the bracket is the smallest and the largest learner's ratio. No control (nc) is in every table."]
    r1x = res["R1"]
    md += ["", "## R1: events peaking at -4.51 over events beyond 4.51", "",
           "A share of events by their hardest step, not of the samples the registered count holds.", "",
           "| scenario set | arm | " + " | ".join((*CLASSES, "all")) + " |", "|---|---|---|---|---|---|"]
    for name in SETS:
        md += [f"| {name} | {g} | " + " | ".join(share_cell(x[c]) for c in (*CLASSES, "all")) + " |" for g, x in r1x["share"][name].items()]
    md += ["", "Control of the rule (all vehicles): supported if the events at -4.51 per run without a slowdown are at most 1 % of those with one, and the latter is above 0.", "",
           "| arm | per run, with a slowdown | per run, no slowdown | the rule | R1 reads |", "|---|---|---|---|---|"]
    md += [f"| {g} | {num(x['at451_per_run_with'], 3)} | {num(x['at451_per_run_without'], 3)} | {'supported' if x['supported'] else 'not supported'} | {x['reads']} |" for g, x in r1x["control"].items()]
    md += ["", "What the count holds, scenarios with a slowdown: events at -4.51 whose peak lies inside the slowdown's time, and their class and road group.", "",
           "| arm | events at -4.51 | inside the slowdown | by class and road group |", "|---|---|---|---|"]
    md += [f"| {g} | {x['at451']} | {x['in_window']} = {pct(x['share_in_window'])} | {', '.join(f'{p.replace("|", " on ")} {n}' for p, n in x['by_class_and_road'].items()) or '-'} |" for g, x in r1x["trace"].items()]
    r1bx = res["R1b"]
    md += ["", "## R1b: traced steps at -4.510 over all traced steps, automated cars", ""]
    if "stopped" in r1bx:
        md.append(f"Not reported: {r1bx['stopped']}. First runs: {dict(list(r1bx['runs'].items())[:5])}.")
    else:
        md += ["| scenario set | arm | steps at -4.510 / traced steps | of them by period | within 1 s after a drop of the vehicle's cap |", "|---|---|---|---|---|"]
        for name in SETS:
            md += [f"| {name} | {g} | {share_cell(x)} | {', '.join(f'{p} {n}' for p, n in x['at_by_period'].items()) or '-'} | {x['at_within_1s_of_cap_drop']} |" for g, x in r1bx["share"][name].items()]
        md += ["", "Control of the rule, scenarios without a slowdown: N0 = steps at -4.510, B0 = half the mean count of the ten rounded values -4.511 to -4.520; supported if N0 <= 2 B0 + 10. "
               "With a slowdown the share is raw and net of the same background.", "",
               "| arm | N0 | B0 | the rule | R1b reads | with a slowdown: N1 | B1 | raw share | net share |", "|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {g} | {x['N0']} | {num(x['B0'], 2)} | {'supported' if x['supported'] else 'not supported'} | {x['reads']} | {x['N1']} | {num(x['B1'], 2)} | {pct(x['share_with_raw'])} | {pct(x['share_with_net'])} |"
               for g, x in r1bx["control"].items()]
    cols = [(q, c) for q in R2 for c in ("all", "alks")]
    md += ["", "## R2: per run, median (mean)", "",
           "Events reaching 4.49 and 4.45, beyond 4.51 and 4.55, and step seconds below -5.0; all vehicles and automated cars (alks). The stored medians of the samples are beside.", "",
           "| scenario set | arm | runs | " + " | ".join(f"{R2[q]}, {c}" for q, c in cols) + " | stored median " + " | stored median ".join(STORED_BESIDE) + " |", "|" + "---|" * (len(cols) + 3 + len(STORED_BESIDE))]
    for name in SETS:
        for g, x in res["R2"][name].items():
            md.append(f"| {name} | {g} | {x['runs']} | " + " | ".join("-" if x[f"{q}_{c}"] is None else f"{num(x[f'{q}_{c}']['median'])} ({num(x[f'{q}_{c}']['mean'], 2)})" for q, c in cols)
                      + " | " + " | ".join(num(x["stored_median"][q]) for q in STORED_BESIDE) + " |")
    md += ["", "## R3: the registered braking line's statistic on four classes of all vehicles", "",
           f"Effect in % of the opponent's median (or total), + = the training is better, with the {r16.LEVEL:.0f} % interval. {len(PRINTED)} pairs x {len(R3)} classes x {len(SETS)} scenario sets = "
           f"{len(PRINTED) * len(R3) * len(SETS)} intervals, without multiplicity control beyond that level. A class is read in its own mode: the threshold of {r16.MIN_EVENTS:g} is on the opponent's "
           "median in the class's own unit, events per run or seconds per run.", "",
           "Lower end above -5 %: yes or no (report-only; not the registered line; the registered verdicts stand).", "",
           "| scenario set | class | pair | effect | reads | lower end above -5 % | registered b451 line | b451 line, same scenarios | b451 line in the class's mode |", "|---|---|---|---|---|---|---|---|---|"]
    for name in SETS:
        if "not_read" in res["R3"][name]:
            md.append(f"| {name} | - | - | not read: {res['R3'][name]['not_read']} | - | - | - | - | - |")
            continue
        for c in R3:
            for pair, e in res["R3"][name][c].items():
                eff = f"{e['not_defined']}: totals {num(e['totals']['first'])} and {num(e['totals']['opponent'])}" if "not_defined" in e else span(e)
                md.append(f"| {name} (n = {res['R3'][name]['scenarios']}) | {c} | {pair} | {eff} | {e.get('reads', '-')} | {'-' if 'not_defined' in e else 'yes' if e['lower_end_above_-5'] else 'no'} | "
                          f"{span(e['registered_b451'])} | {span(e['b451_same_scenarios']) if 'b451_same_scenarios' in e else '-'} | {span(e['b451_in_class_mode']) if 'b451_in_class_mode' in e else '-'} |")
    return "\n".join(md + hashes(res)) + "\n"


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("r0", "read"))
    ap.add_argument("run", type=Path, nargs="?")
    ap.add_argument("--stored", type=Path, default=STORED)
    ap.add_argument("--reading", type=Path, default=READING)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if (a.mode == "read") != (a.run is not None):
        raise SystemExit("read needs RUN; r0 takes none")
    res = run_r0(a.stored, a.reading) if a.mode == "r0" else read(a.run, a.stored, a.reading)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "brake_classes.json").write_text(json.dumps(res, indent=1))
    text = markdown(res)
    (a.out / "brake_classes.md").write_text(text)
    print(text[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
