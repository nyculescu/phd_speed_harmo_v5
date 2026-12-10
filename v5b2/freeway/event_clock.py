"""Per-car decision timing by events (plan v5b6 §3.1). A car is due when what it follows has changed since its last decision
and at least `min_s` has passed, or when `max_s` has passed. No SUMO here: the environment hands in the readings."""
from __future__ import annotations

FAR, APPROACH, MERGE = 0, 1, 2
ACCEL_ROADS = ("3a", "4a")
BEFORE_MERGE = {"2": "3a", "3": "4a"}     # the road that ends at each acceleration section


def place(road: str, to_end: float, approach_m: float, merges: tuple = ACCEL_ROADS) -> int:
    """Where a car is relative to the next merge; `to_end` is the distance to the end of its road."""
    if road in merges:
        return MERGE
    if BEFORE_MERGE.get(road) in merges and to_end <= approach_m:
        return APPROACH
    return FAR


class EventClock:
    def __init__(self, min_s: float = 2.0, max_s: float = 10.0, closing: float = 2.0, gap_s: tuple = (1.0, 2.0), approach_m: float = 400.0):
        if not 0.0 < min_s <= max_s:
            raise ValueError("event clock needs 0 < min_s <= max_s")
        self.min_s, self.max_s, self.closing, self.gap_s, self.approach_m = float(min_s), float(max_s), float(closing), tuple(sorted(gap_s)), float(approach_m)
        self.reset()

    def reset(self) -> None:
        self.asked, self.seen = {}, {}

    def state(self, bound: bool, leader: str | None, closing: float, time_gap: float, where: int) -> tuple:
        """What a decision depends on, in bands, so a change inside a band is no event. Without a leader the closing and
        gap bands are fixed."""
        if not leader:
            return bool(bound), "", False, len(self.gap_s), int(where)
        return bool(bound), leader, closing >= self.closing, sum(time_gap >= g for g in self.gap_s), int(where)

    def due(self, v: str, t: float, state: tuple) -> bool:
        """True at a car's first reading, after max_s, or after min_s once its state differs from the one it last decided on."""
        last = self.asked.get(v)
        if last is not None and t - last < self.max_s - 1e-9 and (state == self.seen[v] or t - last < self.min_s - 1e-9):
            return False
        self.asked[v], self.seen[v] = t, state
        return True

    def keep(self, live) -> None:
        """Forgets the cars that left."""
        for v in [v for v in self.asked if v not in live]:
            del self.asked[v], self.seen[v]
