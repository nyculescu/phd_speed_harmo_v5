"""T1107 reading (protocol §8, report-only, fixed before data). Every arm against the window's fixed-share policy M_k, per window and per
fixed share, on delay, close-following and served flow, whole and split; learner spread; drops, stuck runs and truck-ALKS counters.
Nothing is decided and no multiplicity correction is applied; the CIs hold the 5 learners fixed.
usage: read.py EVAL_DIR TRAIN_ROOT OUT_DIR"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from study import ARMS, LEARNERS, TRAININGS, arm_names, load_scenarios

MAX_DROPS = 19     # T-D7
METRICS = {"delay": ("all_delay", -1), "close": ("ttc_net", -1), "flow": ("passed", 1)}     # sign: + means better than M_k
REPORTED = ("N", "brake_net", "alks_full_moving", "collisions", "stuck300", "talks_coll_steps", "talks_b4_step", "talks_emerg_events")
NOTE = "Report-only (§8): nothing is decided; no multiplicity correction; the CIs resample scenarios with the 5 learners fixed."
RNG_SEED, B = 20261104, 20_000


def val(r: dict, k: str) -> float:
    v = r.get(k)
    return 0.0 if v is None else float(v)


def load(d: Path) -> tuple:
    T, drops = {}, set()
    for f in sorted(d.glob("*_[0-9].jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            sid, arm = r["name"].rsplit("|", 1)
            T[(sid, arm)] = r
    for f in sorted(d.glob("drops_*.json")):
        drops |= set(json.loads(f.read_text())["dropped_scenarios"])
    return T, drops


def arm_rows(T: dict, sids: list, arm: str, learners: tuple = tuple(range(LEARNERS))) -> dict:
    """sid -> row; a training's arm is the per-scenario mean over its learners (every numeric key)."""
    if arm not in TRAININGS:
        return {s: T[(s, arm)] for s in sids}
    out = {}
    for s in sids:
        rs = [T[(s, f"{arm}c{i}")] for i in learners]
        keys = {k for r in rs for k, v in r.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        out[s] = {k: sum(val(r, k) for r in rs) / len(rs) for k in keys}
    return out


def stat1(P: dict, O: dict, key: str, sign: int) -> list:
    """sign × median(P − O) / median(O) × 100, 95 % percentile bootstrap of the paired differences, denominator fixed (V396)."""
    ss = sorted(set(P) & set(O))
    ref = max(float(np.median([val(O[s], key) for s in ss])), 1e-9)
    d = np.array([sign * (val(P[s], key) - val(O[s], key)) / ref * 100 for s in ss])
    rng = np.random.default_rng(RNG_SEED)
    lo, hi = np.percentile(np.median(d[rng.integers(0, len(d), (B, len(d)))], axis=1), (2.5, 97.5))
    return [round(float(np.median(d)), 2), round(float(lo), 2), round(float(hi), 2), len(ss)]


def stat2(P: dict, O: dict, key: str, sign: int) -> list:
    """The median of per-scenario relative differences, 95 % bootstrap; scenarios with O = 0 are left out and counted."""
    ss = [s for s in sorted(set(P) & set(O)) if val(O[s], key) > 0]
    if not ss:
        return [None, None, None, 0]
    d = np.array([sign * (val(P[s], key) - val(O[s], key)) / val(O[s], key) * 100 for s in ss])
    rng = np.random.default_rng(RNG_SEED)
    lo, hi = np.percentile(np.median(d[rng.integers(0, len(d), (B, len(d)))], axis=1), (2.5, 97.5))
    return [round(float(np.median(d)), 2), round(float(lo), 2), round(float(hi), 2), len(ss)]


def splits(part: str, rows: list) -> dict:
    """T-D4 share bins, the shares above 92.5 % in W3 and W4, demand direction, mean level thirds, slowdown or none."""
    out = {"all": [x["id"] for x in rows]}
    if part.startswith("W"):
        base, n = {"W1": (0.0, 4), "W2": (0.25, 4), "W3": (0.5, 4), "W4": (0.75, 2)}[part]
        edges = tuple(base + 0.125 * i for i in range(n + 1))
        for a, b in zip(edges, edges[1:]):
            out[f"share {a:.3f}-{b:.3f}"] = [x["id"] for x in rows if a <= x["share"] < b or (b == edges[-1] and x["share"] == b)]
        if part in ("W3", "W4"):
            out["share above 0.925 (truck-ALKS)"] = [x["id"] for x in rows if x["share"] > 0.925]
    out["rising"] = [x["id"] for x in rows if x["end"] > x["start"]]
    out["falling"] = [x["id"] for x in rows if x["end"] <= x["start"]]
    for a, b in ((4500.0, 5000.0), (5000.0, 5500.0), (5500.0, 6000.01)):
        out[f"mean level {a:.0f}-{min(b, 6000.0):.0f}"] = [x["id"] for x in rows if a <= (x["start"] + x["end"]) / 2 < b]
    out["slowdown"] = [x["id"] for x in rows if x["slowdown"]["kind"] == "slowdown"]
    out["no slowdown"] = [x["id"] for x in rows if x["slowdown"]["kind"] != "slowdown"]
    return out


def read(T: dict, scen: list, drops: set, arms: list) -> dict:
    res = {}
    for part in sorted({x["part"] for x in scen}):
        rows = [x for x in scen if x["part"] == part and x["id"] not in drops]
        ref = rows[0]["ref"]
        sp = splits(part, rows)
        P = {}
        for name, sids in sp.items():
            if not sids:
                continue
            O = arm_rows(T, sids, ref)
            P[name] = {a: {m: {"s1": stat1(arm_rows(T, sids, a), O, k, sg), "s2": stat2(arm_rows(T, sids, a), O, k, sg)} for m, (k, sg) in METRICS.items()}
                       for a in arms if a != ref}
        all_ids = sp["all"]
        O = arm_rows(T, all_ids, ref)
        spread = {}
        for m in TRAININGS:
            spread[m] = {"learner": {i: {mm: stat1(arm_rows(T, all_ids, f"{m}c{i}"), O, k, sg) for mm, (k, sg) in METRICS.items()} for i in range(LEARNERS)},
                         "leave_one_out": {i: {mm: stat1(arm_rows(T, all_ids, m, tuple(j for j in range(LEARNERS) if j != i)), O, k, sg) for mm, (k, sg) in METRICS.items()}
                                           for i in range(LEARNERS)}}
        counters = {a: {k: round(float(np.mean([val(r, k) for r in arm_rows(T, all_ids, a).values()])), 3) for k in REPORTED} for a in arms}
        res[part] = {"ref": ref, "n": len(rows), "splits": {k: len(v) for k, v in sp.items()}, "effects": P, "spread": spread, "counters": counters}
    return res


def fmt(x: list) -> str:
    return "–" if x[0] is None else f"{x[0]:+.1f} [{x[1]:+.1f}, {x[2]:+.1f}]"


def table(res: dict, dec: dict, drops_by: dict) -> str:
    out = [f"# T1107 reading\n\n{NOTE}\n\nEffect: sign × median(P − O) / median(O) × 100 [95 % CI], against the part's fixed-share policy; + means better. "
           "Statistic 2 is the median of per-scenario relative differences.\n"]
    trained = "; ".join(f"{m} decisions {d['decisions']:.0f}, collapsed learners {d['collapsed']}" for m, d in dec.items()) or "no training checks found"
    for part, r in res.items():
        out.append(f"\n## {part} (against {r['ref']}, n = {r['n']}, dropped {len(drops_by.get(part, []))})\n\n{NOTE}\n\nTrainings (T-D5): {trained}.\n")
        for name, A in r["effects"].items():
            out.append(f"\n### {name} (n = {r['splits'][name]})\n\n| arm | delay | close-following | served flow | delay, stat. 2 | close-following, stat. 2 | served flow, stat. 2 |"
                       "\n|---|---|---|---|---|---|---|")
            for a, e in A.items():
                out.append(f"| {a} | {fmt(e['delay']['s1'])} | {fmt(e['close']['s1'])} | {fmt(e['flow']['s1'])} | {fmt(e['delay']['s2'])} | {fmt(e['close']['s2'])} | {fmt(e['flow']['s2'])} |")
        out.append("\n### Learner spread, all scenarios\n\n| training | learner | delay, this learner | delay, the other four | close-following, this learner | close-following, the other four |\n|---|---|---|---|---|---|")
        for m, sp in r["spread"].items():
            for i in range(LEARNERS):
                out.append(f"| {m} | {i} | {fmt(sp['learner'][i]['delay'])} | {fmt(sp['leave_one_out'][i]['delay'])} | {fmt(sp['learner'][i]['close'])} | {fmt(sp['leave_one_out'][i]['close'])} |")
        out.append("\n### Counters, mean per scenario\n\n| arm | " + " | ".join(REPORTED) + " |\n|" + "---|" * (len(REPORTED) + 1))
        for a, c in r["counters"].items():
            out.append(f"| {a} | " + " | ".join(f"{c[k]:g}" for k in REPORTED) + " |")
    return "\n".join(out) + "\n"


def scenario_faults(T: dict, scen: list) -> list:
    """Each row against its scenario: share, demand ramp and seed (M3 of the build review)."""
    by = {x["id"]: x for x in scen}
    bad = []
    for (sid, arm), r in T.items():
        x = by.get(sid)
        if x is None or abs(val(r, "share") - x["share"]) > 1e-9 or r.get("ramp") != [x["start"], x["end"]] or r.get("seed") != x["seed"]:
            bad.append(f"{sid}|{arm}")
    return bad


if __name__ == "__main__":
    ev, troot, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    T, drops = load(ev)
    scen = load_scenarios()
    if len(drops) > MAX_DROPS:
        raise SystemExit(f"STOP FOR THE AUTHOR: {len(drops)} dropped scenarios, more than {MAX_DROPS} (T-D7); no reading written")
    arms = list(TRAININGS) + sorted(ARMS["rules"])
    need = {(x["id"], a) for x in scen if x["id"] not in drops for a in arm_names()}
    missing = sorted(need - set(T))
    if missing:
        raise SystemExit(f"{len(missing)} runs missing, first {missing[:3]}")
    wrong = scenario_faults(T, scen)
    if wrong:
        raise SystemExit(f"{len(wrong)} rows differ from their scenario's share, ramp or seed, first {wrong[:3]}")
    res = read(T, scen, drops, arms)
    dec = {m: json.loads((troot / f"train_{m}" / "checks.json").read_text()) for m in TRAININGS if (troot / f"train_{m}" / "checks.json").exists()}
    part_of = {x["id"]: x["part"] for x in scen}
    drops_by = {p: sorted(d for d in drops if part_of.get(d) == p) for p in sorted(set(part_of.values()))}
    meta = {"dropped": drops_by, "training_checks": dec, "note": NOTE}
    (out / "reading.json").write_text(json.dumps({"meta": meta, "parts": res}, indent=1))
    (out / "reading.md").write_text(table(res, dec, drops_by) + f"\n## Dropped scenarios (T-D7)\n\n{len(drops)} in all: {sorted(drops)}\n")
    print(f"read {len(T)} rows, {len(drops)} dropped scenarios; wrote {out / 'reading.md'}", flush=True)
