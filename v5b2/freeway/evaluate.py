"""V314: staged no-control sweeps towards the best no-control plant. Only no-control runs are scored, so no controller
result can shape the plant. Stages: A one setting at a time; B random combinations in three families (lane changing;
plus road; plus drivers); C the best of each family on more seeds; D each family's winner against the adopted plant on a
demand ladder. The author picks from D; a frozen plant is then checked on unused seeds.

Usage: python -m v5b2.freeway.evaluate stages --out DIR --workers 28

Two row fields that are checks of the run, not traffic values:
- `teleports`: a 1-Hz sample of SUMO's teleport count. Teleporting is off on this plant (`health.time_to_teleport` is -1), so it is 0 in every row and tests nothing.
- A stuck vehicle stays stuck instead: read `health.stuck_max`, `health.stuck_end`, `end_stop`, `end_stop2`.
- `health`: the runner's checks at the end of the run (sim/runner.py `row_health`).
- `health.fatal` lists the FAIL codes other than H-R4 (collisions, which this plant measures); `matrix` refuses a row that has any.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import re
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import numpy as np

LC = {"lcStrategic": [0.5, 2, 5], "lcCooperative": [0.5, 0.8], "lcSpeedGain": [0.5, 2, 5, 10], "lcKeepRight": [0, 0.5, 2],
      "lcAssertive": [0.5, 1.5, 2, 3], "lcLookaheadLeft": [1, 4], "lcSpeedGainLookahead": [5, 10], "lcImpatience": [0.5, 1]}
ROAD = {"limit_kmh": [80, 90, 110, 120], "accel_len": [200, 450, 600]}
DRIVER = {"tau_scale": [0.7, 0.9, 1.0], "asl_scale": [0.25, 1.0], "sigma_scale": [0.25, 0.5, 0.75], "accel": [2.0, 3.2], "model": ["IDM", "EIDM"]}
# T1108 (V622): a car at its service-braking limit (decel 4.5) reads -4.5 up to rounding, so `<= -4.5` counts about one such step in
# six. These two thresholds read the limit itself, and braking harder than it, without that edge.
B_LIMIT, B_OVER = 4.49, 4.51
FAMILIES = {"lc": LC, "lc_road": {**LC, **ROAD}, "all": {**LC, **ROAD, **DRIVER}}
SEEDS = {"A": range(7_419_610, 7_419_615), "B": range(7_419_615, 7_419_618), "C": range(7_419_618, 7_419_623), "D": range(7_419_623, 7_419_640)}
LEVELS, LADDER = (4600.0, 5300.0), (4090.0, 4600.0, 5300.0, 6000.0)
N_RANDOM, N_TOP = 100, 5
METRICS = (("flow", "passed", 1), ("ttt", "N", -1), ("fuel", "fuel_km", -1), ("ttc", "ttc_net", -1), ("brake", "brake_net", -1), ("hard", "b45_net", -1))
CLIP = 30.0     # no single metric may decide the score
REF_SPEED = 100.0 / 3.6
ST_DT, ST_DX, ST_T, ST_X = 10.0, 100.0, 150, 65
ST_OFFSET = {"1": 0.0, "2": 3000.0, "3a": 3498.3, "3": 3793.02, "4": 4989.02, "5": 5989.02}
PLANT_KEYS = frozenset(LC) | {
    "tau_scale", "asl_scale", "sigma_scale", "accel_len", "accel2_len", "limit_kmh", "accel", "model", "human_undertake", "smooth", "ease",
    "ease_max", "smooth_s", "tau_rise", "taper_fast", "fix_x", "x_remap", "geom", "alks_undertake", "x_built", "fresh_obs",
    "hdv_tune", "weather", "truck_share", "ramp_shares"}
RUN_KEYS = frozenset({"ctrl", "share", "ramp2_assertive", "m2_counts", "trace_end", "t0_event", "split", "measure", "vv_count", "vv_trace", "vv_log", "vv_meter", "vv_obs",
                      "ramp", "t1107", "readback", "time_rule", "trace_coll", "trace_over", "main_queue"})
RULE_KEYS = ("cav_rule", "local_rule", "pattern", "adaptive_4a", "own_state", "road_levels", "pt", "zone_own_state", "pts", "switch", "asch", "mpcf", "told", "detect",
             "approach")
CTRL_KEYS = frozenset(RULE_KEYS) | {"env", "speed", "zones", "meter", "st", "attrib", "per_car_clock", "cap_ahead", "keep_left"} # the last two wrap a rule
# Braking at 4.5 m/s² sits on the service-braking cap, so rounding decides the existing counts; these pairs clear it (B1, audit 2026-11-26).
WIDE_BRAKE = ("b445", "b455", "alks_b445", "alks_b455", "b445_step", "b455_step", "alks_b445_step", "alks_b455_step")


def check_cfg(c: dict, name: str = "") -> None:
    """A key the code does not read would be dropped, and a misspelt controller would run as no control under its arm's name."""
    bad = sorted(set(c) - PLANT_KEYS - RUN_KEYS)
    if bad:
        raise ValueError(f"{name}: unknown configuration key(s) {bad}; known: {sorted(PLANT_KEYS | RUN_KEYS)}")
    ctrl = c.get("ctrl", {})
    if not isinstance(ctrl, dict):
        raise ValueError(f"{name}: ctrl must be a dict, got {type(ctrl).__name__}")
    bad = sorted(set(ctrl) - CTRL_KEYS)
    if bad:
        raise ValueError(f"{name}: unknown controller key(s) {bad}; known: {sorted(CTRL_KEYS)}")
    rules = [k for k in RULE_KEYS if k in ctrl]
    if len(rules) > 1:
        raise ValueError(f"{name}: one controller per run, got {rules}")
    if "speed" in ctrl and rules != ["cav_rule"]:
        raise ValueError(f"{name}: speed is an option of cav_rule")
    if "zones" in ctrl and rules:
        raise ValueError(f"{name}: zones would be ignored beside {rules[0]}")
    if ctrl.get("per_car_clock") and not rules:
        raise ValueError(f"{name}: per_car_clock is an option of a per-vehicle controller")
    pert = (ctrl.get("env") or {}).get("perturb") or {}
    reads = [k for k, on in (("st", ctrl.get("st")), ("oracle", pert.get("oracle")), ("hw_oracle", pert.get("hw_oracle"))) if on]
    if reads and not c.get("x_built"):
        from v5b2.freeway.environments import old_tables_fit
        if not old_tables_fit(c):
            raise ValueError(f"{name}: {reads} place roads by m32's table, not this road's (geom {c.get('geom')!r}, accel_len "
                             f"{c.get('accel_len', 300.0)}); set x_built")


