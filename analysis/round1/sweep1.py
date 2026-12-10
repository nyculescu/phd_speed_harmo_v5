"""Round 1, step 0: demand sweep that sets the training range (protocol round_1_sweep.md). Training slowdowns, 2,500-7,500 veh/h by 250,
no control, p333, os1_15_10 and baseline-v3's final policies, 10 seeds. usage: sweep1.py run|read OUT WORKERS [--no-policies] [--stuck-gate]
--stuck-gate also requires no stuck vehicle for a clean level; without it the clean rule is the protocol's, and stuck counts are reported only."""
import json
import sys
from pathlib import Path

import numpy as np

from common1 import LEARNERS, OPPONENTS, RULE, TRAINING_SLOWDOWNS, check_rows, incumbent, load, med, paired_median, pt_cfg, raw, rule_cfg, val
from v5b2.freeway import evaluate as ps

LEVELS = tuple(float(x) for x in range(2500, 7501, 250))
SEEDS = range(7_440_600, 7_440_610)
RULES = {"nc": {}, "p333": OPPONENTS["ctrl"]["p333"], RULE: OPPONENTS["ctrl"][RULE]}
P95 = (2.5, 97.5)


def arms(policies: bool = True) -> dict:
    a = {f"T|{n}": rule_cfg(k, "S", TRAINING_SLOWDOWNS) for n, k in RULES.items()}
    return a | ({f"T|d{i}": pt_cfg(incumbent(i, "final"), "S", TRAINING_SLOWDOWNS) for i in range(LEARNERS)} if policies else {})


def served(r: dict) -> float:
    """Vehicles entering road 4, past both merges, over the demand in the window."""
    return val(r, "passed") / (r["q"] * (r["steps"]) / 3600.0)


def stuck(a: dict):
    """Vehicles waiting beyond the runner's limit, the most at any checkpoint of a run, summed over an arm's runs (health.stuck_max).
    Teleporting is off on this plant, so `teleports` is 0 in every row and a stuck vehicle is what its check was for. None: rows
    written before rows carried the runner's health, which cannot be checked."""
    h = [r.get("health") for r in a.values()]
    if not any(h):
        return None
    if not all(h):
        raise SystemExit("some rows carry the runner's health and some do not: a sweep is read from rows of one code")
    return sum(x["stuck_max"] for x in h)


def read(T: dict, names: list, stuck_gate: bool = False) -> dict:
    """stuck_gate False keeps the registered clean rule (round_1_sweep.md); True, not yet approved by the author, also needs stuck_free."""
    per, controllable, clean = {}, [], []
    for q in LEVELS:
        A = {n: T[(f"T|{n}", q)] for n in names}
        nc = A["nc"]
        x = {n: {"delay": med(a, "all_delay"), "ttc": med(a, "ttc_net"), "served": float(np.median([served(r) for r in a.values()])),
                 "teleports": sum(val(r, "teleports") for r in a.values()), "collisions": sum(val(r, "collisions") for r in a.values()), "stuck": stuck(a)}
             for n, a in A.items()}
        for n in names:
            if n != "nc":
                x[n] |= {"delay_vs_nc": raw(A[n], nc, "all_delay", pct=P95), "ttc_vs_nc": raw(A[n], nc, "ttc_net", pct=P95)}
        hit = any(abs(e[0]) >= 10.0 and (e[1] > 0 or e[2] < 0) for n in ("p333", RULE) for e in (x[n]["delay_vs_nc"], x[n]["ttc_vs_nc"]))
        ok = all(x[n]["teleports"] == 0 and x[n]["collisions"] <= 2 for n in names) and max(x[n]["served"] for n in names) >= 0.90
        free = None if any(x[n]["stuck"] is None for n in names) else not any(x[n]["stuck"] for n in names)
        if stuck_gate and free is None:
            raise SystemExit(f"--stuck-gate needs rows that carry the runner's health; the rows at {q} veh/h carry none")
        ok = ok and (free or not stuck_gate)
        controllable += [q] if hit else []
        clean += [q] if ok else []
        per[str(q)] = {"arms": x, "controllable": hit, "clean": ok, "stuck_free": free}
    lo = min(controllable) if controllable else None
    hi = max(clean) if clean else None
    rng = [lo, hi] if lo is not None and hi is not None and lo <= hi else None
    return {"levels": per, "L": lo, "U": hi, "range": rng, "note": None if rng else "no range: goes to the author", **band(T, names, per),
            "stuck_gate": stuck_gate, "stuck_checked": all(x["stuck_free"] is not None for x in per.values()),
            "stuck_in_clean": [q for q in clean if per[str(q)]["stuck_free"] is False]}


