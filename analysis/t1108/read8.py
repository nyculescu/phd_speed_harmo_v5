"""T1108 reading (protocol §8, report-only, fixed before data). Every training against every non-learning arm with the typical-learner
statistic; each candidate against its control with the same-recipe range and the 4-of-5 learner rule; range against fixed; the one
rule for a confirmatory. Nothing is decided; no multiplicity correction; the intervals hold the 5 learners fixed.
usage: read8.py EVAL_DIR OUT_DIR [WORKERS]"""
import itertools
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from study import ARMS, CONTROL, LEARNERS, TRAININGS, load_scenarios

NOTE = "Report-only (§8): nothing is decided; no multiplicity correction; the intervals resample scenarios with the 5 learners fixed."
# §6: measure -> (row value, +1 when higher is better, in the clean-win rule, the smallest effect in % that counts as clear)
MEASURES = {
    "delay": (lambda r: r["all_delay"], -1, True, 1.0),
    "delay, worst 5 %": (lambda r: r["delay_p95"], -1, True, 1.0),
    "served": (lambda r: r["passed"], 1, True, 1.0),
    "TTC < 3 s": (lambda r: r["ttc_net"], -1, True, 5.0),
    "TTC < 2 s": (lambda r: r.get("ttc2", 0.0), -1, True, 5.0),
    "braking >= 3": (lambda r: r["brake_net"], -1, True, 5.0),
    "braking at the limit or harder": (lambda r: r.get("b449", 0.0), -1, True, 5.0),
    "braking harder than the limit": (lambda r: r.get("b451", 0.0), -1, True, 5.0),
    "jerk": (lambda r: r["jerk"] / r["vs"], -1, True, 1.0),
    "squared acceleration": (lambda r: r["a2"] / r["vs"], -1, True, 1.0),
    "fuel per km": (lambda r: r["fuel_km"], -1, True, 1.0),
    "braking >= 4.5 as T1107 counted": (lambda r: r["b45_net"], -1, False, 5.0),
    "ALKS braking at the limit or harder, step": (lambda r: r.get("alks_b449_step", 0.0), -1, False, 5.0),
}
RULE = [m for m, x in MEASURES.items() if x[2]]
MARGIN = {m: x[3] for m, x in MEASURES.items()}
B, BOOT_SEED, DROP_LIMIT = 20_000, 20261104, 6
PAIRS = [(1, "M5", "V0")]     # range against fixed for the plain recipe; the candidates' own pairs are added in main


def sets(sc: list) -> dict:
    """§8: the pooled set, the two parts and the splits; each a list of scenario indices."""
    lvl = [(x["start"] + x["end"]) / 2.0 for x in sc]
    out = {"all": list(range(len(sc)))}
    for part in sorted({x["part"] for x in sc}):
        out[f"part {part}"] = [i for i, x in enumerate(sc) if x["part"] == part]
    for lo in (4500, 5000, 5500):
        out[f"mean level {lo}-{lo + 500}"] = [i for i, v in enumerate(lvl) if lo <= v < lo + 500 or (lo == 5500 and v == 6000)]
    out["rising"] = [i for i, x in enumerate(sc) if x["end"] > x["start"]]
    out["falling"] = [i for i, x in enumerate(sc) if x["end"] <= x["start"]]
    out["slowdown"] = [i for i, x in enumerate(sc) if x["slowdown"]["kind"] == "slowdown"]
    out["no slowdown"] = [i for i, x in enumerate(sc) if x["slowdown"]["kind"] != "slowdown"]
    return out


