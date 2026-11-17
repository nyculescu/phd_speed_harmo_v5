"""T1107 checks before the long runs (protocol §9, items 2-8). Each prints PASS or FAIL lines and exits 1 on a failure. All run on rented
machines (V483).
usage: checks.py MODE OUT [ARG]
  t3        stored rows reproduce on every key; two new-path scenarios run twice and agree (writes t3_newpath.jsonl for `compare`)
  compare   ARG = machine 1's t3_newpath.jsonl: this machine's new-path rows equal it on every numeric key (§9.2)
  data      the shipped files every arm needs: the MPC-F model against its SHA-256, the scenario table (S5 of the build review)
  identity  ARG = the old code's folder (v5b2 07cb891): one update in baseline-v3's mode gives identical weights, and the route file at 50 %
            is byte-identical
  t0        truck-ALKS counts at 0.925, 0.95 and 1.0, then in SUMO at 0.95 and 1.0 under p333: bodies, cap and command (§9.4)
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
from tbcheck import expected_share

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
    bad = say(set(mine) == set(theirs) and len(mine) == 2, f"T3 new paths: names here {sorted(mine)}, on machine 1 {sorted(theirs)}")
    for n in sorted(set(mine) & set(theirs)):
        diff = [k for k, v in mine[n].items() if isinstance(v, (int, float, list)) and theirs[n].get(k) != v]
        bad += say(not diff, f"T3 {n} across machines: differing {diff[:8]}")
    return bad


def data() -> list:
    """Every model file an arm names exists and has the SHA-256 the arm names; the scenario table checks against its own SHA-256."""
    import hashlib
    from study import ARMS, load_scenarios
    found = []

    def walk(x):
        if isinstance(x, dict):
            if "model" in x:
                found.append((x["model"], x.get("model_sha256")))
            for v in x.values():
                walk(v)
    walk(ARMS)
    bad = say(len(found) == 1, f"arms naming a model file: {len(found)} (MPC-F only)")
    for f, want in found:
        got = hashlib.sha256(Path(f).read_bytes()).hexdigest() if Path(f).exists() else None
        bad += say(got == want, f"model file {f}: SHA-256 {got}, expected {want}")
    load_scenarios()
    return bad + say(True, "scenario table matches its SHA-256 and a fresh draw")


def identity(out: Path, old: Path) -> list:
    """§9.3: one pilot and one update in baseline-v3's mode with the old and the new code; and the route file at 50 %. The episode is
    600 s so that the update holds more than one minibatch (BATCH decisions) and takes gradient steps."""
    env = json.dumps({**ENV_V3, **SHORT, "episode": 600.0})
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
        res[tag + "_tb"] = tb_read(d / "tb" / "C0")
        script = ("import sys, json; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from v5b2.freeway import merge_bind_check as bm, vehicles as fl; "
                  "cfg = bm.setup(0.5, 0.1); fl.tune(json.loads(sys.argv[2])); fl.FleetDemand(int(sys.argv[3]), [(0.0, 1800.0, 5300.0)], cfg).write(Path(sys.argv[4]))")
        subprocess.run([PY, "-c", script, str(code), json.dumps(ENV_V3["plant"]), str(SEEDS_SMOKE[0]), str(out / f"route_{tag}.xml")], cwd=code, env=run_env, check=True)
    a, b = res["old"]["net"], res["new"]["net"]
    diff = [k for k in a if not torch.equal(a[k], b[k])] + sorted(set(a) ^ set(b))
    ok = not diff and res["old"]["scale"] == res["new"]["scale"] and res["old_pilot"] == res["new_pilot"]
    bad += say(ok, f"identity of the training path: weights differ in {diff}, scale and pilot statistics equal {ok or 'no'}")
    n = [v for _, v in res["new_tb"].get("ppo/n", [])]
    bad += say(bool(n) and min(n) >= ct.BATCH, f"identity update holds a full minibatch: decisions {n}, BATCH {ct.BATCH}")
    common = sorted(set(res["old_tb"]) & set(res["new_tb"]))
    tdiff = [t for t in common if res["old_tb"][t] != res["new_tb"][t] and t != "ppo/wall_s"]     # wall-clock time differs on every run
    extra = sorted(set(res["new_tb"]) ^ set(res["old_tb"]))
    bad += say(bool(common) and not tdiff and all(t.endswith("/share") for t in extra),
               f"identity of the logged scalars, episode counters included: {len(common)} tags, differing {tdiff[:8]}, only in one code {extra}")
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
    rows = pool([(f"T0|{int(sh * 100)}|p333", arm_cfg("p333", sh, (5300.0, 5300.0)), 5300.0, s, str(out / "rd")) for sh in (0.95, 1.0)], w)
    for r in rows:
        ok = (r.get("talks_n", 0) > 0 and r.get("talks_seen", 0) > 0 and r.get("talks_body_bad", 1) == 0 and r.get("talks_vmax", 99.0) <= CAP
              and r.get("talks_cap_max", 99.0) <= CAP and r.get("talks_s", 0) > 0 and r.get("talks_cmd_s", 0) > 0)
        bad += say(ok, f"T0 {r['name']}: {r.get('talks_n')} truck-ALKS in the demand, {r.get('talks_seen')} seen in SUMO, wrong class or length {r.get('talks_body_bad')}, "
                       f"fastest {r.get('talks_vmax')} m/s, highest cap {r.get('talks_cap_max')} m/s, seconds seen {r.get('talks_s')}, "
                       f"at a commanded headway (level 1 or more) {r.get('talks_cmd_s')}")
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
    body = [r["name"] for r in rows if r.get("talks_body_bad", 0) > 0 or r.get("talks_seen", 0) == 0]
    bad += say(not coll and not fast and not body and all(r.get("talks_n", 0) > 0 for r in rows),
               f"gate T-D8 on {len(rows)} runs: collisions with a truck-ALKS in {coll}, above 25 m/s in {fast}, wrong or unseen bodies in {body}")
    for kind, ramp in (("rising", (4600.0, 5900.0)), ("falling", (5900.0, 4600.0)), ("flat", (5300.0, 5300.0))):
        dem = fl.FleetDemand(SEEDS_SMOKE[3], be.ramp_profile(ramp, 300.0, 1800.0), bm.setup(0.5, 0.1))
        z = ramp_z(ramp, np.histogram(dem.depart_times, bins=np.arange(0.0, 1860.0, 60.0))[0])
        bad += say(ramp_ok(z), f"ramp {kind}: arrivals per 60 s within Poisson noise (largest |z| {max(abs(x) for x in z):.2f}, pooled z {sum(z) / math.sqrt(len(z)):+.2f})")
    spec = {"kind": "slowdown", "edge": "4", "limit_kmh": 40.0, "dur": 150.0, "times": [700.0], "taper": 20.0}
    c = arm_cfg("nc", 0.5, (4600.0, 5900.0), spec) | {"t0_event": True}
    r = pool([("RS|nc", c, 4600.0, SEEDS_SMOKE[4], rd)], 1)[0]
    ev = r.get("t0_event", {})
    z = ramp_z((4600.0, 5900.0), r.get("dem_per_min", [0] * 30))
    bad += say(ev.get("limit_bad", 1) == 0 and ev.get("hold_steps", 0) > 0 and ramp_ok(z),
               f"ramp and slowdown in one evaluation run: limit read back wrong on {ev.get('limit_bad')} steps, hold steps {ev.get('hold_steps')}, "
               f"the run's own demand per 60 s against the rising ramp: largest |z| {max(abs(x) for x in z):.2f}, pooled z {sum(z) / math.sqrt(len(z)):+.2f}")
    return bad


def ramp_z(ramp: tuple, per_min) -> list:
    """z of each 60-s departure count after the 300-s warm-up against the ramp's level for that minute."""
    prof = be.ramp_profile(ramp, 300.0, 1800.0)
    return [(per_min[int(t0_ // 60)] - q / 60.0) / math.sqrt(q / 60.0) for t0_, _, q in prof[1:]]


def ramp_ok(z: list) -> bool:
    return max(abs(x) for x in z) < 4.0 and abs(sum(z) / math.sqrt(len(z))) < 3.0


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
        pairs = [(sd, sh) for e in range(3) for (_, sd), (_, sh) in zip(S.get(f"ep/e{e}/seed", []), S.get(f"ep/e{e}/share", []))]
        sh_ok = len(pairs) == 6 and all(abs(sh - expected_share(m, int(round(sd)))) < 1e-6 for sd, sh in pairs)     # float32 in the event file
        if m in SHARE_RANGE:
            sh_ok = sh_ok and len(set(shares)) > 1
        rew = [v for _, v in S["ppo/reward_per_decision"]]
        ok = not miss and steps_ok and finite and sh_ok and len(set(rew)) > 1
        bad += say(ok, f"smoke {m}: missing {miss}, steps ok {steps_ok}, finite {finite}, shares {[round(x, 3) for x in shares]}, rewards {rew}")
    for share, want in ((0.3, 0.25), (0.45, 0.5), (0.97, 1.0)):
        env = be.make(**{**ct.ENV, **env_for("M2", placeholder_refs()), **SHORT, "share": share, "levels": (5300.0,), "run_dir": str(out / "rd")})
        env.reset()
        got = env._ref()[2]
        env.close()
        bad += say(abs(got - (300.0 + 100.0 * want)) < 1e-9, f"references at share {share}: picked the {want} table ({got})")
    from study import REF_SHARES
    env = be.make(**{**ct.ENV, **env_for("M6", placeholder_refs()), **SHORT, "seeds": list(SEEDS_SMOKE[5:10]), "levels": (5300.0,), "run_dir": str(out / "rd")})
    for _ in range(5):
        env.reset()
        want = min(REF_SHARES, key=lambda k: abs(k - env.share))
        got = env._ref()[2]
        bad += say(abs(got - (300.0 + 100.0 * want)) < 1e-9, f"references after the drawn share {env.share:.3f}: picked the {want} table ({got})")
    env.close()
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
    bad = {"t3": lambda: t3(out), "compare": lambda: cross(out, Path(sys.argv[3])), "data": data, "identity": lambda: identity(out, Path(sys.argv[3])),
           "t0": lambda: t0(out), "gate": lambda: gate(out, w), "smoke": lambda: smoke(out), "timing": lambda: timing(out, float(sys.argv[3]), w)}[mode]()
    print("ALL PASS" if not bad else f"FAILED: {bad}", flush=True)
    sys.exit(1 if bad else 0)
