"""T1115: does a slower return of the gap command remove the hard braking after cut-ins? (protocol t1115.md, fixed before data)
usage: screen.py smoke OUT | run OUT W | check OUT | read OUT"""
import json
import sys
from pathlib import Path

import numpy as np

from study import BASE, BASE_RATE, CHECK_ARMS, LEARNER_ARMS, POLICY, RATES, RULES, RUN_ARMS, STORED, load_scenarios, split
from v5b2.freeway.brake_trace import FIELDS

SKIP = {"name", "cfg", "over_trace"}
A, TAU, RISE = FIELDS.index("a"), FIELDS.index("tau"), FIELDS.index("tau_rise_age")
HARD, WINDOW = 5.0, 3.0
GROUPS = {a: [a] for a in RULES} | {POLICY: LEARNER_ARMS}
# measure -> (value of a row, smallest relative rise in % that counts as a cost; None: not in the cost call)
MEASURES = {
    "over the limit, s": (lambda r: 0.1 * len(r["over_trace"]), None),
    "harder than 5 m/s², s": (lambda r: 0.1 * sum(x[A] < -HARD for x in r["over_trace"]), None),
    "of which within 3 s of a rise, s": (lambda r: 0.1 * sum(x[A] < -HARD and x[RISE] <= WINDOW for x in r["over_trace"]), None),
    "delay": (lambda r: r["all_delay"], 1.0),
    "delay, worst 5 %": (lambda r: r["delay_p95"], 1.0),
    "served": (lambda r: r["passed"], None),
    "TTC < 3 s": (lambda r: r["ttc_net"], 5.0),
    "TTC < 2 s": (lambda r: r.get("ttc2", 0.0), 5.0),
    "squared acceleration": (lambda r: r["a2"] / r["vs"], None),
    "jerk": (lambda r: r["jerk"] / r["vs"], None),
    "collisions": (lambda r: r["collisions"], None),
    "full emergency events": (lambda r: r.get("alks_full_events", 0.0), None),
}
CAUSE = "harder than 5 m/s², s"
BETWEEN = ("over the limit, s", "harder than 5 m/s², s", "squared acceleration", "TTC < 3 s", "TTC < 2 s", "delay")


def load(d: Path, pattern: str) -> dict:
    R = {}
    for f in sorted(d.glob(pattern)):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            R[r["name"]] = r
    return R


def stored(names: set) -> dict:
    return {n: r for n, r in load(STORED, "*_[0-9].jsonl").items() if n in names}


def on_grid(tau: float, rate: float) -> bool:
    k = (tau - 0.8) / rate
    return abs(k - round(k)) < 1e-6


def check(out: Path) -> int:
    """Protocol checks: the two identity sets equal their stored rows, the trace has as many steps as the row's counter, and the
    traced gap commands lie on the rate's grid with some off the plant's 0.2-s grid."""
    R = load(out, "rate_*.jsonl")
    S = stored({n.split("@")[0] for n in R})
    bad, off = [], {}
    for n in sorted(R):
        sid_arm, arm = n.split("@")[0], n.rsplit("|", 1)[1]     # a scenario id has a bar of its own
        a, rate = split(arm)
        tr = R[n]["over_trace"]
        sec = R[n].get("alks_b451_step", 0.0)
        if not (len(tr) == 0 and sec == 0.0 or len(tr) and abs(sec / len(tr) - 0.1) < 1e-6):
            bad.append(f"{n}: {len(tr)} traced steps, counter {sec:.1f} s")
        if arm in CHECK_ARMS:
            new = json.loads(json.dumps(R[n]))
            d = [k for k in S[sid_arm] if k not in SKIP and new.get(k) != S[sid_arm][k]] if sid_arm in S else ["no stored row"]
            if d:
                bad.append(f"{n}: differs from its stored row on {d[:6]}")
        if a != "nc":
            if not all(on_grid(x[TAU], rate) for x in tr):
                bad.append(f"{n}: a gap command off the {rate}-s grid")
            off[arm] = off.get(arm, 0) + sum(not on_grid(x[TAU], BASE_RATE) for x in tr)
    for arm, k in sorted(off.items()):
        slow = split(arm)[1] != BASE_RATE
        if slow != (k > 0):
            bad.append(f"{arm}: {k} traced gap commands off the 0.2-s grid")
        print(f"{arm}: {k} traced gap commands off the 0.2-s grid", flush=True)
    for b in bad:
        print("FAIL", b, flush=True)
    want = len(load_scenarios()) * len(RUN_ARMS)
    print(f"{len(R)} of {want} rows; " + ("ALL PASS" if not bad else f"{len(bad)} FAILED"), flush=True)
    return len(bad)


