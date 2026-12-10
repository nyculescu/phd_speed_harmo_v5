"""Post hoc, audit 2026-11-26, wave 2 (spec_infer.md section 6): the D9 rule beside conf3's readings, the counting filter at round 2's
validation stage, the label-swap null with one sign per seed and the two-way intervals of the lane-length study, and the benchmark's
effects in six forms with intervals. Report-only; no registered verdict is replaced. Estimators come from infer.py; no registered
reader is imported.

usage: infer2.py PART [--out DIR] [--workers N]
  PART: d9 | d4val | vv | c4 | all"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from audit1 import infer as I # noqa: E402

RESULTS = HERE / "results"
LABEL = I.LABEL


# 6.2 the D9 rule beside conf3's readings

def d9_variants() -> dict:
    return {"registered": I.REG} | I.variant_set(c2=True, d4=("none", "tune"))


def d9_pick(r: dict) -> dict:
    return {"tuned": r["tuned"], "tuned_won": r["tuned_won"], "counts": r["counts"], "copy_counts": r["copy_counts"],
            "share_closed": r["adaptation"]["share_closed"]}


def d9_cell(X: dict, cell: str, o: dict, v: I.Var, ctx: dict | None) -> dict:
    old, new = I.cell3(X, cell, o, v, ctx), I.cell3(X, cell, o, v, ctx, rule="current")
    return {"07cb891": d9_pick(old), "current": d9_pick(new), "fields_differ": I.differs(old, new, I.CELL3_FIELDS)}


def run_d9() -> dict:
    X3, o = I.load_conf3()
    ctx = I.tune_ctx(o)
    res = {"part": "d9", "label": LABEL, "studies": {}}
    for study, X in (("conf3", X3), ("conf3b", I.load_conf3b())):
        stored = I.stored_conf3() if study == "conf3" else I.stored_conf3b()
        wave1 = json.loads((RESULTS / f"infer_{study}.json").read_text())["sensitivity"]
        cells = [c for c in I.PRIMARY if (f"{c}|d0", I.Q) in X]
        step0 = {c: {"07cb891": I.differs(I.cell3(X, c, o), stored[c], I.CELL3_FIELDS),
                     "current": I.differs(I.cell3(X, c, o, rule="current"), stored[c], I.CELL3_FIELDS)} for c in cells}
        out = {"reproduction": {"differs": {c: x["07cb891"] for c, x in step0.items()}, "ok": not any(x["07cb891"] for x in step0.values()),
                                "current_rule_differs_from_stored": {c: x["current"] for c, x in step0.items()}}, "variants": {}}
        for label, v in d9_variants().items():
            r = {c: d9_cell(X, c, o, v, ctx) for c in cells}
            vd = {rule: {f"{c}.tuned_won": r[c][rule]["tuned_won"] for c in cells} for rule in ("07cb891", "current")}
            w1 = wave1["registered"] if label == "registered" else wave1["variants"][label]
            out["variants"][label] = {"cells": r, "verdict_changed_by_rule": sorted(k for k in vd["07cb891"] if vd["07cb891"][k] != vd["current"][k]),
                                      "07cb891_equals_wave1": vd["07cb891"] == {k: w1["verdict"][k] for k in vd["07cb891"]}}
        out["changed_by_rule_under"] = {k: x["verdict_changed_by_rule"] for k, x in out["variants"].items() if x["verdict_changed_by_rule"]}
        if study == "conf3b":
            P = I.table([I.RUNS / "conf3b" / "eval_x2.jsonl", I.RUNS / "conf3" / "eval_primary.jsonl"], I.KEYS3, 40, keep=lambda r: r["name"].startswith("X2|"))
            out["pooled_40_report_only"] = d9_cell(P, "X2", o, I.REG, None)
        res["studies"][study] = out
    res["reproduction"] = {"ok": all(x["reproduction"]["ok"] for x in res["studies"].values())}
    return res


# 6.3 the counting filter at round 2's validation stage

D4VAL = {"D4 none": I.Var(counting="none"), "D4 tune": I.Var(counting="tune"), "D4 tune+3e": I.Var(counting="tune+3e")}


def validation_summary(val: dict) -> dict:
    return {k: {"count": r["count"], "count_by_cell": {c: x["tuned"] for c, x in r["cells"].items()}, "advances": r["advances"], "score": r["score"]}
            for k, r in val["results"].items()}


def counting_sets(X: dict, o2: dict, v: I.Var, ctx: dict | None) -> dict:
    out = {}
    for c in I.PRIMARY:
        A = lambda name, c=c: X[(f"{c}|{name}", I.Q)]
        out[c] = I.counting3(list(dict.fromkeys(["p333", *o2["cells"][c]["forms"].values()])), A, c, v, ctx)
    return out


def run_d4val() -> dict:
    D = I.load_round2()
    sv = json.loads((I.R2 / "val" / "validation.json").read_text())
    killed = sv["importance"]["killed"]
    ctx = I.val_ctx(D, I.tune_ctx(D["o"]))
    reg = json.loads(json.dumps(I.validation2(D["val"], D["o2"], killed)))
    diff = I.differs(reg, sv, ("chosen", "finalists")) + [f"results.{k}" for k in I.ORDER2 if not I.close(reg["results"][k], sv["results"][k])]
    res = {"part": "d4val", "label": LABEL, "seeds": [D["val"]["_seeds"][0], D["val"]["_seeds"][-1]], "reproduction": {"differs": diff, "ok": not diff}}
    if diff:
        return res
    reg_test = I.read_round2(D, sv)["verdict"]
    wave1 = json.loads((RESULTS / "infer_round2.json").read_text())["sensitivity"]
    res["registered"] = {"counting_sets": counting_sets(D["val"], D["o2"], I.REG, None), "candidates": validation_summary(reg), "finalists": reg["finalists"]}
    res["variants"] = {}
    for label, v in D4VAL.items():
        val = json.loads(json.dumps(I.validation2(D["val"], D["o2"], killed, v, ctx)))
        fin = val["finalists"]
        test = I.read_round2(D, sv | {"finalists": fin}, v, ctx)["verdict"]
        res["variants"][label] = {"counting_sets": counting_sets(D["val"], D["o2"], v, ctx), "candidates": validation_summary(val), "finalists": fin,
                                  "finalists_changed": fin != reg["finalists"], "finalist_set_changed": set(fin) != set(reg["finalists"]),
                                  "test_verdict_both_stages": test, "changed": sorted(k for k in reg_test if test.get(k) != reg_test[k]),
                                  "equals_wave1_test_stage_variant": test == wave1["variants"][label]["verdict"]}
    res["registered_test_verdict"] = reg_test
    return res


# 6.4 and 6.5 the lane-length study

VV_DIR = I.RUNS / "vv_remote" / "vv_screen"
VV_RULES, VV_REFS = ("lr400_16_1", "grid_lr400_13_1"), ("p333", "nc")
VV_KEYS = ("ttc_net", "vv_ttc3_main", "vv_m_time", "end_stop", "end_stop2")
VV_B, VV_SEED = 20_000, 20261108
P9875 = (0.625, 99.375)
VV_BAR, VV_BAR_W = 0.019, 0.0094
VV_SWAPS, VV_NB, VV_RE_SWAPS, VV_NB_W = 2000, 1000, 20000, 4000
VV_NULL_SEEDS = {"replication": 20261300, "main_lane": 20261320, "holds_600": 20261340, "worse_600": 20261360}
VV_MARGIN, VV_CUT_BAR = 3.0, 0.80
VV_PRINTED = {"source": "paper_2 index.qmd:93-95; thesis ch08_disturbed_plants.qmd:195-225",
              "replication": {"lr400_16_1": {"pt": 16.0, "lo": 12.2}, "grid_lr400_13_1": {"pt": 21.7, "lo": 16.2}},
              "worse_600": {"lr400_16_1": {"pt": -21.0, "lo": -29.0, "hi": -11.4}},
              "holds_600": {"grid_lr400_13_1": {"pt": -6.6, "lo": -15.4, "hi": 3.0}},
              "change": {"lr400_16_1": {"pt": -37.0, "lo": -44.4, "hi": -28.9}, "grid_lr400_13_1": {"pt": -28.3, "lo": -36.2, "hi": -19.1}},
              "v2": {"lr400_16_1": {"pt": 0.23, "lo": -0.41, "hi": 0.60}, "grid_lr400_13_1": {"pt": -0.05, "lo": -0.56, "hi": 0.47}}}


def load_vv(path: Path = VV_DIR) -> dict:
    """cell -> arm -> key -> values over the read seeds, as read_vv.derive reads them; a None stops the reading."""
    lo, hi = json.loads((path / "jobs.json").read_text())["seed_range"]
    drops = sorted({s for x in json.loads((path / "drops.json").read_text()).values() for s in x})
    seeds = [s for s in range(lo, hi + 1) if s not in set(drops)]
    T = {}
    for r in I.read_jsonl(path / "s6_rows.jsonl"):
        A = T.setdefault(tuple(r["name"].split("|", 1)), {})
        if r["seed"] in A:
            raise ValueError(f"duplicate row {r['name']} {r['seed']}")
        x = [r["ttc_net"], *(r.get(k, 0.0) for k in VV_KEYS[1:])]
        if None in x:
            raise ValueError(f"{r['name']} {r['seed']}: a None among {VV_KEYS}")
        A[r["seed"]] = [float(y) for y in x]
    out = {"_seeds": seeds, "_drops": drops}
    for c in ("L300", "L600"):
        out[c] = {}
        for a in (*I.V3W, *VV_RULES, *VV_REFS):
            A = T.get((c, a), {})
            miss = [s for s in seeds if s not in A]
            if miss:
                raise ValueError(f"{c}|{a}: {len(miss)} of the {len(seeds)} seeds missing, e.g. {miss[:3]}")
            M = np.array([A[s] for s in seeds])
            out[c][a] = {k: M[:, j] for j, k in enumerate(VV_KEYS)}
    return out


def summ(pt: float, b: np.ndarray, pct: tuple) -> dict:
    lo, hi = I.ci(b, pct)
    lo95, hi95 = I.ci(b, I.L95)
    return {"pt": pt, "lo": lo, "hi": hi, "lo95": lo95, "hi95": hi95, "se": float(np.std(b))}


def vv_edges(V: dict, bt: I.Boot, two_way: bool) -> dict:
    """Every edge the readings use: (cell, key, rule) -> (point, draws)."""
    v = I.Var(two_way=two_way)
    return {(c, k, r): I.moe(I.learner_d(V[c], r, k), bt, v) for c, k in (("L300", "ttc_net"), ("L300", "vv_ttc3_main"), ("L300", "vv_m_time"), ("L600", "ttc_net"))
            for r in VV_RULES}


def cut_draws(V: dict, bt: I.Boot, arm: str, k: str, two_way: bool) -> tuple:
    """VV-D12's cut 1 - median(600 m) / median(300 m) and its draws; the policy's series is the mean of its (drawn) learners."""
    if arm != "v3w":
        x3, x6 = V["L300"][arm][k], V["L600"][arm][k]
        return 1.0 - float(np.median(x6)) / max(float(np.median(x3)), 1e-9), 1.0 - bt.median(x6) / np.maximum(bt.median(x3), 1e-9)
    L3, L6 = (np.array([V[c][w][k] for w in I.V3W]) for c in ("L300", "L600"))
    x3, x6 = L3.mean(0), L6.mean(0)
    pt = 1.0 - float(np.median(x6)) / max(float(np.median(x3)), 1e-9)
    if not two_way:
        return pt, 1.0 - bt.median(x6) / np.maximum(bt.median(x3), 1e-9)
    W = I.learner_draws(len(I.V3W), bt.b, bt.seed)
    out = np.empty(bt.b)
    for s, idx in bt.chunks():
        m3, m6 = (np.median(np.take_along_axis(W[s] @ L, idx, 1), axis=1) for L in (L3, L6))
        out[s] = 1.0 - m6 / np.maximum(m3, 1e-9)
    return pt, out


def vv_read(V: dict, bt: I.Boot, two_way: bool, nulls: dict) -> dict:
    """read_vv.v3's deciding readings with the given intervals and nulls (name -> {rate, swaps, ok, ...}; absent = not computed)."""
    E = vv_edges(V, bt, two_way)
    out = {}
    for name, (c, k, pct) in {"replication": ("L300", "ttc_net", I.L975), "main_lane": ("L300", "vv_ttc3_main", I.L975),
                              "holds_600": ("L600", "ttc_net", I.L975), "worse_600": ("L600", "ttc_net", P9875)}.items():
        x = {}
        for r in VV_RULES:
            x[r] = summ(*E[(c, k, r)], pct)
            clears = x[r]["hi"] < 0 if name == "worse_600" else x[r]["lo"] > 0
            if clears:
                x[r]["null"] = nulls.get(f"{name} {r}", "needed, not computed")
        if name == "worse_600":
            x["worse"] = [r for r in VV_RULES if x[r]["hi"] < 0 and isinstance(x[r].get("null"), dict) and x[r]["null"]["ok"]]
        else:
            x["shown"] = all(x[r]["lo"] > 0 and isinstance(x[r].get("null"), dict) and x[r]["null"]["ok"] for r in VV_RULES)
        out[name] = x
    out["v2"] = {}
    for r in VV_RULES:
        (pa, ba), (pb, bb) = E[("L300", "vv_m_time", r)], E[("L300", "ttc_net", r)]
        d = summ(pa - pb, ba - bb, I.L95)
        out["v2"][r] = {"edge_01s": summ(pa, ba, I.L975), "edge_1hz": summ(pb, bb, I.L975), "diff": d, "within": -VV_MARGIN < d["lo"] and d["hi"] < VV_MARGIN}
    out["v2"]["outcome"] = "MET" if all(out["v2"][r]["within"] for r in VV_RULES) else "LIMIT"
    out["change"] = {}
    for r in VV_RULES:
        (pa, ba), (pb, bb) = E[("L600", "ttc_net", r)], E[("L300", "ttc_net", r)]
        out["change"][r] = summ(pa - pb, ba - bb, I.L95)
        out["change"][r]["depends"] = out["change"][r]["lo"] > 0 or out["change"][r]["hi"] < 0
    out["cut"] = {}
    for m, k in (("merge1", "end_stop"), ("merge2", "end_stop2")):
        out["cut"][m] = {}
        for arm in ("v3w", *VV_RULES, *VV_REFS):
            pt, b = cut_draws(V, bt, arm, k, two_way)
            out["cut"][m][arm] = {"cut": pt, "lo95": float(np.percentile(b, 2.5)), "se": float(np.std(b))}
        out["cut"][m]["removed"] = all(out["cut"][m][a]["lo95"] >= VV_CUT_BAR for a in ("v3w", *VV_RULES, "nc"))
    rep, main = out["replication"], out["main_lane"]
    out["verdict"] = {"V3a replication": "REPLICATED" if rep["shown"] else "NOT REPLICATED",
                      "V3a main lane": "also shown on main-lane samples" if main["shown"] else "not shown on main-lane samples alone",
                      "V3b": "WORSE" if out["worse_600"]["worse"] else "HOLDS" if out["holds_600"]["shown"] else "NOT SHOWN",
                      "V2": out["v2"]["outcome"], **{f"change depends {r}": out["change"][r]["depends"] for r in VV_RULES},
                      **{f"cut removed {m}": out["cut"][m]["removed"] for m in ("merge1", "merge2")}}
    return out


