"""T1116: the benchmark's reading (protocol t1116_bench.md §4, fixed before data).
usage: read16.py EVAL_DIR REPORT_DIR [--partial]   (--partial reads although runs are missing, and says so)"""
import json
import sys
from pathlib import Path

import numpy as np

import read8 as r8
from study import CONDITIONS, DRL, NEW_MPC, N_STRESS, RULES16, SEEDS_BENCH, STRESS, bench_arms, bench_scenario, s8

OPPONENTS = [*RULES16, NEW_MPC, "nc"]
LEVEL = 100.0 * (1.0 - 0.05 / len(OPPONENTS))     # 99 %: 95 % corrected for the five opponents
B, B8, B8_SMALL, B_HOLD, SEED = 10_000, 20_000, 5_000, 10_000, 20261119     # §4.1's intervals always use B; T1108's rule beside it uses B8, B8_SMALL per regime and condition
MIN_EVENTS = 20.0     # under this opponent median a count measure is read on totals
COUNTS = ("TTC < 3 s", "braking harder than the limit")
# §4.1: measure -> (kind, margin in %)
RULE = {"delay": ("efficiency", 1.0), "TTC < 3 s": ("safety", 5.0), "served": ("side", 1.0), "braking harder than the limit": ("side", 5.0),
        "squared acceleration": ("side", 2.0), "jerk": ("side", 2.0)}
REGIMES = {"share 25-37.5 %": lambda x: x["share"] < 0.375, "share 37.5-50 %": lambda x: x["share"] >= 0.375,
           "demand 4,500-5,000": lambda x: (x["start"] + x["end"]) / 2 < 5000, "demand 5,000-5,500": lambda x: 5000 <= (x["start"] + x["end"]) / 2 < 5500,
           "demand 5,500-6,000": lambda x: (x["start"] + x["end"]) / 2 >= 5500, "rising demand": lambda x: x["end"] > x["start"],
           "falling demand": lambda x: x["end"] <= x["start"], "with a slowdown": lambda x: x["slowdown"], "no slowdown": lambda x: not x["slowdown"]}