def calls(base: np.ndarray, new: np.ndarray, idx: np.ndarray) -> dict:
    """Paired difference of the means over scenarios, with its interval and its size in % of the mean at the plant's rate."""
    D = new - base
    lo, hi = np.percentile(D[idx].mean(1), [2.5, 97.5])
    m = float(base.mean())
    return {"base": m, "new": float(new.mean()), "d": float(D.mean()), "lo": float(lo), "hi": float(hi), "pct": 100.0 * float(D.mean()) / m if m else float("nan")}


def cause(c: dict) -> bool:
    return c["new"] <= 0.5 * c["base"] and c["hi"] < 0


def cost(c: dict, margin: float) -> bool:
    return c["pct"] >= margin and c["lo"] > 0


def read(out: Path) -> None:
    R = load(out, "rate_*.jsonl")
    for n, r in load(BASE, "trace_*.jsonl").items():
        R[f"{n}@{BASE_RATE}"] = r
    sc = load_scenarios()
    rates = (BASE_RATE,) + RATES
    V = {m: {(g, r): np.mean([[f(R[f"{x['id']}|{a}@{r}"]) for x in sc] for a in mem], axis=0) for g, mem in GROUPS.items() for r in rates}
         for m, (f, _) in MEASURES.items()}     # the policy: mean of its learners per scenario
    nc = {m: np.array([f(R[f"{x['id']}|nc@{BASE_RATE}"]) for x in sc]) for m, (f, _) in MEASURES.items()}
    idx = np.random.default_rng(20261118).integers(0, len(sc), (5000, len(sc)))
    print(f"scenarios {len(sc)}; arms {list(GROUPS)}; rates {rates} s per second; no control at 0.2 beside them\n")
    C = {}
    for m, (_, margin) in MEASURES.items():
        print(f"{m}: mean per run; below it the difference to the same arm at 0.2 in % [95 % interval of the difference, in the measure's unit]")
        print(f"{'':<8}" + "".join(f"{r:>30}" for r in rates) + f"{'no control':>14}")
        for g in GROUPS:
            line = f"{g:<8}{V[m][(g, BASE_RATE)].mean():>30.2f}"
            for r in RATES:
                c = C[(m, g, r)] = calls(V[m][(g, BASE_RATE)], V[m][(g, r)], idx)
                line += f"{c['new']:>10.2f} {c['pct']:>+6.1f} % [{c['lo']:+.2f}, {c['hi']:+.2f}]".rjust(30)
            print(line + (f"{nc[m].mean():>14.2f}" if g == list(GROUPS)[0] else ""))
        print()
    print("calls (t1115.md)")
    for r in RATES:
        ok = True
        for g in GROUPS:
            ca = cause(C[(CAUSE, g, r)])
            co = [m for m, (_, margin) in MEASURES.items() if margin is not None and cost(C[(m, g, r)], margin)]
            if V["collisions"][(g, r)].sum() > V["collisions"][(g, BASE_RATE)].sum():
                co.append("collisions")
            ok &= ca and not co
            print(f"  rate {r}, {g}: the rise is the cause: {'yes' if ca else 'no'}; cost: {', '.join(co) if co else 'none'}")
        print(f"  rate {r}: {'USABLE' if ok else 'not usable'}")
    print("\nthe policy against each rule at the same rate, and against no control at 0.2: difference in % of the opponent's mean [95 %]; minus = the policy has less")
    for m in BETWEEN:
        print(f"  {m}")
        for o in RULES + ["nc"]:
            line = f"    {o:<6}"
            for r in rates:
                base = nc[m] if o == "nc" else V[m][(o, r)]
                c = calls(base, V[m][(POLICY, r)], idx)
                k = 100.0 / c["base"] if c["base"] else float("nan")
                line += f"  {r}: {c['pct']:+.1f} [{k * c['lo']:+.1f}, {k * c['hi']:+.1f}]"
            print(line)


if __name__ == "__main__":
    mode, out = sys.argv[1], Path(sys.argv[2])
    if mode in ("smoke", "run"):
        from evaluate_slice import slice_run
        if mode == "smoke":     # two runs that the batch then skips: the rate must show in the traced gap commands
            slice_run("rate", 0, out, 2, rows=load_scenarios()[:1], arm_list=["3ex2@0.05", f"{LEARNER_ARMS[0]}@0.02"])
        else:
            slice_run("rate", 0, out, int(sys.argv[3]), rows=load_scenarios(), arm_list=RUN_ARMS)
    elif mode == "check":
        sys.exit(1 if check(out) else 0)
    elif mode == "read":
        read(out)
    else:
        sys.exit(__doc__)
