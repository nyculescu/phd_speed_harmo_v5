"""T1113: run and read the screen of hidden human-driver conditions (protocol docs/local/research/protocols/t1113.md). No claim.
usage: screen.py smoke OUT WORKERS            one scenario per condition with the read-back on; each condition's inputs must show in SUMO
       screen.py run OUT WORKERS [COND ...]   every arm on the 40 tuning scenarios under each condition; resumable
       screen.py identity OUT STORED.jsonl    the nominal rows against T1109's stored rows of the same seeds
       screen.py read OUT                     the lookup gain per measure and condition, with the rule of the protocol"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

import gain
from study import BASE, CONDITIONS, FAST, NOMINAL, POLICY, RULES, SEEDS, STORED, arm_names, load_scenarios

B, BOOT_SEED = 4000, 20261120
RAIN = {"medium": (1.12, 0.946), "heavy": (1.23, 0.930)}     # vehicles.WEATHER_STATES, restated so that a changed table fails the smoke
EXTRA_COLLISIONS = 2     # a condition is void if no control collides more than this above the nominal total


def rows(out: Path, kinds: str = "c_*.jsonl") -> dict:
    S = defaultdict(dict)
    for f in sorted(out.glob(kinds)):
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            cond, seed, arm = r["name"].split("|")
            S[(cond, int(seed))][arm] = r
    return S


def expected(cond: str) -> dict:
    c = CONDITIONS[cond]
    g, saf = RAIN.get(c.get("weather"), (1.0, 1.0))
    return {"lc_hdv": c.get("hdv_tune", {}).get("lcAssertive", NOMINAL["lcAssertive"]), "lc_other": NOMINAL["lcAssertive"],
            "trucks": c.get("truck_share", NOMINAL["truck_share"]), "tau": g * c.get("tau_scale", NOMINAL["tau_scale"]) / NOMINAL["tau_scale"],
            "tau_tol": 0.02 if "tau_scale" not in c else 0.04, "saf": saf}


def smoke_checks(cond: str, r: dict, nom: dict) -> list:
    """(passed, text with the reading) per check; r and nom are the same arm and seed under the condition and the nominal plant."""
    e, n = expected(cond), {k: r.get(f"rb_n_{k}", 0.0) for k in ("hdv_car", "truck", "alks")}
    tot = sum(n.values())
    out = [(tot > 1000 and min(n.values()) > 0, f"vehicles read back: {n}")]
    out.append((r.get("rb_bad_tau", 1.0) == 0 and r.get("rb_bad_cap", 0.0) == 0, f"tau differing from the specification {r.get('rb_bad_tau')}, cap differing {r.get('rb_bad_cap', 0.0)}"))
    lc = {k: r.get(f"rb_lc_{k}", 0.0) / max(n[k], 1.0) for k in n}
    out.append((abs(lc["hdv_car"] - e["lc_hdv"]) < 1e-6 and all(abs(lc[k] - e["lc_other"]) < 1e-6 for k in ("truck", "alks")),
                f"lcAssertive human cars {lc['hdv_car']:.3f} (want {e['lc_hdv']}), trucks {lc['truck']:.3f}, ALKS {lc['alks']:.3f} (want {e['lc_other']})"))
    share = n["truck"] / max(tot, 1.0)
    out.append((abs(share - e["trucks"]) < 0.015, f"truck share {share:.4f} (want {e['trucks']})"))
    ratio = (r.get("rb_tau_hdv_car", 0.0) / max(n["hdv_car"], 1.0)) / max(nom.get("rb_tau_hdv_car", 0.0) / max(nom.get("rb_n_hdv_car", 0.0), 1.0), 1e-9)
    out.append((abs(ratio - e["tau"]) < e["tau_tol"], f"mean human-car tau against nominal {ratio:.4f} (want {e['tau']:.4f} within {e['tau_tol']})"))
    capped = r.get("rb_capped_hdv_car", 0.0)
    if e["saf"] == 1.0:
        out.append((capped == 0 and r.get("rb_capped_truck", 0.0) == 0, f"human vehicles with a weather cap {capped:.0f} (want 0)"))
    else:
        cr = r.get("rb_cap_ratio_hdv_car", 0.0) / max(capped, 1.0)
        out.append((capped == n["hdv_car"] and abs(cr - e["saf"]) < 1e-3, f"human cars capped {capped:.0f} of {n['hdv_car']:.0f}, cap over desired speed {cr:.4f} (want {e['saf']})"))
    return out


def smoke(out: Path, w: int) -> int:
    from checks import compare
    from evaluate_slice import slice_run
    arms = ["nc", BASE]
    sc = [x | {"readback": True} for x in load_scenarios() if x["seed"] == SEEDS[0]]
    slice_run("smoke", 0, out, w, rows=sc, arm_list=arms)
    twin = [x | {"id": f"twin|{x['seed']}"} for x in load_scenarios(["nominal"]) if x["seed"] == SEEDS[0]]
    slice_run("twin", 0, out, w, rows=twin, arm_list=arms)
    S, T, bad = rows(out, "smoke_0.jsonl"), rows(out, "twin_0.jsonl"), 0
    for a in arms:     # the read-back must not change the run it reads
        d = compare(S[("nominal", SEEDS[0])][a], T[("twin", SEEDS[0])][a])
        bad += bool(d)
        print(f"{'PASS' if not d else 'FAIL'} read-back leaves the nominal {a} row unchanged: {len(T[('twin', SEEDS[0])][a])} keys, differing {d[:8]}", flush=True)
    for cond in CONDITIONS:
        for a in arms:
            for ok, text in smoke_checks(cond, S[(cond, SEEDS[0])][a], S[("nominal", SEEDS[0])][a]):
                bad += not ok
                print(f"{'PASS' if ok else 'FAIL'} {cond} {a}: {text}", flush=True)
    print("ALL PASS" if not bad else f"{bad} FAILED", flush=True)
    return bad


def identity(out: Path, stored: Path) -> int:
    from checks import compare
    old = defaultdict(dict)
    for line in stored.read_text().splitlines():
        r = json.loads(line)
        _, seed, arm = r["name"].split("|")
        old[int(seed)][arm] = r
    S, bad = rows(out, "c_nominal_0.jsonl"), 0
    for a in sorted(STORED):
        same = [not compare(S[("nominal", s)][a], old[s][a]) for s in SEEDS if a in S.get(("nominal", s), {}) and a in old.get(s, {})]
        ok = len(same) == len(SEEDS) and all(same)
        gate = a in RULES     # a policy's row can differ between CPU models (V518); it is printed, not required
        bad += gate and not ok
        print(f"{'PASS' if ok else 'FAIL' if gate else 'NOTE'} nominal {a} equals T1109's stored rows: {sum(same)} of {len(same)} scenarios compared, {len(SEEDS)} wanted", flush=True)
    print("ALL PASS" if not bad else f"{bad} FAILED", flush=True)
    return bad


def effect(P: np.ndarray, O: np.ndarray, idx: np.ndarray) -> list:
    """Median paired difference in % of the opponent's median, + = better (lower); P is scenarios x replicates."""
    D, den = P - O[:, None], np.median(O)
    if den <= 0:
        return [float("nan")] * 3
    b = np.median(D[idx].reshape(len(idx), -1), axis=1)
    lo, hi = sorted(-np.percentile(b, [2.5, 97.5]) / den * 100.0)
    return [-float(np.median(D)) / den * 100.0, float(lo), float(hi)]