def vv_null_job(a: tuple) -> dict:
    """One registered null of read_vv (the 1.9 % null with its one re-estimate, or WORSE's 0.94 % null), in either flip mode."""
    name, Dl, seed, per_seed, worse = a
    if worse:
        rate = I.null_rate_cf(Dl, seed, per_seed, VV_RE_SWAPS, VV_NB_W, P9875)
        return {"name": name, "per_seed": per_seed, "seed": seed, "rate": rate, "swaps": VV_RE_SWAPS, "ok": rate <= VV_BAR_W,
                "mc_se": float(np.sqrt(rate * (1 - rate) / (2 * VV_RE_SWAPS)))}
    rate = I.null_rate_cf(Dl, seed, per_seed, VV_SWAPS, VV_NB, I.L975)
    out = {"name": name, "per_seed": per_seed, "seed": seed, "rate": rate, "swaps": VV_SWAPS, "mc_se": float(np.sqrt(rate * (1 - rate) / (2 * VV_SWAPS)))}
    if rate > VV_BAR:
        out["re_rate"] = rate = I.null_rate_cf(Dl, seed + 7_919, per_seed, VV_RE_SWAPS, VV_NB, I.L975)
    out["ok"] = rate <= VV_BAR
    return out


def vv_null_jobs(V: dict, reading: dict, per_seed: bool) -> list:
    """The nulls the registered rule computes on a reading: where a bound clears."""
    cell_key = {"replication": ("L300", "ttc_net"), "main_lane": ("L300", "vv_ttc3_main"), "holds_600": ("L600", "ttc_net"), "worse_600": ("L600", "ttc_net")}
    jobs = []
    for name, (c, k) in cell_key.items():
        for i, r in enumerate(VV_RULES):
            if "null" in reading[name][r]:
                jobs.append((f"{name} {r}", I.learner_d(V[c], r, k), VV_NULL_SEEDS[name] + 2 * i, per_seed, name == "worse_600"))
    return jobs


