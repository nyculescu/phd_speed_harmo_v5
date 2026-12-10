"""B training environment on m32 (V263): one central merge coordinator capping the mainline ALKS nearest the merge.

Every 1 s it picks a cap offset for each of the K mainline-origin ALKS on road lane 0 closest to the 3a start (within
CZ m). Actuator as in the CAV contract (bind_B_core_v2 §3): controllers.command with the run step, lane-change lock 1537
while capped, exact restore at release; no changeLane, openGap or setSpeed. The observation holds current states only,
no schedule and no lane-change wishes. Reward per second: minus hard braking (>= 3 m/s²) and TTC < 3 s exposure on the
merge lanes inside MA and the vehicles in the system (network + insertion queue, so delay moved to the ramp or the entry
counts), each against a no-control reference; a SUMO collision event costs COLLISION_COST. TTC < 1.5 s (the bind
check's E_MA) is too sparse to train on (V265: 0.002-0.11 /s under no control) and stays an evaluation metric.
"""
from __future__ import annotations

import bisect
import copy
import dataclasses
import os
from collections import defaultdict
from pathlib import Path

import gymnasium as gym
import libsumo as ls
import numpy as np

from v5b2.sim.paths import RUNS_ROOT
from v5b2.freeway import merge_bind_check as bm, controllers as ct, vehicles as fl, disturbances as pt, event_clock as ec
from v5b2.freeway.network import R2M3
from v5b2.freeway.reference_day import CrashSim

K, R = 6, 4
OFFSETS_KMH = (0.0, 5.0, 10.0, 15.0, 20.0, 30.0)
SHARED_OFFSETS_KMH = (0.0, 10.0, 20.0, 30.0, 40.0, 50.0)
CZ = 1500.0
TTC_EVAL, TTC_REWARD = 1.5, 3.0
HARD_BRAKE, EMERG_BRAKE = 3.0, 4.5
EMERG_TIER = 4.49     # T1108 tier (U-D10): a car at its service limit reads -4.5 up to rounding, so the tier reads the limit with a margin
JERK_REF = 3.0     # m/s² of acceleration change in one second that counts as a full jerk unit (T1108)
LOCK = 1537
MIN_GAP = 2.5
MOVING = 1.0     # a stopped queue rests at about minGap (2.5 m), so only followers above this speed count as short gaps (V283)
V2V_RANGE = 150.0
HEADWAYS_S = (1.6, 1.2, 1.0, 0.8)
N_ZONES = 3
ZONE_UP, ZONE_MERGE, ZONE_DOWN = 0, 1, 2
ZONE_NORM = 300.0
ZONE_HOLD = 60.0
W_GAP = 2.0     # per follower-second with a bumper gap < 2.5 m; about the size of the flow and speed gains (V276)
V_FLOOR = 5.0
GAP_NORM = 100.0
COLLISION_COST = 10.0
SEED0 = 7_410_000
SEEDS_PER_WORKER = 400     # workers 0-23 stay below 7,419,600; the top of the block is validation and the V265 scan
REF_BRAKE, REF_E3, REF_N = 0.6, 0.5, 350.0     # no-control scan, V265
W_BRAKE, W_E3, W_N = 1.0, 1.0, 10.0
# No control per level (V267): braking >= 3 m/s² /s, TTC < 3 s /s, vehicles in system.
REF_LEVEL = {4090.0: (0.48, 0.249, 299.3), 4300.0: (0.672, 0.606, 321.9), 4600.0: (0.813, 0.784, 369.5),
             5300.0: (0.603, 0.64, 539.8)}
# The same with ALKS action step 0.5 s (V280 delay-only rows, seeds 7,419,910-929).
REF_DELAY = {4090.0: (0.696, 0.378, 299.6), 4600.0: (0.931, 0.857, 377.6), 5300.0: (0.807, 0.742, 530.3)}
SAFETY_TAU = 60.0
ALKS_TAU0 = fl.ALKS_TAU
CAV_LOCAL, CAV_GLOBAL = 16, 10
BIN_M = 200.0
RAMP_LEN, RAMP_R_LEN = 420.0, 392.0     # edges r + rj before the 3a start
LEN_3, LEN_4 = 1196.0, 1000.0
RAMP_ZONE_END = 295.0 + bm.MA_EDGE3_HEAD     # end of the merge zone from the 3a start
TRAIN_LEN = {"3a": 294.72, "4a": 294.72}     # lane-0 lengths of the r2m3 net every policy was trained on (V532 VV-D7)
RAMP_ROADS = ("r", "rj", "r2", "rj2")
MAIN_ROADS = ("1", "2", "3a", "3", "4a", "4", "5")     # r2m3, in driving order
STAND_V = 0.5     # m/s: a car slower than this on an acceleration lane stands at its end

# G-B1 (plan v5b6 §3.3): the actor inputs of option `inputs`, each (scale, low, high, raw value when absent); the actor reads
# clip(raw / scale, low, high). "n" is N's on-board set, with no absolute position; "priv" adds what no car knows (G1's teacher). The
# plant's rate is left out: it is 0.05 in every cell P-T trains on, so it could not vary (V387).
_SIDE = {f"{s}_{w}_{k}": (GAP_NORM, -1.0, 1.0, GAP_NORM) if k == "gap" else (10.0, -1.0, 1.0, 0.0)
         for s in ("left", "right") for w in ("ahead", "behind") for k in ("gap", "dv")}
N_INPUTS = {"speed": (fl.LIMIT, 0.0, 1.5, 0.0), "accel": (3.0, -3.0, 1.0, 0.0), "gap_cmd": (1.0, 0.0, 1.0, 0.0),
            "gap_applied": (3.0, 0.0, 1.0, ALKS_TAU0), "since_move": (120.0, 0.0, 1.0, 120.0), "link": (1.0, 0.0, 1.0, 0.0),
            "link_age": (120.0, 0.0, 1.0, 0.0), "lane": (3.0, 0.0, 1.0, 0.0), "on_ramp": (1.0, 0.0, 1.0, 0.0),
            "lead_gap": (GAP_NORM, 0.0, 1.0, GAP_NORM), "lead_tgap": (3.0, 0.0, 2.0, 6.0), "lead_closing": (10.0, -1.0, 1.0, 0.0),
            "lead_alks": (1.0, 0.0, 1.0, 0.0), "lead2_relayed": (1.0, 0.0, 1.0, 0.0), "lead2_speed": (fl.LIMIT, 0.0, 1.5, 0.0),
            "fol_gap": (GAP_NORM, 0.0, 1.0, GAP_NORM), "fol_closing": (10.0, -1.0, 1.0, 0.0), "fol_alks": (1.0, 0.0, 1.0, 0.0),
            **_SIDE,
            "merge_to_start": (1000.0, -0.5, 3.5, 3500.0), "merge_to_end": (1000.0, 0.0, 3.5, 3500.0), "merge_len": (1000.0, 0.0, 1.0, 0.0),
            "v_200": (fl.LIMIT, 0.0, 1.5, fl.LIMIT), "v_400": (fl.LIMIT, 0.0, 1.5, fl.LIMIT), "v_800": (fl.LIMIT, 0.0, 1.5, fl.LIMIT),
            "accel_n": (40.0, 0.0, 1.0, 0.0), "accel_v": (fl.LIMIT, 0.0, 1.5, fl.LIMIT)}
PRIV_INPUTS = {"stand_n": (5.0, 0.0, 1.0, 0.0), "stand_wait": (60.0, 0.0, 5.0, 0.0), "share": (1.0, 0.0, 1.0, 0.0),
               "q": (5000.0, 0.0, 1.5, 0.0), "ramp1": (0.2, 0.0, 1.0, 0.0), "ramp2": (0.2, 0.0, 1.0, 0.0),
               "slow_dist": (1000.0, 0.0, 3.5, 3500.0), "slow_ratio": (1.0, 0.0, 1.0, 1.0),
               **{f"g{i}": (1.0, -5.0, 5.0, 0.0) for i in range(CAV_GLOBAL)}}
INPUTS = {"n": N_INPUTS, "priv": N_INPUTS | PRIV_INPUTS}


def family_draw(seed: int, q: tuple, share: tuple) -> tuple:
    """Start level, end level, then the share, in this order, from the seed's own stream."""
    r = np.random.default_rng(np.random.SeedSequence([seed, SCENARIO_KEY]))
    q0, q1 = (float(r.uniform(*q)) for _ in range(2))
    return q0, q1, float(share[0] + (share[1] - share[0]) * r.random())


def scale_inputs(raw: dict, spec: dict) -> list:
    """One actor row. raw holds every input of spec, None where its source is absent, so a misspelt source fails here."""
    if len(raw) != len(spec):
        raise KeyError(f"inputs {sorted(set(spec) ^ set(raw))}")
    return [min(max((a if raw[k] is None else raw[k]) / s, lo), hi) for k, (s, lo, hi, a) in spec.items()]


def input_report(rows: np.ndarray, spec: dict) -> dict:
    """Per input: the share of rows at a clip bound and whether it never varied (a dead input, V387)."""
    out = {}
    for j, (k, (_, lo, hi, _)) in enumerate(spec.items()):
        c = rows[:, j]
        out[k] = {"clipped": float(np.mean((c <= lo) | (c >= hi))) if len(c) else 0.0, "dead": bool(len(c) == 0 or np.ptp(c) == 0.0)}
    return out


def road_starts(n) -> dict:
    """Each r2m3 road's start from the 3a start, given lane-0 lengths n(road)."""
    m2 = n("3a") + n("3")
    return {"1": -n("1") - n("2"), "2": -n("2"), "3a": 0.0, "3": n("3a"), "4a": m2, "4": m2 + n("4a"), "5": m2 + n("4a") + n("4"),
            "r": -n("r") - n("rj"), "rj": -n("rj"), "r2": m2 - n("r2") - n("rj2"), "rj2": m2 - n("rj2")}


def geometry_is_trained(lane_len) -> bool:
    """True if the acceleration lanes have the training lengths; lane_len(lane id) gives a built length."""
    return all(abs(lane_len(e + "_0") - L) < 1e-6 for e, L in TRAIN_LEN.items())
# Per-vehicle reward (V289, V292). Own level hardly moves own speed; randomised per trip, the flow term at 0.4 makes short headways pay outside the merge zone. Safety 20: at 10, run 3 kept 0.8 s through the merge zone.
W_CAV_OWN, W_CAV_NEAR, W_CAV_TTC = 0.5, 0.5, 20.0
W_CAV_FLOW = 0.4
Q_REF = 0.6     # veh/s per lane, about 2,200 veh/h
FREE_SPACING = 200.0     # no leader within sensing range
W_MOVE = 0.01     # per move; small, the rate limit is what prevents chatter
MOVES = (-1, 0, 1)     # move_action: level change of actions 0, 1, 2; a higher level is a shorter gap
REWARD_MODES = ("v3", "attr", "lagr")     # round 1: v3 as baseline-v3; attr = 1A attributed delay; lagr = 2C safety reward plus a delay cost
W_ATTR = 0.5     # 1A: the own-speed weight, so a TTC flag costs 20 vehicle-seconds of delay, the bar's own rate (V413)
ATTR_MERGE_M = 50.0     # 1A: an accelerating-lane vehicle's lost time goes to the nearest mainline ALKS within this distance
ACCEL_LANES = ("3a_0", "4a_0")
LANE_LEFT, LANE_RIGHT = 1, 2
CONGESTED = 60.0 / 3.6     # SUMO's speed below which passing on the right is allowed
ROAD_X = {"1": 0.0, "2": 3000.0, "3a": 3498.3, "3": 3793.02, "4": pt.EDGE4_X}
SMOOTH_S = 5.0
TYPE_TAU, TYPE_SIGMA, TYPE_SF, TYPE_RANGE = 0.94, 0.30, 1.05, 60.0     # human medians; speed factor about its upper third
SPEED_CAPS = (None, 90.0 / 3.6, 80.0 / 3.6)     # V334 step 3: per-CAV speed action
SMOOTH_RATIO = 1.1     # at most this ratio per second; only the ease flag holds to it (V367)
FREE_MAX_SPEED = 55.56
LANE_RULE_M = 1500.0
SCENARIO_KEY = 1107     # v5b6 G-B2: family episodes draw as T1107's and the benchmark's scenarios (analysis/t1107/study.py draws)
SHARE_SALT = 1_107_001     # T1107: the per-episode share has its own stream, apart from the slowdown's (seed + 910,000)
RAMP_STEP = 60.0


