"""T1116: what each SUMO collision was. Reads only; it calls no method of the environment (V386: a trace that called one changed
the run). One record per new (collider, victim) pair, as the plant counts them, with both vehicles' last seconds."""
from collections import deque

KEEP = 80     # steps of history per vehicle
HIST = ("t", "road", "lane", "pos", "v", "a", "tau")
AGE_NONE = 999.0


class CollisionTrace:
    def __init__(self, ls, env):
        self.ls, self.env = ls, env
        self.rows, self.contact = [], set()
        self.hist = {}
        self.lc_t = {}     # time of each vehicle's last lane change on one road
        self.trucks = None

    def _kind(self, v: str) -> str:
        if self.trucks is None:
            self.trucks = {x.vid for x in self.env.dem.veh if x.cls == "truck" or x.truck_body}
        return ("alks" if v in self.env.alks_all else "hdv") + ("_truck" if v in self.trucks else "_car")

    def _side(self, v: str, t: float) -> dict:
        env, ls = self.env, self.ls
        here = v in ls.vehicle.getIDList()
        return {"id": v, "kind": self._kind(v), "length": round(ls.vehicle.getLength(v), 3) if here else None, "min_gap": round(ls.vehicle.getMinGap(v), 3) if here else None, "lc_age": round(t - self.lc_t[v], 2) if v in self.lc_t else AGE_NONE, "level": getattr(env, "lvl", {}).get(v),
                "bound": v in getattr(env, "on", ()), "v2v": v in getattr(env, "v2v_on", ()), "hist": [list(h) for h in self.hist.get(v, ())]}

    def step(self, t: float, period) -> None:
        """period: a function of time, called only when a collision is recorded."""
        ls = self.ls
        for v in ls.simulation.getArrivedIDList():
            self.hist.pop(v, None)
        for v in ls.vehicle.getIDList():
            road, lane = ls.vehicle.getRoadID(v), ls.vehicle.getLaneIndex(v)
            h = self.hist.get(v)
            if h is None:
                h = self.hist[v] = deque(maxlen=KEEP)
            elif h[-1][1] == road and h[-1][2] != lane:
                self.lc_t[v] = t
            h.append((round(t, 2), road, lane, round(ls.vehicle.getLanePosition(v), 2), round(ls.vehicle.getSpeed(v), 3),
                      round(ls.vehicle.getAcceleration(v), 3), round(ls.vehicle.getTau(v), 3)))
        pairs = {(c.collider, c.victim): c for c in ls.simulation.getCollisions()}
        for k in sorted(pairs.keys() - self.contact):
            c = pairs[k]
            self.rows.append({"t": round(t, 2), "period": period(t), "type": c.type, "lane": c.lane, "pos": round(c.pos, 2), "lane_len": round(ls.lane.getLength(c.lane), 2),
                              "collider_speed": round(c.colliderSpeed, 3), "victim_speed": round(c.victimSpeed, 3), "collider_vtype": c.colliderType,
                              "victim_vtype": c.victimType, "collider": self._side(c.collider, t), "victim": self._side(c.victim, t)})
        self.contact = set(pairs)