def load(ev: Path) -> dict:
    R = {}
    for f in sorted(ev.glob("b_*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            R[r["name"]] = r
    return R


def load_drops(ev: Path) -> set:
    """Scenario ids (cond|seed) that a slice dropped after a run failed twice."""
    return {x for f in sorted(ev.glob("drops_b_*.json")) for x in json.loads(f.read_text())["dropped_scenarios"]}


def complete(R: dict, cond: str, seeds, drops: set = frozenset(), partial: bool = False) -> list:
    """Seeds with every arm under the condition. A scenario that is neither complete nor dropped stops the reading."""
    arms = bench_arms()
    ok = [s for s in seeds if all(f"{cond}|{s}|{a}" in R for a in arms)]
    miss = [s for s in seeds if s not in set(ok) and f"{cond}|{s}" not in drops]
    if miss and not partial:
        raise SystemExit(f"{cond}: {len(miss)} scenarios neither complete nor dropped, first {miss[:3]}; runs are missing")
    return ok


def arrays(R: dict, cond: str, seeds: list) -> tuple:
    """measure -> scenarios x learners per training; measure -> scenarios per single arm; collisions and teleports per arm."""
    M = r8.MEASURES
    get = lambda a, f: np.array([f(R[f"{cond}|{s}|{a}"]) for s in seeds], float)
    T = {t: {m: np.stack([get(f"{t}c{i}", f) for i in range(s8.LEARNERS)], 1) for m, (f, _, _, _) in M.items()} for t in DRL}
    O = {o: {m: get(o, f) for m, (f, _, _, _) in M.items()} for o in OPPONENTS}
    extra = {k: {a: get(a, lambda r, k=k: float(r.get(k, 0.0))) for a in bench_arms()} for k in ("collisions", "teleports", "alks_b451_step")}
    return T, O, extra


def draw(n: int, learners: int, b: int, rng) -> tuple:
    return rng.integers(0, n, (b, n)), rng.integers(0, learners, (b, learners))


def effect(P: np.ndarray, o: np.ndarray, sg: int, idx: tuple, totals: bool, level: float = LEVEL) -> dict:
    """P: scenarios x learners (one column for a single arm), o: scenarios. Effect in % of the opponent's median, + = P better, or on
    totals. The interval resamples scenarios and learners together; the denominator stays the full sample's."""
    D = P - o[:, None]
    si, li = idx
    if totals:
        den = float(o.sum())
        stat = lambda d: d.sum(0).mean()
        boot = np.array([D[s][:, l].sum(0).mean() for s, l in zip(si, li)])
    else:
        den = float(np.median(o))
        stat = np.median
        boot = np.array([np.median(D[s][:, l]) for s, l in zip(si, li)])
    if den <= 0:
        return {"e": float("nan"), "lo": float("nan"), "hi": float("nan"), "totals": totals, "den": den}
    e = float(sg * stat(D) / den * 100.0)
    a, b = np.percentile(sg * boot / den * 100.0, [(100.0 - level) / 2, 100.0 - (100.0 - level) / 2])
    return {"e": e, "lo": float(min(a, b)), "hi": float(max(a, b)), "totals": totals, "den": den}


def decide(per: dict, coll_p: float, coll_o: float) -> dict:
    """§4.1: win, no win (the failed lines named) or loss."""
    failed = []
    for m, (kind, margin) in RULE.items():
        x = per[m]
        ok = (x["e"] >= margin and x["lo"] > 0) if kind == "safety" else x["lo"] > -margin
        if not ok:
            failed.append(m)
    if coll_p > coll_o:
        failed.append("collisions")
    loss = per["delay"]["hi"] < -RULE["delay"][1] or per["TTC < 3 s"]["hi"] < 0
    return {"verdict": "loss" if loss else "no win" if failed else "win", "failed": failed}


def versus(P: dict, O: dict, idx: tuple) -> dict:
    """Every rule measure of P (scenarios x learners per measure) against opponent O (scenarios per measure)."""
    out = {}
    for m in RULE:
        sg = r8.MEASURES[m][1]
        out[m] = effect(P[m], O[m], sg, idx, m in COUNTS and float(np.median(O[m])) < MIN_EVENTS)
    return out


def hold(arm_c: np.ndarray, nc_c: np.ndarray, arm_0: np.ndarray, nc_0: np.ndarray, idx: tuple, coll_arm: float, coll_nc: float) -> dict:
    """§4.3: the arm's delay gain over no control under the condition against half its gain on the nominal twins, in % of no
    control's nominal median; 95 % interval over scenarios and learners."""
    gc, g0 = nc_c[:, None] - arm_c, nc_0[:, None] - arm_0
    den = float(np.median(nc_0))
    f = lambda a, b: (np.median(a) - 0.5 * np.median(b)) / den * 100.0
    boot = np.array([f(gc[s][:, l], g0[s][:, l]) for s, l in zip(*idx)])
    lo, hi = np.percentile(boot, [2.5, 97.5])
    more = coll_arm > coll_nc
    return {"gain": float(np.median(gc) / den * 100.0), "nominal_gain": float(np.median(g0) / den * 100.0), "margin": float(f(gc, g0)), "lo": float(lo), "hi": float(hi),
            "verdict": "breaks" if hi < 0 or more else "holds" if lo > 0 else "unclear", "more_collisions": bool(more)}


def void(extra_c: dict, extra_0: dict, n: int, n_planned: int) -> list:
    why = [f"no control has {int(extra_c[k]['nc'].sum())} {k} against {int(extra_0[k]['nc'].sum())} on the nominal twins"
           for k in ("collisions", "teleports") if extra_c[k]["nc"].sum() > extra_0[k]["nc"].sum() + 2]
    return why + ([f"{n_planned - n} of {n_planned} scenarios dropped"] if n_planned - n > 0.05 * n_planned else [])


def block(T: dict, O: dict, extra: dict, half: np.ndarray, b: int, b8: int, rng) -> dict:
    """Both rules for every training against every opponent, and MPC-F2 against the rules and no control."""
    n = len(half)
    idx5, idx1 = draw(n, s8.LEARNERS, b, rng), draw(n, 1, b, rng)
    idx8 = rng.integers(0, n, (b8, n))
    out = {}
    for t in DRL:
        for o in OPPONENTS:
            per = versus(T[t], O[o], idx5)
            d = decide(per, float(np.mean([extra["collisions"][f"{t}c{i}"].sum() for i in range(s8.LEARNERS)])), float(extra["collisions"][o].sum()))
            v8 = r8.versus(T[t], O[o], half, idx8)
            out[f"{t} vs {o}"] = {"per": per, **d, "t1108": r8.verdict(v8), "t1108_worse": [m for m in r8.RULE if v8[m]["clear"] < 0], "t1108_better": [m for m in r8.RULE if v8[m]["clear"] > 0]}
    col = lambda X: {m: X[m][:, None] for m in X}
    for o in OPPONENTS:
        if o != NEW_MPC:
            per = versus(col(O[NEW_MPC]), O[o], idx1)
            d = decide(per, float(extra["collisions"][NEW_MPC].sum()), float(extra["collisions"][o].sum()))
            v8 = r8.versus(col(O[NEW_MPC]), O[o], half, idx8)
            out[f"{NEW_MPC} vs {o}"] = {"per": per, **d, "t1108": r8.verdict(v8), "t1108_worse": [m for m in r8.RULE if v8[m]["clear"] < 0], "t1108_better": [m for m in r8.RULE if v8[m]["clear"] > 0]}
    return out


def cell(x: dict) -> str:
    return f"{x['e']:+.1f} [{x['lo']:+.1f}, {x['hi']:+.1f}]" + (" (totals)" if x["totals"] else "")


def table(res: dict, title: str) -> list:
    out = [f"\n### {title}\n", "| pair | verdict | failed | " + " | ".join(RULE) + " | T1108's rule | clearly worse there |", "|" + "---|" * (len(RULE) + 5)]
    for k, v in res.items():
        out.append(f"| {k} | **{v['verdict']}** | {', '.join(v['failed']) or '-'} | " + " | ".join(cell(v["per"][m]) for m in RULE) + f" | {v['t1108']} | {', '.join(v['t1108_worse']) or '-'} |")
    return out


def reading(R: dict, drops: set = frozenset(), partial: bool = False, gate=None, b: int = B, b8: int = B8, b8_small: int = B8_SMALL, b_hold: int = B_HOLD) -> tuple:
    rng = np.random.default_rng(SEED)
    md = ["# T1116 benchmark reading", "", f"Deciding rule: protocol §4.1, intervals at {LEVEL:.0f} % over scenarios and learners; effects in % of the opponent's median, + = the first arm is better. T1108's rule beside it decides nothing."]
    res = {}
    if gate is False:
        md.append(f"\n**{NEW_MPC} failed its gate (t1116_mpc.md): it is a disclosed failed build in every table below.**")
    md.append(f"\nDropped scenarios (a run failed twice): {sorted(drops) or 'none'}." + (" PARTIAL reading: runs are still missing." if partial else ""))
    seeds = complete(R, "nominal", SEEDS_BENCH, drops, partial)
    sc = [bench_scenario(s) | {"slowdown": s8.random_slowdown(s)["kind"] != "none"} for s in seeds]
    T, O, extra = arrays(R, "nominal", seeds)
    half = np.array([s % 2 for s in seeds])
    md.append(f"\n## Benchmark: nominal plant, {len(seeds)} of {len(SEEDS_BENCH)} scenarios complete")
    res["nominal"] = block(T, O, extra, half, b, b8, rng)
    md += table(res["nominal"], "All scenarios")
    md += ["\n### Medians per run", "", "| arm | " + " | ".join(r8.MEASURES) + " | collisions (total) | automated seconds over the limit |", "|" + "---|" * (len(r8.MEASURES) + 3)]
    for a in OPPONENTS:
        md.append(f"| {a} | " + " | ".join(f"{np.median(O[a][m]):.4g}" for m in r8.MEASURES) + f" | {int(extra['collisions'][a].sum())} | {np.median(extra['alks_b451_step'][a]):.1f} |")
    for t in DRL:
        md.append(f"| {t} | " + " | ".join(f"{np.median(T[t][m]):.4g}" for m in r8.MEASURES)
                  + f" | {np.mean([extra['collisions'][f'{t}c{i}'].sum() for i in range(s8.LEARNERS)]):.1f} | {np.median([extra['alks_b451_step'][f'{t}c{i}'] for i in range(s8.LEARNERS)]):.1f} |")
    res["regimes"] = {}
    md.append("\n## Operating map by regime (nominal plant)")
    for name, f in REGIMES.items():
        ids = [i for i, x in enumerate(sc) if f(x)]
        if len(ids) < 30:
            continue
        sub = lambda X: {k: {m: v[ids] for m, v in d.items()} for k, d in X.items()}
        res["regimes"][name] = block(sub(T), sub(O), {k: {a: v[ids] for a, v in d.items()} for k, d in extra.items()}, half[ids], b, b8_small, rng)
        md += table(res["regimes"][name], f"{name} (n = {len(ids)})")
    res["stress"] = {}
    md.append("\n## Stress conditions (first 250 seeds; every row is outside the plant's validated intended use)")
    planned = list(SEEDS_BENCH[:N_STRESS])
    for cond in STRESS:
        ss = [s for s in complete(R, cond, planned, drops, partial) if s in set(seeds)]
        if len(ss) < 30:
            md.append(f"\n### {cond}: {len(ss)} complete scenarios, not read")
            continue
        Tc, Oc, ec = arrays(R, cond, ss)
        T0, O0, e0 = arrays(R, "nominal", ss)
        h = np.array([s % 2 for s in ss])
        v = void(ec, e0, len(ss), len(planned))
        blk = block(Tc, Oc, ec, h, b, b8_small, rng)
        idx5, idx1 = draw(len(ss), s8.LEARNERS, b_hold, rng), draw(len(ss), 1, b_hold, rng)
        holds = {}
        for a in OPPONENTS:
            if a != "nc":
                holds[a] = hold(Oc[a]["delay"][:, None], Oc["nc"]["delay"], O0[a]["delay"][:, None], O0["nc"]["delay"], idx1, float(ec["collisions"][a].sum()), float(ec["collisions"]["nc"].sum()))
        for t in DRL:
            holds[t] = hold(Tc[t]["delay"], Oc["nc"]["delay"], T0[t]["delay"], O0["nc"]["delay"], idx5,
                            float(np.mean([ec["collisions"][f"{t}c{i}"].sum() for i in range(s8.LEARNERS)])), float(ec["collisions"]["nc"].sum()))
        change = {a: {m: float(r8.MEASURES[m][1] * np.median((Oc[a][m] if a in Oc else Tc[a][m]) - (O0[a][m] if a in O0 else T0[a][m])) / max(float(np.median(O0[a][m] if a in O0 else T0[a][m])), 1e-9) * 100.0)
                      for m in r8.MEASURES} for a in OPPONENTS + list(DRL)}
        res["stress"][cond] = {"n": len(ss), "void": v, "pairs": blk, "holds": holds, "change": change,
                               "collisions": {a: float(ec["collisions"][a].sum()) for a in bench_arms()}, "teleports_nc": float(ec["teleports"]["nc"].sum())}
        md.append(f"\n### {cond}: {CONDITIONS[cond]} (n = {len(ss)})" + (f"\n\n**VOID: {'; '.join(v)}**" if v else ""))
        md += ["", "| arm | holds or breaks | delay gain over no control, % | on the nominal twins, % | gain − half nominal [95 %] | change against its own twin, % (+ better): " + ", ".join(r8.MEASURES) + " |", "|---|---|---|---|---|---|"]
        for a, x in holds.items():
            md.append(f"| {a} | **{x['verdict']}**{' (more collisions)' if x['more_collisions'] else ''} | {x['gain']:+.1f} | {x['nominal_gain']:+.1f} | {x['margin']:+.1f} [{x['lo']:+.1f}, {x['hi']:+.1f}] | "
                      + ", ".join(f"{change[a][m]:+.1f}" for m in r8.MEASURES) + " |")
        md += table(blk, f"{cond}: pairs")
    return "\n".join(md) + "\n", res


if __name__ == "__main__":
    ev, rep = Path(sys.argv[1]), Path(sys.argv[2])
    rep.mkdir(parents=True, exist_ok=True)
    gate = json.loads((s8.RUNS.parent / "t1116" / "mpc" / "mpcf.json").read_text())["gate_passed"]
    text, res = reading(load(ev), load_drops(ev), partial="--partial" in sys.argv, gate=gate)
    (rep / "reading.md").write_text(text)
    (rep / "reading.json").write_text(json.dumps(res, indent=1))
    print(text[:3000])