def ramp_profile(ramp: tuple, warm: float, t_end: float, step: float = RAMP_STEP) -> list:
    """T1107 (T-D3): the start level through the warm-up, then steps of `step` seconds at the ramp's midpoint values."""
    q0, q1 = ramp
    n = int(round((t_end - warm) / step))
    return [(0.0, warm, q0)] + [(warm + i * step, warm + (i + 1) * step, q0 + (q1 - q0) * (i + 0.5) / n) for i in range(n)]


def _lost(speed: float) -> float:
    """Share of the limit not driven this second: one vehicle-second of delay at standstill."""
    return 1.0 - min(speed / fl.LIMIT, 1.0)


def _plain(v) -> bool:
    return isinstance(v, (bool, int, float, str, tuple, list, dict, frozenset, type(None)))


FL_DEFAULTS = {k: copy.deepcopy(v) for k, v in vars(fl).items() if k.isupper() and _plain(v)} # import values: this module is imported before any run


def restore_plant_defaults() -> None:
    """Puts every plain setting of `vehicles` back to its import value, dicts and lists in place, so that a run's plant does not
    depend on what ran before it in the same process (F9)."""
    for k, v in FL_DEFAULTS.items():
        cur = getattr(fl, k)
        if isinstance(v, dict) and isinstance(cur, dict):
            cur.clear()
            cur.update(copy.deepcopy(v))
        elif isinstance(v, list) and isinstance(cur, list):
            cur[:] = copy.deepcopy(v)
        else:
            setattr(fl, k, copy.deepcopy(v))


def old_tables_fit(p: dict) -> bool:
    """ROAD_X, disturbances.EDGE4_X and evaluate.ST_OFFSET are m32's built road starts with a 300-m lane. On r2m3 they put edge 4
    where 4a starts and have no 4a; a longer lane moves every road after 3a. `p` is a configuration or a plant (F8)."""
    return p.get("geom", bm.PLANT) == bm.PLANT and p.get("accel_len", 300.0) == 300.0


def main_starts(geom: str) -> dict:
    """Each main-route road's start in metres from the start of edge 1, from the built lane-0 lengths."""
    out, x = {}, 0.0
    for e in fl.routes(geom)["main"][0].split():
        out[e] = x
        x += ls.lane.getLength(e + "_0")
    return out


def make(zones: bool = False, cav: bool = False, **kw):
    return CavEnv(**kw) if cav else ZoneEnv(**kw) if zones else MergeEnv(**kw)


def ease_cap(speed: float, target: float, dt: float, need: float = 0.0) -> float:
    """The cap for the next step. A cap below the current speed is reached within one step and the action step holds that
    braking (V367), so it stays a small step under the speed until the target is reached. `need` is a harder deceleration
    in m/s², when the ratio alone would pass a slower left-lane vehicle."""
    return target if speed <= target else max(target, speed - max(speed * (1.0 - 1.0 / SMOOTH_RATIO), need) * dt)


class MergeEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, share: float = 0.5, levels: tuple = (4000.0, 4090.0), episode: float = 1500.0, warm: float = 300.0,
                 worker: int = 0, seed0: int = SEED0, step: float = 0.1, seeds: list | None = None,
                 run_dir: str | None = None, report_net: bool = False, shared: bool = False, decision: float = 1.0,
                 n_ep0: int = 0, reward: str = "safety", tau: float | None = None,
                 v2v_tau: float | None = None, alks_asl: float | None = None, ref_delay: bool = False, plant: dict | None = None, perturb: dict | None = None, seeds_per_worker: int = SEEDS_PER_WORKER,
                 share_range: tuple | None = None, ramp: tuple | None = None, family: dict | None = None, q_follow: bool = False):
        self.seeds_per_worker = seeds_per_worker
        self.plant = plant or {}
        if family and (share_range is not None or ramp is not None or self.plant.get("ref_share") or self.plant.get("ramp_shares")):
            raise ValueError("family draws the share, the demand ramp, the ramp shares and the reference itself")
        if q_follow and not hasattr(self, "_q_now"):
            raise ValueError("q_follow is a CavEnv option")
        self.family, self.q_follow, self.cell_i = family, q_follow, None     # v5b6 G-B2
        self.share_range = tuple(share_range) if share_range is not None else None
        self.demand_ramp = tuple(ramp) if ramp is not None else None
        self.ref_share = {float(sh): {float(k): tuple(v) for k, v in t.items()} for sh, t in self.plant.get("ref_share", {}).items()}
        if perturb and (perturb.get("oracle") or perturb.get("hw_oracle")) and not self.plant.get("x_built") and not old_tables_fit(self.plant):
            raise ValueError(f"the oracle caps place roads by ROAD_X, which is m32's road with a 300-m lane, not geom {self.plant.get('geom')!r} "
                             f"with accel_len {self.plant.get('accel_len', 300.0)}; set the plant key x_built")
        self.perturb, self.pert, self.v2v_down = perturb, None, False
        self.x_oracle = None
        self.plant_ref = {float(k): tuple(v) for k, v in self.plant.get("ref", {}).items()}
        self.share, self.levels, self.episode, self.warm, self.worker = share, tuple(levels), episode, warm, worker
        self.seed0, self.dt, self.seeds, self.report_net = seed0, step, seeds, report_net
        self.run_dir = Path(run_dir) if run_dir else RUNS_ROOT / "b_train_rd"
        self.n_ep = n_ep0
        self.shared, self.decision, self.reward, self.tau = shared, decision, reward, tau
        self.v2v_tau, self.alks_asl, self.ref = v2v_tau, alks_asl, self.plant_ref or (REF_DELAY if ref_delay else REF_LEVEL)
        self.offsets = SHARED_OFFSETS_KMH if shared else OFFSETS_KMH
        self.sim = None
        self.action_space = gym.spaces.Discrete(len(self.offsets)) if shared else gym.spaces.MultiDiscrete([len(self.offsets)] * K)
        self.observation_space = gym.spaces.Box(0.0, 1.0, shape=(R * 3 + K * 5 + 4,), dtype=np.float32)

    health = None # the last closed run's health (runner.row_health)
    health_outcome = ("H-R4",) # collisions are a result on this plant (ep["collisions"]), not a fault of the run
    keep_failed_log = False # set by an evaluation: a run with a fatal health code keeps its SUMO log beside the route file
    log_tag = "" # arm and level of the evaluation job, so that paired seeds of two arms in one worker do not share a log name

    def _close(self) -> None:
        if self.sim is not None:
            from v5b2.sim.runner import row_health
            self.health = row_health(self.sim.close(drained=False), self.health_outcome)
            log = self.sim.log_file
            if self.keep_failed_log and self.health["fatal"] and log.exists():
                kept = self.rou.with_name(self.rou.name.replace(".rou.xml", f"_{self.log_tag}.sumo.log" if self.log_tag else ".sumo.log"))
                log.replace(kept)
                self.health["log"] = str(kept) # only a failed run's health carries a path
            for f in (self.rou, self.sim.stat_file, log):
                f.unlink(missing_ok=True)
            self.sim = None

    def close(self) -> None:
        self._close()

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self._close()
        opt = options or {}
        if self.seeds is not None:
            s = self.seeds[self.n_ep % len(self.seeds)]
        else:
            if self.n_ep >= self.seeds_per_worker:
                raise ValueError("worker out of training seeds")
            s = self.seed0 + self.worker * self.seeds_per_worker + self.n_ep
        if self.family:     # v5b6 G-B2: the cell by the seed's rest, then the demand ramp and the share as T1107's draws
            self.cell_i = s % len(self.family["cells"])
            cell = self.family["cells"][self.cell_i]
            q0, q1, self.share = family_draw(s, self.family["q"], self.family["share"])
            self.plant = {**self.plant, "ramp_shares": list(cell["ramp_shares"])}
            self.ref_share = {float(sh): {float(k): tuple(v) for k, v in t.items()} for sh, t in cell["ref_share"].items()}
            self.demand_ramp = (q0, q1)
            opt = {**opt, "q": q0}
        q = opt.get("q", self.levels[self.n_ep % len(self.levels)])
        self.n_ep += 1
        if self.share_range is not None:
            self.share = float(np.random.default_rng([s, SHARE_SALT]).uniform(*self.share_range))
        if self.ref_share:
            self.ref = self.ref_share[min(self.ref_share, key=lambda k: abs(k - self.share))]
        self.cfg = self._set_plant()
        self.x_oracle = None
        d = fl.build_net(self.cfg)
        self.t_end = self.warm + self.episode
        self.dem = fl.FleetDemand(s, ramp_profile(self.demand_ramp, self.warm, self.t_end) if self.demand_ramp else [(0.0, self.t_end, q)], self.cfg)
        self.v2v_lead, self.v2v_on, self.v2v_cur = {}, set(), {}
        self.smooth_cap, self.smooth_target, self.smooth_need = {}, {}, {}
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.rou = self.run_dir / f"r_{os.getpid()}_{s}.rou.xml"
        self.v2v_down = False
        self.pert = (pt.Multi if self.perturb.get("kind") == "multi" else pt.Perturb)(self, self.perturb, s) if self.perturb else None
        if self.pert:
            self.pert.demand()
        self._demand_sets()     # after demand(): a surge replaces the demand list (planb.md §4.3)
        self.dem.write(self.rou)
        self.sim = CrashSim(d / "net.xml", self.rou, self.run_dir, self.dem, additional=[d / "add.xml"],
                            step_length=self.dt, seed=s)
        self.sim.start()
        fl.all_green(bm.PLANT)
        if "limit" in self.plant:
            for x in ls.lane.getIDList():
                ls.lane.setMaxSpeed(x, self.plant["limit"])
        self.l1, self.l2 = ls.lane.getLength("1_0"), ls.lane.getLength("2_0")
        self.held = {}
        self.contact = set()
        self.ep = {"E15": 0.0, "E30": 0.0, "brake3": 0.0, "brake45": 0.0, "N": 0.0, "collisions": 0, "contact_steps": 0, "commands": 0, "restore_mismatch": 0, "lock_mismatch": 0,
                   "out_E30": 0.0, "out_b3": 0.0, "arrived": 0, "passed": 0, "mean_v": 0.0, "gap25": 0, "stop_gap": 0, "alks_s": 0, "v2v_s": 0, "changes": 0, "reversals": 0, "ignored": 0,
                   "seed": s, "q": q, "share": self.share, "offset_s": 0.0, "steps": 0, "dist_s": 0.0}
        if self.family:
            self.ep["cell_i"] = self.cell_i
        per_s = int(round(1.0 / self.dt))
        k = 0
        while self.sim.t < self.warm - 1e-9:
            self._sim_step()
            self._ease()
            k += 1
            if k % per_s == 0:
                self._v2v()
                self._smooth()
        self.q = q
        self.seen4 = set(ls.edge.getLastStepVehicleIDs("4"))
        self.ema_b3, self.ema_e30 = self._ref()[:2] if q in self.ref or self.q_follow else (0.0, 0.0)     # q_follow: from the warm-up level
        if self.plant.get("fresh_obs"):
            self._fresh_obs()
        return self._obs(), {"seed": s, "q": q, "share": self.share}

    def _set_plant(self):
        """The run's plant settings, every one from this environment's options; an absent option takes the module default, as in a
        fresh process (F9). Returns the run's config."""
        restore_plant_defaults()
        cfg = bm.setup(self.share, self.dt)
        fl.tune(self.plant) # an absent tau_scale or asl_scale keeps the value bm.setup's v199 plant has just set
        if "geom" in self.plant:
            cfg = dataclasses.replace(cfg, geom=self.plant["geom"])
        fl.ALKS_TAU = ALKS_TAU0 if self.tau is None else self.tau
        if self.alks_asl is not None:
            fl.ALKS_EXPLICIT["actionStepLength"] = self.alks_asl
        return cfg

    def _fresh_obs(self) -> None:
        """Plant key fresh_obs (F12): CavEnv sets here what its first observation reads; this environment's observation reads nothing stale."""

    def _road_x(self) -> dict:
        """Road starts for the oracle caps, in the frame where edge 4 starts at disturbances.EDGE4_X. With the plant key x_built they
        come from the built lanes and include 4a; without it, ROAD_X (F8)."""
        if not self.plant.get("x_built"):
            return ROAD_X
        if self.x_oracle is None:
            x = main_starts(self.cfg.geom)
            self.x_oracle = {e: v - x["4"] + pt.EDGE4_X for e, v in x.items() if e != "5"}
        return self.x_oracle

    def _ref(self) -> tuple:
        """Levels outside the table use the nearest one; only an evaluation reaches them, where the reward is unused."""
        return self.ref[min(self.ref, key=lambda k: abs(k - self.q))]

    def _v2v(self) -> None:
        """Short headway only behind an ALKS within V2V range, seen as the same leader on two updates; else the contract's."""
        if self.v2v_tau is None:
            return
        for v in ls.vehicle.getIDList():
            if v not in self.alks_all:
                continue
            lead = ls.vehicle.getLeader(v, V2V_RANGE)
            cur = lead[0] if lead and lead[0] in self.alks_all else None
            on = cur is not None and self.v2v_lead.get(v) == cur and not self.v2v_down
            self.v2v_lead[v] = cur
            if on and v not in self.v2v_on:
                ls.vehicle.setTau(v, self.v2v_tau)
                self.v2v_on.add(v)
            elif not on and v in self.v2v_on:
                ls.vehicle.setTau(v, ALKS_TAU0)
                self.v2v_on.discard(v)
            self.ep["alks_s"] += 1
            self.ep["v2v_s"] += on

    def _sim_step(self) -> None:
        self.sim.step()
        pairs = {(c.collider, c.victim) for c in ls.simulation.getCollisions()}
        self.ep["collisions"] += len(pairs - self.contact)
        self.ep["contact_steps"] += len(pairs)
        self.contact = pairs

    def _dist(self, v: str, lane: str) -> float:
        """Distance to the 3a start along road lane 0."""
        x = ls.vehicle.getLanePosition(v)
        return self.l2 - x if lane == "2_0" else self.l2 + self.l1 - x

    def _slots(self) -> list:
        out = []
        for lane in ("2_0", "1_0"):
            for v in ls.lane.getLastStepVehicleIDs(lane):
                if v in self.alks:
                    d = self._dist(v, lane)
                    if d <= CZ:
                        out.append((d, v))
        return sorted(out)[:K]

    def _release(self, v: str, live: set) -> None:
        h = self.held.pop(v)
        if v in live:
            ls.vehicle.setMaxSpeed(v, h["own"])
            ls.vehicle.setLaneChangeMode(v, h["mode"])
            self.ep["restore_mismatch"] += abs(ls.vehicle.getMaxSpeed(v) - h["own"]) > 1e-9
            self.ep["lock_mismatch"] += ls.vehicle.getLaneChangeMode(v) != h["mode"]

    def _apply(self, action) -> None:
        slots = self._slots()
        if self.shared:
            action = [action] * K
        live = set(ls.vehicle.getIDList())
        keep = set()
        for (_, v), a in zip(slots, action):
            off = self.offsets[int(a)] / 3.6
            if off <= 0:
                continue
            des = self.desired[v]
            cap = max(des - off, 0.5 * des, V_FLOOR)
            if v not in self.held:
                self.held[v] = {"own": ls.vehicle.getMaxSpeed(v), "mode": ls.vehicle.getLaneChangeMode(v)}
                ls.vehicle.setLaneChangeMode(v, LOCK)
                self.ep["commands"] += 1
            self.held[v]["cap"] = cap
            self.ep["offset_s"] += off * 3.6
            keep.add(v)
        for v in list(self.held):
            if v not in keep:
                self._release(v, live)

    def _taper(self) -> None:
        live = set(ls.vehicle.getIDList())
        for v, h in list(self.held.items()):
            if v not in live:
                self.held.pop(v)
                continue
            sp = ls.vehicle.getSpeed(v)
            ls.vehicle.setMaxSpeed(v, ct.command(h["cap"], sp, h["own"], dt=self.dt))

    def _merge_stats(self) -> tuple:
        """On the merge lanes inside MA: followers with closing rear TTC below 1.5 s and 3 s (the reference_day.py sampler), and
        vehicles braking at >= 3 and >= 4.5 m/s²."""
        ids = [v for v in ls.lane.getLastStepVehicleIDs("2_0") if ls.vehicle.getLanePosition(v) > self.l2 - bm.MA_EDGE2_TAIL]
        ids += list(ls.lane.getLastStepVehicleIDs("3a_0")) + list(ls.lane.getLastStepVehicleIDs("3a_1"))
        ids += [v for v in ls.lane.getLastStepVehicleIDs("3_0") if ls.vehicle.getLanePosition(v) < bm.MA_EDGE3_HEAD]
        e15 = e30 = b3 = b45 = 0
        for v in ids:
            ac = ls.vehicle.getAcceleration(v)
            b3 += ac <= -HARD_BRAKE
            b45 += ac <= -EMERG_BRAKE
            lead = ls.vehicle.getLeader(v, 200.0)
            if not lead or not lead[0]:
                continue
            dv = ls.vehicle.getSpeed(v) - ls.vehicle.getSpeed(lead[0])
            if dv > 0:
                ttc = (lead[1] + ls.vehicle.getMinGap(v)) / dv
                e15 += ttc < TTC_EVAL
                e30 += ttc < TTC_REWARD
        return e15, e30, b3, b45

    def _net_stats(self) -> tuple:
        """The same counts over every vehicle on the network (report-only, to see exposure moved out of the merge area),
        plus moving followers with a bumper gap below 2.5 m."""
        e30 = b3 = 0
        for v in ls.vehicle.getIDList():
            b3 += ls.vehicle.getAcceleration(v) <= -HARD_BRAKE
            lead = ls.vehicle.getLeader(v, 200.0)
            if not lead or not lead[0]:
                continue
            gap = lead[1] + ls.vehicle.getMinGap(v)
            if gap < MIN_GAP:
                self.ep["gap25" if ls.vehicle.getSpeed(v) > MOVING else "stop_gap"] += 1
            dv = ls.vehicle.getSpeed(v) - ls.vehicle.getSpeed(lead[0])
            e30 += dv > 0 and gap / dv < TTC_REWARD
        return e30, b3

    def _obs(self) -> np.ndarray:
        o = []
        ramp = []
        for lane, base in (("3a_0", 0.0), ("rj_0", ls.lane.getLength("3a_0")),
                           ("r_0", ls.lane.getLength("3a_0") + ls.lane.getLength("rj_0"))):
            ln = ls.lane.getLength(lane)
            for v in ls.lane.getLastStepVehicleIDs(lane):
                if v in self.ramp:
                    ramp.append((base + ln - ls.vehicle.getLanePosition(v), v, lane == "3a_0"))
        ramp.sort()
        for i in range(R):
            if i < len(ramp):
                d, v, on = ramp[i]
                o += [min(d / 750.0, 1.0), min(ls.vehicle.getSpeed(v) / fl.LIMIT, 1.0), float(on)]
            else:
                o += [1.0, 0.0, 0.0]
        slots = self._slots()
        for i in range(K):
            if i < len(slots):
                d, v = slots[i]
                lead = ls.vehicle.getLeader(v, GAP_NORM)
                fol = ls.vehicle.getFollower(v, GAP_NORM)
                des = self.desired[v]
                cap = self.held.get(v, {}).get("cap", des)
                o += [min(d / CZ, 1.0), min(ls.vehicle.getSpeed(v) / fl.LIMIT, 1.0),
                      min(max(lead[1], 0.0) / GAP_NORM, 1.0) if lead and lead[0] else 1.0,
                      min(max(fol[1], 0.0) / GAP_NORM, 1.0) if fol and fol[0] else 1.0,
                      min((des - cap) * 3.6 / self.offsets[-1], 1.0)]
            else:
                o += [1.0, 0.0, 1.0, 1.0, 0.0]
        pend = len(ls.simulation.getPendingVehicles())
        o += [min(max(ls.lane.getLastStepMeanSpeed("2_0"), 0.0) / fl.LIMIT, 1.0),
              min(ls.lane.getLastStepVehicleNumber("3a_0") / 40.0, 1.0), min(pend / 500.0, 1.0),
              min(self.sim.t / self.t_end, 1.0)]
        return np.array(o, dtype=np.float32)

    def _smooth(self) -> None:
        """V326: ALKS do not undertake. Above the congestion speed the desired speed is capped at that of a slower vehicle
        ahead in the left lane within SMOOTH_S, so it eases down; SUMO's abrupt version of this rule is off for ALKS."""
        if not self.plant.get("smooth"):
            return
        ease = self.plant.get("ease")
        window, need_max = self.plant.get("smooth_s", SMOOTH_S), self.plant.get("ease_max", 0.0)
        for v in ls.vehicle.getIDList():
            if v not in self.alks_all:
                continue
            s = ls.vehicle.getSpeed(v)
            cap = min(self._cap_target(v), self._oracle_cap(v), self.vmax.get(v, FREE_MAX_SPEED))     # T1107 B1: a truck-ALKS keeps its cap
            need = 0.0
            if cap < FREE_MAX_SPEED and not ease:
                cap = max(cap, s / SMOOTH_RATIO)
            if s > CONGESTED and ls.vehicle.getLaneID(v) not in ("3a_0", "4a_0"):
                for nv, gap in ls.vehicle.getNeighbors(v, 2):
                    if gap < window * s:
                        vn = ls.vehicle.getSpeed(nv)
                        cap = min(cap, max(vn, CONGESTED, 0.0 if ease else s / SMOOTH_RATIO))
                        if need_max and s > vn:
                            need = max(need, min((s - vn) ** 2 / (2.0 * max(gap, 1.0)), need_max))
            if ease:
                self.smooth_target[v] = cap
                self.smooth_need[v] = need
            elif abs(self.smooth_cap.get(v, FREE_MAX_SPEED) - cap) > 0.1:
                ls.vehicle.setMaxSpeed(v, cap)
                self.smooth_cap[v] = cap

    def _ease(self) -> None:
        """V369: every step, moves each ALKS's cap toward the target `_smooth` set on the last whole second."""
        if not self.smooth_target:
            return
        live = set(ls.vehicle.getIDList())
        for v, target in list(self.smooth_target.items()):
            if v not in live:
                del self.smooth_target[v]
                continue
            cap = ease_cap(ls.vehicle.getSpeed(v), target, self.dt, self.smooth_need.get(v, 0.0))
            if abs(self.smooth_cap.get(v, FREE_MAX_SPEED) - cap) > 1e-3:
                ls.vehicle.setMaxSpeed(v, cap)
                self.smooth_cap[v] = cap

    def _cap_target(self, v: str) -> float:
        return FREE_MAX_SPEED

    def _demand_sets(self) -> None:
        """The vehicle sets the controllers and counters use, from the demand list as it will be written."""
        self.ramp = {v.vid for v, r in zip(self.dem.veh, self.dem.route_of) if r.startswith("ramp")}
        self.alks = {v.vid for v in self.dem.veh if v.cls == "alks" and v.vid not in self.ramp}
        self.alks_all = {v.vid for v in self.dem.veh if v.cls == "alks"}
        self.desired = {v.vid: v.desired for v in self.dem.veh}
        self.vmax = {v.vid: fl.TRUCK_MAX for v in self.dem.veh if v.truck_body}

    def _oracle_cap(self, v: str) -> float:
        o = self.pert.oracle_now if self.pert else None
        off = self._road_x().get(ls.vehicle.getRoadID(v)) if o else None
        if off is None or not o[0] <= off + ls.vehicle.getLanePosition(v) < pt.EDGE4_X:
            return FREE_MAX_SPEED
        return o[1]

    def _second(self) -> float:
        for _ in range(int(round(1.0 / self.dt))):
            self._taper()
            self._sim_step()
            self._ease()
            if self.pert and self.plant.get("taper_fast"):
                self.pert.tick(self.sim.t)
            self.ep["arrived"] += ls.simulation.getArrivedNumber()
        self._v2v()
        self._smooth()
        if self.pert:
            self.pert.step(self.sim.t)
        e15, e30, b3, b45 = self._merge_stats()
        if self.report_net:
            ne30, nb3 = self._net_stats()
            self.ep["out_E30"] += ne30 - e30
            self.ep["out_b3"] += nb3 - b3
        n = ls.vehicle.getIDCount() + len(ls.simulation.getPendingVehicles())
        for k, x in (("E15", e15), ("E30", e30), ("brake3", b3), ("brake45", b45), ("N", n)):
            self.ep[k] += x
        self.ep["steps"] += 1
        c0 = self.ep.setdefault("_c", 0)
        new_c = self.ep["collisions"] - c0
        self.ep["_c"] = self.ep["collisions"]
        ids4 = set(ls.edge.getLastStepVehicleIDs("4"))
        passed = len(ids4 - self.seen4)
        self.seen4 |= ids4
        live = ls.vehicle.getIDList()
        self.sv = sum(ls.vehicle.getSpeed(v) for v in live)
        vbar = self.sv / len(live) if live else fl.LIMIT
        self.n_sys = n
        self.ep["passed"] += passed
        self.ep["mean_v"] += vbar
        self.ep["dist_s"] += self.sv     # metres per 1-s sample: training-mode delay = N - dist_s / 27.78 (round 1)
        if self.reward == "safety":
            return -W_BRAKE * b3 / REF_BRAKE - W_E3 * e30 / REF_E3 - W_N * (n / REF_N - 1.0) - COLLISION_COST * new_c
        return self._efficiency(passed, vbar, n, b3, e30) - COLLISION_COST * new_c

    def _efficiency(self, passed: int, vbar: float, n: int, b3: int, e30: int) -> float:
        """Past-merge flow against demand, mean speed and vehicles in system; safety only as a limit: a smoothed exposure
        above its no-control level costs, below it earns nothing."""
        ref_b3, ref_e30, ref_n = self._ref()
        w = 1.0 / SAFETY_TAU
        self.ema_b3 += w * (b3 - self.ema_b3)
        self.ema_e30 += w * (e30 - self.ema_e30)
        over = max(self.ema_b3 / ref_b3 - 1.0, 0.0) + max(self.ema_e30 / ref_e30 - 1.0, 0.0)
        return passed / (self.q / 3600.0) - 1.0 + vbar / fl.LIMIT - 1.0 - (n / ref_n - 1.0) - over

    def step(self, action):
        self._apply(action)
        secs = int(round(self.decision))
        r = sum(self._second() for _ in range(secs)) / secs
        trunc = self.sim.t >= self.t_end - 1e-9
        info = {}
        if trunc:
            live = set(ls.vehicle.getIDList())
            for v in list(self.held):
                self._release(v, live)
            info["ep"] = {k: v for k, v in self.ep.items() if not k.startswith("_")}
        return self._obs(), float(r), False, trunc, info