def stat(D: np.ndarray, den: float, sg: int, half: np.ndarray, idx: np.ndarray, margin: float = 0.0) -> dict:
    """D: scenarios × pairs of P − O. Effect in % of the opponent's median, + better; interval over scenarios; the sign on both halves.
    Clear: the interval excludes zero, both halves have the effect's sign, and the effect is at least `margin` in size."""
    eff = lambda x: float(sg * np.median(x) / den * 100.0) if den > 0 else float("nan")
    boot = np.concatenate([np.median(D[idx[i:i + 1000]].reshape(min(1000, len(idx) - i), -1), axis=1) for i in range(0, len(idx), 1000)])
    lo, hi = np.percentile(sg * boot / den * 100.0, [2.5, 97.5]) if den > 0 else (float("nan"),) * 2
    lo, hi = float(min(lo, hi)), float(max(lo, hi))
    e = eff(D)
    ha, hb = (eff(D[half == h]) if (half == h).any() else float("nan") for h in (0, 1))
    same = bool(np.sign(ha) == np.sign(hb) == np.sign(e)) and e != 0.0 and abs(e) >= margin
    return {"e": e, "lo": lo, "hi": hi, "halves": [ha, hb], "clear": int(lo > 0 and same) - int(hi < 0 and same), "interval_only": int(lo > 0) - int(hi < 0)}


def verdict(per: dict) -> str:
    w, l = [m for m in RULE if per[m]["clear"] > 0], [m for m in RULE if per[m]["clear"] < 0]
    return "clean win" if w and not l else "loss" if l and not w else "trade-off" if w else "tie"


def versus(P: dict, O: dict, half: np.ndarray, idx: np.ndarray) -> dict:
    """A training (measure -> scenarios × learners) against an opponent (measure -> scenarios), or against another training, learner i
    with learner i."""
    out = {}
    for m, (_, sg, _, margin) in MEASURES.items():
        o = O[m]
        D = P[m] - (o if o.ndim == 2 else o[:, None])
        out[m] = stat(D, float(np.median(o)), sg, half, idx, margin)
        out[m]["mean_of_5"] = float(sg * np.median(P[m].mean(1) - (o.mean(1) if o.ndim == 2 else o)) / np.median(o) * 100.0) if np.median(o) > 0 else float("nan")
    return out


def between(P: dict, Q: dict, half: np.ndarray, idx: np.ndarray) -> dict:
    """A candidate against its control (§8): the interval and halves as usual, at least 4 of the 5 paired learners with the effect's sign,
    and the effect outside the range that the control's own learners give when split 2 against 2 (15 ways)."""
    out = versus(P, Q, half, idx)
    for m, (_, sg, _, _) in MEASURES.items():
        den = float(np.median(Q[m]))
        per = [float(sg * np.median(P[m][:, i] - Q[m][:, i]) / den * 100.0) if den > 0 else float("nan") for i in range(LEARNERS)]
        null = []
        for a in itertools.combinations(range(LEARNERS), 2):
            for b in itertools.combinations([i for i in range(LEARNERS) if i not in a], 2):
                if a < b:
                    D = np.stack([Q[m][:, a[0]] - Q[m][:, b[0]], Q[m][:, a[1]] - Q[m][:, b[1]]], 1)
                    null.append(float(sg * np.median(D) / den * 100.0) if den > 0 else float("nan"))
        x = out[m]
        agree = sum(np.sign(v) == np.sign(x["e"]) for v in per)
        x |= {"learners": per, "agree": int(agree), "same_recipe": [min(null), max(null)], "n_splits": len(null)}
        x["clear"] = x["clear"] if agree >= 4 and abs(x["e"]) > max(abs(v) for v in null) else 0
    return out


