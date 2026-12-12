"""Plant c4, v5b5 stages 0 and 1 (protocol docs/local/research/protocols/v5b5_s01.md): cells, arms, scenarios and jobs, and the
runs of both stages on a rented machine. The judges of stage 0 are in checks01.py, the reading of stage 1 in read01.py.
usage: s01.py pinned | c4 OUT | stage0 OUT W | stage1 OUT STAGE0_OUT W | retest OUT W"""
import copy
import functools
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in map(str, (ROOT / "analysis" / "t1107", ROOT / "analysis" / "t1116", ROOT, HERE)):     # t1116 ahead of t1107, so `study` is T1116's
    if p in sys.path:     # a spawned worker inherits the path, in an order the main module may have changed
        sys.path.remove(p)
    sys.path.insert(0, p)

import study as s16     # noqa: E402

ROADS = {"R295": 300.0, "R445": 450.0}     # accel_len and accel2_len; 300 is the default and is not written
RATE_NEW, RATE_OLD = 0.05, 0.2
LEVELS = (5, 10, 23)     # % of all vehicles on a ramp (V858); C6 may lower the last one
HIGH_TRY = (23, 20, 17, 15)     # 15 is the stored split, the fallback if the others fail
HEAVY = 5500.0     # veh/h: a scenario whose higher demand level reaches it is in C6's heavy stratum
TWIN = 15
SEEDS_SCAN = range(7_528_000, 7_528_040)
SEEDS_SMOKE = range(7_528_900, 7_528_920)
SEEDS_C1 = range(7_526_000, 7_526_004)
SEEDS_RETEST = range(7_528_040, 7_528_080)     # §13
RETEST_ARMS = ("nc", "f12", "f08", "LA")     # the arms §7.2 reads
TWO = (7_528_900, 7_528_902)     # the traced and equality checks; the second is the first smoke seed with a slowdown
C11_SEED = 7_528_902
EVENT_CLOCK = {"min_s": 2.0, "max_s": 10.0, "closing": 2.0, "gap_s": [1.0, 2.0], "approach_m": 400.0}
CLOCK_STEP = 2.0     # the environment's step under the clock: the clock may not ask more often than the environment steps
# arm -> (level of cav_rule everywhere, the gap list or None for the stored 1.6, 1.2, 1.0, 0.8 s); f09 and f11 command the mean
# of their neighbours' gaps at every step of a car's climb
FIXED = {"f12": (1, None), "f11": (2, [1.6, 1.2, 1.1, 0.8]), "f10": (2, None), "f09": (3, [1.6, 1.2, 1.0, 0.9]), "f08": (3, None)}
STORED = {"LA": "lr400_16_1", "ZR1": "3ex1", "ZR2": "3ex2", "3E-L": "3E-L", "LP-F": "V0c0", "LP-R": "M5c0"}
ARMS = ("nc", "na", *FIXED, *STORED, "AP")
READS_X = {"ZR1", "ZR2", "3E-L", "LP-F", "LP-R"}     # read positions, so x_remap on R445
AP = {"th": 2.0, "long": 1, "base": 3}     # 1.2 s while closing at 2 m/s or more, else 0.8 s
POLICIES = {"LP-F": "train_V0/C0_final.pt", "LP-R": "train_M5/C0_final.pt"}
C1_ARMS = ("nc", "lr400_16_1", "V0c0", "3ex1", "3ex2", "M5c0")
C1_ROWS = HERE / "data" / "c1_rows.json"


def cell(road: str, p1: int, p2: int, rate: float) -> dict:
    return {"id": f"{road}-{p1:02d}-{p2:02d}-t{round(rate * 100):02d}", "road": road, "ramp": [p1, p2], "rate": rate}