class ZoneEnv(MergeEnv):
    """V277: a central policy picks a target headway per zone every decision; the V2V rule applies it. An ALKS behind an
    ALKS within V2V range, the same leader on two updates, uses its zone's target; any other ALKS keeps the contract's
    tau. No speed or lane-change commands. Observation: the ramp vehicles and mainline slots of MergeEnv without their
    cap, plus per zone the mean speed, vehicle count, current target and remaining hold, plus the lane speed, 3a count and
    insertion queue. A zone's target changes at most once per ZONE_HOLD s and by one level (V278); other requests are ignored."""

    def __init__(self, headways: tuple = HEADWAYS_S, w_change: float = 0.0, shared_reward: bool = False, w_n: float = 1.0, **kw):
        kw.setdefault("reward", "efficiency")
        super().__init__(**kw)
        self.headways, self.w_change, self.shared_reward, self.w_n = tuple(headways), w_change, shared_reward, w_n
        self.action_space = gym.spaces.MultiDiscrete([len(self.headways)] * N_ZONES)
        self.observation_space = gym.spaces.Box(0.0, 1.0, shape=(R * 3 + K * 4 + N_ZONES * 4 + 3,), dtype=np.float32)
        self._clear_zones()

    def _clear_zones(self) -> None:
        self.target = np.zeros(N_ZONES, int)
        self.last_change = [-1e9] * N_ZONES
        self.last_dir = [0] * N_ZONES

    def reset(self, *, seed=None, options=None):
        self._clear_zones()
        self.v2v_tau = self.headways[0]
        o, info = super().reset(seed=seed, options=options)
        self.flow_ema = self.q / 3600.0
        return o, info

    def _zone(self, v: str) -> int:
        """The merge zone is merge 1's area only: on r2m3 road 4a counts as downstream, so CavEnv's actor column 13 and the critic's
        merge-zone speed and count describe merge 1, not merge 2 (E7)."""
        e = ls.vehicle.getRoadID(v)
        if e == "2":
            return ZONE_MERGE if ls.vehicle.getLanePosition(v) > self.l2 - bm.MA_EDGE2_TAIL else ZONE_UP
        if e == "3":
            return ZONE_MERGE if ls.vehicle.getLanePosition(v) < bm.MA_EDGE3_HEAD else ZONE_DOWN
        if e in ("3a", ":m", ":ae") or e.startswith((":m_", ":ae_")):
            return ZONE_MERGE
        if e in ("4", "5", "4a") or e.startswith((":d_", ":b_")):
            return ZONE_DOWN
        return ZONE_UP

    def _apply(self, action) -> None:
        t = self.sim.t
        for z, want in enumerate(np.asarray(action, int)):
            d = int(np.sign(want - self.target[z]))
            if not d:
                continue
            if t - self.last_change[z] < ZONE_HOLD - 1e-9:
                self.ep["ignored"] += 1
                continue
            self.target[z] += d
            self.last_change[z] = t
            self.ep["changes"] += 1
            self.ep["reversals"] += self.last_dir[z] == -d
            self.last_dir[z] = d

    def _taper(self) -> None:
        pass

    def step(self, action):
        c0 = self.ep["changes"]
        o, r, term, trunc, info = super().step(action)
        return o, r - self.w_change * (self.ep["changes"] - c0), term, trunc, info

    def _v2v(self) -> None:
        for v in ls.vehicle.getIDList():
            if v not in self.alks_all:
                continue
            lead = ls.vehicle.getLeader(v, V2V_RANGE)
            cur = lead[0] if lead and lead[0] in self.alks_all else None
            on = cur is not None and self.v2v_lead.get(v) == cur and not self.v2v_down
            self.v2v_lead[v] = cur
            want = self.headways[self.target[self._zone(v)]] if on else ALKS_TAU0
            if self.v2v_cur.get(v, ALKS_TAU0) != want:
                ls.vehicle.setTau(v, want)
                self.v2v_cur[v] = want
                self.ep["commands"] += 1
            self.ep["alks_s"] += 1
            self.ep["v2v_s"] += want != ALKS_TAU0

    def _shared(self, passed: int, vbar: float, n: int) -> float:
        """Flow, speed and vehicles in system; flow smoothed, no excess-exposure term (V286)."""
        self.flow_ema += (passed - self.flow_ema) / SAFETY_TAU
        ref_n = self._ref()[2]
        return self.flow_ema / (self.q / 3600.0) - 1.0 + vbar / fl.LIMIT - 1.0 - self.w_n * (n / ref_n - 1.0)

    def _efficiency(self, passed: int, vbar: float, n: int, b3: int, e30: int) -> float:
        if self.shared_reward:
            return self._shared(passed, vbar, n)
        g0 = self.ep["gap25"]
        self._net_stats_gap()
        return super()._efficiency(passed, vbar, n, b3, e30) - W_GAP * (self.ep["gap25"] - g0)

    def _net_stats_gap(self) -> None:
        """Counts bumper gaps below 2.5 m unless the reporting pass has just done it."""
        if not self.report_net:
            self._net_stats()

    def _obs(self) -> np.ndarray:
        o = []
        ramp = []
        for lane, base in (("3a_0", 0.0), ("rj_0", ls.lane.getLength("3a_0")),
                           ("r_0", ls.lane.getLength("3a_0") + ls.lane.getLength("rj_0"))):
            ln = ls.lane.getLength(lane)
            for v in ls.lane.getLastStepVehicleIDs(lane):
                if v in self.ramp:
                    ramp.append((base + ln - ls.vehicle.getLanePosition(v), v, lane == "3a_0"))
        ramp.sort()
        for i in range(R):
            if i < len(ramp):
                d, v, on = ramp[i]
                o += [min(d / 750.0, 1.0), min(ls.vehicle.getSpeed(v) / fl.LIMIT, 1.0), float(on)]
            else:
                o += [1.0, 0.0, 0.0]
        slots = self._slots()
        for i in range(K):
            if i < len(slots):
                d, v = slots[i]
                lead = ls.vehicle.getLeader(v, GAP_NORM)
                fol = ls.vehicle.getFollower(v, GAP_NORM)
                o += [min(d / CZ, 1.0), min(ls.vehicle.getSpeed(v) / fl.LIMIT, 1.0),
                      min(max(lead[1], 0.0) / GAP_NORM, 1.0) if lead and lead[0] else 1.0,
                      min(max(fol[1], 0.0) / GAP_NORM, 1.0) if fol and fol[0] else 1.0]
            else:
                o += [1.0, 0.0, 1.0, 1.0]
        sp, cnt = [0.0] * N_ZONES, [0] * N_ZONES
        for v in ls.vehicle.getIDList():
            z = self._zone(v)
            sp[z] += ls.vehicle.getSpeed(v)
            cnt[z] += 1
        for z in range(N_ZONES):
            o += [min(sp[z] / cnt[z] / fl.LIMIT, 1.0) if cnt[z] else 1.0, min(cnt[z] / ZONE_NORM, 1.0),
                  self.headways[self.target[z]] / self.headways[0],
                  min(max(ZONE_HOLD - (self.sim.t - self.last_change[z]), 0.0) / ZONE_HOLD, 1.0)]
        o += [min(max(ls.lane.getLastStepMeanSpeed("2_0"), 0.0) / fl.LIMIT, 1.0),
              min(ls.lane.getLastStepVehicleNumber("3a_0") / 40.0, 1.0),
              min(len(ls.simulation.getPendingVehicles()) / 500.0, 1.0)]
        return np.array(o, dtype=np.float32)


