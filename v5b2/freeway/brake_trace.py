"""T1111: context of every step on which an ALKS brakes harder than the service limit. Reads only; it calls no method of the
environment (V386: a trace that called one changed the run).
One record per over-limit step, as a list in FIELDS order. Ages are seconds since the event, AGE_NONE if it never happened."""

FIELDS = ("t", "veh", "a", "v", "road", "lane", "to_end", "tau", "tau_rise_age", "tau_rise_from", "tau_fall_age", "bound", "unbound_age",
          "bound_age", "level", "lead", "lead_cls", "gap", "lead_v", "lead_a", "lead_since", "lead_lc_age", "own_lc_age", "cap_drop_age",
          "over_allowed", "period")
AGE_NONE = 999.0
LEAD_RANGE = 200.0


class OverTrace:
    def __init__(self, ls, env, over: float):
        self.ls, self.env, self.over = ls, env, over
        self.rows = []
        self.where = {}     # every vehicle: (road, lane index) at the last step
        self.lc_t = {}     # every vehicle: time of its last lane change on one road
        self.tau, self.tau_rise, self.tau_fall = {}, {}, {}
        self.lead, self.lead_t = {}, {}
        self.was_on, self.unbound_t, self.bound_t = {}, {}, {}
        self.cap, self.cap_t = {}, {}

    def _age(self, t: float, x) -> float:
        return AGE_NONE if x is None else round(t - x, 2)

    def step(self, t: float, period: str) -> None:
        ls, env = self.ls, self.env
        alks, on = env.alks_all, getattr(env, "on", ())
        for v in ls.vehicle.getIDList():
            at = (ls.vehicle.getRoadID(v), ls.vehicle.getLaneIndex(v))
            was = self.where.get(v)
            if was is not None and was[0] == at[0] and was[1] != at[1]:
                self.lc_t[v] = t
            self.where[v] = at
        for v in ls.vehicle.getIDList():
            if v not in alks:
                continue
            tau = ls.vehicle.getTau(v)
            old = self.tau.get(v)
            if old is not None and tau > old + 1e-9:
                self.tau_rise.setdefault(v, [t, old])
                if t - self.tau_rise[v][0] > 3.0:     # a new rise, not the next step of a rate-limited one
                    self.tau_rise[v] = [t, old]
                self.tau_rise[v][0] = t
            if old is not None and tau < old - 1e-9:
                self.tau_fall[v] = t
            self.tau[v] = tau
            lead = ls.vehicle.getLeader(v, LEAD_RANGE)
            lid = lead[0] if lead and lead[0] else None
            if lid != self.lead.get(v):
                self.lead[v], self.lead_t[v] = lid, t
            bound = v in on
            if self.was_on.get(v) is not None and bound != self.was_on[v]:
                (self.bound_t if bound else self.unbound_t)[v] = t
            self.was_on[v] = bound
            cap = ls.vehicle.getMaxSpeed(v)
            if self.cap.get(v) is not None and cap < self.cap[v] - 1e-6:
                self.cap_t[v] = t
            self.cap[v] = cap
            a = ls.vehicle.getAcceleration(v)
            if not a < -self.over:
                continue
            s = ls.vehicle.getSpeed(v)
            road, lane = self.where[v]
            lane_id = ls.vehicle.getLaneID(v)
            rise = self.tau_rise.get(v)
            cls = "none" if lid is None else "alks" if lid in alks else "truck" if ls.vehicle.getVehicleClass(lid) in ("truck", "trailer") else "hdv"
            self.rows.append([
                round(t, 2), v, round(a, 3), round(s, 3), road, lane, round(ls.lane.getLength(lane_id) - ls.vehicle.getLanePosition(v), 1),
                round(tau, 3), self._age(t, rise[0] if rise else None), rise[1] if rise else None, self._age(t, self.tau_fall.get(v)),
                bool(bound), self._age(t, self.unbound_t.get(v)), self._age(t, self.bound_t.get(v)), getattr(env, "lvl", {}).get(v),
                lid, cls, None if lid is None else round(lead[1], 2), None if lid is None else round(ls.vehicle.getSpeed(lid), 3),
                None if lid is None else round(ls.vehicle.getAcceleration(lid), 3), self._age(t, self.lead_t.get(v)),
                self._age(t, self.lc_t.get(lid)), self._age(t, self.lc_t.get(v)), self._age(t, self.cap_t.get(v)),
                round(s - ls.vehicle.getAllowedSpeed(v), 3), period])