def stored_view(x: dict) -> dict:
    """The fields of read_vv.v3's output that vv_read recomputes, in its layout."""
    v3a, v3b = x["v3a"], x["v3b"]
    keep = lambda d: {r: d[r] for r in VV_RULES} | {k: d[k] for k in ("shown", "worse") if k in d}
    return {"replication": keep(v3a["replication"]), "main_lane": keep(v3a["main_lane"]), "holds_600": keep(v3b["holds"]), "worse_600": keep(v3b["worse"]),
            "v2": {r: x["v2"][r] for r in VV_RULES} | {"outcome": x["v2"]["outcome"]}, "change": v3b["change"],
            "cut": {m: {a: {f: v3b["cut"][m][a][f] for f in ("cut", "lo95")} for a in ("v3w", *VV_RULES, *VV_REFS)} | {"removed": v3b["cut"][m]["removed"]}
                    for m in ("merge1", "merge2")},
            "verdict": {"V3a replication": v3a["replication"]["reading"], "V3a main lane": v3a["main_lane"]["reading"], "V3b": v3b["reading"], "V2": x["v2"]["outcome"],
                        **{f"change depends {r}": v3b["change"][r]["depends"] for r in VV_RULES},
                        **{f"cut removed {m}": v3b["cut"][m]["removed"] for m in ("merge1", "merge2")}}}


