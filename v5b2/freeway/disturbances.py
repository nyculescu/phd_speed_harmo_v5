"""V341: perturbations X on the frozen plant, for the phase 2 wave check. Applied inside the window only, so a run with X
and its pair without X are identical until the first event. Kinds:
brake: every `period` s a human car near the middle of edge 4 slows to `target_kmh` (or `factor` x its speed), holds, then resumes.
truck: every `period` s a truck entering edge 1 is capped at `cap_kmh` for the rest of its trip.
burst: ramp departures are grouped on a `cycle` s grid, as behind an upstream signal.
slowdown: edge 4's limit drops to `limit_kmh` for `dur` s at `times`.
outage: V2V is lost for `dur` s at `times`, so every ALKS reverts to the contract's headway.
A slowdown with `oracle` {d, cap_kmh} also caps every ALKS within d m upstream of edge 4, from d / ORACLE_SPEED s before the
event until it ends (V343): the upper bound of what a controller that knows the event in advance can do with a speed cap.
With `hw_oracle` {d, level, after} every ALKS from d m upstream of edge 4 to its end uses at most that headway level, from
d / ORACLE_SPEED s before the event until `after` s past its end (V346). `taper` lowers the limit gradually, because vehicles
already on the edge must obey a new limit at once (V345).
Kind slowdown_draw (V505 EV-A): a slowdown on `edge` to `limit_kmh` whose onset and duration are drawn uniformly from the ranges
`onset` and `dur` with default_rng(seed + `salt`), then run as a slowdown.
Kind random: for training (V358), each episode draws no perturbation (one third) or a tapered slowdown on edge 3, 4 or 5, from
the episode's seed, so the draw repeats. `edge` selects a slowdown's edge, 4 by default.
Plan B (planb.md §4.2) adds two kinds that act only on the demand list, before the route file is written:
surge: the demand follows `profile` [[t0, t1, veh/h], ...] instead of the constant level; the run equals the constant one until
the first segment ends, because the arrival stream restarts at each segment edge and vehicles are drawn by index.
truck_fixed: for k = 0 .. n-1, the first main-route truck on departure lane `lane`, not already chosen, departing at or after
first + k * spacing, gets its maximum speed capped at `cap_kmh` for the whole trip; every arm meets the same trucks.
Positions: the oracle constants below place edge 4 as on m32 with 300-m acceleration lanes, and BRAKE_POS is the middle of a
1,000-m edge 4. A spec's `geometry` "fixed" (the default) keeps them on every plant; "built" reads the network the run uses and
refuses what neither the constants nor the plant key x_built can place there.
"""
from __future__ import annotations

import json
import math

import libsumo as ls
import numpy as np

from v5b2.freeway import vehicles as fl

BRAKE_EDGE, BRAKE_LANE, BRAKE_POS, BRAKE_RANGE = "4", 1, 500.0, 200.0
DECEL = 4.0
TRUCK_ENTRY_M = 600.0
SLOW_EDGE = "4"
FREE_LIMIT = 100.0 / 3.6
EDGE4_LEN = 1000.0
EDGE4_X = 4989.02
ORACLE_SPEED = 25.0
GEOMETRY = ("fixed", "built")


def built_lanes(cfg) -> dict:
    """Lane lengths of the network cfg runs on, from its build's spec.json (the build is cached, so this reads a file)."""
    return json.loads((fl.build_net(cfg) / "spec.json").read_text())["lane_lengths"]


def edge4_start(lanes: dict, geom: str) -> float:
    """Edge 4's start in the frame of EDGE4_X and environments.ROAD_X: lane-0 lengths along the main route, junctions left out."""
    x = 0.0
    for e in fl.routes(geom)["main"][0].split():
        if e == "4":
            return x
        x += lanes[f"{e}_0"]
    raise ValueError(f"the main route of {geom} has no edge 4")


def event_period(spec: dict | None, t: float) -> str:
    """The period label of time t under a perturbation: slowdown as evaluate.run_one's period(); surge before, during and after the
    profile's middle segments; truck_fixed before and after the first slot; every other kind "rest"."""
    if spec is None:
        return "rest"
    k = spec["kind"]
    if k == "slowdown":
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
    if k == "surge":
        prof = spec["profile"]
        return "before" if t < prof[1][0] else "surge" if t < prof[-1][0] else "post"
    if k == "truck_fixed":
        return "before" if t < spec["first"] else "trucks"
    return "rest"


def draw_slowdown(spec: dict, seed: int) -> dict:
    """V505 EV-A: a slowdown whose onset and duration are drawn from the seed, so every arm on a seed meets the same event and
    period splits see the drawn times."""
    r = np.random.default_rng(seed + spec["salt"])
    t0, dur = float(r.uniform(*spec["onset"])), float(r.uniform(*spec["dur"]))
    return {"kind": "slowdown", "edge": spec["edge"], "limit_kmh": spec["limit_kmh"], "dur": dur, "times": [t0], "taper": spec.get("taper", 0.0)}