def cells(high: int = LEVELS[-1]) -> list:
    """§3: 18 map cells, then the twin cells and the old-rate cells, R295 first in each. With high level 15 the twin cells are map
    cells, so there are 20."""
    lv = (*LEVELS[:-1], high)
    out = [cell(r, a, b, RATE_NEW) for r in ROADS for a in lv for b in lv]
    out += [c for r in ROADS if (c := cell(r, TWIN, TWIN, RATE_NEW)) not in out]
    return out + [cell(r, TWIN, TWIN, RATE_OLD) for r in ROADS]


def scenario(seed: int) -> dict:
    """§2: T1116's nominal draws (demand ramp, automated share; training's slowdown comes from the seed in the run)."""
    x = s16.bench_scenario(seed)
    return {"seed": seed, "share": x["share"], "start": x["start"], "end": x["end"]}


def old_cfg(arm: str, x: dict) -> dict:
    """The arm on the old plant (baseline v6's rows): the stored configuration on scenario x, with the arm's own controller."""
    c = s16.s8.arm_cfg("nc" if arm in ("nc", "na", "AP") else "p333" if arm in FIXED else STORED[arm], x["share"], (x["start"], x["end"]))
    ctrl = c.setdefault("ctrl", {})
    env = ctrl.setdefault("env", {})
    if arm in FIXED:
        lev, gaps = FIXED[arm]
        ctrl["cav_rule"] = [lev] * 3
        if gaps:
            env["headways"] = list(gaps)
    if arm == "AP":
        ctrl["approach"] = dict(AP)
        env |= {"decision": CLOCK_STEP, "event_clock": copy.deepcopy(EVENT_CLOCK)}
    if arm == "na":
        c["share"] = 0.0
    return c


def c4_cfg(arm: str, ce: dict, x: dict) -> dict:
    """§2: plant c4 in cell ce. R295 writes no lane length (300 m is the default); x_remap only where a controller reads positions."""
    c = old_cfg(arm, x)
    env = c["ctrl"]["env"]
    env["perturb"] = {**env["perturb"], "geometry": "built"}     # a new dict: the stored one is a module constant
    c |= {"tau_rise": ce["rate"], "ramp_shares": [ce["ramp"][0] / 100.0, ce["ramp"][1] / 100.0], "x_built": True}
    L = ROADS[ce["road"]]
    if L != 300.0:
        c |= {"accel_len": L, "accel2_len": L}
        if arm in READS_X:
            c["x_remap"] = True
    return c


def on_clock(c: dict) -> dict:
    """A rule configuration moved to the event clock (C7)."""
    c = copy.deepcopy(c)
    env = c["ctrl"]["env"]
    env.pop("hold", None)     # the clock sets the hold to its min_s
    env |= {"decision": CLOCK_STEP, "event_clock": copy.deepcopy(EVENT_CLOCK)}
    return c


def job(name: str, c: dict, x: dict, rd: str) -> tuple:
    return (name, c, x["start"], x["seed"], rd)


def stage1_jobs(high: int, rd: str) -> list:
    """§7.1: every arm on every scenario of every cell; 22 x 40 x 14 = 12,320 runs (11,200 with high level 15)."""
    return [job(f"{ce['id']}|{s}|{a}", c4_cfg(a, ce, x), x, rd) for ce in cells(high) for s in SEEDS_SCAN for x in [scenario(s)] for a in ARMS]


def retest_cell() -> dict:
    return cell("R445", 20, 10, RATE_NEW)


def retest_jobs(rd: str) -> list:
    """§13: the four arms of the room rule in R445-20-10-t05 on fresh seeds; 4 x 40 = 160 runs."""
    ce = retest_cell()
    return [job(f"{ce['id']}|{s}|{a}", c4_cfg(a, ce, x), x, rd) for s in SEEDS_RETEST for x in [scenario(s)] for a in RETEST_ARMS]


def parse(name: str) -> tuple:
    """(cell id, seed, arm) of a stage-1 row name."""
    ce, s, a = name.rsplit("|", 2)
    return ce, int(s), a


def twin(road: str = "R295", rate: float = RATE_NEW) -> dict:
    return cell(road, TWIN, TWIN, rate)


