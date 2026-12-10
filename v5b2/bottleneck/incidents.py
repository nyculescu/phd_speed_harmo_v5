"""Screen D2 Rule 2: the incident window on the BN4 bottleneck (docs/local/research/protocols/screen_D2_incidents.md).

This module only draws when an incident happens: episode.Incident lowers the bottleneck edge's limit for 'slow', and
'close' is the blocker vehicle that plant.Demand writes into the route file.
Timing (Rule 2): onset ~ U(t_ctrl0, t_ctrl0 + control_s / 3), duration ~ U(120, 480) s, from one seeded stream
rng(seed + INCIDENT_SALT). They depend on the seed only, so every arm and both incident types of a seed share the
same window (paired). Every incident ends inside the control period (300 + 480 < 900 s).
"""
from __future__ import annotations

import numpy as np

DUR_MIN_S, DUR_MAX_S = 120.0, 480.0
INCIDENT_SALT = 3301   # independent of SUMO / demand rng(seed) and of D1's salts (2027, 4049)


def incident_window(seed: int, t_ctrl0: float, control_s: float) -> tuple:
    """(onset, duration) of this seed's incident; the same for both incident types and for every arm."""
    rng = np.random.default_rng(seed + INCIDENT_SALT)
    onset = float(rng.uniform(t_ctrl0, t_ctrl0 + control_s / 3.0))
    duration = float(rng.uniform(DUR_MIN_S, DUR_MAX_S))
    return onset, duration