def random_slowdown(seed: int) -> dict:
    """Training's random slowdown of a seed: none in one run of three, else one slowdown on edge 3, 4 or 5."""
    r = np.random.default_rng(seed + 910_000)
    if r.random() < 1.0 / 3.0:
        return {"kind": "none"}
    return {"kind": "slowdown", "edge": str(r.choice(("3", "4", "5"))), "limit_kmh": float(r.uniform(25.0, 60.0)), "dur": float(r.uniform(60.0, 180.0)), "times": [float(r.uniform(400.0, 1200.0))], "taper": 20.0}


class Perturb:
    def __init__(self, env, spec: dict, seed: int = 0):
        drawn = None
        geometry = spec.get("geometry", "fixed")
        if geometry not in GEOMETRY:
            raise ValueError(f"perturbation geometry {geometry!r}: expected one of {GEOMETRY}")
        if spec["kind"] == "random":
            spec = random_slowdown(seed)
        elif spec["kind"] == "slowdown_draw":
            spec, drawn = draw_slowdown(spec, seed), spec
        self.env, self.s, self.kind, self.seed = env, spec, spec["kind"], seed
        self.next_t = spec.get("first", env.warm)
        self.active = None
        self.slow_on = False
        self.log = [("drawn", spec["times"][0], spec["dur"])] if drawn else []
        self.oracle_now = self.hw_now = None
        self.slow_v = env.plant.get("limit", FREE_LIMIT)
        self.brake_pos, self.edge4_len = BRAKE_POS, EDGE4_LEN
        if geometry == "built":
            self._built(built_lanes(env.cfg), env.cfg.geom)

    def _built(self, lanes: dict, geom: str) -> None:
        """The brake sits at the middle of its built lane. The truck window needs edge 1 at least that long. The hw_oracle window
        ends with the built edge 4. The environment places the capped vehicles: from the built lanes with the plant key x_built,
        else by environments.ROAD_X, which fits only where edge 4 is where EDGE4_X says."""
        if self.kind == "brake":
            self.brake_pos = lanes[f"{BRAKE_EDGE}_{BRAKE_LANE}"] / 2.0
        if self.kind == "truck" and lanes["1_0"] < TRUCK_ENTRY_M:
            raise ValueError(f"truck: edge 1 is {lanes['1_0']:.2f} m, shorter than the {TRUCK_ENTRY_M:g}-m entry window")
        if self.s.get("oracle") or self.s.get("hw_oracle"):
            x4, self.edge4_len = edge4_start(lanes, geom), lanes["4_0"]
            if not self.env.plant.get("x_built") and (abs(x4 - EDGE4_X) > 0.01 or abs(self.edge4_len - EDGE4_LEN) > 0.01):
                raise ValueError(f"oracle caps on {geom}: edge 4 is built at {x4:.2f} m, {self.edge4_len:.2f} m long, but "
                                 f"environments.ROAD_X places it at {EDGE4_X} m, {EDGE4_LEN:g} m long; set the plant key x_built")

    def demand(self) -> None:
        if self.kind == "surge":
            self._demand_surge()
            return
        if self.kind == "truck_fixed":
            self._demand_truck_fixed()
            return
        if self.kind != "burst":
            return
        d, cycle = self.env.dem, self.s["cycle"]
        for v, r in zip(d.veh, d.route_of):
            if r.startswith("ramp") and v.depart >= self.env.warm:
                v.depart = math.ceil(v.depart / cycle) * cycle
        order = sorted(range(len(d.veh)), key=lambda i: d.veh[i].depart)
        d.veh[:], d.route_of[:] = [d.veh[i] for i in order], [d.route_of[i] for i in order]

    def _demand_surge(self) -> None:     # not _surge: step() dispatches to _<kind>
        prof = [tuple(float(x) for x in seg) for seg in self.s["profile"]]
        if prof[0][0] != 0.0 or abs(prof[-1][1] - self.env.t_end) > 1e-9 or any(a[1] != b[0] for a, b in zip(prof, prof[1:])):
            raise ValueError(f"surge profile must cover 0 to {self.env.t_end} s without gaps: {prof}")
        self.env.dem = fl.FleetDemand(self.seed, prof, self.env.cfg)
        self.log.append(("profile", [list(x) for x in prof]))

    def _demand_truck_fixed(self) -> None:
        d, s = self.env.dem, self.s
        route, lane, cap = s.get("route", "main"), s.get("lane", 0), s["cap_kmh"] / 3.6
        chosen = set()
        for k in range(s["n"]):
            t_k = s["first"] + k * s["spacing"]
            v = next((v for v, r in zip(d.veh, d.route_of) if v.cls == "truck" and r == route and v.lane == lane
                      and v.depart >= t_k and v.vid not in chosen), None)
            if v is None:
                raise ValueError(f"truck_fixed: no truck left for slot {k} (seed {self.seed})")
            v.max_speed = cap
            chosen.add(v.vid)
            self.log.append((k, v.vid, v.depart))

    def step(self, t: float) -> None:
        o = self.s.get("oracle")
        if o:
            lead = o["d"] / ORACLE_SPEED
            on = any(t0 - lead <= t < t0 + self.s["dur"] for t0 in self.s["times"])
            self.oracle_now = (EDGE4_X - o["d"], o["cap_kmh"] / 3.6) if on else None
        h = self.s.get("hw_oracle")
        if h:
            lead = h["d"] / ORACLE_SPEED
            on = any(t0 - lead <= t < t0 + self.s["dur"] + h["after"] for t0 in self.s["times"])
            self.hw_now = (EDGE4_X - h["d"], EDGE4_X + self.edge4_len, h["level"]) if on else None
        getattr(self, "_" + self.kind, lambda _: None)(t)

    def tick(self, t: float) -> None:
        """V378: a slowdown's limit moves every step, so that the taper has no 1-s stairs."""
        if self.kind == "slowdown":
            self._slowdown(t)

    def _brake(self, t: float) -> None:
        if self.active:
            v, target, t_hold, t_end, phase = self.active
            if v not in ls.vehicle.getIDList():
                self.active = None
            elif phase == 0 and t >= t_hold:
                ls.vehicle.setSpeed(v, target)
                self.active = (v, target, t_hold, t_end, 1)
            elif phase == 1 and t >= t_end:
                ls.vehicle.setSpeed(v, -1)
                self.active = None
            return
        if t < self.next_t:
            return
        near = [v for v in ls.lane.getLastStepVehicleIDs(f"{BRAKE_EDGE}_{BRAKE_LANE}")
                if v not in self.env.alks_all and ls.vehicle.getVehicleClass(v) != "trailer" and abs(ls.vehicle.getLanePosition(v) - self.brake_pos) < BRAKE_RANGE]
        if not near:
            return
        v = min(near, key=lambda x: abs(ls.vehicle.getLanePosition(x) - self.brake_pos))
        s = ls.vehicle.getSpeed(v)
        target = min(s, self.s["target_kmh"] / 3.6) if "target_kmh" in self.s else self.s["factor"] * s
        down = max((s - target) / DECEL, 0.1)
        ls.vehicle.slowDown(v, target, down)
        self.active = (v, target, t + down, t + down + self.s["hold"], 0)
        self.log.append((round(t), v, round(s, 1), round(target, 1)))
        self.next_t += self.s["period"]

    def _truck(self, t: float) -> None:
        if t < self.next_t:
            return
        for v in ls.edge.getLastStepVehicleIDs("1"):
            if ls.vehicle.getVehicleClass(v) == "trailer" and ls.vehicle.getLanePosition(v) < TRUCK_ENTRY_M:
                ls.vehicle.setMaxSpeed(v, self.s["cap_kmh"] / 3.6)
                self.log.append((round(t), v))
                self.next_t += self.s["period"]
                return

    def _slowdown(self, t: float) -> None:
        free, lim, taper = self.env.plant.get("limit", FREE_LIMIT), self.s["limit_kmh"] / 3.6, self.s.get("taper", 0.0)
        v = free
        for t0 in self.s["times"]:
            if t0 <= t < t0 + self.s["dur"]:
                v = free + (lim - free) * (t - t0) / taper if t < t0 + taper else lim
        if v != self.slow_v:
            ls.edge.setMaxSpeed(self.s.get("edge", SLOW_EDGE), v)
            self.slow_v = v
        on = v != free
        if on != self.slow_on:
            self.slow_on = on
            self.log.append((round(t), on))

    def _outage(self, t: float) -> None:
        on = any(t0 <= t < t0 + self.s["dur"] for t0 in self.s["times"])
        if on != self.env.v2v_down:
            self.log.append((round(t), on))
        self.env.v2v_down = on


class Multi:
    """T1116: several perturbations in one run, e.g. training's slowdown and a stress beside it. The plant reads the kind, the
    spec and the oracle fields of the first part only, so the period labels stay the first part's."""

    def __init__(self, env, spec: dict, seed: int = 0):
        self.parts = [Perturb(env, s, seed) for s in spec["parts"]]
        if sum(p.kind == "slowdown" for p in self.parts) > 1:
            raise ValueError("two slowdowns would write the same speed limit")
        first = self.parts[0]
        self.env, self.s, self.kind, self.seed = env, first.s, first.kind, seed

    oracle_now = property(lambda self: self.parts[0].oracle_now)
    hw_now = property(lambda self: self.parts[0].hw_now)
    log = property(lambda self: [[p.kind, p.log] for p in self.parts])

    def demand(self) -> None:
        for p in self.parts:
            p.demand()

    def step(self, t: float) -> None:
        for p in self.parts:
            p.step(t)

    def tick(self, t: float) -> None:
        for p in self.parts:
            p.tick(t)
