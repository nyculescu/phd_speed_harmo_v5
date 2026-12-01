"""Post hoc, audit 2026-11-26, report-only, wave 2 (HANDOFFS.md rows 32-34): the T1116 benchmark's close-following by stored road group
and follower speed, its count measures as rates with intervals, the four statements that use the exact 4.5 m/s² threshold, what wave 1's
mean-based events limits can show, and a check of one wave-1 sentence. Spec: analysis/audit1/spec_metrics.md §10, written before any
number. Nothing here simulates or uses a seed; every original reading is reproduced from its stored field before another is read.

usage:
  metrics2.py extract: compact T1116 nominal records in the audit scratch folder
  metrics2.py roads|rates|statements|events_limit|rate_moves: one results/metrics2_<step>.json each, in one process"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from analysis.audit1 import metrics as am # noqa: E402

LABEL = am.LABEL
RUNS = am.RUNS
SCRATCH = RUNS / "audit_v5b2_2026-11-26/scratch/metrics2"
OUT = am.OUT
CARRY = RUNS / "audit_v5b2_2026-11-26/scratch/carry_over"

SEEDS16 = range(*am.SEEDS["t1116"])
ROAD16 = ("4a", "3", "ramp2", "rest")
BAND16 = ("lo", "mid", "hi")
# evaluate.py's per-run defaultdict writes these on their first hit only (conflicts() and at_step at 6df3256), so an absent one is 0
FIRST_HIT16 = am.FIRST_HIT_T1116 + ("ttc3", "ttc2") + tuple(f"ttc3_r_{g}" for g in ROAD16) + tuple(f"ttc3_s_{b}" for b in BAND16)
KEEP16 = FIRST_HIT16 + (
    "ttc_net", "brake_net", "b449", "b451", "b45_net", "b7_net", "b45_step", "alks_b449", "alks_b451", "alks_b449_step",
    "alks_b451_step", "alks_b45_step", "all_delay", "vs", "dist", "N", "end_stop", "end_stop2")
GROUPS16 = {
    "all": ("ttc_net",), "4a": ("ttc3_r_4a",), "3": ("ttc3_r_3",), "ramp2": ("ttc3_r_ramp2",), "rest": ("ttc3_r_rest",),
    "4a+ramp2": ("ttc3_r_4a", "ttc3_r_ramp2"), "3+rest": ("ttc3_r_3", "ttc3_r_rest"),
    "lo": ("ttc3_s_lo",), "mid": ("ttc3_s_mid",), "hi": ("ttc3_s_hi",), "mid+hi": ("ttc3_s_mid", "ttc3_s_hi")}
# netconvert at 6df3256 builds junction-internal edges (':<node>_<i>'), and conflicts() sends every road it does not name to rest
HOLDS16 = {
    "all": "every road and junction-internal edge: both acceleration-lane ends",
    "4a": "the downstream acceleration section 4a (merge 2) with the lane end of 4a_0; not the junction-internal edges at its ends",
    "3": "road 3, the section between the merges; no acceleration-lane end",
    "ramp2": "ramp 2 (r2, rj2), which feeds the lane 4a_0; no lane end of its own; not the junction-internal edges on it",
    "rest": (
        "roads 1, 2, 4 and 5, ramp 1 (r, rj), the upstream acceleration section 3a (merge 1) with the lane end of 3a_0, and every "
        "junction-internal edge: at merge 1 (nodes m and ae), at merge 2 (nodes d and e2), on ramp 2 (node rm2) and at the other nodes"),
    "4a+ramp2": "merge 2 (4a, r2, rj2) with the lane end of 4a_0, without its junction-internal edges (nodes d, e2, rm2), which count in rest",
    "3+rest": (
        "every road other than 4a, r2 and rj2: the upstream acceleration section 3a with the lane end of 3a_0, and every junction-internal "
        "edge, those of merge 2 included"),
    "lo": "followers below 5 m/s, any road", "mid": "followers at 5 to 10 m/s, any road", "hi": "followers at 10 m/s or more, any road",
    "mid+hi": "followers at 5 m/s or more, any road"}
ARMS16 = am.OPP16 + tuple(f"{t}c{i}" for t in am.DRL16 for i in range(am.LEARNERS16))
PAIRS16 = [(t, o) for t in am.DRL16 for o in am.OPP16] + [(am.MPC16, o) for o in am.OPP16 if o != am.MPC16]
CONTROLLERS16 = tuple(o for o in am.OPP16 if o != "nc")
RATE_MEASURES = {
    "ttc_net": "TTC < 3 s", "b451": "braking harder than the limit", "ttc2": None, "brake_net": None, "b449": None, "b45_net": None,
    "b7_net": None}
EXPOSURES = ("km", "vh") # per 1,000 vehicle-km, per vehicle-hour


def need16(d: dict, k: str) -> float:
    """A stored value of a T1116 row: an absent first-hit counter is 0; a None, or any other absent key, raises."""
    if d.get(k) is not None:
        return float(d[k])
    if k not in d and k in FIRST_HIT16:
        return 0.0
    raise ValueError(f"{d.get('name')}: {k} is {'None' if k in d else 'absent and is not a first-hit counter'}")


def bind16(d: dict) -> list:
    """Why a T1116 record's road groups or speed bands are not its close-following count; empty if they are."""
    t3, net = need16(d, "ttc3"), need16(d, "ttc_net")
    bad = [] if t3 == net else [f"ttc3 {t3} is not ttc_net {net}"]
    for what, keys in (("road groups", [f"ttc3_r_{g}" for g in ROAD16]), ("speed bands", [f"ttc3_s_{b}" for b in BAND16])):
        s = sum(need16(d, k) for k in keys)
        if s != t3:
            bad.append(f"the {what} add up to {s}, ttc3 is {t3}")
    return bad