def stage0_jobs(rd: str) -> tuple:
    """§6: (untraced jobs, traced jobs). C3 and C4 are not runs. Names start with the check; C1 keeps the stored rows' names."""
    plain, traced = [], []
    two = TWO
    for s in SEEDS_C1:
        x = s16.bench_scenario(s)
        plain += [(f"nominal|{s}|{a}", s16.bench_cfg(a, x), x["start"], x["seed"], rd) for a in C1_ARMS]
    t5 = twin()
    for s in two:
        x = scenario(s)
        for a in ("nc", "f08"):     # C2
            c = c4_cfg(a, t5, x)
            plain.append(job(f"C2|{t5['id']}|{s}|{a}", c, x, rd))
            plain.append(job(f"C2|{t5['id']}|{s}|{a}~absent", {k: v for k, v in c.items() if k != "ramp_shares"}, x, rd))
        for a in ("f08", "LP-F"):     # C5
            for rate in (RATE_NEW, RATE_OLD):
                ce = twin(rate=rate)
                traced.append(job(f"C5|{ce['id']}|{s}|{a}", c4_cfg(a, ce, x), x, rd))
            plain.append(job(f"C5|old|{s}|{a}", old_cfg(a, x), x, rd))
        traced.append(job(f"C7|{t5['id']}|{s}|AP", c4_cfg("AP", t5, x), x, rd))
        traced.append(job(f"C7|{t5['id']}|{s}|f08~clock", on_clock(c4_cfg("f08", t5, x)), x, rd))
        traced.append(job(f"C9|{t5['id']}|{s}|na", c4_cfg("na", t5, x), x, rd))
        traced += [job(f"C10|{t5['id']}|{s}|{a}", c4_cfg(a, t5, x), x, rd) for a in ("f09", "f11")]
    for road in ROADS:     # C6, and C6b on the main-line entry in the low cells
        for p1, p2 in [(h, 10) for h in HIGH_TRY] + [(10, h) for h in HIGH_TRY] + [(5, 5), (10, 10)]:
            ce = cell(road, p1, p2, RATE_NEW)
            tag = "C6b" if p1 == p2 else "C6"
            for s in SEEDS_SMOKE:
                x = scenario(s)
                plain.append(job(f"{tag}|{ce['id']}|{s}|nc", c4_cfg("nc", ce, x) | {"measure": True}, x, rd))
    t445, s = twin("R445"), two[1]     # C8: the new road, twice in separate processes
    x = scenario(s)
    for a in ("nc", "f08", "LP-F"):
        plain += [job(f"C8|{t445['id']}|{s}|{a}{tag}", c4_cfg(a, t445, x), x, rd) for tag in ("", "~2")]
    x = scenario(C11_SEED)
    for ce in c11_cells():     # C11: every arm on both roads before the scan
        plain += [job(f"C11|{ce['id']}|{C11_SEED}|{a}", c4_cfg(a, ce, x), x, rd) for a in ARMS]
    return plain, traced


def c11_cells() -> list:
    """R445 15/15; R445 with the highest tried level on ramp 2 and the low one on ramp 1; R295 the reverse."""
    h = HIGH_TRY[0]
    return [twin("R445"), cell("R445", LEVELS[0], h, RATE_NEW), cell("R295", h, LEVELS[0], RATE_NEW)]


def heavy(seed: int) -> bool:
    x = scenario(seed)
    return max(x["start"], x["end"]) >= HEAVY


def sha(f: Path) -> str:
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()


def pinned() -> list:
    """Policy files whose SHA-256 differs from the benchmark's or that are absent (empty: all as stored)."""
    return [k for k in POLICIES.values() if not (s16.s8.RUNS / k).is_file() or sha(s16.s8.RUNS / k) != s16.PINNED[k]]


