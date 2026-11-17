"""T1107 checks before the long runs (protocol §9, items 2-8). Each prints PASS or FAIL lines and exits 1 on a failure. All run on rented
machines (V483).
usage: checks.py MODE OUT [ARG]
  t3        stored rows reproduce on every key; two new-path scenarios run twice and agree (writes t3_newpath.jsonl for `compare`)
  compare   ARG = another machine's t3_newpath.jsonl: equal on every numeric key
  identity  ARG = the old code's folder (v5b2 07cb891): one update in baseline-v3's mode gives identical weights, and the route file at 50 %
            is byte-identical
  t0        truck-ALKS counts at 0.95 and 1.0, their bodies, cap and command (§9.4)
  gate      T-D8 on the 20 smoke seeds at 100 % under no control and p333; then the ramp and slowdown check (§9.6)
  smoke     training mode, 2 updates, M1, M4 and M6 (§9.7)
  timing    ARG = $/h: one update of M4 with 5 learners, and the 56 arms on three scenarios; projected time and cost (§9.8)"""
import json
import math
import multiprocessing as mp
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from study import DATA, ENV_V3, GAMMA, LAM, LEARNERS, LEVELS, NET_SEED, PER_WINDOW, RUNS, SEEDS_SMOKE, SHARE_RANGE, TRAININGS, WINDOWS, arm_cfg, arm_names, draws, env_for
from v5b2.freeway import environments as be, evaluate as ps, train_per_cav as ct, vehicles as fl
from v5b2.freeway import merge_bind_check as bm

PY = sys.executable
SKIP = {"name", "cfg"}
SHORT = {"episode": 150.0, "warm": 120.0, "seeds": [SEEDS_SMOKE[0]]}
INCUMBENT = "/home/catalin/work/phd/v5b1_runs/baseline_v3/conf3/train/C0_final.pt"     # the read-only copy round 1's T3 used
CAP = fl.TRUCK_MAX + 1e-6