def slim16(r: dict) -> dict:
    """The fields read here from one T1116 row; a row whose groups do not bind stops the extraction."""
    d = {"name": r["name"], "seed": r["seed"], "slowdown": bool(r.get("pert_log")), "pert_log": r.get("pert_log") or []} | {k: r[k] for k in KEEP16 if k in r}
    d["absent"] = [k for k in FIRST_HIT16 if k in KEEP16 and k not in r]
    bad = bind16(d)
    if bad:
        raise RuntimeError(f"{r['name']}: {bad}")
    return d


def extract() -> Path:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    out, n, tag = SCRATCH / "t1116_nominal.jsonl", 0, '{"name": "nominal|'
    with out.open("w") as w:
        for rows, _ in am.STUDIES["t1116"]:
            with (RUNS / rows).open() as h:
                for line in h:
                    if line.startswith(tag):
                        w.write(json.dumps(slim16(json.loads(line))) + "\n")
                        n += 1
    if n != len(SEEDS16) * len(ARMS16):
        raise RuntimeError(f"{n} nominal rows, expected {len(SEEDS16) * len(ARMS16)}")
    print("t1116 nominal", n, "rows ->", out, flush=True)
    return out


def records16() -> dict:
    """arm -> seed -> record; a duplicate or a missing (arm, seed) stops the reading."""
    f = SCRATCH / "t1116_nominal.jsonl"
    if not f.is_file():
        raise SystemExit(f"{f} is missing: run `metrics2.py extract` first")
    R = {a: {} for a in ARMS16}
    for x in f.open():
        d = json.loads(x)
        _, s, a = d["name"].split("|")
        if int(s) in R[a]:
            raise SystemExit(f"duplicate row {d['name']}")
        R[a][int(s)] = d
    gaps = [a for a in ARMS16 if sorted(R[a]) != list(SEEDS16)]
    if gaps:
        raise SystemExit(f"arms without all 500 nominal scenarios: {gaps}")
    return R


def value16(d: dict, key: str) -> float:
    """A count, or a rate: '<count>/km' per 1,000 vehicle-km (1-Hz metres), '<count>/vh' per vehicle-hour (1-Hz vehicle samples)."""
    if "/" not in key:
        return sum(need16(d, k) for k in GROUPS16.get(key, (key,)))
    k, e = key.split("/")
    if e == "km":
        return am.per_kvkm(need16(d, k), need16(d, "dist"))
    if e == "vh":
        return am.per_kvs(need16(d, k), need16(d, "vs")) * 3.6 # per 1,000 vehicle-seconds x 3,600 / 1,000
    raise ValueError(key)


def matrices(R: dict, keys) -> dict:
    """arm -> key -> scenarios x learners (5 for a training, 1 for a rule or no control)."""
    one = lambda a, k: np.array([[value16(R[a][s], k)] for s in SEEDS16])
    A = {o: {k: one(o, k) for k in keys} for o in am.OPP16}
    for t in am.DRL16:
        A[t] = {k: np.concatenate([one(f"{t}c{i}", k) for i in range(am.LEARNERS16)], axis=1) for k in keys}
    return A


_G = {} # inputs of _eff and _check_a, set by the step that maps them


def draws() -> dict:
    """read16's index matrices, in the order wave 1 reproduced them: five learners first, then one."""
    rng = np.random.default_rng(am.SEED16)
    n = len(SEEDS16)
    return {"idx5": am.draw16(n, am.LEARNERS16, am.B16, rng), "idx1": am.draw16(n, 1, am.B16, rng)}


def _eff(a: tuple) -> dict:
    p, o, key, sg, totals = a
    P = _G["A"][p][key]
    return am.effect16(P, _G["A"][o][key][:, 0], sg, _G["idx5"] if P.shape[1] > 1 else _G["idx1"], totals, am.LEVEL16)


def mode_totals(o: np.ndarray) -> bool:
    """read16's rule for a count: read on totals when the opponent's median is under 20 per run."""
    return bool(float(np.median(o)) < am.MIN_EVENTS16)


def with_label(x: dict) -> dict:
    mode = "totals" if x["totals"] else "median"
    if not x["den"] > 0:
        return x | {"e": None, "lo": None, "hi": None, "label": f"not readable: opponent {mode} 0", "mode": mode}
    return x | {"label": am.sign_label(x["lo"], x["hi"]), "mode": mode}