def to_plant(c: dict) -> dict:
    check_cfg(c)
    p = {"lc": {k: v for k, v in c.items() if k in LC}}
    for k in ("tau_scale", "asl_scale", "sigma_scale", "accel_len", "accel2_len"):
        if k in c:
            p[k] = c[k]
    if "limit_kmh" in c:
        p["limit"] = c["limit_kmh"] / 3.6
    p["hdv"] = {}
    if "accel" in c:
        p["hdv"]["accel"] = c["accel"]
    if "model" in c:
        p["hdv"]["carFollowModel"] = c["model"]
    p["truck"] = {"sigma": 0.5 * c["sigma_scale"]} if "sigma_scale" in c else {}     # trucks use SUMO's default Krauss sigma
    if "human_undertake" in c:
        p["hdv"]["lcOvertakeRight"] = p["truck"]["lcOvertakeRight"] = c["human_undertake"]
    p["hdv"] |= c.get("hdv_tune", {})     # T1113: vType attributes of human cars only; they override the common lane-change values
    for k in ("weather", "truck_share", "ramp_shares"):
        if k in c:
            p[k] = c[k]
    if c.get("smooth"):
        p["smooth"] = True
    if c.get("ease"):
        p["ease"] = True
    for k in ("ease_max", "smooth_s", "tau_rise", "taper_fast", "fix_x", "x_remap", "x_built", "fresh_obs"):
        if k in c:
            p[k] = c[k]
    if "geom" in c:
        p["geom"] = c["geom"]
    if c.get("smooth") or c.get("alks_undertake"):
        p["alks"] = {"lcOvertakeRight": 1}
    return p


REMAP_OK = {"cav_rule", "local_rule", "adaptive_4a", "road_levels", "own_state", "zone_own_state", "pattern"}


def geometry_guard(c: dict, kw: dict) -> None:
    """Merge V&V (V532): on longer acceleration lanes only controllers that read the built geometry may run; the others have
    300-m zones or positions built in and would run silently wrong."""
    if c.get("accel_len", 300.0) == 300.0 and c.get("accel2_len", 300.0) == 300.0:
        return
    ctrl = c.get("ctrl", {})
    kind = set(ctrl) - {"env", "per_car_clock"} # per_car_clock times the controller and reads no geometry (E1)
    ok = (not kind or (kind == {"cav_rule"} and len(set(ctrl["cav_rule"])) == 1 and not ctrl.get("speed")) or kind in ({"local_rule"}, {"approach"})
          or (kind == {"pt"} and c.get("fix_x") and c.get("x_remap") and not kw.get("base_rule")))
    if not ok and c.get("fix_x") and c.get("x_remap") and len(kind) == 1 and not ctrl.get("speed") and not kw.get("base_rule"):
        # T1112: with the road-preserving remap these read positions on the training net's scale, or road names only
        mpc = kind == {"mpcf"} # its member rules are built without the remap flag, so a zone pattern stays refused there
        members = ctrl["mpcf"]["actions"] if mpc else [ctrl]
        ok = all(len(set(m) - {"env"}) == 1 and set(m) - {"env"} <= REMAP_OK - ({"pattern"} if mpc else set()) for m in members)
    if not ok:
        raise ValueError(f"controller {sorted(kind)} reads 300-m geometry; not allowed with accel_len/accel2_len {c.get('accel_len')}/{c.get('accel2_len')}")


def log_tag(name: str, q: float) -> str:
    return re.sub(r"[^A-Za-z0-9._+-]+", "-", f"{name}_{q:g}")