class ZoneRule:
    """Non-learning opponent for ZoneEnv: the short level in the given zones while the merge zone's mean speed is below
    `on` (share of the limit), back to the first level above `on` + HYST. It reads only the policy's observation."""
    HYST = 0.1

    def __init__(self, level: int, on: float, zones: tuple):
        self.level, self.on, self.zones = level, on, tuple(zones)
        self.active = False

    def __call__(self, o: np.ndarray) -> np.ndarray:
        v = float(o[R * 3 + K * 4 + ZONE_MERGE * 4])
        self.active = v < self.on + (self.HYST if self.active else 0.0)
        a = np.zeros(N_ZONES, int)
        if self.active:
            a[list(self.zones)] = self.level
        return a


def cav_sizes(lane_action: bool = False, residual: tuple | None = None, speed_action: bool = False, base_rule: dict | None = None,
              move_action: bool = False, inputs: str | None = None, **_) -> tuple:
    """Local observation size and number of actions of a CavEnv with these settings."""
    if inputs:
        return len(INPUTS[inputs]), 3 if move_action else len(HEADWAYS_S)
    if base_rule:
        return CAV_LOCAL + 1, 3
    return CAV_LOCAL + (2 if lane_action else 0) + (1 if speed_action else 0), (3 if residual or move_action else len(HEADWAYS_S)) * (3 if lane_action or speed_action else 1)