def slowdown16(seed: int) -> tuple | None:
    """The benchmark's slowdown of a scenario, (edge, onset s, duration s), or None: the draw of disturbances.random_slowdown at
    6df3256 (lines 75-80), re-implemented without libsumo; bind_slowdown checks it against the row's own log."""
    r = np.random.default_rng(seed + 910_000)
    if r.random() < 1.0 / 3.0:
        return None
    edge = str(r.choice(("3", "4", "5")))
    r.uniform(25.0, 60.0) # the limit, drawn between edge and duration
    dur, t0 = float(r.uniform(60.0, 180.0)), float(r.uniform(400.0, 1200.0))
    return edge, t0, dur


def bind_slowdown(seed: int, log: list) -> list:
    """Why a scenario's drawn slowdown is not the one its row logged; empty if it is."""
    x = slowdown16(seed)
    if x is None:
        return [] if not log else [f"{seed}: no slowdown drawn, {log} logged"]
    _, t0, dur = x
    if len(log) != 2 or not log[0][1] or log[1][1] or abs(log[0][0] - t0) > 1.0 or abs(log[1][0] - (t0 + dur)) > 1.0:
        return [f"{seed}: slowdown drawn at {t0:.1f}-{t0 + dur:.1f} s, {log} logged"]
    return []


# HANDOFFS 32 (A1): close-following by stored road group and follower speed