def comparable(mine: dict) -> dict:
    """mine without the fields read_vv.v3 does not store (the cut's SE, the nulls' bookkeeping)."""
    out = json.loads(json.dumps(mine))
    for m in ("merge1", "merge2"):
        for a in ("v3w", *VV_RULES, *VV_REFS):
            out["cut"][m][a].pop("se")
    for name in ("replication", "main_lane", "holds_600", "worse_600"):
        for r in VV_RULES:
            n = out[name][r].get("null")
            if isinstance(n, dict):
                out[name][r]["null"] = {k: n[k] for k in ("rate", "swaps", "re_rate", "ok") if k in n}
    return out


def run_vv(workers: int = 2) -> dict:
    V = load_vv()
    stored = json.loads((VV_DIR / "v3.json").read_text())
    n = len(V["_seeds"])
    bt = I.Boot(n, VV_B, VV_SEED)
    res = {"part": "vv", "label": LABEL, "seeds": [V["_seeds"][0], V["_seeds"][-1]], "n": n, "dropped": V["_drops"], "printed": VV_PRINTED}
    first = vv_read(V, bt, False, {})
    jobs = {m: vv_null_jobs(V, first, m) for m in (False, True)}
    with I.pool(workers) as ex:
        done = list(ex.map(vv_null_job, [j for m in (False, True) for j in jobs[m]]))
    nulls = {m: {d["name"]: d for d in done if d["per_seed"] == m} for m in (False, True)}
    reg = vv_read(V, bt, False, nulls[False])
    want = stored_view(stored)
    diff = [k for k in want if not I.close(comparable(reg)[k], want[k])]
    res["reproduction"] = {"differs": diff, "ok": not diff, "n_equal_stored": n == stored["n"] and V["_drops"] == stored["dropped"]}
    res["registered"] = reg
    if diff:
        return res
    per_seed = vv_read(V, bt, False, nulls[True])
    two_way = vv_read(V, bt, True, nulls[False])
    res["C1_null"] = {"rates": {k: {"per_learner": nulls[False][k], "per_seed": nulls[True][k]} for k in nulls[False]},
                      "verdict": per_seed["verdict"], "changed": sorted(k for k in reg["verdict"] if per_seed["verdict"][k] != reg["verdict"][k])}
    se = lambda a, b: float(b["se"] / a["se"]) if a["se"] > 0 else None
    iv = lambda x: [x["pt"], x["lo"], x["hi"]]
    rows = {}
    for name in ("replication", "main_lane", "holds_600", "worse_600"):
        for r in VV_RULES:
            rows[f"{name} {r}"] = {"seed_only": iv(reg[name][r]), "two_way": iv(two_way[name][r]), "se_ratio": se(reg[name][r], two_way[name][r]),
                                   "null_needed": two_way[name][r].get("null") == "needed, not computed"}
    for name in ("change", "v2"):
        for r in VV_RULES:
            a, b = (reg[name][r], two_way[name][r]) if name == "change" else (reg[name][r]["diff"], two_way[name][r]["diff"])
            rows[f"{name} {r}"] = {"seed_only": iv(a), "two_way": iv(b), "se_ratio": se(a, b)}
    for m in ("merge1", "merge2"):
        a, b = reg["cut"][m]["v3w"], two_way["cut"][m]["v3w"]
        rows[f"cut {m} v3w"] = {"seed_only": [a["cut"], a["lo95"]], "two_way": [b["cut"], b["lo95"]], "se_ratio": se(a, b)}
    res["C3_intervals"] = {"rows": rows, "verdict": two_way["verdict"], "changed": sorted(k for k in reg["verdict"] if two_way["verdict"][k] != reg["verdict"][k]),
                           "learner_seed": VV_SEED + I.LEARNER_SALT}
    return res