def load(ev: Path) -> tuple:
    rows, drops = {}, set()
    for f in sorted(ev.glob("*_[0-9].jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            rows[r["name"]] = r
    for f in sorted(ev.glob("drops_*.json")):
        drops |= set(json.loads(f.read_text())["dropped_scenarios"])
    return rows, drops


def arrays(rows: dict, sc: list, opponents: list) -> tuple:
    """measure -> scenarios × learners per training, measure -> scenarios per opponent; stops on a missing run."""
    need = [f"{x['id']}|{a}" for x in sc for a in [f"{t}c{i}" for t in TRAININGS for i in range(LEARNERS)] + opponents]
    miss = [n for n in need if n not in rows]
    if miss:
        raise SystemExit(f"{len(miss)} runs missing of {len(need)}, first {miss[:3]}")
    T = {t: {m: np.array([[f(rows[f"{x['id']}|{t}c{i}"]) for i in range(LEARNERS)] for x in sc], float) for m, (f, _, _, _) in MEASURES.items()} for t in TRAININGS}
    O = {o: {m: np.array([f(rows[f"{x['id']}|{o}"]) for x in sc], float) for m, (f, _, _, _) in MEASURES.items()} for o in opponents}
    return T, O


def _job(a: tuple) -> tuple:
    kind, key, P, Q, half, n, b, seed = a
    idx = np.random.default_rng(seed).integers(0, n, (b, n))
    return key, (between if kind == "between" else versus)(P, Q, half, idx)


def take(X: dict, ids: list) -> dict:
    return {m: v[ids] for m, v in X.items()}


def reading(rows: dict, drops: set, sc_all: list, opponents: list, b: int = B, workers: int = 1) -> dict:
    if len(drops) > DROP_LIMIT:
        raise SystemExit(f"{len(drops)} dropped scenarios, above the limit of {DROP_LIMIT}: stop and go to the author (§6)")
    sc = [x for x in sc_all if x["id"] not in drops]
    T, O = arrays(rows, sc, opponents)
    half = np.array([x["seed"] % 2 for x in sc])
    S = sets(sc)
    pairs = [(0, c, k) for c, k in CONTROL.items()] + [(1, "Cr", "Cf"), (1, "Hr", "Hf")] + PAIRS
    jobs = []
    for si, (name, ids) in enumerate(S.items()):
        if len(ids) < 10:
            continue
        seed = [BOOT_SEED, si]
        for t in TRAININGS:
            for o in opponents:
                jobs.append(("versus", (name, t, o), take(T[t], ids), take(O[o], ids), half[ids], len(ids), b, seed))
        for kind, p, q in pairs:
            jobs.append(("between", (name, p, q), take(T[p], ids), take(T[q], ids), half[ids], len(ids), b, seed))
    ids = S["all"]
    for t in TRAININGS:     # each learner alone, pooled set only
        for i in range(LEARNERS):
            for o in opponents:
                jobs.append(("versus", ("all", f"{t}c{i}", o), {m: v[:, i:i + 1] for m, v in T[t].items()}, O[o], half, len(ids), b, [BOOT_SEED, 0]))
    if workers > 1:
        with ProcessPoolExecutor(workers) as ex:
            res = dict(ex.map(_job, jobs, chunksize=8))
    else:
        res = dict(map(_job, jobs))
    out = {"n": len(sc), "dropped": sorted(drops), "sets": {k: len(v) for k, v in S.items()}, "opponents": opponents, "versus": {}, "between": {}, "counts": {}, "confirmatory": {}}
    for (name, p, q), r in res.items():
        k = "between" if (p in TRAININGS and q in TRAININGS) else "versus"
        out[k].setdefault(name, {}).setdefault(p, {})[q] = r
    for name, by in out["versus"].items():
        for p, per in by.items():
            v = [verdict(per[o]) for o in opponents]
            out["counts"].setdefault(name, {})[p] = {k: v.count(k) for k in ("clean win", "trade-off", "loss", "tie")} | {"not beaten cleanly": [o for o, x in zip(opponents, v) if x != "clean win"]}
    for t in TRAININGS:     # §8, one rule: no trade-off and no loss against any opponent, and at least one clean win, on the pooled set
        c = out["counts"]["all"][t]
        out["confirmatory"][t] = bool(c["trade-off"] == 0 and c["loss"] == 0 and c["clean win"] >= 1)
    out["totals"] = {a: {k: float(sum(rows[f"{x['id']}|{n}"].get(k, 0.0) for x in sc for n in ([f"{a}c{i}" for i in range(LEARNERS)] if a in TRAININGS else [a])))
                         for k in ("collisions", "stuck300")} for a in list(TRAININGS) + opponents}
    return out


def cell(x: dict) -> str:
    mark = {1: " +", -1: " −", 0: ""}[x["clear"]] + (" ~" if x["interval_only"] and not x["clear"] else "")
    return f"{x['e']:+.1f} [{x['lo']:+.1f}, {x['hi']:+.1f}]{mark}"


def table(res: dict) -> str:
    out = [f"# T1108 reading\n\n{NOTE}\n\nEffect in % of the opponent's median, + better; ` +` or ` −` clearly better or worse (interval and both halves; between two "
           f"trainings also 4 of 5 learners and outside the same-recipe range); ` ~` the interval alone excludes zero. Scenarios {res['n']}, dropped {len(res['dropped'])}.\n"]
    out.append("## What goes to a confirmatory (pooled, 27 opponents)\n\n| training | clean wins | trade-offs | losses | ties | goes | not beaten cleanly |\n|---|---|---|---|---|---|---|")
    for t in TRAININGS:
        c = res["counts"]["all"][t]
        out.append(f"| {t} | {c['clean win']} | {c['trade-off']} | {c['loss']} | {c['tie']} | {'yes' if res['confirmatory'][t] else 'no'} | {', '.join(c['not beaten cleanly'])} |")
    out.append("\n## Each learner alone (pooled)\n\n| learner | clean wins | trade-offs | losses | ties |\n|---|---|---|---|---|")
    for t in TRAININGS:
        for i in range(LEARNERS):
            c = res["counts"]["all"][f"{t}c{i}"]
            out.append(f"| {t}c{i} | {c['clean win']} | {c['trade-off']} | {c['loss']} | {c['tie']} |")
    out.append("\n## Collisions and stuck vehicles, totals\n\n| arm | collisions | stuck 300 s |\n|---|---|---|")
    out += [f"| {a} | {v['collisions']:.0f} | {v['stuck300']:.0f} |" for a, v in res["totals"].items()]
    for name in res["sets"]:
        if name not in res["between"]:
            continue
        out.append(f"\n## Trainings against each other: {name} (n = {res['sets'][name]})\n\n{NOTE}\n")
        for p, by in res["between"][name].items():
            for q, per in by.items():
                out.append(f"\n### {p} against {q}\n\n| measure | effect | mean of 5 | learners with the sign | each learner | same-recipe range ({q}'s learners 2 against 2) |\n|---|---|---|---|---|---|")
                for m in MEASURES:
                    x = per[m]
                    out.append(f"| {m} | {cell(x)} | {x['mean_of_5']:+.1f} | {x['agree']} of 5 | {' '.join(f'{v:+.1f}' for v in x['learners'])} | {x['same_recipe'][0]:+.1f} to {x['same_recipe'][1]:+.1f} |")
        out.append(f"\n## Trainings against the opponents: {name} (n = {res['sets'][name]})\n\n{NOTE}\n")
        for t in TRAININGS:
            c = res["counts"][name][t]
            out.append(f"\n### {t}: {c['clean win']} clean wins, {c['trade-off']} trade-offs, {c['loss']} losses, {c['tie']} ties\n\n| opponent | verdict | " + " | ".join(MEASURES) + " |\n|" + "---|" * (len(MEASURES) + 2))
            for o in res["opponents"]:
                per = res["versus"][name][t][o]
                out.append(f"| {o} | {verdict(per)} | " + " | ".join(cell(per[m]) for m in MEASURES) + " |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    ev, out = Path(sys.argv[1]), Path(sys.argv[2])
    w = int(sys.argv[3]) if len(sys.argv) > 3 else max(1, (os.cpu_count() or 2) // 2)
    rows, drops = load(ev)
    opponents = sorted(ARMS["rules"])
    if len(opponents) != 27:
        raise SystemExit(f"{len(opponents)} non-learning arms; the reading waits for 3E-L (27)")
    res = reading(rows, drops, load_scenarios(), opponents, B, w)
    out.mkdir(parents=True, exist_ok=True)
    (out / "reading.json").write_text(json.dumps(res))
    (out / "reading.md").write_text(table(res))
    print(f"read {len(rows)} rows, {res['n']} scenarios, {len(drops)} dropped; to a confirmatory: {[t for t, v in res['confirmatory'].items() if v]}; wrote {out / 'reading.md'}", flush=True)