def read(out: Path, guard: bool = True) -> dict:
    S = rows(out)
    conds, arms = list(CONDITIONS), list(RULES)
    seeds = [s for s in SEEDS if all(a in S.get((c, s), {}) for c in conds for a in arm_names())]
    print(f"scenarios with every arm under every condition: {len(seeds)} of {len(SEEDS)}; conditions {conds}")
    if len(seeds) < 20:
        raise SystemExit("fewer than 20 complete scenarios: no reading")
    V = {m: np.array([[[fn(S[(c, s)][a]) for a in arms] for s in seeds] for c in conds], float) for m, (fn, _) in gain.MEASURES.items()}
    ref, fast = arms.index(BASE), np.array([a in FAST for a in arms])
    res = gain.verdicts(V, ref, fast, guard=guard)
    coll = {c: sum(S[(c, s)]["nc"]["collisions"] for s in seeds) for c in conds}
    void = [c for c in conds if coll[c] > coll["nominal"] + EXTRA_COLLISIONS]
    print(f"collisions under no control: {coll}; void conditions: {void or 'none'}")
    all_idx = np.arange(len(seeds))
    print("\nlookup gain G in % of the single pick's median, + = the per-condition pick is better; [2.5, 97.5 %]; delay = the same picks' delay; differs = share of halvings whose pick is not the single pick")
    survive = []
    for m, g in res.items():
        per, one = gain.picks(V[m], all_idx, ref, fast | (m == "delay"))
        g["pick_all"], g["single_all"] = [arms[i] for i in per], arms[one]
        print(f"\n{m}: bar {g['bar']} %, over all conditions {g['all'][0]:+.1f} [{g['all'][1]:+.1f}, {g['all'][2]:+.1f}]; picked on all scenarios: single {arms[one]}")
        for i, c in enumerate(conds):
            ok = g["pass"][i] and c not in void
            survive += [(m, c)] if ok else []
            print(f"  {c:8s} G {g['G'][i]:+6.1f} [{g['lo'][i]:+6.1f}, {g['hi'][i]:+6.1f}]  delay {g['delay'][i]:+5.1f}  differs {g['differs'][i]:.2f}  pick {arms[per[i]]:18s} {'REACHES THE BAR' if ok else 'void' if c in void and g['pass'][i] else ''}")
    idx = np.random.default_rng(BOOT_SEED).integers(0, len(seeds), (B, len(seeds)))
    rep = {}
    print(f"\nreport rows, no rule: M5 (5 learners) against {BASE} and against the single pick, per condition; + = M5 better; * = interval excludes 0")
    for i, c in enumerate(conds):
        rep[c] = {}
        for m, (fn, _) in gain.MEASURES.items():
            P = np.array([[fn(S[(c, s)][a]) for a in POLICY] for s in seeds], float)
            one = arms.index(res[m]["single_all"])
            rep[c][m] = {"base": effect(P, V[m][i, :, ref], idx), "single": effect(P, V[m][i, :, one], idx)}
        print(f"  {c:8s} " + "  ".join(f"{m} {rep[c][m]['base'][0]:+.1f}{'*' if rep[c][m]['base'][1] * rep[c][m]['base'][2] > 0 else ' '}/{rep[c][m]['single'][0]:+.1f}{'*' if rep[c][m]['single'][1] * rep[c][m]['single'][2] > 0 else ' '}" for m in gain.MEASURES))
    verdict = "SURVIVE: " + ", ".join(f"{m} in {c}" for m, c in survive) if survive else "KILL: no measure reaches its bar in any condition"
    print(f"\n{verdict}")
    table = {m: {c: gain.rel(V[m], all_idx, ref)[i].tolist() for i, c in enumerate(conds)} for m in gain.MEASURES}     # each arm against 3ex2, as a share
    (out / "reading.json").write_text(json.dumps({"n": len(seeds), "seeds": seeds, "arms": arms, "conditions": conds, "void": void, "collisions_nc": coll,
                                                  "gain": res, "m5": rep, "against_base": table, "guard": guard, "verdict": verdict}, indent=1))
    return res


if __name__ == "__main__":
    mode, out = sys.argv[1], Path(sys.argv[2])
    if mode == "smoke":
        sys.exit(1 if smoke(out, int(sys.argv[3])) else 0)
    if mode == "identity":
        sys.exit(1 if identity(out, Path(sys.argv[3])) else 0)
    if mode == "run":
        from evaluate_slice import slice_run
        for c in sys.argv[4:] or list(CONDITIONS):
            slice_run(f"c_{c}", 0, out, int(sys.argv[3]), rows=load_scenarios([c]), arm_list=arm_names())
    elif mode == "read":
        read(out)