# 6.6 the benchmark's effects in six forms

FORMS = ("read16", "mean_of_5", "learner_medians", "mean", "dom_pooled", "dom_mean_of_5")
C4_PATH = I.RUNS / "audit_v5b2_2026-11-26" / "scratch" / "carry_over" / "c4.json"


def forms_points(P: np.ndarray, O: np.ndarray, sg: int) -> dict:
    """c4.py's six point effects of P (scenarios x learners) against O (scenarios), positive = P better, read16 without totals."""
    D = P - O[:, None]
    den, Pm = float(np.median(O)), P.mean(1)
    return {"read16": sg * float(np.median(D)) / den * 100.0, "mean_of_5": sg * float(np.median(Pm - O)) / den * 100.0,
            "learner_medians": float(np.mean([sg * np.median(D[:, i]) / den * 100.0 for i in range(P.shape[1])])),
            "mean": sg * float(D.mean()) / float(O.mean()) * 100.0, "dom_pooled": sg * (float(np.median(P)) - float(np.median(O))) / den * 100.0,
            "dom_mean_of_5": sg * (float(np.median(Pm)) - float(np.median(O))) / den * 100.0}


def forms_draws(P: np.ndarray, O: np.ndarray, sg: int, idx: tuple, seeds_only: bool = False, chunk: int = 500) -> dict:
    """The six forms on every draw of read16's bootstrap (scenarios and learners together, or scenarios only); denominators fixed."""
    si, li = idx
    if seeds_only:
        li = np.tile(np.arange(P.shape[1]), (len(si), 1))
    den, den_mean = float(np.median(O)), float(O.mean())
    out = {f: np.empty(len(si)) for f in FORMS}
    for lo in range(0, len(si), chunk):
        s = slice(lo, lo + chunk)
        Pb = np.take_along_axis(P[si[s]], li[s][:, None, :], 2)
        Ob = O[si[s]]
        Db = Pb - Ob[:, :, None]
        Pm, mo = Pb.mean(2), np.median(Ob, axis=1)
        flat = Db.reshape(len(Ob), -1)
        out["read16"][s] = np.median(flat, axis=1) / den
        out["mean_of_5"][s] = np.median(Pm - Ob, axis=1) / den
        out["learner_medians"][s] = np.median(Db, axis=1).mean(1) / den
        out["mean"][s] = flat.mean(1) / den_mean
        out["dom_pooled"][s] = (np.median(Pb.reshape(len(Ob), -1), axis=1) - mo) / den
        out["dom_mean_of_5"][s] = (np.median(Pm, axis=1) - mo) / den
    return {f: sg * x * 100.0 for f, x in out.items()}