def roads() -> dict:
    R = records16()
    A = matrices(R, GROUPS16)
    _G.update(A=A, **draws())
    jobs = []
    for p, o in PAIRS16:
        for g in GROUPS16:
            tot = mode_totals(A[o][g][:, 0])
            jobs.append((p, o, g, -1, tot))
            if tot:
                jobs.append((p, o, g, -1, False)) # the median form beside the reader's
    res = dict(zip([(j[0], j[1], j[2], j[4]) for j in jobs], [_eff(j) for j in jobs]))
    stored = json.loads((RUNS / "baseline_v6/reading/reading.json").read_text())["nominal"]
    out = {
        "n": len(SEEDS16), "groups": {g: {"keys": list(k), "holds": HOLDS16[g]} for g, k in GROUPS16.items()},
        "upstream_acceleration_section_in": "rest", "pairs": {}, "shares": {}}
    for p, o in PAIRS16:
        name = f"{p} vs {o}"
        am.must_match(f"T1116 {name} TTC < 3 s", res[(p, o, "all", False)], stored[name]["per"]["TTC < 3 s"], ("e", "lo", "hi"))
        per = {}
        for g in GROUPS16:
            tot = mode_totals(A[o][g][:, 0])
            P, O = A[p][g], A[o][g][:, 0]
            per[g] = {
                "reader": with_label(res[(p, o, g, tot)]), "median_form": with_label(res[(p, o, g, False)]),
                "opp_median_per_run": float(np.median(O)), "opp_mean_per_run": float(O.mean()),
                "mean_diff_per_run": float((P.mean(1) - O).mean())}
        out["pairs"][name] = per
    for a in ("nc", "lr400_16_1", "3ex1", "3ex2", "MPC-F2", "V0", "M5"):
        tot = {g: float(A[a][g].sum()) for g in GROUPS16}
        out["shares"][a] = {g: tot[g] / tot["all"] for g in GROUPS16 if g != "all"} | {"mean_per_run": tot["all"] / A[a]["all"].size}
    out["absent_counters"] = {k: sum(k in R[a][s]["absent"] for a in ARMS16 for s in SEEDS16) for k in FIRST_HIT16}
    out["by_slowdown_edge"] = by_slowdown(R, A)
    f = CARRY / "where16b.json"
    out["where16b_cross_check"] = where16b_cross(out["pairs"], json.loads(f.read_text())["effects"]) | {
        "path": str(f), "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
    r2 = lambda x: None if x is None else round(x, 2)
    rd = lambda x: [r2(x[k]) for k in ("e", "lo", "hi")] + [x["label"]]
    out["summary"] = {f"{p} vs {o}": {g: rd(out["pairs"][f"{p} vs {o}"][g]["reader"]) for g in GROUPS16} for p, o in PAIRS16}
    return out


W16B = {"all": "all", "road 3 and rest": "3+rest", "road 3": "3", "rest (holds 3a and ramp 1)": "rest", "4a and ramp 2": "4a+ramp2"}


def where16b_cross(pairs: dict, w: dict) -> dict:
    """carry_over's where16b.json holds the median-form points by group; ours must agree."""
    n = 0
    for name, v in w.items():
        for g, x in v.items():
            ours = pairs[name][W16B[g]]
            got = (ours["median_form"]["e"], ours["opp_median_per_run"], ours["mean_diff_per_run"])
            if got[0] is None or not all(am.same(a, b, 1e-6) for a, b in zip(got, (x["e"], x["opp_median"], x["mean_diff_per_run"]))):
                raise RuntimeError(f"{name} {g}: {got} here, {x} in where16b.json")
            n += 1
    return {"values_compared": n}


def by_slowdown(R: dict, A: dict) -> dict:
    """Post-spec diagnostic (points only): each road group's samples and the totals-form effect, by the edge of the scenario's slowdown."""
    bad = [x for s in SEEDS16 for a in ARMS16 for x in bind_slowdown(s, R[a][s]["pert_log"])]
    if bad:
        raise RuntimeError(f"the drawn slowdowns are not the logged ones: {bad[:3]}")
    edge = np.array([(slowdown16(s) or ("none",))[0] for s in SEEDS16])
    out = {"scenarios": {e: int((edge == e).sum()) for e in ("none", "3", "4", "5")}, "share_of_samples": {}, "totals_effect": {}}
    for a in ("nc", "lr400_16_1", "3ex1", "3ex2", "MPC-F2", "V0", "M5"):
        out["share_of_samples"][a] = {g: {e: float(A[a][g][edge == e].sum() / max(A[a][g].sum(), 1e-9)) for e in out["scenarios"]} for g in ROAD16}
    for p, o in PAIRS16:
        res = {}
        for g in ROAD16 + ("4a+ramp2", "3+rest"):
            res[g] = {}
            for e in out["scenarios"]:
                m = edge == e
                P, O = A[p][g][m], A[o][g][m][:, 0]
                res[g][e] = {
                    "effect_totals": float(-(P - O[:, None]).sum(0).mean() / O.sum() * 100.0) if O.sum() > 0 else None,
                    "opp_total_per_run": float(O.mean()), "mean_diff_per_run": float((P.mean(1) - O).mean())}
        out["totals_effect"][f"{p} vs {o}"] = res
    # does close-following on road 3 come with standing at the lane ends? rank correlation over runs, per arm
    out["road3_rank_correlation"] = {}
    for a in ("nc", "lr400_16_1", "3ex1", "3ex2", "MPC-F2", "V0", "M5"):
        names = [a] if a in am.OPP16 else [f"{a}c{i}" for i in range(am.LEARNERS16)]
        rows = [R[n][s] for n in names for s in SEEDS16]
        x = np.array([need16(d, "ttc3_r_3") for d in rows])
        out["road3_rank_correlation"][a] = {k: spearman(x, np.array([need16(d, k) for d in rows])) for k in ("end_stop2", "end_stop", "ttc3_r_4a")}
    return out


def ranks(x: np.ndarray) -> np.ndarray:
    """Ranks from 0, ties given their mean rank."""
    r = np.empty(len(x))
    r[np.argsort(x, kind="mergesort")] = np.arange(len(x))
    _, inv, cnt = np.unique(x, return_inverse=True, return_counts=True)
    return (np.bincount(inv, weights=r) / cnt)[inv]


def spearman(x: np.ndarray, y: np.ndarray) -> float | None:
    rx, ry = ranks(x), ranks(y)
    if rx.std() == 0 or ry.std() == 0:
        return None
    return float(np.corrcoef(rx, ry)[0, 1])


# HANDOFFS 33 (B2): count measures as rates with intervals

def rates() -> dict:
    R = records16()
    keys = [k for m in RATE_MEASURES for k in (m, f"{m}/km", f"{m}/vh")]
    A = matrices(R, keys)
    _G.update(A=A, **draws())
    jobs = [(p, o, k, -1, mode_totals(A[o][k.split("/")[0]][:, 0])) for p, o in PAIRS16 for k in keys]
    res = dict(zip([(j[0], j[1], j[2]) for j in jobs], [_eff(j) for j in jobs]))
    stored = json.loads((RUNS / "baseline_v6/reading/reading.json").read_text())["nominal"]
    w1 = json.loads((OUT / "metrics_t1116.json").read_text())["pairs"]
    out = {
        "n": len(SEEDS16),
        "exposure": {"km": "per 1,000 vehicle-km, 1-Hz metres (dist)", "vh": "per vehicle-hour, 1-Hz vehicle samples in the network (vs / 3,600)"},
        "mode_rule": "the count's mode: totals when the opponent's median count is under 20 per run", "pairs": {}, "changed_lines": {}}
    for p, o in PAIRS16:
        name = f"{p} vs {o}"
        for m, line in RATE_MEASURES.items():
            if line is not None:
                am.must_match(f"T1116 {name} {line}", res[(p, o, m)], stored[name]["per"][line], ("e", "lo", "hi"))
                am.must_match(
                    f"T1116 {name} {m} per vehicle-hour against wave 1's per 1,000 vehicle-seconds", res[(p, o, f"{m}/vh")],
                    w1[name]["alternatives"][f"{m}_vs"], ("e", "lo", "hi"))
                am.must_match(
                    f"T1116 {name} {m} per 1,000 vehicle-km against wave 1", res[(p, o, f"{m}/km")], w1[name]["alternatives"][f"{m}_km"],
                    ("e", "lo", "hi"))
        per = {}
        for m, line in RATE_MEASURES.items():
            per[m] = {k: with_label(res[(p, o, k)]) for k in (m, f"{m}/km", f"{m}/vh")}
            if line is not None:
                for k in per[m]:
                    per[m][k]["line_ok"] = am.line16(line, per[m][k])
                per[m]["changes"] = [k for k in per[m] if per[m][k]["line_ok"] != per[m][m]["line_ok"]]
            per[m]["label_changes"] = [k for k in (f"{m}/km", f"{m}/vh") if per[m][k]["label"] != per[m][m]["label"]]
        out["pairs"][name] = per
    out["changed_lines"] = {m: [n for n, v in out["pairs"].items() if v[m]["changes"]] for m, line in RATE_MEASURES.items() if line is not None}
    out["changed_labels"] = {m: [n for n, v in out["pairs"].items() if v[m]["label_changes"]] for m in RATE_MEASURES}
    return out


# HANDOFFS 34: the "within 1 point" sentence

def largest_moves(pairs: dict, measures=("ttc_net", "b451"), learned=am.DRL16, opps=CONTROLLERS16, w1: bool = True) -> dict:
    """Per measure and exposure, the largest |rate - count| over the learned trainings against the controllers, in points. pairs is
    metrics_t1116.json's (w1) or metrics2_rates.json's."""
    out = {}
    for m in measures:
        for e, w2 in (("km", "km"), ("vs", "vh")):
            moves = {}
            for t in learned:
                for o in opps:
                    x = pairs[f"{t} vs {o}"]
                    c, r = (x["per"][RATE_MEASURES[m]]["e"], x["alternatives"][f"{m}_{e}"]["e"]) if w1 else (x[m][m]["e"], x[m][f"{m}/{w2}"]["e"])
                    moves[f"{t} vs {o}"] = {"count": c, "rate": r, "move": r - c}
            top = max(moves, key=lambda k: abs(moves[k]["move"]))
            out[f"{m} per {'1,000 vehicle-km' if e == 'km' else 'vehicle-second (or hour)'}"] = {
                "largest": top, "move": moves[top]["move"], "moves": moves,
                "within_1_point": bool(all(abs(v["move"]) <= 1.0 for v in moves.values()))}
    return out


def rate_moves() -> dict:
    w1 = json.loads((OUT / "metrics_t1116.json").read_text())["pairs"]
    out = {
        "sentence": "audit1_metrics.md, B2: 'T1116, against the controllers: the rate effects are within 1 point of the counts'",
        "metrics_t1116": largest_moves(w1)}
    f = CARRY / "b2.json"
    b2 = json.loads(f.read_text())
    lab = {"ttc_net": "close-following", "b451": "braking beyond the limit"}
    cross = {}
    for m in ("ttc_net", "b451"):
        for t in am.DRL16:
            for o in CONTROLLERS16:
                ours, theirs = w1[f"{t} vs {o}"]["alternatives"][f"{m}_vs"]["e"], b2[f"{lab[m]}|{t} vs {o}"]["rate"]
                if not am.same(ours, theirs):
                    raise RuntimeError(f"{m} {t} vs {o}: {ours} per vehicle-second here, {theirs} in b2.json")
                cross[f"{m}|{t} vs {o}"] = ours
    out["b2_json"] = {"path": str(f), "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "same_points_within_1e-9": len(cross)}
    return out


# HANDOFFS 33 (B1): the four statements on the exact 4.5 threshold

def ratios16(R: dict, arms: dict) -> dict:
    """Plant record PR-09, PR-22, L4: once-per-second over step counts, pooled and per run, at 4.5 (all vehicles) and, for the automated
    cars, at 4.49 and 4.51."""
    out = {}
    for lab, names in arms.items():
        rows = [R[n][s] for n in names for s in SEEDS16]
        res = {}
        for one, step in (("b45_net", "b45_step"), ("alks_b449", "alks_b449_step"), ("alks_b451", "alks_b451_step")):
            a = np.array([need16(d, one) for d in rows])
            b = np.array([need16(d, step) for d in rows])
            ok = b > 0
            if not ok.any():
                raise ValueError(f"{lab}: no run has a {step} count, so {one}/{step} is not defined")
            per = a[ok] / b[ok]
            res[f"{one}/{step}"] = {
                "pooled": float(a.sum() / b.sum()), "median_per_run": float(np.median(per)), "min_per_run": float(per.min()),
                "max_per_run": float(per.max()), "runs": len(rows), "runs_with_step_count": int(ok.sum()),
                "pooled_within_7_percent": bool(abs(1.0 - a.sum() / b.sum()) <= 0.07)}
        out[lab] = res
    return out


def cf_statement() -> dict:
    """app_b_studies.qmd:117 and paper 2 index.qmd:80, from wave 1's metrics_cf.json: braking_shown at 4.49, 4.51 and 4.55."""
    cf = json.loads((OUT / "metrics_cf.json").read_text())["braking_shown"]
    names = {
        "ev_reach45": "events reaching 4.49", "ev_beyond45": "events beyond 4.51", f"ev_beyond45@{am.TOL_WIDE:g}": "events beyond 4.55",
        f"ev_reach45@{am.TOL_WIDE:g}": "events reaching 4.45", "s_reach45": "seconds reaching 4.49", "s_beyond45": "seconds beyond 4.51",
        f"s_beyond45@{am.TOL_WIDE:g}": "seconds beyond 4.55", "t_lt40": "steps below -4.0", "t_lt50": "steps below -5.0"}
    out = {"stored": {"field": cf["stored_field"], "shown": cf["stored"], "not_above_0": [a for a, v in cf["lower_bounds"].items() if v <= 0]}, "classes": {}}
    for k, lab in names.items():
        x = cf["stand_ins"][k]
        nulls_ok = all(v["ok"] for v in x["nulls"].values()) if "nulls" in x else None
        expect = x["all_lower_bounds_above_0"] and nulls_ok is not False
        if x["shown"] != expect or x["all_lower_bounds_above_0"] != all(v > 0 for v in x["lower_bounds"].values()):
            raise RuntimeError(f"metrics_cf.json {k}: shown {x['shown']} does not follow from its bounds and nulls")
        out["classes"][lab] = {
            "key": k, "shown": x["shown"], "not_above_0": x["not_above_0"], "smallest_lower_bound": min(x["lower_bounds"].values()),
            "nulls_pass": nulls_ok, "changes": x["shown"] != cf["stored"]}
    return out


def merge2(d: dict) -> dict:
    """The eight merge-2 stand-ins of one compact C1-checks record: events whose peak lies on 4a or ramp 2, and their seconds, reaching
    and beyond the cap at TOL and TOL_WIDE. At TOL the event counts must equal the record's side.merge2."""
    road = d["side"]["road"]
    v = [sum(road.get(g, [0] * len(am.ROAD_VARIANTS))[j] for g in ("4a", "ramp2")) for j in range(len(am.ROAD_VARIANTS))]
    if [int(x) for x in v[:2]] != list(d["side"]["merge2"]):
        raise RuntimeError(f"{d['name']} {d['seed']}: 4a and ramp 2 hold {v[:2]} events by road group, {d['side']['merge2']} in side.merge2")
    return {f"m2:{k}": float(x) for k, x in zip(am.ROAD_VARIANTS, v)}


def _check_a(k: str | None) -> dict:
    T, F = _G["T"], _G["F"]
    if k is not None:
        T = {ka: {s: v | {"b45_merge2": F[ka][s][k]} for s, v in A.items()} for ka, A in T.items()}
    return _G["rc"].check_a(T, _G["seeds"])


def summary_a(a: dict) -> dict:
    tests = {t: (v if isinstance(v, str) else {"pt": v["pt"], "ci": list(v["ci"]), "sensitive": v["sensitive"]}) for t, v in a["tests"].items()}
    sens = [v for v in tests.values() if isinstance(v, dict) and v["sensitive"]]
    read = [v for v in tests.values() if isinstance(v, dict)]
    return {
        "label": a["label"], "null_rate": a.get("label_null_rate"), "n_tests": a.get("n_tests"), "tests": tests,
        "sensitive_of_read": [len(sens), len(read)], "not_readable": [t for t, v in tests.items() if isinstance(v, str)],
        "sensitive_falls_pct": [round(-max(v["pt"] for v in sens), 1), round(-min(v["pt"] for v in sens), 1)] if sens else None}


def c1_statement() -> dict:
    """app_a_plant_record.qmd:305: C1 checks (a) with b45_merge2 replaced by the merge-2 stand-ins."""
    rc, _, _ = am.readers()
    rows = am.RUNS / am.STUDIES["c1_checks"][0][0]
    seeds = list(range(*am.SEEDS["c1_checks"]))
    stored = json.loads((am.RUNS / "c1_remote/c1_checks/checks.json").read_text())["a"]
    F = {}
    for d in am.records("c1_checks"):
        F.setdefault(am.key_of("c1_checks", d), {})[d["seed"]] = merge2(d)
    keys = [f"m2:{k}" for k in am.ROAD_VARIANTS]
    _G.update(rc=rc, seeds=seeds, T=rc.load([rows]), F=F)
    a0, *res = [_check_a(k) for k in [None, *keys]]
    for k, x in stored["tests"].items():
        y = a0["tests"][k]
        if isinstance(x, dict):
            am.must_match(f"C1 checks {k}", {"pt": y["pt"], "lo": y["ci"][0], "hi": y["ci"][1]}, {"pt": x["pt"], "lo": x["ci"][0], "hi": x["ci"][1]}, ("pt", "lo", "hi"))
    if a0["label"] != stored["label"] or not am.same(a0["label_null_rate"], stored["label_null_rate"]):
        raise RuntimeError("C1 checks (a): the stored label or its null rate is not reproduced")
    out = {"statement": "app_a_plant_record.qmd:305: 'fell by about 35 to 98 % ... in 8 of 8 tests'", "stored": summary_a(a0)}
    lim = {
        "ev_reach45": "events reaching 4.49", "ev_beyond45": "events beyond 4.51", f"ev_reach45@{am.TOL_WIDE:g}": "events reaching 4.45",
        f"ev_beyond45@{am.TOL_WIDE:g}": "events beyond 4.55", "s_reach45": "seconds reaching 4.49", "s_beyond45": "seconds beyond 4.51",
        f"s_reach45@{am.TOL_WIDE:g}": "seconds reaching 4.45", f"s_beyond45@{am.TOL_WIDE:g}": "seconds beyond 4.55"}
    w1 = json.loads((OUT / "metrics_c1_checks.json").read_text())
    for k, a in zip(keys, res):
        s = summary_a(a)
        s["label_changes"] = s["label"] != out["stored"]["label"]
        out[lim[k[3:]]] = s
    # the two TOL event stand-ins equal wave 1's, which read side.merge2
    for k, w in (("ev_reach45", "ev_reach45_m2"), ("ev_beyond45", "ev_beyond45_m2")):
        for t, v in w1[w]["tests"].items():
            got = out[lim[k]]["tests"][t]
            if isinstance(v, str) != isinstance(got, str) or (isinstance(v, dict) and not am.same(v["pt"], got["pt"])):
                raise RuntimeError(f"C1 checks {t} on {k}: not wave 1's {w}")
    return out


def form_gaps(R: dict, keys=("b45_net", "b449", "b451", "all_delay", "ttc_net")) -> dict:
    """ch03_method.qmd:200: the registered form (median over all scenario-learner pairs) minus the mean-of-five form (T1107's read.py:
    the per-scenario mean over the five learners, then the median of the paired differences), points in % of the opponent's median."""
    A = matrices(R, keys)
    out = {}
    for t in am.DRL16:
        for o in CONTROLLERS16:
            res = {}
            for k in keys:
                P, O = A[t][k], A[o][k][:, 0]
                den = float(np.median(O))
                reg = -float(np.median(P - O[:, None])) / den * 100.0
                mean5 = -float(np.median(P.mean(1) - O)) / den * 100.0
                res[k] = {"registered": reg, "mean_of_five": mean5, "gap": reg - mean5, "opp_median": den}
            out[f"{t} vs {o}"] = res
    return out


def statements() -> dict:
    R = records16()
    learners = lambda t: [f"{t}c{i}" for i in range(am.LEARNERS16)]
    arms = {a: [a] for a in am.OPP16} | {t: learners(t) for t in am.DRL16}
    gaps = form_gaps(R)
    c4 = json.loads((CARRY / "c4.json").read_text())
    out = {
        "plant_record": {
            "statement": (
                "PR-09 (app_a_plant_record.qmd:132), PR-22 (:145), :248, L4 (:393): 'the one-second and step counts over all vehicles "
                "agree within 7 % at 4.5 m/s²'"),
            "not_stored": "no all-vehicle step count at 4.49 or 4.51; only the automated cars have both rates there",
            "arms": ratios16(R, arms)},
        "cf": cf_statement(),
        "c1_checks": c1_statement(),
        "statistic_change": {
            "statement": "ch03_method.qmd:200: 'about 5 % on braking beyond 4.5 m/s² in the rows where it was found' (V612, T1107 rows)",
            "t1107_rows": "carry no b449, b451 or event peaks: not re-readable at 4.49 or 4.51 (needs a simulation)",
            "t1116_nominal": gaps,
            "c4_json": {"path": str(CARRY / "c4.json"), "sha256": hashlib.sha256((CARRY / "c4.json").read_bytes()).hexdigest()}}}
    out["statistic_change"]["c4_cross_check"] = c4_cross(gaps, c4)
    return out


C4_NAMES = {"ttc_net": "TTC < 3 s", "b451": "braking harder than the limit", "all_delay": "delay"}


def c4_cross(gaps: dict, c4: dict) -> dict:
    """carry_over's c4.json holds the registered and the mean-of-five forms of three of these measures; ours must agree within 1e-9."""
    n = 0
    for name, v in gaps.items():
        for k, m in C4_NAMES.items():
            x = c4["effects"][f"{name}|{m}"]
            if x["totals"]:
                continue # read16 read this pair on totals; the median form here is not that reading
            for ours, theirs in ((v[k]["registered"], x["read16"]), (v[k]["mean_of_five"], x["mean_of_5"])):
                if not am.same(ours, theirs):
                    raise RuntimeError(f"{name} {m}: {ours} here, {theirs} in c4.json")
                n += 1
    return {"values_compared": n}


# HANDOFFS 33 (C2): wave 1's mean-based events limits, and what each can show

C2_STUDIES = ("conf3", "conf3b", "round1", "round2", "s6")
C2_REGISTERED = ("conf3", "conf3b", "round1", "round2") # the studies whose verdicts read the limit; S6's events are report-only
C2_VARIANTS = {"C2a": "C2a means", "C2b": "C2b upper bound"}
C2A_CLAUSE = 5.0 # infer.py events_limit "a": or mean(P - O) <= 5 per run


def tuned_diffs(a, b, path: tuple = ()) -> dict:
    """Every 'tuned' or 'T2_tuned' count (policies that clear the reading against every counting rule) that differs between the
    registered numbers a and a variant's numbers b, by its path."""
    out = {}
    if isinstance(a, dict):
        for k, v in a.items():
            if k in ("tuned", "T2_tuned"):
                if v != b[k]:
                    out[".".join(path + (k,))] = [v, b[k]]
            else:
                out |= tuned_diffs(v, b[k], path + (k,))
    return out


def verdict_changes(sens: dict, variant: str) -> dict | None:
    """The verdict fields and tuned counts that one variant of wave 1's sensitivity table changes; None if the table has no such variant."""
    if variant not in sens["variants"]:
        return None
    reg, var = sens["registered"], sens["variants"][variant]
    if sorted(var["changed"]) != sorted(sens["changed_under"].get(variant, [])):
        raise RuntimeError(f"{variant}: changed {var['changed']}, changed_under {sens['changed_under'].get(variant)}")
    return {"fields": {k: [reg["verdict"][k], var["verdict"][k]] for k in var["changed"]}, "tuned_counts": tuned_diffs(reg["numbers"], var["numbers"])}


def by_cell(rows: list) -> dict:
    """Per cell (the first word of a row's pair): applications, C2b fails, and those of them with a mean excess at or under 0."""
    out = {}
    for r in rows:
        x = out.setdefault(r["pair"].split()[0], {"applications": 0, "b_fail": 0, "b_fail_with_mean_diff_at_or_under_0": 0})
        x["applications"] += 1
        x["b_fail"] += int(not r["b"])
        x["b_fail_with_mean_diff_at_or_under_0"] += int(not r["b"] and r["mean_diff"] <= 0)
    return out


def events_limit() -> dict:
    out = {
        "source": "analysis/audit1/infer.py events_audit and sensitivity (wave 1); read here, not recomputed",
        "forms": {
            "registered": "median(d) >= -5 % or median(P - O) <= 5 per run; can fail only if median(P) > 5",
            "C2a": (
                "the same on means: -mean(P - O) / mean(O) >= -5 % or mean(P - O) <= 5 per run; can fail only if mean(P) > 5, which needs "
                "a run with more than 5 events"),
            "C2b": (
                "one-sided 95 % bootstrap upper bound of mean(P - O) at most 0.10 events per run; tolerance borrowed from Plan B, where it was "
                "set for 240 seeds, and not registered for conf3, conf3b or rounds 1 and 2")},
        "studies": {}}
    for st in C2_STUDIES:
        f = OUT / f"infer_{st}.json"
        j = json.loads(f.read_text())
        c = j["C2_events"]
        rows = c["rows"]
        tally = {
            "applications": len(rows), "could_fail": sum(r["could_fail"] for r in rows), "reg_fail": sum(not r["reg"] for r in rows),
            "a_fail": sum(not r["a"] for r in rows), "b_fail": sum(not r["b"] for r in rows),
            "b_fail_with_mean_diff_at_or_under_0": sum(not r["b"] and r["mean_diff"] <= 0 for r in rows)}
        bad = [k for k, v in tally.items() if v != c[k]]
        if bad:
            raise RuntimeError(f"{f.name}: totals {bad} disagree with its rows")
        sp, so = np.array([r["share_nonzero_P"] for r in rows]), np.array([r["share_nonzero_O"] for r in rows])
        changes = {k: verdict_changes(j["sensitivity"], v) for k, v in C2_VARIANTS.items()}
        out["studies"][st] = tally | {
            "n_seeds": c["n_seeds"], "share_nonzero_policy": [float(sp.min()), float(np.median(sp)), float(sp.max())],
            "share_nonzero_opponent": [float(so.min()), float(np.median(so)), float(so.max())],
            "applications_with_policy_median_0": float(np.mean([r["median_P"] == 0 for r in rows])),
            "largest_mean_excess": float(max(r["mean_diff"] for r in rows)), "largest_ub95": float(max(r["mean_diff_ub95"] for r in rows)),
            "applications_with_mean_excess_above_0": sum(r["mean_diff"] > 0 for r in rows),
            "largest_count_in_a_run": float(max(r["max_P"] for r in rows)),
            "a_could_fail_at_most": sum(r["max_P"] > C2A_CLAUSE for r in rows),
            "verdict_changes": changes if any(v is not None for v in changes.values()) else "no C2 variant in its sensitivity table",
            "by_cell": by_cell(rows) if st in C2_REGISTERED else None,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
    S = [out["studies"][s] for s in C2_REGISTERED]
    out["registered_studies"] = {"studies": list(C2_REGISTERED)} | {
        k: sum(x[k] for x in S) for k in (
            "applications", "could_fail", "reg_fail", "a_could_fail_at_most", "a_fail", "b_fail", "b_fail_with_mean_diff_at_or_under_0",
            "applications_with_mean_excess_above_0")} | {
        "largest_count_in_a_run": max(x["largest_count_in_a_run"] for x in S),
        "share_nonzero_policy": [min(x["share_nonzero_policy"][0] for x in S), max(x["share_nonzero_policy"][2] for x in S)],
        "largest_mean_excess": max(x["largest_mean_excess"] for x in S), "largest_ub95": max(x["largest_ub95"] for x in S),
        "verdicts_changed_under": {k: {s: x["verdict_changes"][k]["fields"] for s, x in zip(C2_REGISTERED, S) if x["verdict_changes"][k]["fields"]} for k in C2_VARIANTS}}
    return out


def write(step: str, res: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / f"metrics2_{step}.json"
    used = ("analysis/audit1/metrics2.py", "analysis/audit1/metrics.py", "analysis/c1/read_c1.py", "analysis/planb/read6.py")
    code = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in used}
    f.write_text(json.dumps({"label": LABEL, "runs_root": str(RUNS), "code_sha256": code} | res, indent=1, default=float) + "\n")
    print("wrote", f, f"{f.stat().st_size / 1e3:.0f} kB", flush=True)


STEPS = {"roads": roads, "rates": rates, "statements": statements, "events_limit": events_limit, "rate_moves": rate_moves}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("extract", *STEPS))
    x = ap.parse_args(argv)
    if x.step == "extract":
        extract()
    else:
        write(x.step, STEPS[x.step]())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