def run_one(a: tuple) -> dict:
    name, c, q, seed, rd = a
    check_cfg(c, name)
    import libsumo as ls
    from v5b2.freeway import environments as be, controllers as ct, vehicles as fl
    ctrl = c.get("ctrl", {})     # V332: rules on the frozen plant: {"cav_rule": [u, m, d]}, {"zones": [u, m, d]} or {"meter": {"setpoint": %}}
    kw = {"cav": True, "decision": 5.0} if set(RULE_KEYS) & set(ctrl) else {"zones": True, "decision": 10.0, "w_change": 0.1}
    kw |= ctrl.get("env", {})
    if "pt" in ctrl:     # round 1: a policy brings the environment options it acts through, e.g. 3B's base rule
        from v5b2.freeway.train_per_cav import act_env
        kw |= act_env(ctrl["pt"])
    if "pts" in ctrl or "switch" in ctrl:     # round 2: tail takes the options of its members, sw those of its policy
        from v5b2.freeway.train_per_cav import act_env
        kw |= act_env(ctrl["pts"][-1] if "pts" in ctrl else ctrl["switch"]["pt"])
    geometry_guard(c, kw)
    env = be.make(alks_asl=0.5, ref_delay=True, share=c.get("share", 0.5), levels=(q,), run_dir=rd, seeds=[seed], report_net=True, plant=to_plant(c), ramp=c.get("ramp"), **kw)
    env.keep_failed_log = True
    env.log_tag = log_tag(name, q)
    rule = be.CavRule(ctrl["cav_rule"], speed=ctrl.get("speed", 0)) if "cav_rule" in ctrl else None
    if "local_rule" in ctrl:
        rule = be.LocalRule(env, **ctrl["local_rule"])
    if "pattern" in ctrl:
        rule = be.ZonePattern(ctrl["pattern"], fix=bool(c.get("fix_x")), remap=bool(c.get("x_remap")))
    if "adaptive_4a" in ctrl:
        rule = be.AdaptiveOn4a(env, **ctrl["adaptive_4a"])
    if "own_state" in ctrl:
        rule = be.OwnState(**ctrl["own_state"])
    if "road_levels" in ctrl:
        rule = be.RoadLevels(ctrl["road_levels"])
    if "approach" in ctrl:     # v5b6 gate G1
        rule = be.ApproachRule(**ctrl["approach"], move=bool(kw.get("move_action")))
    if "pt" in ctrl:
        from v5b2.freeway.train_per_cav import Greedy
        rule = Greedy(ctrl["pt"])
    if "zone_own_state" in ctrl:
        rule = be.ZoneOwnState(ctrl["zone_own_state"]["zones"])
    if "pts" in ctrl:
        from v5b2.freeway.train_per_cav import TailMean
        rule = TailMean(ctrl["pts"])
    if "switch" in ctrl:
        from v5b2.freeway.train_per_cav import Greedy, ZoneSwitch
        sw = ctrl["switch"]
        rule = ZoneSwitch(be.OwnState(**sw["own_state"]), Greedy(sw["pt"]), sw["x_from"])
    if "asch" in ctrl:     # Plan B (planb.md §3.4)
        from v5b2.freeway.supervisory import Asch, build_rule
        sw = ctrl["asch"]
        rule = Asch(env, build_rule(env, sw["steady"], bool(c.get("fix_x"))), build_rule(env, sw["dist"], bool(c.get("fix_x"))),
                    sw["theta_kmh"], sw["tau_s"], sw["h_kmh"])
    if "mpcf" in ctrl:     # Plan B (planb.md §3.5)
        from v5b2.freeway.supervisory import MpcF
        rule = MpcF(env, ctrl["mpcf"], bool(c.get("fix_x")))
    if "cap_ahead" in ctrl:     # T1109: scripted wrappers on the rule built above
        rule = be.CapAhead(env, rule, **ctrl["cap_ahead"])
    if "keep_left" in ctrl:
        rule = be.KeepLeft(rule, **ctrl["keep_left"])
    sw = None
    if "told" in ctrl or "detect" in ctrl:     # V505 EV §3: the FX base rule decides; the switch replaces its level per second
        from v5b2.freeway.supervisory import build_rule
        from v5b2.freeway.merge_variants import Detect, Told
        if ctrl.get("env", {}).get("hw_type") or (ctrl.get("env", {}).get("perturb") or {}).get("hw_oracle"):
            raise ValueError("a told or detected switch replaces the level after the hw_type and hw_oracle caps; do not combine them")
        k = "told" if "told" in ctrl else "detect"
        x = dict(ctrl[k])
        rule = build_rule(env, x.pop("base"), bool(c.get("fix_x")))
        sw = env.hw_switch = (Told if k == "told" else Detect)(env, **x)
    meter = bank = None
    clock = bool(ctrl.get("per_car_clock")) # E1: the rule acts for a vehicle only when its 10-s decision clock is due, as the policy does
    W = dict.fromkeys(WIDE_BRAKE, 0.0)
    st_x = ST_OFFSET
    S, arr, prev, left, prev_a = defaultdict(float), {}, {}, {}, {}
    road_lane, lane_t, accel_t = {}, {}, {}
    flow_min, v20_min = defaultdict(int), defaultdict(list)
    st = np.zeros((2, ST_T, ST_X)) if ctrl.get("st") else None
    attr = defaultdict(lambda: [0, 0, 0]) if ctrl.get("attrib") else None     # exposure, TTC below 3 s, braking at 3 m/s²
    step0, sec0 = env._sim_step, env._second
    meas = None     # V468: report-only measurement pack, created after reset; reads only
    mq, mq_route = None, {}     # v5b5 stage 2 B1: the main route's insertion queue per minute, counted as the pack counts it; reads only
    if c.get("main_queue") and c.get("measure"):
        raise ValueError(f"{name}: main_queue and measure both write m_main_pending_min")
    vv = None     # merge V&V instruments (V532), created after reset; reads only
    # V508 D3 (variant V-A): ramp-2 cars merge with lcAssertive = a while on 4a_0; the hook runs every 0.1-s step, so a merged car
    # is reset within one step. The base value is the plant's own, which vehicles.VehSpec.vtype_xml writes last into every vType.
    from v5b2.freeway.merge_variants import Ramp2Assertive
    r2 = Ramp2Assertive(ls, c.get("ramp2_assertive"), c.get("lcAssertive", 1.0)) if "ramp2_assertive" in c or c.get("m2_counts") else None
    etrace = [] if c.get("trace_end") else None
    r2_lane = {}     # last 1-Hz lane of each tracked ramp-2 car
    t0ev = {} if c.get("t0_event") else None     # EV §8 T0: the slowdown's limit read back from SUMO every step
    split = bool(c.get("split"))     # C1 §4: braking (every step) and fuel (1 Hz) by road group; reads only
    t11 = bool(c.get("t1107"))     # T1107: truck-ALKS counters, a stuck counter and the scenario in the row; reads only
    rb = None     # T1113: what SUMO holds for each vehicle in its insertion step, against the fleet's specification; reads only
    if c.get("readback"):
        from v5b2.freeway.readback import Readback
        rb = Readback(ls, env, S)
    stand = {}
    from v5b2.freeway.measures import group
    otr = [None] if c.get("trace_over") else None     # T1111: context of ALKS over-limit braking steps; reads only
    ctr = None     # T1116: what each collision was; reads only
    if c.get("trace_coll"):
        from v5b2.freeway.collision_trace import CollisionTrace
        ctr = CollisionTrace(ls, env)

    def t0_event(t):
        p = env.pert
        if p is None or p.kind != "slowdown":
            return
        from v5b2.freeway.merge_variants import t0_step
        edge = p.s.get("edge", "4")
        t0_step(t0ev, p.s, t, env.dt, ls.lane.getMaxSpeed(f"{edge}_0"), ls.edge.getLastStepMeanSpeed(edge), env.plant.get("limit", 100.0 / 3.6))

    tprev, tseen = {}, set()

    def talks_step(dt):
        """§9.4, every step from time 0: each truck-ALKS as SUMO holds it. The full-emergency count fires at -8.99, which a truck-ALKS (7.0) never reaches."""
        for v in ls.vehicle.getIDList():
            if v not in env.vmax:
                continue
            a, s = ls.vehicle.getAcceleration(v), ls.vehicle.getSpeed(v)
            if v not in tseen:
                tseen.add(v)
                S["talks_body_bad"] += ls.vehicle.getVehicleClass(v) != "trailer" or ls.vehicle.getLength(v) < fl.TRUCK_LEN[0]
            S["talks_b4_step"] += dt * (a <= -4.0)
            S["talks_emerg_events"] += a <= -6.99 and tprev.get(v, 0.0) > -6.99
            S["talks_vmax"] = max(S["talks_vmax"], s)
            S["talks_cap_max"] = max(S["talks_cap_max"], ls.vehicle.getMaxSpeed(v))
            tprev[v] = a

    def step():
        step0()
        if r2 is not None:
            r2.step(env.sim.t > env.warm + 1e-9)
        if t0ev is not None:
            t0_event(env.sim.t)
        for v in ls.simulation.getArrivedIDList():
            arr[v] = env.sim.t
        if rb is not None:
            rb.step()
        if ctr is not None:
            ctr.step(env.sim.t, period)
        if t11 and env.vmax:     # T-D8: steps on which a truck-ALKS is in a collision (SUMO repeats a pair while it overlaps)
            S["talks_coll_steps"] += any(v in env.vmax for v in ls.simulation.getCollidingVehiclesIDList())
            talks_step(env.dt)
        if env.sim.t > env.warm + 1e-9:
            at_step(env.sim.t)

    def at_step(t):
        """V369: the 1-Hz samples below can miss what a 1-Hz actuator causes (V367), so braking and fuel are also read every step."""
        half = abs(t % 1.0 - 0.5) < 1e-6
        dt = env.dt
        if vv is not None:
            vv.step(t, True)
        if otr is not None:
            if otr[0] is None:
                from v5b2.freeway.brake_trace import OverTrace
                otr[0] = OverTrace(ls, env, B_OVER)
            otr[0].step(t, period(t))
        for v in ls.vehicle.getIDList():
            a, s = ls.vehicle.getAcceleration(v), ls.vehicle.getSpeed(v)
            if vv is not None and vv.meter:
                vv.meter_step(t, v, s)
            alks = v in env.alks_all
            f = ls.vehicle.getFuelConsumption(v)
            S["dist_step"] += s * dt
            S["fuel_step"] += f * dt
            if meas is not None:
                meas.vehicle_step(ls, v, a, s, f, t)
            S["jerk_step"] += abs(a - prev_a.get(v, a))
            if a <= -3.0:
                S["b3_step"] += dt
                S["b45_step"] += dt * (a <= -4.5)
                S["b7_step"] += dt * (a <= -7.0)
                if split and a <= -4.5:
                    S["b45_step_g_" + group(ls.vehicle.getRoadID(v))] += dt
                if alks:
                    S["alks_b3_step"] += dt
                    S["alks_b45_step"] += dt * (a <= -4.5)
                    S["alks_b449_step"] += dt * (a <= -B_LIMIT)     # T1108: at the service limit or harder, and harder than it
                    S["alks_b451_step"] += dt * (a < -B_OVER)
                    S["alks_b7_step"] += dt * (a <= -7.0)
                    if a <= -8.99 and prev_a.get(v, 0.0) > -8.99:
                        S["alks_full_events"] += 1
                        S["alks_full_moving" if s >= 2.0 else "alks_full_creep"] += 1     # a lane-end crawl reads -9 m/s² at 0.4 m/s (V377)
                    lead = ls.vehicle.getLeader(v, 200.0)
                    if not (lead and lead[0]) or lead[1] / max(s, 1.0) > 3.0:
                        S["free_brake_alks_step"] += dt
            if a <= -4.45:
                W["b445_step"] += dt
                W["b455_step"] += dt * (a < -4.55)
                if alks:
                    W["alks_b445_step"] += dt
                    W["alks_b455_step"] += dt * (a < -4.55)
            prev_a[v] = a
            if half:
                lead = ls.vehicle.getLeader(v, 200.0)
                if lead and lead[0]:
                    dv = s - ls.vehicle.getSpeed(lead[0])
                    S["ttc_half"] += dv > 0 and (lead[1] + ls.vehicle.getMinGap(v)) / dv < 3.0

    def period(t):
        if env.pert is not None and env.pert.kind in ("surge", "truck_fixed"):     # Plan B labels; slowdown keeps the code below
            from v5b2.freeway.disturbances import event_period
            return event_period(env.pert.s, t)
        spec = env.pert.s if env.pert is not None and env.pert.kind == "slowdown" else None
        if spec is None:
            return "rest"
        if t < spec["times"][0]:
            return "before"
        for t0 in spec["times"]:
            if t0 <= t < t0 + spec.get("taper", 0.0):
                return "taper"
            if t0 <= t < t0 + spec["dur"]:
                return "hold"
            if t0 + spec["dur"] <= t < t0 + spec["dur"] + 120.0:
                return "after"
        return "rest"

    def conflicts(t):
        """V378: the 1-Hz TTC count by road, follower speed and period, with two shorter thresholds and a severity count: what the deciding count is made of."""
        per = period(t)
        for v in ls.vehicle.getIDList():
            lead = ls.vehicle.getLeader(v, 200.0)
            if not lead or not lead[0]:
                continue
            s = ls.vehicle.getSpeed(v)
            dv = s - ls.vehicle.getSpeed(lead[0])
            if dv <= 0:
                continue
            gap = lead[1] + ls.vehicle.getMinGap(v)
            road = raw = ls.vehicle.getRoadID(v)
            road = road if road in ("3", "4a") else "ramp2" if road in ("r2", "rj2") else "rest"
            band = "lo" if s < 5.0 else "mid" if s < 10.0 else "hi"
            ttc = gap / dv
            if vv is not None and ttc < 3.0:
                vv.hit(t, v, lead, s, s - dv, gap, raw)
            for m, hit in (("ttc3", ttc < 3.0), ("ttc2", ttc < 2.0), ("ttc15", ttc < 1.5), ("sev3", dv * dv / (2.0 * max(gap, 0.1)) >= 3.0)):
                if hit:
                    S[m] += 1
                    S[f"{m}_r_{road}"] += 1
                    S[f"{m}_s_{band}"] += 1
                    S[f"{m}_p_{per}"] += 1

    def pass_kind(v, n, s, t):
        """V369: most counted passes are cars side by side (48-89 per run); only straight driving while closing is an undertake."""
        if t - accel_t.get(v, -99.0) <= 5.0 or t - accel_t.get(n, -99.0) <= 5.0:
            return "pass_merging"
        if t - lane_t.get(v, -99.0) <= 5.0 or t - lane_t.get(n, -99.0) <= 5.0:
            return "pass_lane_change"
        return "pass_straight" if s - ls.vehicle.getSpeed(n) > 1.0 else "pass_side_by_side"

    def sec():
        p0 = env.ep["passed"]
        r = sec0()
        if meter is not None:
            if round(env.sim.t) % 30 == 0:
                bank.read(env.sim.t)
            meter.step(env.sim.t)
        conflicts(env.sim.t)
        if hasattr(env, "lvl"):
            for v in env.alks_all & set(ls.vehicle.getIDList()):
                road = ls.vehicle.getRoadID(v)
                if not road.startswith(":"):
                    S[f"lv_sum_{road}"] += env.lvl.get(v, 0)
                    S[f"lv_n_{road}"] += 1
                tau = ls.vehicle.getTau(v)
                S["tau_mismatch"] += abs(tau - env.v2v_cur.get(v, be.ALKS_TAU0)) > 1e-6
                if v in env.on:
                    S["tau_on_n"] += 1
                    S["tau_on_match"] += abs(tau - env.headways[env.lvl.get(v, 0)]) < 1e-6
                if t11 and v in env.vmax:
                    S["talks_s"] += 1
                    lv = env.lvl.get(v, 0)     # level 0's headway is the default tau, so only a raised level shows a command
                    S["talks_cmd_s"] += v in env.on and lv >= 1 and abs(tau - env.headways[lv]) < 1e-6
        m = int(env.sim.t // 60)
        flow_min[m] += env.ep["passed"] - p0
        v20_min[m].append(ls.lane.getLastStepMeanSpeed("2_0"))
        for v in ls.vehicle.getIDList():
            ln = ls.vehicle.getLaneID(v)
            if not ln.startswith(":"):
                e, i = ln.rsplit("_", 1)
                rl = int(i) - 1 if e in ("3a", "4a") else int(i)
                if road_lane.get(v, rl) != rl:
                    lane_t[v] = env.sim.t
                    if r2 is not None and v in r2.state:     # M2 §2: lane changes of merged ramp-2 cars among 4a_1-3, 4 and 5 (merges: r2_merge)
                        prev_ln = r2_lane.get(v, "")
                        if e in ("4a", "4", "5") and ln != "4a_0" and prev_ln != "4a_0" and prev_ln.rsplit("_", 1)[0] in ("4a", "4", "5"):
                            S[f"r2_lc_{e}"] += 1
                if r2 is not None and v in r2.state:
                    r2_lane[v] = ln
                road_lane[v] = rl
                if ln in ("3a_0", "4a_0"):
                    accel_t[v] = env.sim.t
        if t11 and env.sim.t > env.warm + 1e-9:     # stage R: vehicles in the system or waiting, by half of the window (§4)
            S["n_h1" if env.sim.t <= env.warm + env.episode / 2 else "n_h2"] += ls.vehicle.getIDCount() + len(ls.simulation.getPendingVehicles())
        for v in ls.vehicle.getIDList():
            x, s, f = ls.vehicle.getAcceleration(v), ls.vehicle.getSpeed(v), ls.vehicle.getFuelConsumption(v)
            if t11 and env.sim.t > env.warm + 1e-9:
                stand[v] = stand.get(v, 0) + 1 if s < 0.1 else 0
                S["stuck300"] += stand[v] == 300
            S["vs"] += 1
            S["dist"] += s
            S["a2"] += x * x
            S["jerk"] += abs(x - prev.get(v, x))
            prev[v] = x
            S["fuel"] += f
            if split:
                S["fuel_g_" + group(ls.vehicle.getRoadID(v))] += f
            S["fuel_truck"] += f * (v in trucks)
            S["b45"] += x <= -4.5
            S["b449"] += x <= -B_LIMIT
            S["b451"] += x < -B_OVER
            if v in env.alks_all:
                S["alks_b449"] += x <= -B_LIMIT
                S["alks_b451"] += x < -B_OVER
            S["b7"] += x <= -7.0
            W["b445"] += x <= -4.45
            W["b455"] += x < -4.55
            if v in env.alks_all:
                W["alks_b445"] += x <= -4.45
                W["alks_b455"] += x < -4.55
            if attr is not None:
                sp = env.dem.by_id[v]
                lead = ls.vehicle.getLeader(v, 200.0)
                dv = s - ls.vehicle.getSpeed(lead[0]) if lead and lead[0] else 0.0
                gap = lead[1] + ls.vehicle.getMinGap(v) if lead and lead[0] else 1e9
                for key in (sp.cls, f"tau{min(int(sp.tau // 0.4), 3)}" if sp.cls == "hdv_car" else None, f"sigma{min(int(sp.sigma // 0.2), 3)}" if sp.cls == "hdv_car" else None, f"sf{int(sp.sf * 10)}" if sp.cls == "hdv_car" else None):
                    if key:
                        c = attr[key]
                        c[0] += 1
                        c[1] += dv > 0 and gap / dv < 3.0
                        c[2] += x <= -3.0
            if st is not None:
                off = st_x.get(ls.vehicle.getRoadID(v))
                if off is not None:
                    i, j = int((env.sim.t - env.warm) // ST_DT), int((off + ls.vehicle.getLanePosition(v)) // ST_DX)
                    if j >= st.shape[2]:
                        raise RuntimeError(f"st: {ls.vehicle.getRoadID(v)} at {ls.vehicle.getLanePosition(v):.2f} m lies beyond the "
                                           f"{st.shape[2]}-cell grid")
                    if i < ST_T:
                        st[0, i, j] += s
                        st[1, i, j] += 1
            if v in env.alks_all:
                if x <= -3.0:
                    lead = ls.vehicle.getLeader(v, 200.0)
                    if not (lead and lead[0]) or lead[1] / max(s, 1.0) > 3.0:
                        S["free_brake_alks"] += 1
                if s > 60.0 / 3.6:     # a left-lane leader one second ago is now a left-lane follower: passed on the right
                    for n, _ in ls.vehicle.getNeighbors(v, 0):
                        if n in left.get(v, ()):
                            S["undertakes"] += 1
                            S[pass_kind(v, n, s, env.sim.t)] += 1
                    left[v] = {n for n, _ in ls.vehicle.getNeighbors(v, 2)}
                else:
                    left.pop(v, None)
        lanes = set(ls.lane.getIDList())
        for x in ("3a_0", "3a_1"):
            S["halt_" + x] += ls.lane.getLastStepHaltingNumber(x)
        for x in lanes & {"3a_1", "3a_2", "3a_3", "3_0", "3_1", "3_2", "4a_1", "4a_3"}:
            n = ls.lane.getLastStepVehicleNumber(x)
            S["n_" + x] += n
            S["nv_" + x] += n * ls.lane.getLastStepMeanSpeed(x)
        if etrace is not None:     # M2 §7 PR-24: raw samples of both accelerating lanes, recounted offline; reads only
            for x in ("3a_0", "4a_0"):
                if x in lanes:
                    etrace.append([env.sim.t, x, ls.lane.getLength(x),     # raw floats: the recount must see what the counter saw
                                   [[v, ls.vehicle.getLanePosition(v), ls.vehicle.getSpeed(v)] for v in ls.lane.getLastStepVehicleIDs(x)]])
        l3a = ls.lane.getLength("3a_0")
        S["end_stop"] += sum(ls.vehicle.getSpeed(v) < 1.0 and ls.vehicle.getLanePosition(v) > l3a - 30.0 for v in ls.lane.getLastStepVehicleIDs("3a_0"))
        if "4a_0" in lanes:
            l4a = ls.lane.getLength("4a_0")
            S["end_stop2"] += sum(ls.vehicle.getSpeed(v) < 1.0 and ls.vehicle.getLanePosition(v) > l4a - 30.0 for v in ls.lane.getLastStepVehicleIDs("4a_0"))
        if vv is not None:
            vv.second(env.sim.t, lanes)
        S["teleports"] += ls.simulation.getStartingTeleportNumber() # 0 by construction, see the module docstring; the key stays for old readers
        if r2 is not None:
            r2.read_back(S)
            r2.counts(S)
        if meas is not None:
            meas.second(ls, env.sim.t)
        if mq is not None:
            m = int((env.sim.t - env.warm - 1e-9) // 60.0)
            if 0 <= m < len(mq):
                mq[m] += sum(mq_route.get(v) not in ("ramp", "ramp2") for v in ls.simulation.getPendingVehicles())
        return r

    env._sim_step, env._second = step, sec
    o = env.reset()[0]
    if c.get("x_built"): # F8: cells from the built lanes, 4a included; ST_OFFSET is m32's road
        st_x = be.main_starts(env.cfg.geom)
        if st is not None: # the grid spans the built main route, which a second merge or a longer lane makes longer than 65 cells
            end = max(st_x, key=st_x.get)
            st = np.zeros((2, ST_T, int((st_x[end] + ls.lane.getLength(end + "_0")) // ST_DX) + 1))
    trucks = {v.vid for v in env.dem.veh if v.cls == "truck" or v.truck_body}
    c1_t0 = None
    if split:     # C1 §10 T0: the realised share, which vehicles are automated, and the lane lengths the run was built with
        alks = sorted(v.vid for v in env.dem.veh if v.cls == "alks")
        c1_t0 = {"veh_n": len(env.dem.veh), "alks_n": len(alks), "alks_sha": hashlib.sha256("\n".join(alks).encode()).hexdigest(),
                 "len_4a_0": ls.lane.getLength("4a_0"), "len_3_0": ls.lane.getLength("3_0"), "len_4_0": ls.lane.getLength("4_0")}
    if c.get("main_queue"):
        mq_route = {v.vid: r for v, r in zip(env.dem.veh, env.dem.route_of)}
        mq = np.zeros(int(np.ceil((env.t_end - env.warm) / 60.0)))
    if c.get("measure"):
        from v5b2.freeway.measures import Measure
        meas = Measure(env, trucks, fl.routes(env.cfg.geom), lambda e: ls.lane.getLength(f"{e}_0"), env.dt)
    from v5b2.freeway import merge_instruments as vv_merge
    if vv_merge.wanted(c):
        origin = {"3a_0": {v.vid for v, r in zip(env.dem.veh, env.dem.route_of) if r == "ramp"},
                  "4a_0": {v.vid for v, r in zip(env.dem.veh, env.dem.route_of) if r == "ramp2"}}
        vv = vv_merge.VV(ls, c, env.alks_all, trucks, Path(c["vv_log"]) if isinstance(c.get("vv_log"), str) else None, origin)
    if "meter" in ctrl:
        bank = ct.LoopBank(fl.loop_ids(env.cfg.geom))
        bank.read(env.sim.t)
        meter = ct.SumoMeter(ct.Meter(ct.MeterLaw("alinea", ctrl["meter"]["setpoint"])), bank, "alinea")
    fixed = np.array(ctrl.get("zones", (0, 0, 0)), int)
    tns = [] if c.get("time_rule") and rule else None     # T1116 B8: wall time of every controller call; reads only
    if tns is not None:
        from time import perf_counter_ns
    while True:
        if tns is None:
            act = rule(o) if rule else fixed
        else:
            t0 = perf_counter_ns()
            act = rule(o)
            tns.append((perf_counter_ns() - t0, int(o[3].sum())))
        if clock:
            due = {v for v, d in zip(o[0], o[3]) if d}
            act = {v: a for v, a in act.items() if v in due}
        if meas is not None and meas.cav and isinstance(act, dict) and act:
            from v5b2.freeway.measures import policy_probs
            before, probs, roads = dict(env.lvl), policy_probs(rule, o), {v: ls.vehicle.getRoadID(v) for v in act}
            o, _, _, tr, inf = env.step(act)
            meas.decisions(ls, env, act, before, probs, roads)
        else:
            o, _, _, tr, inf = env.step(act)
        if vv is not None:
            vv.obs_check(o, env)
        if tr:
            break
    length = {r: sum(ls.lane.getLength(f"{e}_0") for e in x[0].split()) for r, x in fl.routes(env.cfg.geom).items()}
    mrow = meas.finish(env.sim.t, Path(c["measure"]) if isinstance(c["measure"], str) else None, f"{name.replace('|', '__')}__{q:.0f}__{seed}") if meas is not None else {}
    delay, ramp, ramp2 = [], [], []
    planned = done = 0
    for v, r in zip(env.dem.veh, env.dem.route_of):
        if env.warm <= v.depart < env.t_end:
            planned += 1
            t = arr.get(v.vid)
            if t is not None and t <= env.t_end:
                done += 1
                d = t - v.depart - length[r] / (REF_SPEED * v.sf)
                delay.append(d)
                if r == "ramp":
                    ramp.append(d)
                elif r == "ramp2":
                    ramp2.append(d)
    env.close()
    ep = inf["ep"]
    row = {"name": name, "cfg": c, **{k: ep[k] for k in ("q", "seed", "passed", "arrived", "N", "mean_v", "E15", "E30", "out_E30", "brake3", "brake45", "out_b3", "collisions", "contact_steps", "stop_gap", "gap25", "steps")}}
    row |= {k: float(v) for k, v in S.items()}
    if t11:
        dep = np.histogram(env.dem.depart_times, bins=np.arange(0.0, env.t_end + 60.0, 60.0))[0]     # §9.6: this run's own demand list
        row |= {"share": env.share, "ramp": list(env.demand_ramp) if env.demand_ramp else None, "talks_n": len(env.vmax), "talks_seen": len(tseen),
                "dem_per_min": [int(x) for x in dep]}
    row |= {"ttc_net": ep["E30"] + ep["out_E30"], "brake_net": ep["brake3"] + ep["out_b3"], "b45_net": S["b45"], "b7_net": S["b7"], "fuel_km": S["fuel"] / max(S["dist"], 1.0) * 1000.0,
            "delay": float(np.mean(delay)) if delay else None, "delay_p95": float(np.percentile(delay, 95)) if delay else None, "delay_ramp": float(np.mean(ramp)) if ramp else None,
            "finished_pct": 100.0 * done / max(planned, 1), "flow_min": [flow_min[m] for m in sorted(flow_min)], "v20_min": [round(float(np.mean(v20_min[m])), 2) for m in sorted(v20_min)]}
    if ramp2:
        row["delay_ramp2"] = float(np.mean(ramp2))
    row["all_delay"] = ep["N"] - S["dist_step"] / REF_SPEED     # vehicle-seconds; unfinished vehicles and the insertion queue included
    if "dist_s" in ep:     # the same, from 1-s samples, as training computes it (round 1, 2C)
        row["delay_s"] = ep["N"] - ep["dist_s"] / REF_SPEED
    if "lv" in ep:
        row["lv"] = ep["lv"]
    if attr is not None:
        row["attrib"] = dict(attr)
    if st is not None:     # mean speed x 10 and vehicle-seconds per 10-s, 100-m cell along the mainline
        row |= {"st_v": np.round(10.0 * st[0] / np.maximum(st[1], 1.0)).astype(int).ravel().tolist(), "st_n": st[1].astype(int).ravel().tolist()}
        if c.get("x_built"):
            row["st_cells"] = st.shape[2] # cells per 10-s row; without x_built always ST_X
    if etrace is not None:
        row["end_trace"] = etrace
    if otr is not None:
        row["over_trace"] = otr[0].rows if otr[0] is not None else []
    if t0ev is not None:
        row["t0_event"] = dict(t0ev)
    if c1_t0 is not None:
        row["c1_t0"] = c1_t0
    if sw is not None:
        row["t0_switch"] = dict(sw.t0)
    if env.pert is not None:
        row["pert_log"] = env.pert.log
    if rule is not None and hasattr(rule, "log") and ("asch" in ctrl or "mpcf" in ctrl):
        row["ctrl_log"] = rule.log
        if hasattr(rule, "diag"):
            row["ctrl_diag"] = rule.diag
    if tns is not None:
        row["rule_ns"] = tns
    if ctr is not None:
        row["coll_trace"] = ctr.rows
    if meter is not None:
        ms = meter.summary()
        row |= {"meter_wait_p95": ms["wait_p95_s"], "meter_wait_max": ms["wait_max_s"], "meter_served": ms["n_waits"]}
    row |= mrow
    if mq is not None:
        row["m_main_pending_min"] = np.round(mq, 3).tolist()
    if vv is not None:
        row |= vv.finish(f"{name.replace('|', '__')}__{q:.0f}__{seed}")
    row |= {k: float(W[k]) for k in WIDE_BRAKE}
    return with_health(row, env)


def with_health(row: dict, env) -> dict:
    """The row with the closed run's health as its last field."""
    if env.health is None:
        raise RuntimeError(f"{row['name']} {row['seed']}: the run was closed without a health result")
    row["health"] = env.health
    return row


def health_fatal(row: dict) -> list:
    """The FAIL codes that make a row unusable. A row written before rows carried `health` has none to read."""
    return list(row["health"]["fatal"]) if "health" in row else []


def same_cfg(a, b) -> bool:
    """Equal after the JSON round trip a stored row went through (tuples become lists)."""
    return json.loads(json.dumps(a)) == json.loads(json.dumps(b))


def matrix(cfgs: dict, levels: tuple, seeds, f: Path, workers: int, rd: str) -> list:
    for n, c in cfgs.items():
        check_cfg(c, n)
    done = {(r["name"], r["q"], r["seed"]): r for r in map(json.loads, f.read_text().splitlines())} if f.exists() else {}
    other = [(n, q, s) for n, c in cfgs.items() for q in levels for s in seeds if (n, q, s) in done and not same_cfg(done[(n, q, s)].get("cfg"), c)]
    if other: # a resume skips stored rows, so they must be this call's runs
        raise ValueError(f"{f.name}: {len(other)} stored row(s) were made with another configuration than this call's, first {other[0]}; not resumed")
    jobs = [(n, c, q, s, rd) for n, c in cfgs.items() for q in levels for s in seeds if (n, q, s) not in done]
    print(f.name, len(jobs), "jobs", flush=True)
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex, f.open("a") as w:
        futs = {ex.submit(run_one, j): j for j in jobs}
        failed = []
        for fut in as_completed(futs):
            try:
                row = fut.result()
            except BrokenProcessPool:
                raise
            except Exception as x:     # keep the batch's other rows; the name is logged at once
                failed.append(futs[fut][0])
                print("FAILED", futs[fut][0], futs[fut][2], futs[fut][3], repr(x)[:300], flush=True)
                continue
            if bad := health_fatal(row): # kept apart, so the rows file holds usable rows only and a resume runs the job again
                failed.append(row["name"])
                print("HEALTH FAIL", row["name"], row["q"], row["seed"], bad, row["health"]["first_fail"], "SUMO log:", row["health"].get("log"), flush=True)
                with f.with_name(f.name + ".health_fail").open("a") as h: # not *.jsonl: readers glob that for rows
                    h.write(json.dumps(row) + "\n")
                continue
            w.write(json.dumps(row) + "\n")
            w.flush()
    if failed:
        raise RuntimeError(f"{len(failed)} of {len(jobs)} jobs failed, first {failed[0]}")
    return [json.loads(x) for x in f.read_text().splitlines()]


def score(rows: list, base: str = "base") -> dict:
    """Per setting: the mean over levels and metrics of the median paired % improvement on the adopted plant, each clipped."""
    T = defaultdict(dict)
    for r in rows:
        T[(r["name"], r["q"])][r["seed"]] = r
    out = defaultdict(lambda: {"parts": defaultdict(list), "collisions": 0, "n": 0})
    for (n, q), A in T.items():
        B = T.get((base, q), {})
        ds = sorted(set(A) & set(B))
        if not ds:
            continue
        o = out[n]
        o["collisions"] += sum(A[k]["collisions"] for k in ds)
        o["n"] += len(ds)
        for lab, key, sign in METRICS:
            ref = max(float(np.median([B[k][key] for k in ds])), 1.0)
            o["parts"][lab].append(float(np.median([sign * (A[k][key] - B[k][key]) / ref * 100.0 for k in ds])))
    res = {}
    for n, o in out.items():
        parts = {k: float(np.mean(v)) for k, v in o["parts"].items()}
        res[n] = {"S": float(np.mean([np.clip(x, -CLIP, CLIP) for x in parts.values()])), "collisions": o["collisions"], "n": o["n"], **parts}
    return res


def family_of(c: dict) -> str:
    if set(c) & set(DRIVER):
        return "all"
    return "lc_road" if set(c) & set(ROAD) else "lc"


def stages(out: Path, workers: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rd = str(out / "rd")
    cfgs = {"base": {}}
    for k, vals in FAMILIES["all"].items():
        for v in vals:
            cfgs[f"{k}={v}"] = {k: v}
    ra = matrix(cfgs, LEVELS, SEEDS["A"], out / "stage_a.jsonl", workers, rd)
    sa = score(ra)
    (out / "stage_a_score.json").write_text(json.dumps(sa, indent=0))
    good = defaultdict(list)
    for n, s in sa.items():
        if n != "base" and s["S"] > 0:
            k, c = n, cfgs[n]
            good[next(iter(c))].append(next(iter(c.values())))
    print("stage A, values that improve:", dict(good), flush=True)
    rng = np.random.default_rng(20261103)
    cb = {"base": {}}
    for fam, knobs in FAMILIES.items():
        pool = {k: good[k] for k in knobs if good.get(k)}
        for i in range(N_RANDOM):
            c = {}
            for k, vals in pool.items():     # each setting: stay at its default, or one improving value
                j = int(rng.integers(0, len(vals) + 1))
                if j:
                    c[k] = vals[j - 1]
            cb[f"{fam}#{i}"] = c
    (out / "stage_b_cfgs.json").write_text(json.dumps(cb, indent=0))
    rb = matrix(cb, LEVELS, SEEDS["B"], out / "stage_b.jsonl", workers, rd)
    sb = score(rb)
    (out / "stage_b_score.json").write_text(json.dumps(sb, indent=0))
    cc = {"base": {}}
    for fam in FAMILIES:
        ok = sorted((n for n in sb if n.startswith(fam + "#") and not sb[n]["collisions"] and family_of(cb[n]) == fam), key=lambda n: -sb[n]["S"])
        cc |= {n: cb[n] for n in ok[:N_TOP]}
    rc = matrix(cc, LEVELS, SEEDS["C"], out / "stage_c.jsonl", workers, rd)
    sc = score(rc)
    (out / "stage_c_score.json").write_text(json.dumps(sc, indent=0))
    cd = {"base": {}}
    for fam in FAMILIES:
        ok = sorted((n for n in cc if n.startswith(fam + "#")), key=lambda n: (bool(sc[n]["collisions"]), -sc[n]["S"]))
        if ok:
            cd[fam] = cc[ok[0]]
    (out / "stage_d_cfgs.json").write_text(json.dumps(cd, indent=0))
    rd_rows = matrix(cd, LADDER, SEEDS["D"], out / "stage_d.jsonl", workers, rd)
    (out / "stage_d_score.json").write_text(json.dumps(score(rd_rows), indent=0))
    print("done", flush=True)


def main(argv: list) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("stages",))
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=28)
    a = ap.parse_args(argv)
    stages(Path(a.out), a.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