def interval(draws: np.ndarray, lvl: float = I.T16_LEVEL) -> tuple:
    tail = (100.0 - lvl) / 2
    a, b = np.percentile(draws, [tail, 100.0 - tail])
    return float(min(a, b)), float(max(a, b))


def run_c4() -> dict:
    D = I.load_t1116()
    stored = json.loads((I.T16_DIR / "reading" / "reading.json").read_text())["nominal"]
    printed = json.loads(C4_PATH.read_text())["effects"] if C4_PATH.exists() else None
    n = len(D["_seeds"])
    idx5 = I.draw16(n, 5, I.B16, np.random.default_rng(I.SEED16))
    stack = lambda t, m: np.stack([D[f"{t}c{i}"][m] for i in range(5)], 1)
    res = {"part": "c4", "label": LABEL, "seeds": [D["_seeds"][0], D["_seeds"][-1]], "n": n, "forms": list(FORMS),
           "names": {"V0": "LP-F", "M5": "LP-R", "lr400_16_1": "LA", "3ex1": "ZR1", "3ex2": "ZR2", "MPC-F2": "PRS", "nc": "no control"},
           "level": I.T16_LEVEL, "resamples": I.B16, "seed": I.SEED16, "pairs": {}}
    diff, printed_diff, form_diff = [], [], []
    for t in I.T16_DRL:
        for o in I.T16_OPP:
            k = f"{t} vs {o}"
            per_form = {f: {} for f in FORMS}
            meas = {}
            for m, (_, sg) in I.T16_MEAS.items():
                P, O = stack(t, m), D[o][m]
                totals = m in I.T16_COUNTS and float(np.median(O)) < I.MIN_EVENTS
                pts = forms_points(P, O, sg)
                reg = I.effect16(P, O, sg, idx5, totals)
                if not I.close({f: reg[f] for f in ("e", "lo", "hi", "totals")}, {f: stored[k]["per"][m][f] for f in ("e", "lo", "hi", "totals")}):
                    diff.append(f"{k} {m}")
                if printed is not None:
                    mine = pts | ({"read16": reg["e"]} if totals else {})
                    printed_diff += [f"{k} {m} {f}" for f in FORMS if not I.close(mine[f], printed[f"{k}|{m}"][f])]
                row = {"totals": totals, "points_c4": pts}
                if totals:
                    for f in FORMS:
                        per_form[f][m] = {"e": reg["e"], "lo": reg["lo"], "hi": reg["hi"]}
                else:
                    dr = forms_draws(P, O, sg, idx5)
                    for f in FORMS:
                        per_form[f][m] = {"e": pts[f], **dict(zip(("lo", "hi"), interval(dr[f])))}
                    if not I.close(per_form["read16"][m], {f: reg[f] for f in ("e", "lo", "hi")}):
                        form_diff.append(f"{k} {m}")
                    if m in ("TTC < 3 s", "delay"):
                        so = forms_draws(P, O, sg, idx5, seeds_only=True)
                        row["seeds_only_report_only"] = {f: interval(so[f]) for f in FORMS}
                row["forms"] = {f: per_form[f][m] for f in FORMS}
                meas[m] = row
            coll_p, coll_o = float(np.mean([D[f"{t}c{i}"]["collisions"].sum() for i in range(5)])), float(D[o]["collisions"].sum())
            verdicts = {f: I.decide16(per_form[f], coll_p, coll_o) for f in FORMS}
            res["pairs"][k] = {"measures": meas, "verdict": {f: x["verdict"] for f, x in verdicts.items()}, "failed": {f: x["failed"] for f, x in verdicts.items()},
                               "registered": {"verdict": stored[k]["verdict"], "failed": stored[k]["failed"]}}
    res["reproduction"] = {"differs": diff, "ok": not diff and not form_diff, "form_differs": form_diff, "read16_form_equals_registered_verdict": all(
        x["verdict"]["read16"] == x["registered"]["verdict"] and x["failed"]["read16"] == x["registered"]["failed"] for x in res["pairs"].values())}
    res["printed_c4"] = {"path": str(C4_PATH), "compared": printed is not None, "differs": printed_diff}
    res["changed"] = {f: sorted(k for k, x in res["pairs"].items() if x["verdict"][f] != x["registered"]["verdict"]) for f in FORMS}
    ctrl = [f"{t} vs {o}" for t in I.T16_DRL for o in I.T16_OPP[:4]]
    res["summary_against_the_four_controllers"] = {f: {m: {"min_e": min(res["pairs"][k]["measures"][m]["forms"][f]["e"] for k in ctrl),
                                                           "max_e": max(res["pairs"][k]["measures"][m]["forms"][f]["e"] for k in ctrl),
                                                           "min_lo": min(res["pairs"][k]["measures"][m]["forms"][f]["lo"] for k in ctrl),
                                                           "n_e_at_least_5": sum(res["pairs"][k]["measures"][m]["forms"][f]["e"] >= 5.0 for k in ctrl),
                                                           "n_lo_above_0": sum(res["pairs"][k]["measures"][m]["forms"][f]["lo"] > 0 for k in ctrl),
                                                           "n_lo_above_minus_1": sum(res["pairs"][k]["measures"][m]["forms"][f]["lo"] > -1.0 for k in ctrl)}
                                                       for m in ("TTC < 3 s", "delay")} for f in FORMS}
    return res


# command line

RUNNERS = {"d9": lambda a: run_d9(), "d4val": lambda a: run_d4val(), "vv": lambda a: run_vv(a.workers), "c4": lambda a: run_c4()}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("part", choices=[*RUNNERS, "all"])
    ap.add_argument("--out", default=str(RESULTS))
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args(argv)
    if a.workers > 6:
        ap.error("at most 6 worker processes (RULES.md); 2 from 23:00 to 09:00 MST")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in (list(RUNNERS) if a.part == "all" else [a.part]):
        res = RUNNERS[name](a)
        (out / f"infer2_{name}.json").write_text(json.dumps(res, indent=1))
        print(name, "reproduced" if res["reproduction"]["ok"] else f"NOT reproduced: {res['reproduction']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