def benefit(A: dict, nc: dict) -> bool:
    """At least 10 % less delay, or at least 10 % and 20 per run fewer TTC seconds, than no control, 95 % CI clear of 0 (V418)."""
    d, t = raw(A, nc, "all_delay", pct=P95), raw(A, nc, "ttc_net", pct=P95)
    return (d[0] >= 10.0 and d[1] > 0) or (t[0] >= 10.0 and t[1] > 0 and paired_median(nc, A, "ttc_net") >= 20.0)


def band(T: dict, names: list, per: dict) -> dict:
    """V418: the impact band (levels where p333, os1_15_10 or at least 4 of 5 policies benefit over no control), among clean levels,
    plus two grid levels on each side as edges where the impact should fade; the training range is the band with its edges."""
    pol = [n for n in names if n.startswith("d")]
    imp = {}
    for q in LEVELS:
        A = {n: T[(f"T|{n}", q)] for n in names}
        who = {n: benefit(A[n], A["nc"]) for n in names if n != "nc"}
        imp[str(q)] = {"rules": [n for n in ("p333", RULE) if who[n]], "policies": sum(who[n] for n in pol),
                       "impact": who["p333"] or who[RULE] or (len(pol) == LEARNERS and sum(who[n] for n in pol) >= 4)}
    ok = [q for q in LEVELS if imp[str(q)]["impact"] and per[str(q)]["clean"]]
    if not ok:
        return {"impact": imp, "band": None, "edges": None, "training_range": None}
    b = [min(ok), max(ok)]
    gaps = [q for q in LEVELS if b[0] <= q <= b[1] and q not in ok]
    edges = [q for q in (b[0] - 500, b[0] - 250, b[1] + 250, b[1] + 500) if q in LEVELS and per[str(q)]["clean"]]
    return {"impact": imp, "band": b, "gaps_in_band": gaps, "edges": edges, "training_range": [min([b[0], *edges]), max([b[1], *edges])]}


if __name__ == "__main__":
    mode, out, w = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
    pol = "--no-policies" not in sys.argv
    gate = "--stuck-gate" in sys.argv
    out.mkdir(parents=True, exist_ok=True)
    f = out / "sweep1.jsonl"
    if mode == "run":
        ps.matrix(arms(pol), LEVELS, SEEDS, f, w, str(out / "rd"))
    T = load(f)
    check_rows(T, len(SEEDS))
    names = [k.split("|")[1] for k in arms(pol)]
    r = read(T, names, gate)
    (out / "sweep1.json").write_text(json.dumps(r, indent=1))
    print("controllable:", [q for q, x in r["levels"].items() if x["controllable"]], flush=True)
    print("clean:", [q for q, x in r["levels"].items() if x["clean"]], flush=True)
    if not r["stuck_checked"]:
        print("stuck vehicles NOT checked: these rows carry no runner health, so clean rests on collisions and the served ratio alone", flush=True)
    if r["stuck_in_clean"]:
        print("WARNING: clean levels with a stuck vehicle (the clean rule does not read it without --stuck-gate):", r["stuck_in_clean"], flush=True)
    print("range rule (L, U):", r["range"] or r["note"], flush=True)
    print("impact band (V418):", r["band"], "gaps", r.get("gaps_in_band"), "edges", r["edges"], "training range", r["training_range"], flush=True)
