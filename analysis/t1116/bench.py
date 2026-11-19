"""T1116: run the benchmark and its stress tests (protocol t1116_bench.md).
usage: bench.py pinned | smoke OUT W | run OUT W K [K ...] | count OUT"""
import hashlib
import json
import sys
from pathlib import Path

from study import CONDITIONS, NEW_MPC, PINNED, SEEDS_BENCH, SLICES, STRESS, bench_arms, bench_scenario, mpc_spec, s8, slice_rows

SMOKE_ARMS = ["nc", "3ex2"]
TAU_RATIO = {"close": 0.875, "rain": 1.23}     # mean human-car tau against nominal (close: scale 0.7 over 0.8)


def pinned() -> int:
    """The ten policies and MPC-F2's model are the files the laptop holds."""
    bad = 0
    files = {s8.RUNS / rel: want for rel, want in PINNED.items()} | {Path(mpc_spec()["model"]): mpc_spec()["model_sha256"]}
    for f, want in sorted(files.items()):
        got = hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None
        bad += got != want
        if got != want:
            print(f"FAIL {f}: here {got}, expected {want}", flush=True)
    print(f"{len(files)} model files; " + ("ALL PASS" if not bad else f"{bad} FAILED"), flush=True)
    return bad


def rows(f: Path) -> dict:
    return {r["name"]: r for r in map(json.loads, f.read_text().splitlines())} if f.exists() else {}


def per_car(r: dict, key: str, cls: str = "hdv_car") -> float:
    return r.get(f"rb_{key}_{cls}", 0.0) / max(r.get(f"rb_n_{cls}", 0.0), 1.0)


def smoke_checks(cond: str, arm: str, r: dict, nom: dict) -> list:
    """(passed, what was read) per check: the condition's change must show in the row, r against its nominal twin nom."""
    from checks import compare
    spec, out = CONDITIONS[cond], []
    diff = [k for k in compare(r, nom) if k != "pert_log"]
    log = r.get("pert_log") or []
    part = log[1][1] if len(log) == 2 and isinstance(log[1], list) and len(log[1]) == 2 and isinstance(log[1][0], str) else None
    if cond == "outage" and arm == "nc":     # no control has no command, so losing the link must change nothing: the two perturbations together leave the run as it was
        out.append((not diff, f"no control is unchanged by the outage beside training's slowdown: differing keys {diff[:6]}"))
    else:
        out.append((r["all_delay"] != nom["all_delay"] and bool(diff), f"the run differs from its nominal twin on {len(diff)} keys"))
    dem, dem0 = sum(r["dem_per_min"]), sum(nom["dem_per_min"])
    if "levels" in spec:
        out.append((all(spec["levels"][0] <= q <= spec["levels"][1] for q in r["ramp"]) and dem > 1.08 * dem0, f"demand levels {r['ramp']}, vehicles {dem} against {dem0}"))
    if "share" in spec:
        out.append((spec["share"][0] <= r["share"] <= spec["share"][1] and r["rb_n_alks"] < nom["rb_n_alks"], f"share {r['share']:.3f}, ALKS {r['rb_n_alks']:.0f} against {nom['rb_n_alks']:.0f}"))
    if "wave" in spec:
        ok = part is not None and log[1][0] == "surge" and part[0][0] == "profile" and abs(dem / dem0 - 1.0) < 0.03 and r["dem_per_min"] != nom["dem_per_min"]
        out.append((ok, f"demand profile replaced, vehicles {dem} against {dem0} (equal mean)"))
    if cond == "bursts":
        # the row's demand per minute is counted before the regrouping, so it equals the twin's; the route file carries the grouped departures
        out.append((part is not None and log[1][0] == "burst", f"burst part present, log {log[1] if len(log) == 2 else None}"))
    if cond == "slow_trucks":
        out.append((part is not None and len(part) == spec["add"]["n"], f"capped trucks {len(part) if part is not None else None}"))
    if cond == "phantom":
        out.append((part is not None and len(part) >= 5, f"braking events {len(part) if part is not None else None}"))
    if cond == "outage":
        out.append((part == [[900, True], [1020, False]], f"outage log {part}"))
    if cond == "hard_slowdown":
        ok = bool(log) and log[0][0] == "drawn" and 400.0 <= log[0][1] <= 1000.0 and log[0][2] == 300.0
        out.append((ok, f"slowdown drawn {log[0] if log else None}"))
    if cond == "bold":
        lc = {k: per_car(r, "lc", k) for k in ("hdv_car", "truck", "alks")}
        out.append((abs(lc["hdv_car"] - 2.0) < 1e-6 and abs(lc["truck"] - 1.4) < 1e-6 and abs(lc["alks"] - 1.4) < 1e-6, f"lcAssertive {lc}"))
    if cond in TAU_RATIO:
        ratio = per_car(r, "tau") / max(per_car(nom, "tau"), 1e-9)
        out.append((abs(ratio - TAU_RATIO[cond]) < 0.02 and r.get("rb_bad_tau", 1.0) == 0, f"mean human-car tau against nominal {ratio:.4f} (want {TAU_RATIO[cond]})"))
    if cond == "rain":
        out.append((r.get("rb_capped_hdv_car", 0.0) == r["rb_n_hdv_car"] > 0, f"human cars with the weather cap {r.get('rb_capped_hdv_car', 0.0):.0f} of {r['rb_n_hdv_car']:.0f}"))
    return out


