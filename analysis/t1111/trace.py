"""T1111: why do automated vehicles brake harder than the service limit? (protocol t1111.md, classes fixed before data)
usage: trace.py run OUT W | check OUT | read OUT"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from study import ARMS_TRACED, POLICY, STORED, load_scenarios
from v5b2.freeway.brake_trace import AGE_NONE, FIELDS

SKIP = {"name", "cfg", "over_trace"}
GAP = 0.5     # steps of one vehicle closer than this in time are one episode
WINDOW = 3.0
CLASSES = ("lane end", "speed cap", "own lane change", "cut-in", "new leader", "gap command rises", "leader brakes hard", "closing fast",
           "no leader near", "other")


def rows(out: Path) -> dict:
    R = {}
    for f in sorted(out.glob("trace_*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            R[r["name"]] = r
    return R


def stored(names: set) -> dict:
    R = {}
    for f in sorted(STORED.glob("*_[0-9].jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            if r["name"] in names:
                R[r["name"]] = r
    return R


def check(out: Path) -> int:
    """The trace must not change the run (V386): every traced row equals its stored T1108 row on every stored key, and the trace
    has as many steps as the row's own counter."""
    R = rows(out)
    S = stored(set(R))
    bad = 0
    for n in sorted(R):
        new = json.loads(json.dumps(R[n]))
        d = [k for k in S[n] if k not in SKIP and new.get(k) != S[n][k]] if n in S else ["no stored row"]
        steps = len(R[n]["over_trace"])
        sec = R[n].get("alks_b451_step", 0.0)
        dt = sec / steps if steps else 0.0
        ok = not d and (steps == 0 and sec == 0.0 or abs(dt - 0.1) < 1e-6)
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {n}: {len(S.get(n, {}))} keys, differing {d[:6]}; {steps} traced steps, counter {sec:.1f} s", flush=True)
    print(f"{len(R)} rows; " + ("ALL PASS" if not bad else f"{bad} FAILED"), flush=True)
    return bad


def episodes(trace: list) -> list:
    """Over-limit steps of one vehicle, contiguous within GAP, as lists of dict records in time order."""
    by = defaultdict(list)
    for x in trace:
        by[x[1]].append(dict(zip(FIELDS, x)))
    out = []
    for steps in by.values():
        steps.sort(key=lambda r: r["t"])
        cur = [steps[0]]
        for r in steps[1:]:
            if r["t"] - cur[-1]["t"] > GAP:
                out.append(cur)
                cur = [r]
            else:
                cur.append(r)
        out.append(cur)
    return out


def flags(ep: list) -> dict:
    """Every condition that holds at the first step of an episode; several may hold at once."""
    r = ep[0]
    lead = r["lead"] is not None
    new = r["lead_since"] <= WINDOW
    return {
        "lane end": r["road"] in ("3a", "4a") and r["lane"] == 0 and r["to_end"] <= 100.0,
        "speed cap": r["cap_drop_age"] <= 1.0 or r["over_allowed"] > 0.5,
        "own lane change": r["own_lc_age"] <= WINDOW,
        "cut-in": lead and new and r["lead_lc_age"] <= r["lead_since"] + 1.0,
        "new leader": lead and new,
        "gap command rises": r["tau_rise_age"] <= WINDOW,
        "leader brakes hard": lead and r["lead_a"] <= -4.5,
        "closing fast": lead and r["v"] - r["lead_v"] >= 5.0,
        "no leader near": not lead or r["gap"] / max(r["v"], 1.0) > 3.0,
    }


def classify(ep: list) -> str:
    """The first condition in CLASSES order that holds (fixed before data, t1111.md)."""
    f = flags(ep)
    return next((c for c in CLASSES[:-1] if f[c]), "other")


