"""T1116: what the collisions in the benchmark rows were (protocol t1116_bench.md §9).
usage: collisions.py run OUT STORED W | check OUT STORED | read OUT"""
import json
import sys
from collections import Counter
from pathlib import Path

from study import bench_scenario, jobs

SKIP = {"name", "cfg", "coll_trace"}
WINDOW = 3.0
HARD = -4.5
SLOW = 5.0
CLASSES = ("collider changed lane", "victim changed lane", "rear-end, victim braked hard", "rear-end, victim slow", "other")


def stored_rows(stored: Path, want=None) -> dict:
    """Stored rows with a collision, or the named ones."""
    R = {}
    for f in sorted(stored.glob("b_*.jsonl")):
        for line in f.read_text().splitlines():
            if want is None and '"collisions": 0,' in line:
                continue
            r = json.loads(line)
            if (r["collisions"] > 0) if want is None else (r["name"] in want):
                R[r["name"]] = r
    return R


def traced_jobs(names: list, rd: str) -> list:
    out = []
    for n in sorted(names):
        cond, seed, arm = n.split("|")
        (name, c, q, s, d), = jobs([bench_scenario(int(seed), cond)], [arm], rd)
        assert name == n
        out.append((name, c | {"trace_coll": True}, q, s, d))
    return out


def rows(out: Path) -> dict:
    f = out / "traced.jsonl"
    return {r["name"]: r for r in map(json.loads, f.read_text().splitlines())} if f.exists() else {}


def differing(new: dict, old: dict) -> list:
    return [k for k in old if k not in SKIP and new.get(k) != old[k]]


def check(out: Path, stored: Path) -> int:
    """The trace must not change the run (V386). Used: collision count and delay equal the stored row's, and one record per collision."""
    R = rows(out)
    names = json.loads((out / "names.json").read_text())
    S = stored_rows(stored, set(names))
    bad = 0
    for n in names:
        if n not in R:
            d, ok = ["no traced row"], False
        else:
            d = differing(R[n], S[n])
            ok = R[n]["collisions"] == S[n]["collisions"] == len(R[n]["coll_trace"]) and R[n]["all_delay"] == S[n]["all_delay"]
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {n}: differing keys {d[:8]}{' and more' if len(d) > 8 else ''}", flush=True)
    print(f"{len(names)} runs; " + ("ALL PASS" if not bad else f"{bad} FAILED"), flush=True)
    return bad


def classify(e: dict) -> str:
    """The first condition in CLASSES order that holds (fixed before data, §9)."""
    if e["collider"]["lc_age"] <= WINDOW:
        return CLASSES[0]
    if e["victim"]["lc_age"] <= WINDOW:
        return CLASSES[1]
    last = [h[5] for h in e["victim"]["hist"] if h[0] >= e["t"] - WINDOW]
    if last and min(last) <= HARD:
        return CLASSES[2]
    if e["victim_speed"] < SLOW:
        return CLASSES[3]
    return CLASSES[4]


def bumper_gap(e: dict):
    """Victim's rear to collider's front at the event, m; None if they are not on one lane or a length is missing."""
    c, v = e["collider"], e["victim"]
    if not c["hist"] or not v["hist"] or c["hist"][-1][1:3] != v["hist"][-1][1:3] or v.get("length") is None:
        return None
    return v["hist"][-1][3] - v["length"] - c["hist"][-1][3]


def group(arm: str) -> str:
    return arm[:2] if arm[:2] in ("V0", "M5") else arm


def line(h: list) -> str:
    return f"t={h[0]:.1f} {h[1]}_{h[2]} x={h[3]:.1f} v={h[4]:.1f} a={h[5]:+.1f} tau={h[6]:.2f}"