def smoke(out: Path, w: int) -> int:
    """One seed, no control and 3ex2 under every condition with the read-back on; MPC-F2 and one policy on the nominal scenario."""
    from checks import compare
    from evaluate_slice import slice_run
    seed = SEEDS_BENCH[0]
    sc = [bench_scenario(seed, c) | {"readback": True} for c in CONDITIONS]
    slice_run("smoke", 0, out, w, rows=sc, arm_list=SMOKE_ARMS)
    twin = [bench_scenario(seed) | {"id": f"twin|{seed}"}]
    slice_run("twin", 0, out, w, rows=twin, arm_list=SMOKE_ARMS + [NEW_MPC, "V0c0", "M5c0"])
    S, T, bad = rows(out / "smoke_0.jsonl"), rows(out / "twin_0.jsonl"), 0
    for a in SMOKE_ARMS:     # the read-back must not change the run it reads
        d = compare(S[f"nominal|{seed}|{a}"], T[f"twin|{seed}|{a}"])
        bad += bool(d)
        print(f"{'PASS' if not d else 'FAIL'} read-back leaves the nominal {a} row unchanged: differing {d[:8]}", flush=True)
    for a in (NEW_MPC, "V0c0", "M5c0"):
        r = T.get(f"twin|{seed}|{a}", {})
        ok = r.get("passed", 0) > 0 and (a != NEW_MPC or bool(r.get("ctrl_log")))
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {a} runs on the nominal scenario: served {r.get('passed')}, delay {r.get('all_delay')}", flush=True)
    for cond in STRESS:
        for a in SMOKE_ARMS:
            for ok, text in smoke_checks(cond, a, S[f"{cond}|{seed}|{a}"], S[f"nominal|{seed}|{a}"]):
                bad += not ok
                print(f"{'PASS' if ok else 'FAIL'} {cond} {a}: {text}", flush=True)
    print("ALL PASS" if not bad else f"{bad} FAILED", flush=True)
    return bad


def count(out: Path) -> None:
    n = {k: len(rows(out / f"b_{k}.jsonl")) for k in range(SLICES)}
    want = {k: len(slice_rows(k)) * len(bench_arms()) for k in range(SLICES)}
    print(f"rows {sum(n.values())} of {sum(want.values())}; slices done {[k for k in n if n[k] == want[k]]}; partial {[(k, n[k]) for k in n if 0 < n[k] < want[k]]}")


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "pinned":
        sys.exit(1 if pinned() else 0)
    out = Path(sys.argv[2])
    if mode == "smoke":
        sys.exit(1 if smoke(out, int(sys.argv[3])) else 0)
    elif mode == "run":
        from evaluate_slice import slice_run
        for k in map(int, sys.argv[4:]):
            slice_run("b", k, out, int(sys.argv[3]), rows=slice_rows(k), arm_list=bench_arms())
    elif mode == "count":
        count(out)
    else:
        sys.exit(__doc__)
