# Port: claude/vsl-lab-core@2a79e5e vsl_lab/ops/guard.py; change: optional in-code overrides (e.g. cpu_limit 0.70 for an overnight run), applied after the live config file. Thermal rules are kept but inactive when the caller passes temp = NaN (thermal rule removed by the author 2026-10-10).
"""Compute guard (author rule 2026-10-05, CLAUDE.md "Limits"): CPU > 90 % for 2 min -> pause; thermal hysteresis.

Pure state machine, fed (now, cpu_util, temp_c) by the scheduler or the training watchdog; no I/O except the live
config file, which is re-read on every update so limits can change while a job runs.

Rules (defaults; overridable in RUNS_ROOT/ops/thermal.json). A missing file means no change; a file or an override that
cannot be used raises ValueError, so write the file in one step (rename):
- launches are allowed only while cpu_util < cpu_limit (0.90) and the thermal state is not paused;
- CPU pause: once cpu_util > cpu_limit continuously for cpu_hold_s (120 s), the caller pauses its newest running job,
  then one more every step_s (30 s) while the condition still holds; once cpu_util <= cpu_limit - resume_margin
  continuously for step_s, it resumes one paused job per step_s (one-at-a-time avoids pause/resume thrashing when
  our own workers are the load);
- thermal: launches pause when temp >= center + band continuously for hold_s (150 s) and resume when
  temp <= center - band continuously for hold_s; temp >= emergency (99 C) pauses launches at once and also asks the
  caller to pause one running job per step_s.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

DEFAULTS = {"cpu_limit": 0.90, "cpu_hold_s": 120.0, "resume_margin": 0.03, "step_s": 30.0,
            "center": 95.0, "band": 3.0, "hold_s": 150.0, "emergency": 99.0}


def _checked(raw, source: str) -> dict:
    """The limits in raw as floats; ValueError names the source and the fault."""
    if not isinstance(raw, dict):
        raise ValueError(f"guard limits in {source}: expected an object, found {type(raw).__name__}")
    unknown = sorted(set(raw) - set(DEFAULTS))
    if unknown:
        raise ValueError(f"guard limits in {source}: unknown keys {unknown}; known: {sorted(DEFAULTS)}")
    out = {}
    for k, v in raw.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"guard limits in {source}: {k} must be a finite number, found {v!r}")
        out[k] = float(v)
    # A limit given in percent would switch the guard off without any sign.
    if "cpu_limit" in out and not 0.0 < out["cpu_limit"] <= 1.0:
        raise ValueError(f"guard limits in {source}: cpu_limit is a share in (0, 1], found {out['cpu_limit']}")
    low = sorted(k for k, v in out.items() if k != "cpu_limit" and v < 0.0)
    if low:
        raise ValueError(f"guard limits in {source}: negative {low}")
    return out


def load_cfg(path: Path | None, overrides: dict | None = None) -> dict:
    cfg = dict(DEFAULTS)
    if path is not None:
        try:
            text = Path(path).read_text()
        except FileNotFoundError:
            text = None
        except OSError as e:
            raise ValueError(f"guard limits in {path}: cannot read ({e})") from e
        if text is not None:
            try:
                raw = json.loads(text)
            except ValueError as e:
                raise ValueError(f"guard limits in {path}: not JSON ({e})") from e
            cfg.update(_checked(raw, str(path)))
    if overrides:
        cfg.update(_checked(overrides, "the in-code override"))
    return cfg


@dataclass
class Decision:
    allow_launch: bool
    pause_one: bool # pause the newest running job now
    resume_one: bool # resume the oldest paused job now
    reason: str = ""


@dataclass
class ComputeGuard:
    cfg_path: Path | None = None
    overrides: dict | None = None
    cfg: dict = field(default_factory=lambda: dict(DEFAULTS))
    cpu_hot_since: float | None = None
    cpu_cool_since: float | None = None
    t_hot_since: float | None = None
    t_cool_since: float | None = None
    thermal_paused: bool = False
    last_action: float = -1e18

    def __post_init__(self) -> None:
        # Limits that cannot be used stop the caller here, before its first reading.
        self.cfg = load_cfg(self.cfg_path, self.overrides)

    def update(self, now: float, cpu_util: float, temp_c: float, n_paused: int = 0) -> Decision:
        self.cfg = c = load_cfg(self.cfg_path, self.overrides)
        # CPU timers
        over = cpu_util > c["cpu_limit"]
        self.cpu_hot_since = (self.cpu_hot_since if self.cpu_hot_since is not None else now) if over else None
        cool = cpu_util <= c["cpu_limit"] - c["resume_margin"]
        self.cpu_cool_since = (self.cpu_cool_since if self.cpu_cool_since is not None else now) if cool else None
        # thermal timers (NaN temperature = sensor missing: thermal rules inactive)
        hi, lo = c["center"] + c["band"], c["center"] - c["band"]
        t_ok = temp_c == temp_c
        self.t_hot_since = (self.t_hot_since if self.t_hot_since is not None else now) if t_ok and temp_c >= hi else None
        self.t_cool_since = (self.t_cool_since if self.t_cool_since is not None else now) if t_ok and temp_c <= lo else None
        emergency = t_ok and temp_c >= c["emergency"]
        if not self.thermal_paused and (emergency or (self.t_hot_since is not None
                                                      and now - self.t_hot_since >= c["hold_s"])):
            self.thermal_paused = True
        elif self.thermal_paused and not emergency and self.t_cool_since is not None \
                and now - self.t_cool_since >= c["hold_s"]:
            self.thermal_paused = False
        cpu_pause = self.cpu_hot_since is not None and now - self.cpu_hot_since >= c["cpu_hold_s"]
        can_act = now - self.last_action >= c["step_s"]
        pause_one = can_act and (cpu_pause or emergency)
        resume_one = (not pause_one and can_act and n_paused > 0 and not emergency and not self.thermal_paused
                      and self.cpu_cool_since is not None and now - self.cpu_cool_since >= c["step_s"])
        if pause_one or resume_one:
            self.last_action = now
        allow = (not over) and not self.thermal_paused and not cpu_pause and n_paused == 0
        reason = ("emergency" if emergency else "thermal" if self.thermal_paused else
                  "cpu>limit 2min" if cpu_pause else "cpu>limit" if over else "")
        return Decision(allow, pause_one, resume_one, reason)