def read(out: Path) -> None:
    R = rows(out)
    sc = load_scenarios()
    arms = [a for a in ARMS_TRACED if all(f"{x['id']}|{a}" in R for x in sc)]
    groups = {a: [a] for a in arms if not a.startswith(POLICY)} | {POLICY: [a for a in arms if a.startswith(POLICY)]}
    print(f"scenarios {len(sc)}, arms {arms}\n")
    sec = {a: np.zeros((len(sc), len(CLASSES))) for a in arms}     # seconds per run and class
    flg = {a: Counter() for a in arms}
    tot = {a: 0.0 for a in arms}
    extra = {a: defaultdict(float) for a in arms}
    examples = defaultdict(list)
    for i, x in enumerate(sc):
        for a in arms:
            for ep in episodes(R[f"{x['id']}|{a}"]["over_trace"]):
                c, d = classify(ep), 0.1 * len(ep)
                sec[a][i, CLASSES.index(c)] += d
                tot[a] += d
                for k, v in flags(ep).items():
                    flg[a][k] += d * bool(v)
                r = ep[0]
                extra[a]["road " + r["road"]] += d
                extra[a]["bound" if r["bound"] else "unbound"] += d
                extra[a]["unbound within 3 s"] += d * (r["unbound_age"] <= WINDOW)
                extra[a]["speed < 5 m/s" if r["v"] < 5.0 else "speed 5-15 m/s" if r["v"] < 15.0 else "speed >= 15 m/s"] += d
                extra[a]["full emergency (-9 m/s² reached)"] += d * (min(s["a"] for s in ep) <= -8.99)
                extra[a]["leader " + r["lead_cls"]] += d
                extra[a]["period " + r["period"]] += d
                if len(examples[(a.rstrip("01234") if a.startswith(POLICY) else a, c)]) < 3:
                    examples[(a.rstrip("01234") if a.startswith(POLICY) else a, c)].append((x["id"], ep))
    mean = {g: np.mean([sec[a] for a in m], axis=0) for g, m in groups.items()}     # the policy: mean of its learners per scenario
    print("seconds per run by class (first condition that holds), mean over scenarios; the policy is the mean of its learners")
    print(f"{'class':<20}" + "".join(f"{g:>10}" for g in mean))
    for j, c in enumerate(CLASSES):
        print(f"{c:<20}" + "".join(f"{mean[g][:, j].mean():>10.2f}" for g in mean))
    print(f"{'total':<20}" + "".join(f"{mean[g].sum(1).mean():>10.2f}" for g in mean))
    if "nc" in mean:
        rng = np.random.default_rng(20261118)
        idx = rng.integers(0, len(sc), (5000, len(sc)))
        print("\nexcess over no control, seconds per run [95 % interval over scenarios], and its share of the arm's total excess")
        for g in mean:
            if g == "nc":
                continue
            D = mean[g] - mean["nc"]
            all_ = D.sum(1).mean()
            print(f"  {g}: total excess {all_:+.2f} s")
            for j, c in enumerate(CLASSES):
                lo, hi = np.percentile(D[idx, j].mean(1), [2.5, 97.5])
                print(f"    {c:<20}{D[:, j].mean():>+8.2f} [{lo:+.2f}, {hi:+.2f}]  {100.0 * D[:, j].mean() / all_ if all_ else float('nan'):>6.0f} %")
    print("\nshare of over-limit seconds on which each condition holds (conditions overlap), %")
    print(f"{'condition':<20}" + "".join(f"{a:>8}" for a in arms))
    for k in CLASSES[:-1]:
        print(f"{k:<20}" + "".join(f"{100.0 * flg[a][k] / tot[a] if tot[a] else 0.0:>8.0f}" for a in arms))
    print("\nother splits, % of the arm's over-limit seconds")
    for k in sorted({k for a in arms for k in extra[a]}):
        print(f"{k:<36}" + "".join(f"{100.0 * extra[a][k] / tot[a] if tot[a] else 0.0:>8.0f}" for a in arms))
    print("\nexamples (first step of up to 3 episodes per arm and class): check that a class is what its name says")
    for (a, c), eps in sorted(examples.items()):
        for sid, ep in eps:
            r = ep[0]
            print(f"  {a} | {c} | {sid} t={r['t']} {r['veh']} {0.1 * len(ep):.1f} s a={r['a']} v={r['v']} {r['road']}_{r['lane']} to_end={r['to_end']} "
                  f"tau={r['tau']} rise_age={r['tau_rise_age']} bound={r['bound']} unbound_age={r['unbound_age']} lead={r['lead_cls']} "
                  f"gap={r['gap']} lead_v={r['lead_v']} lead_a={r['lead_a']} lead_since={r['lead_since']} lead_lc={r['lead_lc_age']} "
                  f"own_lc={r['own_lc_age']} cap_age={r['cap_drop_age']} over={r['over_allowed']} {r['period']}")


if __name__ == "__main__":
    mode, out = sys.argv[1], Path(sys.argv[2])
    if mode == "run":
        from evaluate_slice import slice_run
        slice_run("trace", 0, out, int(sys.argv[3]), rows=load_scenarios(), arm_list=ARMS_TRACED)
    elif mode == "check":
        sys.exit(1 if check(out) else 0)
    elif mode == "read":
        read(out)
    else:
        sys.exit(__doc__)
