"""T1113: read back from SUMO what each vehicle was built with, in its insertion step, and count differences from the fleet's
specification. Reads only; the counters go into the row under rb_*."""
from v5b2.freeway import vehicles as fl

KEY = "laneChangeModel.lcAssertive"
TOL = 1e-3     # the route file writes tau and maxSpeed with three decimals


class Readback:
    def __init__(self, ls, env, S):
        self.ls, self.env, self.S = ls, env, S

    def step(self) -> None:
        ls, S, by_id = self.ls, self.S, self.env.dem.by_id
        for v in ls.simulation.getDepartedIDList():
            spec = by_id.get(v)
            if spec is None:
                continue
            k = "talks" if spec.truck_body else spec.cls
            S[f"rb_n_{k}"] += 1
            S[f"rb_lc_{k}"] += float(ls.vehicle.getParameter(v, KEY))
            if spec.cls not in ("hdv_car", "truck"):     # a controller changes an ALKS's tau and cap; its type is not checked here
                continue
            tau = ls.vehicle.getTau(v)
            S[f"rb_tau_{k}"] += tau
            S["rb_bad_tau"] += abs(tau - (fl.TRUCK_TAU if spec.tau is None else spec.tau)) > TOL
            if spec.max_speed is not None:     # a weather cap on the desired speed
                cap = ls.vehicle.getMaxSpeed(v)
                S[f"rb_capped_{k}"] += 1
                S[f"rb_cap_ratio_{k}"] += cap / spec.desired
                S["rb_bad_cap"] += abs(cap - spec.max_speed) > TOL