class Trace:
    """Read-only per-run trace: each automated car's applied gap as SUMO holds it, every second; and, under CavEnv, each car's
    decisions and level moves. Nothing here writes to the environment or SUMO."""

    def __init__(self):
        self.t_last, self.prev = None, {}
        self.alks_s = self.bound_s = self.n_rise = self.n_over = 0
        self.max_rise, self.rate = 0.0, None
        self.hist = {}     # "level:gap" -> bound car-seconds
        self.first, self.last, self.dec = {}, {}, {}
        self.max_move = 0
        self.n_s = self.veh_s = 0     # seconds read and all vehicle-seconds: a hook that never ran leaves them 0
        self.asked, self.lag = {}, 0.0     # last decision per car; longest wait seen at an observation

    def second(self, env) -> None:
        import libsumo as ls
        t = env.sim.t
        if t == self.t_last:     # a subclass that calls its parent's _v2v is read once
            return
        self.t_last, self.rate = t, env.plant.get("tau_rise")
        self.n_s += 1
        on, lvl = getattr(env, "on", set()), getattr(env, "lvl", {})
        for v in ls.vehicle.getIDList():
            self.veh_s += 1
            if v not in env.alks_all:
                continue
            g = ls.vehicle.getTau(v)
            self.alks_s += 1
            p = self.prev.get(v)
            if p is not None:
                self.n_rise += 1
                self.max_rise = max(self.max_rise, g - p)
                self.n_over += self.rate is not None and g - p > self.rate + 1e-9
            self.prev[v] = g
            if v in on:
                self.bound_s += 1
                k = f"{lvl.get(v, 0)}:{g:.3f}"
                self.hist[k] = self.hist.get(k, 0) + 1

    def observed(self, env, o) -> None:
        t, ids = env.sim.t, list(o[0])
        due = env.due_now if env.clock else {v for v, m in zip(ids, o[3]) if m}
        for v in ids:
            self.first.setdefault(v, t)
            self.last[v] = t
        for v in due:
            self.dec.setdefault(v, []).append(t)
            self.asked[v] = t
        for v in ids:
            if v in self.asked:
                self.lag = max(self.lag, t - self.asked[v])

    def summary(self) -> dict:
        return {"n_s": self.n_s, "veh_s": self.veh_s, "alks_s": self.alks_s, "bound_s": self.bound_s, "n_rise": self.n_rise, "n_over": self.n_over, "max_rise": self.max_rise,
                "rate": self.rate, "hist": self.hist, "max_move": self.max_move, "lag": self.lag,
                "cars": {v: {"first": self.first[v], "last": self.last[v], "dec": self.dec.get(v, [])} for v in self.first}}


def install(T: Trace) -> None:
    """Wraps the environments' 1-Hz gap update, and CavEnv's observation and action, so that T reads after each. A run has its
    own process (evaluate_slice.isolated), so the wrappers end with it."""
    from v5b2.freeway import environments as be

    def after_v2v(orig):
        def f(self):
            orig(self)
            T.second(self)
        return f

    for cls in (be.MergeEnv, be.ZoneEnv, be.CavEnv):
        cls._v2v = after_v2v(cls.__dict__["_v2v"])
    obs0, apply0 = be.CavEnv._obs, be.CavEnv._apply

    def obs(self):
        o = obs0(self)
        T.observed(self, o)
        return o

    def apply(self, action):
        before = {v: self.lvl.get(v, 0) for v in action}
        apply0(self, action)
        T.max_move = max([T.max_move] + [abs(self.lvl.get(v, 0) - b) for v, b in before.items()])

    be.CavEnv._obs, be.CavEnv._apply = obs, apply