def read(out: Path) -> None:
    R = rows(out)
    ev = [(n, e) for n in sorted(R) for e in R[n]["coll_trace"]]
    by_class, by_arm, kinds, merge = Counter(), Counter(), Counter(), Counter()
    print(f"{len(R)} runs, {len(ev)} collisions\n")
    print("| condition | seed | arm | t, s | period | class | collider -> victim | lane | to lane end, m | speeds, m/s | collider gap setting, s (level) | lane change ago, s: collider, victim | SUMO type |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for n, e in ev:
        cond, seed, arm = n.split("|")
        c, v, k = e["collider"], e["victim"], classify(e)
        by_class[k] += 1
        by_arm[(group(arm), k)] += 1
        kinds[(c["kind"], v["kind"])] += 1
        merge[e["lane"]] += 1
        tau = c["hist"][-1][6] if c["hist"] else float("nan")
        age = lambda x: "-" if x["lc_age"] > 900 else f"{x['lc_age']:.1f}"
        print(f"| {cond} | {seed} | {arm} | {e['t']:.1f} | {e['period']} | {k} | {c['kind']} -> {v['kind']} | {e['lane']} | {e['lane_len'] - e['pos']:.0f} | "
              f"{e['collider_speed']:.1f}, {e['victim_speed']:.1f} | {tau:.2f} ({c['level']}) | {age(c)}, {age(v)} | {e['type']} |")
    gaps = [(bumper_gap(e), e["collider"].get("min_gap")) for _, e in ev]
    known = sorted(g for g, _ in gaps if g is not None)
    if known:
        print(f"\nbumper gap at the event, m ({len(known)} of {len(ev)} on one lane): min {known[0]:.2f}, median {known[len(known) // 2]:.2f}, max {known[-1]:.2f}; "
              f"at or under 0 (contact): {sum(g <= 0 for g in known)}; under the collider's minimum gap: {sum(g < m for g, m in gaps if g is not None and m is not None)}; "
              f"collider minimum gap {sorted({m for _, m in gaps if m is not None})}")
    print("\nby class: " + ", ".join(f"{k} {by_class[k]}" for k in CLASSES))
    arms = sorted({a for a, _ in by_arm})
    print("\n| arm | " + " | ".join(CLASSES) + " | total |\n|" + "---|" * (len(CLASSES) + 2))
    for a in arms:
        print(f"| {a} | " + " | ".join(str(by_arm[(a, k)]) for k in CLASSES) + f" | {sum(by_arm[(a, k)] for k in CLASSES)} |")
    print("\ncollider -> victim: " + ", ".join(f"{a} -> {b} {x}" for (a, b), x in kinds.most_common()))
    print("lane: " + ", ".join(f"{k} {x}" for k, x in merge.most_common()))
    print("\nlast 3 s of each event, every 0.5 s (collider / victim): check that a class is what its name says")
    for n, e in ev:
        print(f"\n{n} t={e['t']} {classify(e)}")
        for side in ("collider", "victim"):
            h = [x for x in e[side]["hist"] if x[0] >= e["t"] - WINDOW - 1e-6]
            print(f"  {side} {e[side]['id']} {e[side]['kind']}: " + "; ".join(line(x) for x in h[::5] + ([h[-1]] if h and (len(h) - 1) % 5 else [])))


if __name__ == "__main__":
    mode, out = sys.argv[1], Path(sys.argv[2])
    if mode == "run":
        from evaluate_slice import done_names, run
        out.mkdir(parents=True, exist_ok=True)
        nf = out / "names.json"
        if not nf.exists():
            nf.write_text(json.dumps(sorted(stored_rows(Path(sys.argv[3])))))
        names = json.loads(nf.read_text())
        f = out / "traced.jsonl"
        done = done_names(f)
        print(len(names), "runs with a collision", flush=True)
        failed = run([j for j in traced_jobs(names, str(out / "rd")) if j[0] not in done], f, int(sys.argv[4]))
        sys.exit(1 if failed else 0)
    elif mode == "check":
        sys.exit(1 if check(out, Path(sys.argv[3])) else 0)
    elif mode == "read":
        read(out)
    else:
        sys.exit(__doc__)