def pool(jobs: list, w: int) -> list:
    with ProcessPoolExecutor(w, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex:
        return list(ex.map(ps.run_one, jobs))


def compare(new: dict, old: dict) -> list:
    new = json.loads(json.dumps(new))
    return [k for k in old if k not in SKIP and new.get(k) != old[k]]


def say(ok: bool, what: str) -> list:
    print(f"{'PASS' if ok else 'FAIL'} {what}", flush=True)
    return [] if ok else [what.split(":")[0]]


def newpath_jobs(rd: str) -> list:
    """§9.2: 100 % with a rising ramp and a slowdown, and 37.5 % with a falling ramp."""
    s = SEEDS_SMOKE[1]
    return [("NP|100|p333", arm_cfg("p333", 1.0, (4600.0, 5900.0), {"kind": "slowdown", "edge": "4", "limit_kmh": 40.0, "dur": 120.0, "times": [700.0], "taper": 20.0}), 4600.0, s, rd),
            ("NP|375|nc", arm_cfg("nc", 0.375, (5800.0, 4700.0)), 5800.0, s, rd)]


def t3(out: Path, w: int = 4) -> list:
    rd = str(out / "rd")
    stored = json.loads((DATA / "t3_rows.json").read_text())
    jobs = []
    for k, r in stored.items():
        c = json.loads(json.dumps(r["cfg"]))
        if r["name"] == "X2|d0":
            c["ctrl"]["pt"] = INCUMBENT
        jobs.append((r["name"], c, r["q"], r["seed"], rd))
    got = {r["name"]: r for r in pool(jobs, w)}
    bad = []
    for r in stored.values():
        diff = compare(got[r["name"]], r)
        bad += say(not diff, f"T3 {r['name']}: {len(r) - len(SKIP)} keys, differing {diff[:8]}")
    a, b = pool(newpath_jobs(rd), w), pool(newpath_jobs(rd), w)
    for x, y in zip(a, b):
        diff = compare(x, json.loads(json.dumps(y)))
        bad += say(not diff, f"T3 {x['name']} twice on this machine: differing {diff[:8]}")
    (out / "t3_newpath.jsonl").write_text("".join(json.dumps(r) + "\n" for r in a))
    return bad


def cross(out: Path, other: Path) -> list:
    mine = {json.loads(x)["name"]: json.loads(x) for x in (out / "t3_newpath.jsonl").read_text().splitlines()}
    theirs = {json.loads(x)["name"]: json.loads(x) for x in other.read_text().splitlines()}
    bad = []
    for n in mine:
        diff = [k for k, v in mine[n].items() if isinstance(v, (int, float)) and theirs[n].get(k) != v]
        bad += say(n in theirs and not diff, f"T3 {n} across machines: differing {diff[:8]}")
    return bad


def identity(out: Path, old: Path) -> list:
    """§9.3: one pilot and one update in baseline-v3's mode with the old and the new code; and the route file at 50 %."""
    env = json.dumps({**ENV_V3, **SHORT})
    res, bad = {}, []
    for tag, code in (("old", old), ("new", Path.cwd())):
        d = out / f"identity_{tag}"
        shutil.rmtree(d, ignore_errors=True)
        cmd = [PY, "-m", "v5b2.freeway.train_per_cav", "train", "--out", str(d), "--learner", "0", "--updates", "1", "--n-envs", "1", "--env", env,
               "--levels", json.dumps([5300.0]), "--gamma", str(GAMMA), "--lam", str(LAM), "--net-seed", str(NET_SEED)]
        run_env = {**os.environ, "PYTHONPATH": str(code), "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run(cmd, cwd=code, env=run_env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        res[tag] = torch.load(d / "C0_final.pt", map_location="cpu")
        res[tag + "_pilot"] = json.loads((d / "C0_pilot.json").read_text())
        script = ("import sys, json; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from v5b2.freeway import merge_bind_check as bm, vehicles as fl; "
                  "cfg = bm.setup(0.5, 0.1); fl.tune(json.loads(sys.argv[2])); fl.FleetDemand(int(sys.argv[3]), [(0.0, 1800.0, 5300.0)], cfg).write(Path(sys.argv[4]))")
        subprocess.run([PY, "-c", script, str(code), json.dumps(ENV_V3["plant"]), str(SEEDS_SMOKE[0]), str(out / f"route_{tag}.xml")], cwd=code, env=run_env, check=True)
    a, b = res["old"]["net"], res["new"]["net"]
    diff = [k for k in a if not torch.equal(a[k], b[k])] + sorted(set(a) ^ set(b))
    ok = not diff and res["old"]["scale"] == res["new"]["scale"] and res["old_pilot"] == res["new_pilot"]
    bad += say(ok, f"identity of the training path: weights differ in {diff}, scale and pilot statistics equal {ok or 'no'}")
    same = (out / "route_old.xml").read_bytes() == (out / "route_new.xml").read_bytes()
    bad += say(same, "route file at 50 % byte-identical to the old code's")
    return bad


def expected_talks(seed: int, n: int, share: float) -> int:
    """The class uniforms of the first n vehicles, drawn again: trucks with u + 0.925 < share, or all trucks at 1.0."""
    rc = fl._rng(seed, "class")
    u = [rc.random() for _ in range(n)]
    return sum(x < fl.B_TRUCK_SHARE and (share >= 1.0 or x + (1.0 - fl.B_TRUCK_SHARE) < share) for x in u)


def t0(out: Path, w: int = 4) -> list:
    bad = []
    s = SEEDS_SMOKE[2]
    for share in (0.925, 0.95, 1.0):
        cfg = bm.setup(share, 0.1)
        dem = fl.FleetDemand(s, [(0.0, 1800.0, 5300.0)], cfg)
        got = [v for v in dem.veh if v.truck_body]
        want = expected_talks(s, len(dem.veh), share)
        trucks = sum(v.cls == "truck" for v in dem.veh)
        cars_h = sum(v.cls == "hdv_car" for v in dem.veh)
        ok = len(got) == want and all(v.cls == "alks" and v.length >= fl.TRUCK_LEN[0] and v.desired <= CAP for v in got) and cars_h == 0
        bad += say(ok, f"T0 assignment at {share}: truck-ALKS {len(got)} (expected {want}), human trucks {trucks}, human cars {cars_h}")
    cfg = bm.setup(0.5, 0.1)
    bad += say(not any(v.truck_body for v in fl.FleetDemand(s, [(0.0, 1800.0, 5300.0)], cfg).veh), "T0 no truck-ALKS at 50 %")
    rows = pool([("T0|100|p333", arm_cfg("p333", 1.0, (5300.0, 5300.0)), 5300.0, s, str(out / "rd"))], w)
    r = rows[0]
    ok = r.get("talks_n", 0) > 0 and r.get("talks_vmax", 99.0) <= CAP and r.get("talks_cap_max", 99.0) <= CAP and r.get("talks_s", 0) > 0 and r.get("talks_cmd_s", 0) > 0
    bad += say(ok, f"T0 at 100 % under p333: {r.get('talks_n')} truck-ALKS, fastest {r.get('talks_vmax')} m/s, highest cap {r.get('talks_cap_max')} m/s, "
                   f"seconds seen {r.get('talks_s')}, at the commanded headway {r.get('talks_cmd_s')}")
    return bad


def gate(out: Path, w: int) -> list:
    """T-D8, then §9.6."""
    rd, bad = str(out / "rd"), []
    jobs = []
    for s in SEEDS_SMOKE:
        q0, q1, _ = draws(s, 1.0, 1.0)
        jobs += [(f"G|{s}|{a}", arm_cfg(a, 1.0, (q0, q1)), q0, s, rd) for a in ("nc", "p333")]
    rows = pool(jobs, w)
    (out / "gate.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    coll = [r["name"] for r in rows if r.get("talks_coll_steps", 0) > 0]
    fast = [r["name"] for r in rows if r.get("talks_vmax", 0.0) > CAP or r.get("talks_cap_max", 0.0) > CAP]
    bad += say(not coll and not fast and all(r.get("talks_n", 0) > 0 for r in rows), f"gate T-D8 on {len(rows)} runs: collisions with a truck-ALKS in {coll}, above 25 m/s in {fast}")
    for kind, ramp in (("rising", (4600.0, 5900.0)), ("falling", (5900.0, 4600.0)), ("flat", (5300.0, 5300.0))):
        prof = be.ramp_profile(ramp, 300.0, 1800.0)
        dem = fl.FleetDemand(SEEDS_SMOKE[3], prof, bm.setup(0.5, 0.1))
        z = []
        for t0_, t1_, q in prof[1:]:
            lam = q * (t1_ - t0_) / 3600.0
            n = sum(t0_ <= x < t1_ for x in dem.depart_times)
            z.append((n - lam) / math.sqrt(lam))
        ok = max(abs(x) for x in z) < 4.0 and abs(sum(z) / math.sqrt(len(z))) < 3.0
        bad += say(ok, f"ramp {kind}: arrivals per 60 s within Poisson noise (largest |z| {max(abs(x) for x in z):.2f}, pooled z {sum(z) / math.sqrt(len(z)):+.2f})")
    spec = {"kind": "slowdown", "edge": "4", "limit_kmh": 40.0, "dur": 150.0, "times": [700.0], "taper": 20.0}
    c = arm_cfg("nc", 0.5, (4600.0, 5900.0), spec) | {"t0_event": True}
    r = pool([("RS|nc", c, 4600.0, SEEDS_SMOKE[4], rd)], 1)[0]
    ev = r.get("t0_event", {})
    bad += say(ev.get("limit_bad", 1) == 0 and ev.get("hold_steps", 0) > 0 and r.get("ramp") == [4600.0, 5900.0],
               f"ramp and slowdown in one run: limit read back wrong on {ev.get('limit_bad')} steps, hold steps {ev.get('hold_steps')}, ramp in the row {r.get('ramp')}")
    return bad


def tb_read(d: Path) -> dict:
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
    acc = EventAccumulator(str(d), size_guidance={"scalars": 0})
    acc.Reload()
    return {t: [(e.step, e.value) for e in acc.Scalars(t)] for t in acc.Tags()["scalars"]}


def placeholder_refs() -> dict:
    """The smoke checks wiring, not values: each share gets a distinct vehicles-in-system reference."""
    from study import REF_SHARES
    return {str(s): {str(q): [0.2, 0.01, 300.0 + 100.0 * s] for q in LEVELS} for s in REF_SHARES}


def smoke(out: Path) -> list:
    bad = []
    for m in ("M1", "M4", "M6"):
        d = out / f"smoke_{m}"
        shutil.rmtree(d, ignore_errors=True)
        env = {**env_for(m, placeholder_refs()), **{k: v for k, v in SHORT.items() if k != "seeds"}, "seeds": list(SEEDS_SMOKE[5:8])}
        ct.train(d, 0, 2, 3, env, None, GAMMA, LAM, LEVELS, NET_SEED, None)
        S = tb_read(d / "tb" / "C0")
        need = ["ppo/reward_per_decision", "ppo/entropy", "ppo/n"] + [f"ep/e{e}/{k}" for e in range(3) for k in ("delay_s", "q", "seed", "share")]
        miss = [t for t in need if t not in S]
        steps_ok = all([s for s, _ in S[t]] == [0, 1] for t in S)
        finite = all(np.isfinite(v) for t in S for _, v in S[t])
        shares = [v for e in range(3) for _, v in S.get(f"ep/e{e}/share", [])]
        if m in SHARE_RANGE:
            lo, hi = SHARE_RANGE[m]
            sh_ok = all(lo <= x <= hi for x in shares) and len(set(shares)) > 1
        else:
            sh_ok = all(abs(x - env["share"]) < 1e-6 for x in shares)
        rew = [v for _, v in S["ppo/reward_per_decision"]]
        ok = not miss and steps_ok and finite and sh_ok and len(set(rew)) > 1
        bad += say(ok, f"smoke {m}: missing {miss}, steps ok {steps_ok}, finite {finite}, shares {[round(x, 3) for x in shares]}, rewards {rew}")
    for share, want in ((0.3, 0.25), (0.45, 0.5), (0.97, 1.0)):
        env = be.make(**{**ct.ENV, **env_for("M2", placeholder_refs()), **SHORT, "share": share, "levels": (5300.0,), "run_dir": str(out / "rd")})
        env.reset()
        got = env.ref[5300.0][2]
        env.close()
        bad += say(abs(got - (300.0 + 100.0 * want)) < 1e-9, f"references at share {share}: picked the {want} table ({got})")
    return bad


def stub_policy(path: Path) -> Path:
    """An untrained network for timing only: inference costs the same as a trained one."""
    n_local, n_act = be.cav_sizes()
    net = ct.Net(n_local, n_act)
    torch.save({"net": net.state_dict(), "scale": 1.0, "u": 0, "n_local": n_local, "n_act": n_act}, path)
    return path


def timing(out: Path, price: float, w: int) -> list:
    d = out / "timing_M4"
    shutil.rmtree(d, ignore_errors=True)
    env = {**env_for("M4", placeholder_refs()), "seeds": list(SEEDS_SMOKE)}     # smoke seeds, never the training stream (M9)
    t = time.time()
    procs = [subprocess.Popen([PY, "-m", "v5b2.freeway.train_per_cav", "train", "--out", str(d), "--learner", str(i), "--updates", "2", "--n-envs", "3",
                               "--env", json.dumps(env), "--levels", json.dumps(list(LEVELS)), "--gamma", str(GAMMA), "--lam", str(LAM), "--net-seed", str(NET_SEED)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(LEARNERS)]
    if any(p.wait() for p in procs):
        return say(False, "timing: an M4 learner failed")
    per_update = (time.time() - t) / 3.0     # the pilot episode and 2 updates
    stub = stub_policy(out / "stub.pt")
    rd = str(out / "rd")
    jobs = []
    for tag, share, q in (("t25", 0.25, 4500.0), ("t60", 0.6, 5300.0), ("t100", 1.0, 6000.0)):
        for a in arm_names():
            c = arm_cfg(a, share, (q, q))
            if a[:2] in TRAININGS and a[2] == "c":
                c["ctrl"]["pt"] = str(stub)
            jobs.append((f"{tag}|{a}", c, q, SEEDS_SMOKE[9], rd))
    t = time.time()
    pool(jobs, w)
    per_hour = len(jobs) / (time.time() - t) * 3600.0
    train_h = per_update * 500 / 3600.0 * 1.3
    eval_h = 53_760 / (6 * per_hour) * 1.3
    cost = price * (6 * train_h + 6 * eval_h + 1.0)
    print(f"timing: {per_update:.1f} s per M4 update -> training about {train_h:.1f} h per machine; {per_hour:.0f} evaluation runs per hour on {w} workers "
          f"-> evaluation about {eval_h:.1f} h on 6 machines; projected cost about ${cost:.1f} at ${price}/h (x1.3 margin, V529)", flush=True)
    (out / "timing.json").write_text(json.dumps({"per_update_s": per_update, "runs_per_hour": per_hour, "train_h": train_h, "eval_h": eval_h, "cost": cost}))
    return say(cost <= 25.0, f"projected cost ${cost:.1f} within the $25 cap (T-D6)")


if __name__ == "__main__":
    torch.set_num_threads(1)
    mode, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    w = int(os.environ.get("WORKERS", "30"))
    bad = {"t3": lambda: t3(out), "compare": lambda: cross(out, Path(sys.argv[3])), "identity": lambda: identity(out, Path(sys.argv[3])),
           "t0": lambda: t0(out), "gate": lambda: gate(out, w), "smoke": lambda: smoke(out), "timing": lambda: timing(out, float(sys.argv[3]), w)}[mode]()
    print("ALL PASS" if not bad else f"FAILED: {bad}", flush=True)
    sys.exit(1 if bad else 0)