def traced_run(j: tuple, trace_dir: str) -> dict:
    """One run with the trace; the row is the untraced row's (C5 compares them), the trace goes to a side file."""
    from v5b2.freeway import evaluate as ps
    T = Trace()
    install(T)
    row = ps.run_one(j)
    d = Path(trace_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{j[0].replace('|', '__')}.json").write_text(json.dumps(T.summary()))
    return row


def checked(fn, j: tuple) -> dict:
    """A row with a fatal health code is a failed run (§10)."""
    from v5b2.freeway import evaluate as ps
    row = fn(j)
    if bad := ps.health_fatal(row):
        raise RuntimeError(f"{j[0]}: fatal health {bad}")
    return row


def run_jobs(todo: list, f: Path, w: int, fn, state: Path) -> dict:
    """A failed run is run once more (§10); what fails twice is lost and not tried again. state keeps both lists across restarts."""
    from evaluate_slice import done_names, run
    prior = json.loads(state.read_text()) if state.exists() else {"failed_once": [], "lost": []}
    prior_once, lost = set(prior["failed_once"]), set(prior["lost"])
    done = done_names(f)
    todo = [j for j in todo if j[0] not in done and j[0] not in lost]
    print(f"{f.name}: {len(todo)} runs to do, {len(lost)} lost before", flush=True)
    fn = functools.partial(checked, fn)
    first = run([j for j in todo if j[0] not in prior_once], f, w, fn)
    once = prior_once | {j[0] for j in first}
    state.write_text(json.dumps({"failed_once": sorted(once), "lost": sorted(lost)}))
    again = first + [j for j in todo if j[0] in prior_once]
    lost |= {j[0] for j in run(again, f, w, fn)} if again else set()
    res = {"failed_once": sorted(once), "lost": sorted(lost)}
    state.write_text(json.dumps(res))
    return res


def nc_env(ce: dict, seed: int):
    """No control in cell ce, made with evaluate.run_one's options; no SUMO start."""
    from v5b2.freeway import environments as be, evaluate as ev
    c = c4_cfg("nc", ce, scenario(seed))
    return be.make(zones=True, decision=10.0, w_change=0.1, alks_asl=0.5, ref_delay=True, share=c["share"], levels=(c["ramp"][0],), seeds=[seed],
                   plant=ev.to_plant(c), ramp=c["ramp"], perturb=c["ctrl"]["env"]["perturb"])


def built_lanes(ce: dict) -> dict:
    """C3: lane lengths of the net a c4 cell runs on, set up as a run sets its plant."""
    from v5b2.freeway import disturbances as pt
    return pt.built_lanes(nc_env(ce, SEEDS_SMOKE[0])._set_plant())


def demand(ce: dict, seed: int) -> list:
    """C4: the demand list of a c4 cell's scenario, built as a run's reset builds it."""
    from v5b2.freeway import environments as be, vehicles as fl
    env = nc_env(ce, seed)
    cfg = env._set_plant()
    d = fl.FleetDemand(seed, be.ramp_profile(env.demand_ramp, env.warm, env.warm + env.episode), cfg)
    return [(v.vid, r, v.depart, v.cls, v.length, v.width, v.sf, v.tau, v.sigma, v.asl, v.resampled, v.max_speed, v.truck_body,
             json.dumps(v.extra, sort_keys=True)) for v, r in zip(d.veh, d.route_of)]


def c4_inputs() -> dict:
    """C4's inputs: per ramp pair of every tried high level, the route counts over the 20 smoke seeds and, per seed, the list
    without its routes."""
    pairs = sorted({(a, b) for h in HIGH_TRY for lv in [(*LEVELS[:-1], h)] for a in lv for b in lv} | {(TWIN, TWIN)})
    out = {"pairs": [list(p) for p in pairs], "counts": {}, "lists": {}}
    for p in pairs:
        ce = cell("R295", *p, RATE_NEW)
        cnt, lists = {}, []
        for s in SEEDS_SMOKE:
            dem = demand(ce, s)
            for v in dem:
                cnt[v[1]] = cnt.get(v[1], 0) + 1
            lists.append(hashlib.sha256(json.dumps([v[:1] + v[2:] for v in dem]).encode()).hexdigest())
        out["counts"][f"{p[0]}-{p[1]}"], out["lists"][f"{p[0]}-{p[1]}"] = cnt, lists
    return out


def stage0(out: Path, w: int) -> int:
    import checks01 as ck
    from v5b2.freeway import evaluate as ps
    out.mkdir(parents=True, exist_ok=True)
    bad = pinned()
    if bad:
        print(f"FAIL policy files differ from the benchmark's: {bad}", flush=True)
        return 1
    lanes = {r: built_lanes(twin(r)) for r in ROADS}     # C3 first: it builds both nets before the workers need them
    (out / "c3.json").write_text(json.dumps(lanes, indent=1))
    (out / "c4.json").write_text(json.dumps(c4_inputs()))
    plain, traced = stage0_jobs(str(out / "rd"))
    f = out / "stage0.jsonl"
    runs = {"plain": run_jobs(plain, f, w, ps.run_one, out / "runs_plain.json"),
            "traced": run_jobs(traced, f, w, functools.partial(traced_run, trace_dir=str(out / "trace")), out / "runs_traced.json")}
    (out / "drops.json").write_text(json.dumps(runs))
    res = ck.judge(out)
    (out / "stage0.json").write_text(json.dumps(res, indent=1))
    for k, r in res["checks"].items():
        print(f"{'PASS' if r['pass'] else 'FAIL'} {k}: {r['note']}", flush=True)
    print(f"high level {res['high']}; stage 0 {'PASS' if res['pass'] else 'FAIL'}", flush=True)
    return 0 if res["pass"] else 1


def stage1(out: Path, s0: Path, w: int) -> int:
    from v5b2.freeway import evaluate as ps
    r0 = json.loads((s0 / "stage0.json").read_text())
    if not r0["pass"]:
        print("stage 0 did not pass: stage 1 does not start (§6)", flush=True)
        return 1
    if pinned():
        print(f"FAIL policy files differ from the benchmark's: {pinned()}", flush=True)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    (out / "cells.json").write_text(json.dumps({"high": r0["high"], "cells": cells(r0["high"])}, indent=1))
    f, state = out / "s1.jsonl", out / "runs.json"
    jobs = stage1_jobs(r0["high"], str(out / "rd"))
    first = [j for j in jobs if parse(j[0])[1] == SEEDS_SCAN[0]]     # every arm and cell on one seed before the rest (§10)
    res = run_jobs(first, f, w, ps.run_one, state)
    if res["lost"]:
        (out / "drops.json").write_text(json.dumps({**res, "dropped_scenarios": [], "stopped": "first batch"}))
        print(f"stage 1 stops: the first batch lost {res['lost']}", flush=True)
        return 1
    res = run_jobs(jobs, f, w, ps.run_one, state)
    drops = sorted({n.rsplit("|", 1)[0] for n in res["lost"]})
    (out / "drops.json").write_text(json.dumps({**res, "dropped_scenarios": drops}))
    print(f"stage 1: failed once {len(res['failed_once'])}, dropped scenarios {drops}", flush=True)
    return 0


def retest(out: Path, w: int) -> int:
    from v5b2.freeway import evaluate as ps
    out.mkdir(parents=True, exist_ok=True)
    res = run_jobs(retest_jobs(str(out / "rd")), out / "s1r.jsonl", w, ps.run_one, out / "runs.json")
    drops = sorted({n.rsplit("|", 1)[0] for n in res["lost"]})
    (out / "drops.json").write_text(json.dumps({**res, "dropped_scenarios": drops}))
    print(f"re-test: failed once {len(res['failed_once'])}, dropped scenarios {drops}", flush=True)
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "pinned":
        bad = pinned()
        print("PASS policy files as stored" if not bad else f"FAIL {bad}", flush=True)
        sys.exit(1 if bad else 0)
    if mode == "c4":
        o = Path(sys.argv[2])
        o.mkdir(parents=True, exist_ok=True)
        (o / "c4.json").write_text(json.dumps(c4_inputs()))
        sys.exit(0)
    if mode == "stage0":
        sys.exit(stage0(Path(sys.argv[2]), int(sys.argv[3])))
    if mode == "stage1":
        sys.exit(stage1(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])))
    if mode == "retest":
        sys.exit(retest(Path(sys.argv[2]), int(sys.argv[3])))
    sys.exit(__doc__)