class CavEnv(ZoneEnv):
    """V285: one shared policy picks each ALKS's target headway every decision. The V2V rule is unchanged: the target
    applies only behind an ALKS within V2V range, the same leader on two updates, else the contract's tau. A vehicle's
    target moves one level at most once per `hold` s. Reset, step and rewards hold per-vehicle values keyed by vehicle id;
    an action is a dict {vehicle: level}. Everything observed is on board or a short broadcast from the roadside. The
    observation's mask marks the vehicles whose own `hold`-s clock is due: the policy decides only for them (V290).
    Options of plan v5b6, off by default: `move_action` makes an action a move of one level (MOVES); `event_clock` (the
    arguments of EventClock) replaces the `hold`-s clock by decisions at events, for every controller; `inputs` ("n" or "priv")
    replaces the actor's 16 inputs by those of INPUTS[inputs]."""

    def __init__(self, hold: float = 30.0, w_flow: float = W_CAV_FLOW, w_safety: float = W_CAV_TTC, lane_action: bool = False,
                 residual: tuple | None = None, speed_action: bool = False, hw_type: dict | None = None, reward_mode: str = "v3",
                 w_attr: float = W_ATTR, base_rule: dict | None = None, w_emerg: float = 0.0, w_jerk: float = 0.0,
                 off_gap: dict | None = None, speed_caps: tuple | None = None, move_action: bool = False, event_clock: dict | None = None,
                 flow_floor: bool = False, inputs: str | None = None, **kw):
        kw.setdefault("decision", 5.0)
        super().__init__(**kw)
        if move_action and (residual or base_rule or lane_action or speed_action):
            raise ValueError("move_action needs the plain gap action")
        if inputs is not None:
            if inputs not in INPUTS:
                raise ValueError(f"inputs {inputs!r} not in {sorted(INPUTS)}")
            if residual or base_rule or lane_action or speed_action:
                raise ValueError("inputs needs the plain gap action")
            if not (self.plant.get("fix_x") and self.plant.get("geom") == R2M3):
                raise ValueError("inputs read built r2m3 positions (fix_x)")
        self.move_action = move_action     # v5b6: an action is longer, hold or shorter by one level (MOVES)
        self.clock = ec.EventClock(**event_clock) if event_clock is not None else None     # v5b6: decisions at events
        if self.clock:
            if self.clock.min_s < self.decision - 1e-9:
                raise ValueError("the event clock cannot ask more often than the environment steps")
            hold = self.clock.min_s     # one move per decision
        self.due_now = set()
        self.hold, self.w_flow, self.w_safety, self.lane_action, self.residual = hold, w_flow, w_safety, lane_action, residual
        self.flow_floor = flow_floor # E7: an overlap (spacing <= 0) adds no flow instead of an unbounded negative or a division by zero
        self.speed_action, self.hw_type = speed_action, hw_type
        if speed_action and not self.plant.get("smooth"):
            raise ValueError("the speed action is applied through the smooth cap")
        if reward_mode not in REWARD_MODES:
            raise ValueError(f"reward_mode {reward_mode!r} not in {REWARD_MODES}")
        if base_rule and (residual or lane_action or speed_action):
            raise ValueError("base_rule needs the plain level action")
        if (w_emerg or w_jerk) and reward_mode != "v3":
            raise ValueError("w_emerg and w_jerk extend the v3 reward only")
        self.reward_mode, self.w_attr, self.base_rule = reward_mode, w_attr, base_rule
        self.w_emerg, self.w_jerk = w_emerg, w_jerk     # T1108: comfort terms inside the safety bracket; 0 leaves v3 as it was
        if off_gap and not (self.plant.get("fix_x") and self.plant.get("geom") == R2M3):
            raise ValueError("off_gap reads built r2m3 positions (fix_x)")
        if speed_caps is not None and (len(speed_caps) != len(SPEED_CAPS) or speed_caps[0] is not None):
            raise ValueError("speed_caps is (None, km/h, km/h)")
        self.off_gap = off_gap     # T1109: a longer gap for an ALKS the V2V rule does not bind, inside road sections
        self.caps = SPEED_CAPS if speed_caps is None else (None, *(float(c) / 3.6 for c in speed_caps[1:]))
        self.rule = None
        if base_rule:     # T1108: {"zones": [...]} makes the per-zone rule the base; any other dict is OwnState's, as in 3B
            self.rule = ZoneOwnState(base_rule["zones"]) if "zones" in base_rule else OwnState(**base_rule)
        self.inputs = inputs     # v5b6 G-B1
        self.n_local = cav_sizes(lane_action, residual, speed_action, base_rule, inputs=inputs)[0]
        self.n_level = 3 if residual or move_action else len(self.headways)     # base_rule hands _apply absolute levels
        self._clear_cav()

    def _clear_cav(self) -> None:
        self.x_base = {}
        self.lvl, self.moved, self.ldir, self.xlast, self.bins, self.acc = {}, {}, {}, {}, {}, defaultdict(float)
        self.xlast_raw = {}
        self.ids, self.on, self.stats, self.asked, self.lane_dir = [], set(), {}, {}, {}
        self.speed_lvl = {}
        self.cacc, self.c_net, self.offset, self.base_lvl = defaultdict(float), 0.0, {}, {}
        self.prev_acc = {}
        self.off_last = {}
        self.due_now, self.place_last = set(), {}
        self.link_t0, self.n_xlast = {}, {}
        if self.clock:
            self.clock.reset()

    def reset(self, *, seed=None, options=None):
        self._clear_cav()
        o, info = super().reset(seed=seed, options=options)
        self.flow_ema = self.q / 3600.0
        self.ep["lv"] = [0] * (N_ZONES * len(self.headways))
        self.ep["lane_cmds"] = self.ep["lane_rev"] = self.ep["speed_changes"] = 0
        self.ep["speed_s"] = [0] * len(SPEED_CAPS)
        if self.base_rule:
            self.ep["offset_moves"] = 0
        self.acc = defaultdict(float)
        return o, info

    def _residual(self, action: dict) -> dict:
        """3B: a policy action is an offset of -1, 0 or +1 level, held until the vehicle's next decision; every ALKS gets
        the rule's level from the last observation plus its offset, so a zero offset everywhere is the rule's own run."""
        for v, a in action.items():
            off = int(a) - 1
            self.ep["offset_moves"] += self.offset.get(v, 0) != off
            self.offset[v] = off
        top = len(self.headways) - 1
        return {v: int(np.clip(self.base_lvl[v] + self.offset.get(v, 0), 0, top)) for v in self.ids}

    def _apply(self, action: dict) -> None:
        t = self.sim.t
        for v, a in action.items():
            if self.clock and v not in self.due_now:     # every controller acts on the event clock
                continue
            want, cmd = int(a) % self.n_level, int(a) // self.n_level
            if self.move_action:
                want = int(np.clip(self.lvl.get(v, 0) + MOVES[want], 0, len(self.headways) - 1))
            if self.residual:
                want = int(np.clip(self.residual[self._zone(v)] + want - 1, 0, len(self.headways) - 1))
            if self.speed_action:
                if self.speed_lvl.get(v, 0) != cmd:
                    self.speed_lvl[v] = cmd
                    self.ep["speed_changes"] += 1
                    self.acc[v] -= W_MOVE * self.decision
            elif cmd:
                self._lane(v, cmd)
            cur = self.lvl.get(v, 0)
            d = int(np.sign(want - cur))
            if not d:
                continue
            if t - self.moved.get(v, -1e9) < self.hold - 1e-9:
                self.ep["ignored"] += 1
                continue
            self.lvl[v] = cur + d
            self.moved[v] = t
            self.ep["changes"] += 1
            self.ep["reversals"] += self.ldir.get(v, 0) == -d
            self.ldir[v] = d
            self.acc[v] -= W_MOVE * self.decision

    def _risky(self, f: str) -> bool:
        """V352: the driver behind is of the named type; `tau`, `sigma` and `sf` are hidden, `any` and `truck` can be seen."""
        s, m = self.dem.by_id[f], self.hw_type["mode"]
        if m == "truck":
            return s.cls == "truck"
        if s.cls != "hdv_car":
            return m == "any"
        return (m == "any" or (m in ("tau", "either") and s.tau < TYPE_TAU) or (m in ("sigma", "either") and s.sigma > TYPE_SIGMA)
                or (m == "sf" and s.sf > TYPE_SF))

    def _hw_level(self, v: str, lev: int) -> int:
        if self.hw_type:
            f = ls.vehicle.getFollower(v, TYPE_RANGE)[0]
            if f and f not in self.alks_all and self._risky(f):
                lev = min(lev, 1)
        o = self.pert.hw_now if self.pert else None
        off = self._road_x().get(ls.vehicle.getRoadID(v)) if o else None
        if off is None or not o[0] <= off + ls.vehicle.getLanePosition(v) < o[1]:
            return lev
        return min(lev, o[2])

    def _cap_target(self, v: str) -> float:
        k = self.speed_lvl.get(v, 0)
        if "speed_s" in self.ep:
            self.ep["speed_s"][k] += 1
        return self.caps[k] if k else FREE_MAX_SPEED

    def _off_tau(self, v: str) -> float:
        """T1109: the gap of an ALKS the V2V rule does not bind. For a mainline ALKS inside a section of off_gap (metres from
        the 3a start, built position) it is off_gap's tau, never below the contract's; with merge_side only on the lane next to
        the acceleration lane. Inside a junction a vehicle keeps its last value."""
        og = self.off_gap
        if not og or v in self.ramp:
            return ALKS_TAU0
        road = ls.vehicle.getRoadID(v)
        base = self._x_base().get(road)
        if base is None:
            return self.off_last.get(v, ALKS_TAU0)
        x = base + ls.vehicle.getLanePosition(v)     # not _x: that writes the position the observation keeps (V386)
        hit = any(lo <= x < hi for lo, hi in og["x"])
        if hit and og.get("merge_side"):
            hit = ls.vehicle.getLaneIndex(v) == (1 if road in ("3a", "4a") else 0)
        self.off_last[v] = max(float(og["tau"]), ALKS_TAU0) if hit else ALKS_TAU0
        return self.off_last[v]

    def _lane(self, v: str, cmd: int) -> None:
        """Asks SUMO to move one lane and stay until the next decision; SUMO's own safety checks still apply. Never into the
        acceleration lane or on the ramp."""
        road = ls.vehicle.getRoadID(v)
        if road.startswith(":") or road in ("r", "rj"):
            return
        d = 1 if cmd == LANE_LEFT else -1
        j = ls.vehicle.getLaneIndex(v) + d
        if j < 0 or j >= ls.edge.getLaneNumber(road) or (road == "3a" and j == 0):
            return
        ls.vehicle.changeLane(v, j, self.hold)
        self.ep["lane_cmds"] += 1
        self.ep["lane_rev"] += self.lane_dir.get(v, 0) == -d
        self.lane_dir[v] = d
        self.acc[v] -= W_MOVE * self.decision

    def _lane_view(self, v: str) -> list:
        """Mean speed on the lanes to the left and right; 0 where there is no lane to move to."""
        road = ls.vehicle.getRoadID(v)
        if road.startswith(":"):
            return [1.0, 1.0]
        i, n = ls.vehicle.getLaneIndex(v), ls.edge.getLaneNumber(road)
        return [min(max(ls.lane.getLastStepMeanSpeed(f"{road}_{j}"), 0.0) / fl.LIMIT, 1.0) if 0 <= j < n and not (road == "3a" and j == 0) else 0.0 for j in (i + 1, i - 1)]

    def _v2v(self) -> None:
        lv = self.ep.get("lv")
        rise = self.plant.get("tau_rise")
        for v in ls.vehicle.getIDList():
            if v not in self.alks_all:
                continue
            lead = ls.vehicle.getLeader(v, V2V_RANGE)
            cur = lead[0] if lead and lead[0] in self.alks_all else None
            on = cur is not None and self.v2v_lead.get(v) == cur and not self.v2v_down
            self.v2v_lead[v] = cur
            lev = self._hw_level(v, self.lvl.get(v, 0))
            sw = getattr(self, "hw_switch", None)     # V505 EV: a told or detected switch replaces the level (absent: unchanged)
            if sw is not None:
                lev = sw.level(v, lev, on)
            want = self.headways[lev] if on else self._off_tau(v)
            (self.on.add if on else self.on.discard)(v)
            if rise:     # an instant rise brakes hard and ends before the next 1-Hz sample (V377)
                want = min(want, round(self.v2v_cur.get(v, ALKS_TAU0) + rise, 6))
            if self.v2v_cur.get(v, ALKS_TAU0) != want:
                ls.vehicle.setTau(v, want)
                self.v2v_cur[v] = want
                self.ep["commands"] += 1
            self.ep["alks_s"] += 1
            self.ep["v2v_s"] += want != ALKS_TAU0
            if on and lv is not None:
                lv[self._zone(v) * len(self.headways) + lev] += 1

    def _net_stats(self) -> tuple:
        """The parent's counts, plus each ALKS's values this second: speed, speed around it, flow contribution (speed over its
        spacing, which pays the vehicle directly for what it adds to flow), its TTC < 3 s and hard braking, and its direct
        follower's."""
        e30 = b3 = 0
        bins, st = defaultdict(list), {}
        attr = self.reward_mode == "attr"
        comfort = bool(self.w_emerg or self.w_jerk)
        cm, prev = defaultdict(lambda: [0, 0, 0.0]), {}     # per ALKS: own emergency braking, its follower's, own jerk share
        merging, beside = [], []
        for v in ls.vehicle.getIDList():
            sp = ls.vehicle.getSpeed(v)
            a = ls.vehicle.getAcceleration(v)
            hard = a <= -HARD_BRAKE
            b3 += hard
            if comfort:
                emerg = a <= -EMERG_TIER
                prev[v] = a
                if v in self.alks_all:
                    cm[v][0] = emerg
                    cm[v][2] = min(abs(a - self.prev_acc.get(v, a)) / JERK_REF, 1.0)
            ttc = False
            spacing = FREE_SPACING
            lead = ls.vehicle.getLeader(v, 200.0)
            if lead and lead[0]:
                gap = lead[1] + ls.vehicle.getMinGap(v)
                if gap < MIN_GAP:
                    self.ep["gap25" if sp > MOVING else "stop_gap"] += 1
                dv = sp - ls.vehicle.getSpeed(lead[0])
                ttc = bool(dv > 0 and gap / dv < TTC_REWARD)
                e30 += ttc
                spacing = gap + ls.vehicle.getLength(v)
                if lead[0] in self.alks_all:
                    f = st.setdefault(lead[0], [0.0, 0.0, 0.0, 0, 0, 0, 0, 0.0, 0.0])
                    f[4] += ttc
                    f[5] += hard
                    f[7] += _lost(sp)
                    if comfort:
                        cm[lead[0]][1] += emerg
            if v in self.alks_all:
                x = st.setdefault(v, [0.0, 0.0, 0.0, 0, 0, 0, 0, 0.0, 0.0])
                x[0], x[2], x[3], x[6] = sp, (sp / spacing if spacing > 0.0 or not self.flow_floor else 0.0), ttc, hard
            if attr:
                lane = ls.vehicle.getLaneID(v)
                if lane in ACCEL_LANES:
                    merging.append((lane[:-2], ls.vehicle.getLanePosition(v), _lost(sp)))
                elif v in self.alks_all and lane[:-2] in ("3a", "4a"):
                    beside.append((lane[:-2], ls.vehicle.getLanePosition(v), v))
            bins[self._bin(v)].append(sp)
        for edge, pos, lost in merging:     # nearest mainline ALKS on the same edge, ties to the first found
            near = [(abs(p - pos), w) for e, p, w in beside if e == edge and abs(p - pos) <= ATTR_MERGE_M]
            if near:
                st[min(near, key=lambda t: t[0])[1]][8] += lost
        self.bins = {b: sum(x) / len(x) for b, x in bins.items()}
        live = set(ls.vehicle.getIDList())
        for v, x in st.items():
            if v in live:
                x[1] = self.bins[self._bin(v)]
        self.stats = st
        if comfort:
            self.prev_acc = prev
        for v, (sp, near, q, ttc, ft, fh, hard, fdel, mdel) in st.items():
            if self.reward_mode == "v3":
                self.acc[v] += (W_CAV_OWN * (min(sp / fl.LIMIT, 1.0) - 1.0) + W_CAV_NEAR * (min(near / fl.LIMIT, 1.0) - 1.0) + self.w_flow * min(q / Q_REF, 1.5)
                                - self.w_safety * (ttc + hard + 0.5 * (ft + fh)))
                if comfort:
                    em, fe, jk = cm[v]
                    self.acc[v] -= self.w_safety * (self.w_emerg * (em + 0.5 * fe) + self.w_jerk * jk)
                    if self.w_emerg:
                        self.ep["r_emerg"] = self.ep.get("r_emerg", 0.0) + em + 0.5 * fe
                        self.ep["r_safe"] = self.ep.get("r_safe", 0.0) + ttc + hard + 0.5 * (ft + fh)     # the bracket the tier sits on
                    if self.w_jerk:
                        self.ep["r_jerk"] = self.ep.get("r_jerk", 0.0) + jk
            elif attr:
                self.acc[v] += W_CAV_OWN * (min(sp / fl.LIMIT, 1.0) - 1.0) - self.w_attr * (fdel + mdel) - self.w_safety * (ttc + hard + 0.5 * (ft + fh))
            else:
                self.acc[v] -= self.w_safety * (ttc + hard + 0.5 * (ft + fh))
                self.cacc[v] += _lost(sp) + _lost(near)
        return e30, b3

    def _bin(self, v: str) -> tuple:
        return ls.vehicle.getRoadID(v), int(ls.vehicle.getLanePosition(v) // BIN_M)

    def _fresh_obs(self) -> None:
        """Without the plant key fresh_obs the first observation reads `flow_ema` before reset sets it (0 in a new environment, the
        last episode's value after that) and empty bins (F12). With it the smoothed flow starts at this episode's demand, as reset
        sets it afterwards, and the bins hold the speeds at the end of the warm-up."""
        self.flow_ema = self.q / 3600.0
        bins = defaultdict(list)
        for v in ls.vehicle.getIDList():
            bins[self._bin(v)].append(ls.vehicle.getSpeed(v))
        self.bins = {b: sum(x) / len(x) for b, x in bins.items()} # as _net_stats builds them

    def _efficiency(self, passed: int, vbar: float, n: int, b3: int, e30: int) -> float:
        """Flow, speed and vehicles in system, shared by all; flow smoothed, no excess-exposure term. V286: that term's noise
        outweighed everything else, and one vehicle barely moves it. Safety is charged per vehicle in _net_stats."""
        self._net_stats_gap()     # per-vehicle costs come from this pass; in training nothing else runs it (V294)
        shared = self._shared(passed, vbar, n)     # also smooths the flow the critic reads
        if self.reward_mode == "lagr":     # 2C: delay leaves the reward; the network's delay rate per second becomes a shared cost
            self.c_net += (self.n_sys - self.sv / fl.LIMIT) / self._ref()[2]
            return 0.0
        return shared

    def _x(self, v: str, raw: bool = False) -> float:
        """Position along the route, 0 at the 3a start; a vehicle inside a junction keeps its last value. With x_remap (merge V&V,
        VV-D7) the policy's position is the road's start on the 300-m training net plus the lane position scaled to the training
        length; raw=True gives the built position in metres."""
        e = ls.vehicle.getRoadID(v)
        if self.plant.get("fix_x") and self.cfg.geom == R2M3:
            base = self._x_base().get(e)
            if base is None:
                return (self.xlast_raw if raw else self.xlast).get(v, 0.0)
            p = ls.vehicle.getLanePosition(v)
            x = x_raw = base + p
            if self.plant.get("x_remap"):
                x = self._x_base(train=True)[e] + p * self._x_scale(e)
            self.xlast[v], self.xlast_raw[v] = x, x_raw
            return x_raw if raw else x
        base = {"1": -self.l1 - self.l2, "2": -self.l2, "3a": 0.0, "3": self.l3a, "r": -RAMP_LEN, "rj": -RAMP_LEN + RAMP_R_LEN}.get(e)
        if base is None:
            two = self.cfg.geom == R2M3     # the second merge's 4a sits between edges 3 and 4
            if e == "4":
                base = self.l3a + LEN_3 + (self.l3a if two else 0.0)
            elif e == "5":
                base = self.l3a + LEN_3 + LEN_4 + (self.l3a if two else 0.0)
            elif e == "4a":
                base = self.l3a + LEN_3
            elif e in ("r2", "rj2"):
                base = self.l3a + LEN_3 - RAMP_LEN + (RAMP_R_LEN if e == "rj2" else 0.0)
            else:
                return self.xlast.get(v, 0.0)
        x = base + ls.vehicle.getLanePosition(v)
        self.xlast[v] = x
        return x

    def _x_base(self, train: bool = False) -> dict:
        """V378: each r2m3 road's start from the 3a start, from the real lane lengths; train=True: on the 300-m training net."""
        key = "train" if train else "built"
        if key not in self.x_base:
            self.x_base[key] = road_starts(lambda e: TRAIN_LEN.get(e) if train and e in TRAIN_LEN else ls.lane.getLength(e + "_0"))
        return self.x_base[key]

    def _x_scale(self, e: str) -> float:
        return TRAIN_LEN[e] / ls.lane.getLength(e + "_0") if e in TRAIN_LEN else 1.0

    def _q_now(self) -> float:
        """The demand level now: the ramped profile's current step, else the episode's level."""
        if not self.demand_ramp:
            return self.q
        t = self.sim.t
        prof = ramp_profile(self.demand_ramp, self.warm, self.t_end)
        return next((q for a, b, q in prof if a <= t < b), prof[-1][2])

    def _sides(self, v: str, s: float) -> dict:
        """The nearest car ahead and behind on each side within GAP_NORM: gap and its speed minus own speed. In getNeighbors' mode
        bit 0 set is the right (libsumo Vehicle.cpp: dir -1) and bit 1 set the leaders."""
        out = {}
        for side, bit in (("right", 1), ("left", 0)):
            for where, lead_bit in (("behind", 0), ("ahead", 2)):
                d, w = min(((d, w) for w, d in ls.vehicle.getNeighbors(v, bit | lead_bit)), default=(None, None))
                near = w is not None and d <= GAP_NORM
                out[f"{side}_{where}_gap"] = d if near else None
                out[f"{side}_{where}_dv"] = ls.vehicle.getSpeed(w) - s if near else None
        return out

    def _slowed(self, base: dict) -> list:
        """(start, end, limit / plant limit) in built metres of each main road whose limit is now below the plant's."""
        free = self.plant.get("limit", pt.FREE_LIMIT)
        out = []
        for e in MAIN_ROADS:
            vmax = ls.lane.getMaxSpeed(f"{e}_{ls.edge.getLaneNumber(e) - 1}")
            if vmax < free - 0.01:
                out.append((base[e], base[e] + ls.lane.getLength(f"{e}_0"), vmax / free))
        return out

    def _n_rows(self, ids: list, glob: list) -> list:
        """G-B1: the actor rows of option `inputs`, in the order of INPUTS[inputs]. Positions are built metres from the 3a start, so
        x_remap does not change them; this pass writes only link_t0 and n_xlast."""
        t, base, priv = self.sim.t, self._x_base(), self.inputs == "priv"
        merges = [(a, base[a[:-2]], base[a[:-2]] + ls.lane.getLength(a)) for a in ACCEL_LANES]
        main = []
        for w in ls.vehicle.getIDList():
            e = ls.vehicle.getRoadID(w)
            if e in base and e not in RAMP_ROADS and ls.vehicle.getLaneID(w) not in ACCEL_LANES:
                main.append((base[e] + ls.vehicle.getLanePosition(w), ls.vehicle.getSpeed(w)))
        main.sort()
        xs = [m[0] for m in main]
        cum = np.concatenate([[0.0], np.cumsum([m[1] for m in main])])

        def ahead(x: float, a: float, b: float) -> float | None:
            i, j = bisect.bisect_right(xs, x + a), bisect.bisect_right(xs, x + b)
            return (cum[j] - cum[i]) / (j - i) if j > i else None

        cars = {a: [(ls.vehicle.getSpeed(w), ls.vehicle.getWaitingTime(w)) for w in ls.lane.getLastStepVehicleIDs(a)] for a in ACCEL_LANES}
        if priv:
            slowed, q_now = self._slowed(base), self._q_now()
            rs = self.plant.get("ramp_shares") or (None, None)
        top, spec, rows = len(self.headways) - 1, INPUTS[self.inputs], []
        for v in ids:
            e = ls.vehicle.getRoadID(v)
            if e in base:
                self.n_xlast[v] = base[e] + ls.vehicle.getLanePosition(v)
            x = self.n_xlast.get(v, 0.0)     # inside a junction a car keeps its last place
            s = ls.vehicle.getSpeed(v)
            lead, fol = ls.vehicle.getLeader(v, GAP_NORM), ls.vehicle.getFollower(v, GAP_NORM)
            ld = lead[0] if lead and lead[0] else None
            fw = fol[0] if fol and fol[0] else None
            l2 = ls.vehicle.getLeader(ld, GAP_NORM) if ld in self.alks_all else None     # an automated leader relays its own leader
            ld2 = l2[0] if l2 and l2[0] else None
            on = v in self.on
            if on:
                self.link_t0.setdefault(v, t)
            else:
                self.link_t0.pop(v, None)
            nxt = next((m for m in merges if m[2] > x), None)
            acc = cars[nxt[0]] if nxt else []
            raw = {"speed": s, "accel": ls.vehicle.getAcceleration(v), "gap_cmd": self.lvl.get(v, 0) / top,
                   "gap_applied": self.v2v_cur.get(v, ALKS_TAU0), "since_move": t - self.moved[v] if v in self.moved else None,
                   "link": float(on), "link_age": t - self.link_t0[v] if on else None, "lane": ls.vehicle.getLaneIndex(v),
                   "on_ramp": float(e in RAMP_ROADS or (v in self.ramp and ls.vehicle.getLaneID(v) in ACCEL_LANES)),
                   "lead_gap": max(lead[1], 0.0) if ld else None, "lead_tgap": max(lead[1], 0.0) / max(s, 0.1) if ld else None,
                   "lead_closing": s - ls.vehicle.getSpeed(ld) if ld else None, "lead_alks": float(ld in self.alks_all),
                   "lead2_relayed": float(ld2 is not None), "lead2_speed": ls.vehicle.getSpeed(ld2) if ld2 else None,
                   "fol_gap": max(fol[1], 0.0) if fw else None, "fol_closing": ls.vehicle.getSpeed(fw) - s if fw else None,
                   "fol_alks": float(fw in self.alks_all), **self._sides(v, s),
                   "merge_to_start": nxt[1] - x if nxt else None, "merge_to_end": nxt[2] - x if nxt else None,
                   "merge_len": nxt[2] - nxt[1] if nxt else None, "v_200": ahead(x, 0.0, 200.0), "v_400": ahead(x, 200.0, 400.0),
                   "v_800": ahead(x, 400.0, 800.0), "accel_n": len(acc), "accel_v": sum(c[0] for c in acc) / len(acc) if acc else None}
            if priv:
                stand = [wt for sp, wt in acc if sp < STAND_V]
                sl = next((z for z in slowed if z[1] > x), None)
                raw |= {"stand_n": len(stand), "stand_wait": max(stand, default=0.0), "share": self.share, "q": q_now,
                        "ramp1": rs[0], "ramp2": rs[1],
                        "slow_dist": max(sl[0] - x, 0.0) if sl else None, "slow_ratio": sl[2] if sl else None,
                        **{f"g{i}": g for i, g in enumerate(glob)}}
            rows.append(scale_inputs(raw, spec))
        return rows

    def _obs(self) -> tuple:
        self.l3a = ls.lane.getLength("3a_0")
        x_top = 3.3 if self.plant.get("fix_x") else 3.0
        sp, cnt = [0.0] * N_ZONES, [0] * N_ZONES
        ids = []
        for v in ls.vehicle.getIDList():
            z = self._zone(v)
            sp[z] += ls.vehicle.getSpeed(v)
            cnt[z] += 1
            if v in self.alks_all:
                ids.append(v)
        vz = [min(sp[z] / cnt[z] / fl.LIMIT, 1.0) if cnt[z] else 1.0 for z in range(N_ZONES)]
        accel = ("3a_0", "4a_0") if self.cfg.geom == R2M3 else ("3a_0",)
        n3a = sum(ls.lane.getLastStepVehicleNumber(x) for x in accel)
        ramp = sorted((self._x(v, raw=True), v) for x in accel for v in ls.lane.getLastStepVehicleIDs(x))     # "near" stays in metres
        rows, states = [], []
        for v in ids:
            x = self._x(v)
            xr = self.xlast_raw.get(v, x)
            s = ls.vehicle.getSpeed(v)
            lead = ls.vehicle.getLeader(v, GAP_NORM)
            fol = ls.vehicle.getFollower(v, GAP_NORM)
            has_lead, has_fol = lead and lead[0], fol and fol[0]
            on_ramp = ls.vehicle.getRoadID(v) in ("r", "rj", "r2", "rj2") or (v in self.ramp and ls.vehicle.getLaneID(v) in accel)
            others = [r for r, w in ramp if w != v]     # V389: a merging vehicle was its own nearest, so it always read 0
            near = min(others, key=lambda r: abs(r - xr)) - xr if others else GAP_NORM
            if self.clock:
                road = ls.vehicle.getRoadID(v)
                if not road.startswith(":"):     # inside a junction a car keeps its last place, else each crossing is an event
                    to_end = ls.lane.getLength(ls.vehicle.getLaneID(v)) - ls.vehicle.getLanePosition(v)
                    self.place_last[v] = ec.place(road, to_end, self.clock.approach_m, tuple(a[:-2] for a in accel))
                states.append(self.clock.state(v in self.on, lead[0] if has_lead else None, s - ls.vehicle.getSpeed(lead[0]) if has_lead else 0.0,
                                               max(lead[1], 0.0) / max(s, 0.1) if has_lead else 0.0, self.place_last.get(v, ec.FAR)))
            if self.inputs:     # its rows come after glob; _x above still ran, so xlast is as without the option
                continue
            rows.append([np.clip(x / 1000.0, -3.5, x_top), np.clip(x / 300.0, -1.0, 1.0), float(on_ramp), ls.vehicle.getLaneIndex(v) / 3.0,
                         s / fl.LIMIT,
                         min(max(lead[1], 0.0) / GAP_NORM, 1.0) if has_lead else 1.0,
                         np.clip((s - ls.vehicle.getSpeed(lead[0])) / 10.0, -1.0, 1.0) if has_lead else 0.0,
                         float(bool(has_lead) and lead[0] in self.alks_all),
                         min(max(fol[1], 0.0) / GAP_NORM, 1.0) if has_fol else 1.0,
                         np.clip((ls.vehicle.getSpeed(fol[0]) - s) / 10.0, -1.0, 1.0) if has_fol else 0.0,
                         self.lvl.get(v, 0) / (len(self.headways) - 1),
                         min(max(self.hold - (self.sim.t - self.moved.get(v, -1e9)), 0.0) / self.hold, 1.0),
                         min(self.bins.get(self._bin(v), fl.LIMIT) / fl.LIMIT, 1.0),
                         vz[ZONE_MERGE], np.clip(near / GAP_NORM, -1.0, 1.0), min(n3a / 40.0, 1.0)])
            if self.lane_action:
                rows[-1] += self._lane_view(v)
            if self.speed_action:
                rows[-1].append(self.speed_lvl.get(v, 0) / (len(SPEED_CAPS) - 1))
        self.ids = ids
        t = self.sim.t
        if self.clock:
            due = np.array([self.clock.due(v, t, st) for v, st in zip(ids, states)], dtype=bool)
            self.clock.keep(set(ids))
            self.due_now = {v for v, d in zip(ids, due) if d}
        else:
            due = np.array([t - self.asked.get(v, -1e9) >= self.hold - 1e-9 for v in ids], dtype=bool)
        for v, d in zip(ids, due):
            if d:
                self.asked[v] = t
        glob = vz + [min(c / ZONE_NORM, 1.0) for c in cnt] + [min(n3a / 40.0, 1.0),
                                                              min(len(ls.simulation.getPendingVehicles()) / 500.0, 1.0),
                                                              min(self.sim.t / self.t_end, 1.0),
                                                              getattr(self, "flow_ema", 0.0) / (self.q / 3600.0) / 1.5]
        if self.inputs:
            rows = self._n_rows(ids, glob)
        if not self.base_rule:
            return ids, np.array(rows, dtype=np.float32).reshape(-1, self.n_local), np.array(glob, dtype=np.float32), due
        lo = np.array(rows, dtype=np.float32).reshape(-1, CAV_LOCAL)     # the rule reads exactly what its own arm reads
        self.base_lvl = self.rule((ids, lo))
        top = len(self.headways) - 1
        lo = np.hstack([lo, np.array([[self.base_lvl[v] / top] for v in ids], dtype=np.float32).reshape(-1, 1)])
        return ids, lo, np.array(glob, dtype=np.float32), due

    def step(self, action: dict):
        if self.q_follow:     # v5b6 G-B2: the reference, the flow term and the critic read the profile's level of this step
            self.q = self._q_now()
        before = self.ids
        if self.base_rule:
            action = self._residual(action)
        self.acc, self.cacc, self.c_net = defaultdict(float), defaultdict(float), 0.0
        o, g, term, trunc, info = super().step(action)
        secs = self.decision
        if self.reward_mode == "lagr":
            info["cost"] = {v: (self.c_net + self.cacc[v]) / secs for v in before}
        return o, {v: g + self.acc[v] / secs for v in before}, term, trunc, info


class CavRule:
    """Non-learning opponent for CavEnv: a fixed level per zone, read from the policy's own observation (position, on-ramp
    flag), so each vehicle moves toward its zone's level at the allowed rate."""

    def __init__(self, levels: tuple, lane: int = 0, speed: int = 0):
        self.levels, self.lane, self.speed = np.array(levels, int), lane, speed

    def __call__(self, o: tuple) -> dict:
        ids, lo = o[:2]
        x = lo[:, 0] * 1000.0
        ramp = (lo[:, 2] > 0.5) & (x < 0.0)
        up = (x < -bm.MA_EDGE2_TAIL) | ramp
        z = np.where(up, ZONE_UP, np.where(x < RAMP_ZONE_END, ZONE_MERGE, ZONE_DOWN))
        a = self.levels[z] + len(HEADWAYS_S) * self.speed
        if self.lane:     # mainline ALKS leave the merge side first: 1 lane 0 anywhere upstream, 2 lanes 0-1 in the last LANE_RULE_M
            lane = np.rint(lo[:, 3] * 3.0)
            move = (x < 0.0) & (lo[:, 2] < 0.5) & ((lane == 0) if self.lane == 1 else ((lane <= 1) & (x > -LANE_RULE_M)))
            a = a + len(HEADWAYS_S) * LANE_LEFT * (move & o[3])
        return dict(zip(ids, a.tolist()))


class LocalRule:
    """V348: non-learning opponent under disturbances. A vehicle wants 0.8 s unless the mean speed in the next `r` m, from the
    roadside's 200-m bins, is below `th` m/s; then `level`. It knows nothing about an event in advance."""
    NEXT = {"1": "2", "2": "3a", "3a": "3", "3": "4", "4": "5", "5": None, "r": "rj", "rj": "3a"}
    N_BINS = {"1": 15, "2": 3, "3a": 2, "3": 6, "4": 5, "5": 3, "r": 2, "rj": 1}

    def __init__(self, env, r: float, th: float, level: int = 1, free: int = 3):
        self.env, self.k, self.th, self.level, self.free = env, int(r // BIN_M), th, level, free
        self.next = dict(self.NEXT)
        self.n_bins = dict(self.N_BINS)
        if env.plant.get("geom") == R2M3:     # the second merge sits between edges 3 and 4
            self.next |= {"3": "4a", "4a": "4", "r2": "rj2", "rj2": "4a"}
            self.n_bins |= {"4a": 2, "r2": 2, "rj2": 1}

    def _bins_from_net(self) -> None:
        """Merge V&V (V532): bins per road from the built lane-0 lengths; equal to N_BINS on the 300-m net."""
        if not getattr(self, "_net_bins", False):
            self.n_bins = {e: int(np.ceil(ls.lane.getLength(e + "_0") / BIN_M - 1e-9)) for e in self.n_bins}
            self._net_bins = True

    def _ahead(self, v: str) -> float | None:
        self._bins_from_net()
        road, i = self.env._bin(v)
        if road not in self.n_bins:
            return None
        seen = []
        for _ in range(self.k):
            i += 1
            if i >= self.n_bins[road]:
                road, i = self.next[road], 0
                if road is None:
                    break
            s = self.env.bins.get((road, i))
            if s is not None:
                seen.append(s)
        return sum(seen) / len(seen) if seen else None

    def __call__(self, o: tuple) -> dict:
        out = {}
        for v in o[0]:
            s = self._ahead(v)
            out[v] = self.level if s is not None and s < self.th else self.free
        return out


class ZonePattern:
    """V354, r2m3: a fixed level per zone along the road: up, merge 1, between, merge 2, down. Ramp vehicles count as their merge."""
    X = {"1": 0.0, "2": 3000.0, "3a": 3498.3, "3": 3793.02, "4a": 4989.02, "4": 5283.74, "5": 6283.74}
    EDGES = (3398.3, 4093.02, 4889.02, 5583.74)
    X_FIX = {**X, "4a": 4987.32, "4": 5282.04, "5": 6278.04}     # V378: r2m3's real lengths
    EDGES_FIX = (3398.3, 4093.02, 4887.32, 5582.04)

    def __init__(self, levels: tuple, fix: bool = False, remap: bool = False):
        self.levels, self.last, self.remap = list(levels), {}, remap
        if fix:
            self.X, self.EDGES = self.X_FIX, self.EDGES_FIX

    def _zone(self, v: str) -> int:
        road = ls.vehicle.getRoadID(v)
        if road in ("r", "rj"):
            return 1
        if road in ("r2", "rj2"):
            return 3
        if road not in self.X:
            return self.last.get(v, 0)
        p = ls.vehicle.getLanePosition(v)
        if self.remap and road in TRAIN_LEN: # T1112: a longer acceleration lane keeps its zone to its end
            p *= TRAIN_LEN[road] / ls.lane.getLength(road + "_0")
        x = self.X[road] + p
        return sum(x >= e for e in self.EDGES)

    def __call__(self, o: tuple) -> dict:
        out = {}
        for v in o[0]:
            self.last[v] = self._zone(v)
            out[v] = self.levels[self.last[v]]
        return out


class AdaptiveOn4a(LocalRule):
    """V378: the local rule, plus a fixed longer headway on road 4a; inside a junction a vehicle keeps its last road's choice."""

    def __init__(self, env, r: float, th: float, level: int, road_level: int):
        super().__init__(env, r, th, level)
        self.road_level, self.on_4a = road_level, {}

    def __call__(self, o: tuple) -> dict:
        out = super().__call__(o)
        for v in o[0]:
            road = ls.vehicle.getRoadID(v)
            if not road.startswith(":"):
                self.on_4a[v] = road == "4a"
            if self.on_4a.get(v):
                out[v] = self.road_level
        return out


class OwnState:
    """V378: 0.8 s, or a longer headway when past x_min and below th m/s, optionally only with a crowded accelerating lane. It
    reads the policy's own observation: position, own speed, accelerating-lane count."""

    def __init__(self, level: int, th: float, x_min: float = 500.0, crowd: int = 0, free: int = 3):
        self.level, self.th, self.x_min, self.crowd, self.free = level, th, x_min, crowd, free

    def __call__(self, o: tuple) -> dict:
        ids, lo = o[:2]
        hit = (lo[:, 0] * 1000.0 >= self.x_min) & (lo[:, 4] * fl.LIMIT < self.th) & (lo[:, 15] * 40.0 >= self.crowd)
        return dict(zip(ids, np.where(hit, self.level, self.free).tolist()))


class ApproachRule:
    """v5b6 gate G1: a longer gap while closing fast on the leader, else the base gap. It reads the policy's own observation
    (closing speed, own level) and answers in levels, or in moves for an environment with move_action."""

    def __init__(self, th: float, long: int = 1, base: int = 3, move: bool = False):
        self.th, self.long, self.base, self.move = th, long, base, move

    def __call__(self, o: tuple) -> dict:
        ids, lo = o[:2]
        want = np.where(lo[:, 6] * 10.0 >= self.th, self.long, self.base)
        if self.move:
            want = 1 + np.sign(want - np.rint(lo[:, 10] * (len(HEADWAYS_S) - 1))).astype(int)
        return dict(zip(ids, want.tolist()))


class RoadLevels:
    """V360: a fixed level per road, `default` elsewhere; inside a junction a vehicle keeps its last level."""

    def __init__(self, levels: dict, default: int = 3):
        self.levels, self.default, self.last = levels, default, {}

    def __call__(self, o: tuple) -> dict:
        out = {}
        for v in o[0]:
            road = ls.vehicle.getRoadID(v)
            if not road.startswith(":"):
                self.last[v] = self.levels.get(road, self.default)
            out[v] = self.last.get(v, self.default)
        return out


ZONE_EDGES_3E = (-100.0, 594.72, 1389.02, 2083.74)     # metres from the start of 3a: up, merge 1, between, merge 2, down (3E, V441)


def zone_of_3e(x, on_ramp) -> np.ndarray:
    """3E's zone index from the observation's position (m) and ramp flag. A ramp vehicle belongs to its merge, as in ZonePattern."""
    x, ramp = np.asarray(x, float), np.asarray(on_ramp) > 0.5
    z = np.searchsorted(ZONE_EDGES_3E, x, side="right")
    return np.where(ramp & (x < ZONE_EDGES_3E[1]), 1, np.where(ramp & (x < ZONE_EDGES_3E[2]), 3, z))


class ZoneOwnState:
    """3E (round 2): OwnState with one (th, crowd, level, free) set per zone, moved unchanged from cma2.py at d2d0d04. It reads the same
    observation columns as OwnState."""

    def __init__(self, zones: list):
        self.th, self.crowd = (np.array([z[k] for z in zones], float) for k in ("th", "crowd"))
        self.level, self.free = (np.array([z[k] for z in zones], int) for k in ("level", "free"))

    def __call__(self, o: tuple) -> dict:
        ids, lo = o[:2]
        z = zone_of_3e(lo[:, 0] * 1000.0, lo[:, 2])
        hit = (lo[:, 4] * (100.0 / 3.6) < self.th[z]) & (lo[:, 15] * 40.0 >= self.crowd[z])
        return dict(zip(ids, np.where(hit, self.level[z], self.free[z]).tolist()))


class CapAhead:
    """T1109: the base rule's level, plus a speed cap for a mainline ALKS inside [x[0], x[1]) m from the 3a start while the mean
    speed in the next `r` m, from the roadside's 200-m bins, is below `th` m/s. Needs the speed action."""

    def __init__(self, env, base, x: tuple, r: float, th: float, cap: int = 1):
        self.base, self.x, self.th, self.cap = base, tuple(x), th, cap
        self.look = LocalRule(env, r, th)

    def __call__(self, o: tuple) -> dict:
        out = self.base(o)
        ids, lo = o[:2]
        n = len(HEADWAYS_S)
        for v, x, ramp in zip(ids, lo[:, 0] * 1000.0, lo[:, 2]):
            if ramp < 0.5 and self.x[0] <= x < self.x[1]:
                s = self.look._ahead(v)
                if s is not None and s < self.th:
                    out[v] = out[v] + n * self.cap
        return out


class KeepLeft:
    """T1109: the base rule's level, plus one lane to the left for a mainline ALKS on lane `lane` inside [x[0], x[1]) m from the
    3a start, asked at the vehicle's own decision. Needs the lane action."""

    def __init__(self, base, x: tuple, lane: int = 0):
        self.base, self.x, self.lane = base, tuple(x), lane

    def __call__(self, o: tuple) -> dict:
        out = self.base(o)
        ids, lo = o[:2]
        x = lo[:, 0] * 1000.0
        move = (lo[:, 2] < 0.5) & (x >= self.x[0]) & (x < self.x[1]) & (np.rint(lo[:, 3] * 3.0) == self.lane) & o[3]
        n = len(HEADWAYS_S)
        return {v: out[v] + n * LANE_LEFT * int(m) for v, m in zip(ids, move)}
