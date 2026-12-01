"""Post hoc, audit 2026-11-26, report-only: rounding-proof braking classes, exposure rates and measurement checks on stored rows
(register B1, B2, B4; thread 1 Moderate 3). Spec: analysis/audit1/spec_metrics.md, written before any number. Nothing here simulates,
uses a new seed or changes a stored verdict; every original reading is reproduced from its stored field before a stand-in is read.

usage:
  metrics.py extract s6|c1|c1_checks|cf|conf3|t1116|m2_pick|vv [--workers N]: compact per-run records in the audit scratch folder
  metrics.py coverage|repro|arms|model|plant|delay_ref|s6|s6_S|c1|c1_checks|cf|t1116|v505|vv|jerk|printed [--workers N]: one results/metrics_<step>.json each"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import multiprocessing as mp
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LABEL = "post hoc, audit 2026-11-26, report-only"
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
SCRATCH = RUNS / "audit_v5b2_2026-11-26/scratch/audit1_metrics"
OUT = HERE / "results"

CAP, TOL = 4.5, 0.01 # m/s²: the cars' and ALKS' service-braking cap; the spec's margin, which is also the benchmark's (4.49, 4.51)
TOL_WIDE = 0.05 # clears the second mass point: SUMO brakes for a lower limit ahead at CAP + 0.01 (MSVehicle.cpp:3078, NUMERICAL_EPS)
TOLS = (1e-6, 1e-3, TOL, TOL_WIDE)
LIMIT_STEP = 0.001 # m/s: SUMO's NUMERICAL_EPS, the extra speed drop of a step that brakes for a lower limit ahead
CLASSES = ("car", "alks", "truck")
DT = 0.1
REF = 100.0 / 3.6
TRUCK_MAX = 25.0
CAR_SF, TRUCK_SF = (0.98, 0.12, 0.56, 1.40), (0.878, 0.055, 0.60, 1.20) # speed factor: mean, sd, lower and upper bound
TRUCK_SHARE = 0.075
AWAY = ("1", "2", "3", "4", "5")
MAX_WORKERS = 6

STUDIES = {
    "s6": [("planb_s56_remote/s6/s6_rows.jsonl", "planb_s56_remote/jobs/st_rebuilt")],
    "c1": [("c1_remote/c1_pilot/s6_rows.jsonl", "c1_remote/c1_pilot/st"), ("c1_remote/c1_screen/s6_rows.jsonl", "c1_remote/c1_screen/st")],
    "c1_checks": [("c1_remote/c1_checks/s6_rows.jsonl", "c1_remote/c1_checks/st")],
    "cf": [("cf_remote/cf_screen/s6_rows.jsonl", "cf_remote/cf_screen/st")],
    "conf3": [(f"baseline_v3/conf3/{f}.jsonl", None) for f in ("eval_primary", "eval_map", "eval_map_x")],
    "t1116": [(f"baseline_v6/eval_all/b_{i}.jsonl", None) for i in range(28)],
    "m2_pick": [("v505_remote/m2_pick/s6_rows.jsonl", "v505_remote/m2_pick/st")],
    "vv": [("vv_remote/vv_screen/s6_rows.jsonl", "vv_remote/vv_screen/st")],
}
SEEDS = {"s6": (7_480_400, 7_480_640), "c1": (7_490_000, 7_490_960), "c1_checks": (7_489_020, 7_489_080), "cf": (7_489_160, 7_489_640),
         "conf3": (7_440_200, 7_440_220), "t1116": (7_526_000, 7_526_500), "m2_pick": (7_488_020, 7_488_080), "vv": (7_492_000, 7_492_480)}
V3W = ("w0u250", "w1u500", "w2u250", "w3u500", "w4u500")
SCALARS = ("all_delay", "N", "passed", "ttc_net", "ttc_half", "brake_net", "b3_step", "b45_step", "alks_b45_step", "b7_step", "b45_net", "brake45",
           "collisions", "finished_pct", "delay", "delay_p95", "vs", "dist", "dist_step", "jerk_step", "jerk", "a2", "alks_b3_step", "b449", "b451",
           "alks_b449", "alks_b451", "alks_b449_step", "alks_b451_step", "share", "m_stuck_n", "teleports", "b7_net", "alks_b7_step", "alks_full_events")
BRAKE_KEYS = ("b45_step", "events_ge45", "ev_reach45", "ev_beyond45", "s_reach45", "s_beyond45", "t_lt40", "t_lt50")
STAND_INS = ("ev_reach45", "ev_beyond45", "s_reach45", "s_beyond45", "t_lt40", "t_lt50")
# evaluate.run_one's defaultdict writes these on their first hit only; t1116/core's also its two ALKS step counts
FIRST_HIT = ("b3_step", "b45_step", "b7_step", "alks_b3_step", "alks_b45_step", "alks_b7_step", "alks_full_events")
FIRST_HIT_T1116 = FIRST_HIT + ("alks_b449_step", "alks_b451_step")


def need(d: dict, k: str) -> float:
    """A stored value: an absent first-hit counter is 0; a None, or any other absent key, raises."""
    if d.get(k) is not None:
        return float(d[k])
    if k not in d and k in (FIRST_HIT_T1116 if "b449" in d else FIRST_HIT):
        return 0.0
    raise ValueError(f"{d.get('name')} {d.get('seed')}: {k} is {'None' if k in d else 'absent and is not a first-hit counter'}")


def val(x: dict, k: str, where) -> float:
    """One value of a flat record; an absent key stops the reading with the row named."""
    if x.get(k) is None:
        raise ValueError(f"{where}: {k} is {'None' if k in x else 'absent'}")
    return float(x[k])


# B1: classes

def edges(tol: float = TOL) -> tuple:
    """The two limits in m/s², rounded so that TOL gives exactly 4.49 and 4.51."""
    return round(CAP - tol, 9), round(CAP + tol, 9)


def classes(peaks, tol: float = TOL) -> tuple:
    """Reaches the cap (peak <= -(CAP - tol)) and beyond the cap (peak < -(CAP + tol)), compared as float64."""
    p = np.asarray(peaks, np.float64)
    lo, hi = edges(tol)
    return p <= -lo, p < -hi


def cap_step(v, extra: float = 0.0) -> np.ndarray:
    """The acceleration SUMO reports for a full service-braking step from speed v, (v_next - v) / 0.1; extra = LIMIT_STEP gives
    the step that brakes for a lower limit ahead. The value is -4.5 or -4.51 up to rounding."""
    v = np.asarray(v, np.float64)
    return ((v - CAP * DT) - extra - v) / DT


def rounding_by_speed() -> dict:
    """Share of cap-level steps a threshold counts, by speed band: `a <= -4.5` on the cap step, `a < -4.51` on the limit step."""
    v = np.arange(0.5, 40.0, 0.01)
    cap, lim = cap_step(v) <= -CAP, cap_step(v, LIMIT_STEP) < -edges()[1]
    bands = ((0.5, 1), (1, 2), (2, 4), (4, 8), (8, 16), (16, 32), (32, 40))
    return {f"{lo}-{hi} m/s": {"a<=-4.5 on the cap step": float(cap[(v >= lo) & (v < hi)].mean()), "a<-4.51 on the limit step": float(lim[(v >= lo) & (v < hi)].mean())} for lo, hi in bands}


def counted_share(ge45: float, reach: float, beyond: float) -> float | None:
    """Share of the at-the-cap events that the stored count holds; None with no event at the cap."""
    if not beyond <= ge45 <= reach:
        raise ValueError(f"the stored count {ge45} is outside [{beyond}, {reach}]")
    return (ge45 - beyond) / (reach - beyond) if reach > beyond else None


def events(brk: np.ndarray, tol: float = TOL) -> dict:
    """Per class, from a side file's event array (class, peak, duration, time, position): events and their seconds, in all and in
    each of the two classes."""
    cls, pk, dur = brk[:, 0].astype(int), brk[:, 1].astype(np.float64), brk[:, 2].astype(np.float64)
    reach, beyond = classes(pk, tol)
    out = {}
    for i, c in enumerate(CLASSES):
        m = cls == i
        out[c] = {"n": int(m.sum()), "s": float(dur[m].sum()), "n_reach": int((m & reach).sum()), "n_beyond": int((m & beyond).sum()),
                  "s_reach": float(dur[m & reach].sum()), "s_beyond": float(dur[m & beyond].sum())}
    return out


def hist_times(row: dict) -> dict:
    """Step-time bounds from the acceleration histograms (0.5-wide bins from -10 m/s²): a < -4.0 is bins 0-11, a < -5.0 is bins 0-9."""
    lt40 = {c: DT * sum(row[f"m_ah_{c}"][:12]) for c in CLASSES}
    lt50 = {c: DT * sum(row[f"m_ah_{c}"][:10]) for c in CLASSES}
    return {"t_lt40": lt40["car"] + lt40["alks"], "t_lt50": sum(lt50.values()), "t_lt40_all": sum(lt40.values()),
            "alks_t_lt40": lt40["alks"], "alks_t_lt50": lt50["alks"]}


def bind(row: dict, ev: dict) -> list:
    """Why a side file is not this row's; empty if it binds."""
    bad = []
    for c in CLASSES:
        e, ge, sec = ev[c], sum(row[f"m_peak_{c}"][3:]), row[f"m_event_s_{c}"]
        if e["n"] != row[f"m_events_{c}"]:
            bad.append(f"{c}: {e['n']} events in the side file, {row[f'm_events_{c}']} in the row")
        if not e["n_beyond"] <= ge <= e["n_reach"]:
            bad.append(f"{c}: the row counts {ge} events at or beyond 4.5, outside [{e['n_beyond']}, {e['n_reach']}]")
        if abs(e["s"] - sec) > 1e-3 * max(sec, 1.0):
            bad.append(f"{c}: {e['s']} s of events in the side file, {sec} in the row")
    h = hist_times(row)
    b45 = need(row, "b45_step")
    if not h["t_lt50"] - 1e-6 <= b45 <= h["t_lt40_all"] + 1e-6:
        bad.append(f"b45_step {b45} outside the histogram bounds [{h['t_lt50']}, {h['t_lt40_all']}]")
    return bad


# B2: rates

def per_kvkm(count: float, metres: float) -> float:
    """Per 1,000 vehicle-km."""
    if not metres or metres <= 0:
        raise ValueError(f"no exposure: {metres} m")
    return count / (metres / 1e6)


def per_kvs(count: float, veh_s: float) -> float:
    """Per 1,000 vehicle-seconds."""
    if not veh_s or veh_s <= 0:
        raise ValueError(f"no exposure: {veh_s} vehicle-seconds")
    return 1000.0 * count / veh_s


# B4: class-specific delay reference

def _tmean(f, mean: float, sd: float, lo: float, hi: float, n: int = 200_001) -> float:
    """Mean of f(x) for x normal(mean, sd) truncated to [lo, hi], by the trapezoid rule."""
    x = np.linspace(lo, hi, n)
    w = np.exp(-0.5 * ((x - mean) / sd) ** 2)
    trap = lambda y: float(np.sum((y[1:] + y[:-1]) * np.diff(x)) / 2.0)
    return trap(f(x) * w) / trap(w)


def inv_speed() -> dict:
    """Class mean of 1 / reference speed, s/m. 'desired': each class's own desired speed; 'cap': the class's top speed only."""
    return {"stored": {c: 1.0 / REF for c in CLASSES},
            "desired": {"alks": 1.0 / REF, "car": _tmean(lambda sf: 1.0 / (sf * REF), *CAR_SF),
                        "truck": _tmean(lambda sf: 1.0 / np.minimum(sf * REF, TRUCK_MAX), *TRUCK_SF)},
            "cap": {"alks": 1.0 / REF, "car": 1.0 / REF, "truck": 1.0 / TRUCK_MAX}}


def class_delay(n_veh_s: float, dist: dict, h: dict) -> float:
    """Vehicle-seconds in the system minus each class's distance at its reference speed."""
    return n_veh_s - sum(dist[c] * h[c] for c in CLASSES)


def fleet_dist(dist_step: float, share: float) -> dict:
    """T1116 rows have no class distances: the fleet shares stand for the shares of distance (an assumption)."""
    return {"truck": TRUCK_SHARE * dist_step, "alks": share * dist_step, "car": (1.0 - TRUCK_SHARE - share) * dist_step}


# T1116's statistic (read16.effect, re-implemented; `reproduce` checks it against the stored reading)

def draw16(n: int, learners: int, b: int, rng) -> tuple:
    return rng.integers(0, n, (b, n)), rng.integers(0, learners, (b, learners))


def effect16(P: np.ndarray, o: np.ndarray, sg: int, idx: tuple, totals: bool, level: float = 99.0) -> dict:
    """P: scenarios x learners, o: scenarios. Effect in % of the opponent's median (or on totals), + = P better; the interval
    resamples scenarios and learners together with the denominator fixed."""
    D = P - o[:, None]
    si, li = idx
    if totals:
        den = float(o.sum())
        stat = lambda d: d.sum(0).mean()
        boot = np.array([D[s][:, l].sum(0).mean() for s, l in zip(si, li)])
    else:
        den = float(np.median(o))
        stat = np.median
        boot = np.array([np.median(D[s][:, l]) for s, l in zip(si, li)])
    if den <= 0:
        return {"e": float("nan"), "lo": float("nan"), "hi": float("nan"), "totals": totals, "den": den}
    e = float(sg * stat(D) / den * 100.0)
    a, b = np.percentile(sg * boot / den * 100.0, [(100.0 - level) / 2, 100.0 - (100.0 - level) / 2])
    return {"e": e, "lo": float(min(a, b)), "hi": float(max(a, b)), "totals": totals, "den": den}


RULE16 = {"delay": ("efficiency", 1.0), "TTC < 3 s": ("safety", 5.0), "served": ("side", 1.0), "braking harder than the limit": ("side", 5.0),
          "squared acceleration": ("side", 2.0), "jerk": ("side", 2.0)}


def line16(m: str, x: dict) -> bool:
    """One line of T1116's §4.1."""
    kind, margin = RULE16[m]
    return bool(x["e"] >= margin and x["lo"] > 0) if kind == "safety" else bool(x["lo"] > -margin)


def sign_label(lo: float, hi: float) -> str:
    return "better" if lo > 0 else "worse" if hi < 0 else "unclear"


def same(a, b, tol: float = 1e-9) -> bool:
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))


def must_match(what: str, got: dict, stored: dict, keys) -> None:
    bad = [k for k in keys if not same(got[k], stored[k])]
    if bad:
        raise RuntimeError(f"{what}: the stored field does not reproduce the stored output on {bad}: {[got[k] for k in bad]} against {[stored[k] for k in bad]}")


# extraction

def load_side(f: Path) -> tuple:
    if not f.is_file() or f.stat().st_size == 0:
        raise RuntimeError(f"side file {f} is missing or empty")
    with np.load(f) as z:
        if "brk" not in z.files:
            return np.zeros((0, 5), np.float32), np.zeros(0, "<U8")
        return z["brk"], z["brk_road"]


def side_record(brk: np.ndarray, road: np.ndarray) -> dict:
    """What the readings need from one side file: both classes at every tolerance, and the float32 counts thread 3 measured."""
    out = {"tol": {}}
    for tol in TOLS:
        e = events(brk, tol)
        out["tol"][f"{tol:g}"] = {c: [e[c]["n_reach"], e[c]["n_beyond"], e[c]["s_reach"], e[c]["s_beyond"]] for c in CLASSES}
    cls, pk32, dur = brk[:, 0].astype(int), brk[:, 1], brk[:, 2].astype(np.float64)
    eq45, lt45, eq40 = pk32 == np.float32(-4.5), pk32 < np.float32(-4.5), pk32 == np.float32(-4.0)
    reach, beyond = classes(pk32)
    at = reach & ~beyond
    half = np.abs(dur * 2.0 - np.round(dur * 2.0)) < 1e-3
    eq451, eq90, lt90 = pk32 == np.float32(-4.51), pk32 == np.float32(-9.0), pk32 < np.float32(-9.0)
    # events, peak equal to -4.5, peak below -4.5, peak equal to -4.0, at the cap, at the cap lasting a multiple of 0.5 s, at the cap but
    # not equal to -4.5, all events lasting a multiple of 0.5 s, peak equal to -4.51, peak equal to -9.0, peak below -9.0
    out["x32"] = {c: [int(m.sum()), int((m & eq45).sum()), int((m & lt45).sum()), int((m & eq40).sum()), int((m & at).sum()),
                      int((m & at & half).sum()), int((m & at & ~eq45).sum()), int((m & half).sum()), int((m & eq451).sum()),
                      int((m & eq90).sum()), int((m & lt90).sum())]
                  for c, m in ((c, cls == i) for i, c in enumerate(CLASSES))}
    pk, alks = pk32.astype(np.float64), cls == CLASSES.index("alks")
    # ALKS events past the limit and short of the emergency cap (the row's alks_past, peak bins 4-7), without and with the events at -9.0
    out["alks_past"] = [int((alks & (pk <= -5.0 - 1e-6) & (pk > -8.99)).sum()), int((alks & (pk <= -5.0 + 1e-6) & (pk >= -9.01)).sum())]
    on2 = np.isin(road, ("4a", "ramp2"))
    out["merge2"] = [int((reach & on2).sum()), int((beyond & on2).sum())]
    # by the road group of the peak place: events reaching and beyond, then their seconds, at TOL and at TOL_WIDE
    rw, bw = classes(pk32, TOL_WIDE)
    out["road"] = {str(g): [int((m & reach).sum()), int((m & beyond).sum()), int((m & rw).sum()), int((m & bw).sum()),
                            float(dur[m & reach].sum()), float(dur[m & beyond].sum()), float(dur[m & rw].sum()), float(dur[m & bw].sum())]
                   for g, m in ((g, road == g) for g in sorted(set(road.tolist())))}
    return out


ROAD_VARIANTS = ("ev_reach45", "ev_beyond45", f"ev_reach45@{TOL_WIDE:g}", f"ev_beyond45@{TOL_WIDE:g}",
                 "s_reach45", "s_beyond45", f"s_reach45@{TOL_WIDE:g}", f"s_beyond45@{TOL_WIDE:g}") # the order of side_record's "road" lists


def bind_roads(row: dict, side: dict) -> list:
    """Per road group, the row's events at or beyond 4.5 (m_road_ge45) must lie between the side file's two classes."""
    ge = row["m_road_ge45"]
    roads = set(ge) | set(side["road"])
    return [f"{g}: {ge.get(g, 0)} events at or beyond 4.5 in the row, outside {side['road'].get(g, [0, 0])[:2]}" for g in sorted(roads)
            if not side["road"].get(g, [0, 0])[1] <= ge.get(g, 0) <= side["road"].get(g, [0, 0])[0]]


def slim(r: dict, st: Path | None) -> dict:
    """The stored fields this analysis reads from one row, with its side file's classes; the side file must bind to the row."""
    d = {"name": r["name"], "seed": r["seed"], "q": r["q"]} | {k: r[k] for k in SCALARS if k in r}
    if "b45" in r:
        d["b45_1hz"] = r["b45"]
    if "pert_log" in r:
        d["slowdown"] = bool(r["pert_log"])
    if "m_peak_car" not in r:
        return d
    d["pk"] = {c: r[f"m_peak_{c}"] for c in CLASSES}
    d["dist_c"] = {c: r[f"m_dist_m_{c}"] for c in CLASSES}
    d["n_c"] = {c: r[f"m_n_{c}"] for c in CLASSES}
    d |= hist_times(r)
    tot = lambda x, roads: float(sum(sum(x.get(g, {}).values()) for g in roads))
    ttc, vs, m = r["m_road_ttc3"], r["m_road_vs"], r["m_road_dist"]
    d["ttc_away"], d["away_vs"], d["away_m"] = tot(ttc, AWAY), tot(vs, AWAY), tot(m, AWAY)
    d["pend_vs"] = tot(vs, [g for g in vs if g.startswith("pending_")])
    d["net_vs"] = tot(vs, [g for g in vs if not g.startswith("pending_")])
    if r["cfg"].get("split"): # the b45_step_g_ counters exist only then, written on their first hit
        d["b45_merge2"] = float(r.get("b45_step_g_4a", 0.0)) + float(r.get("b45_step_g_ramp2", 0.0))
    if st is not None and r.get("m_st_file"):
        brk, road = load_side(st / r["m_st_file"])
        bad = bind(r, events(brk))
        if bad:
            raise RuntimeError(f"{r['name']} {r['seed']}: {bad}")
        d["side"] = side_record(brk, road)
        bad = bind_roads(r, d["side"]) if "m_road_ge45" in r else []
        if bad:
            raise RuntimeError(f"{r['name']} {r['seed']}: {bad}")
        past = sum(r["m_peak_alks"][4:8])
        if not d["side"]["alks_past"][0] <= past <= d["side"]["alks_past"][1]:
            raise RuntimeError(f"{r['name']} {r['seed']}: alks_past {past} outside {d['side']['alks_past']}")
    return d


def _chunk(a: tuple) -> list:
    lines, st = a
    return [slim(json.loads(x), Path(st) if st else None) for x in lines]


def extract(study: str, workers: int = MAX_WORKERS, size: int = 100) -> Path:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    out, n = SCRATCH / f"{study}.jsonl", 0
    with ProcessPoolExecutor(min(workers, MAX_WORKERS), mp_context=mp.get_context("fork")) as ex, out.open("w") as w:
        for rows, st in STUDIES[study]:
            lines = (RUNS / rows).read_text().splitlines()
            chunks = [(lines[i:i + size], str(RUNS / st) if st else None) for i in range(0, len(lines), size)]
            for recs in ex.map(_chunk, chunks):
                for d in recs:
                    w.write(json.dumps(d) + "\n")
                    n += 1
    print(study, n, "rows ->", out, flush=True)
    return out


# tables of values

H = inv_speed()


def key_of(study: str, d: dict) -> tuple:
    if study == "t1116":
        cond, _, arm = d["name"].split("|")
        return cond, arm
    cell, arm = d["name"].split("|", 1)
    return (f"{cell}@{d['q']:.0f}" if study == "conf3" else cell), arm


def flat(d: dict, tol: float = TOL) -> dict:
    """One record under the names the readings use. An absent first-hit counter is 0, as the readers read it; a key the record does not
    carry is left out; a None, or a missing exposure, raises."""
    z = lambda k: need(d, k)
    hit = FIRST_HIT_T1116 if "b449" in d else FIRST_HIT
    out = {k: z(k) for k in SCALARS + ("b45_1hz",) if k in d or k in hit}
    out["pending_vs"] = z("N") - z("vs")
    for k in ("ttc_net", "b451", "b449", "b45_net", "brake_net"):
        if k in d:
            out[f"{k}_km"], out[f"{k}_vs"] = per_kvkm(z(k), z("dist")), per_kvs(z(k), z("vs"))
    if "pk" not in d:
        if "share" in d and "dist_step" in d:
            fd = fleet_dist(z("dist_step"), z("share"))
            out["all_delay_cls"], out["all_delay_cap"] = class_delay(z("N"), fd, H["desired"]), class_delay(z("N"), fd, H["cap"])
        if "a2" in d and "jerk" in d:
            out["a2v"], out["jerkv"] = z("a2") / z("vs"), z("jerk") / z("vs")
        return out
    km10, vs10 = sum(d["dist_c"].values()), DT * sum(d["n_c"].values())
    if abs(km10 - z("dist_step")) > 1e-9 * z("dist_step"):
        raise ValueError(f"{d['name']} {d['seed']}: the class distances add up to {km10}, dist_step is {z('dist_step')}")
    out["events_ge45"] = float(sum(sum(d["pk"][c][3:]) for c in CLASSES))
    out["alks_past"] = float(sum(d["pk"]["alks"][4:8]))
    for k in ("t_lt40", "t_lt50", "alks_t_lt40", "alks_t_lt50", "ttc_away") + (("b45_merge2",) if "b45_merge2" in d else ()):
        out[k] = float(d[k])
    out["ttc_away_km"], out["ttc_away_vs"] = per_kvkm(d["ttc_away"], d["away_m"]), per_kvs(d["ttc_away"], d["away_vs"])
    out["all_delay_cls"], out["all_delay_cap"] = class_delay(z("N"), d["dist_c"], H["desired"]), class_delay(z("N"), d["dist_c"], H["cap"])
    out["truck_dist_share"], out["alks_dist_share"] = d["dist_c"]["truck"] / km10, d["dist_c"]["alks"] / km10
    if "side" in d:
        t = d["side"]["tol"][f"{tol:g}"]
        for j, k in enumerate(("ev_reach45", "ev_beyond45", "s_reach45", "s_beyond45")):
            out[k], out["alks_" + k] = float(sum(t[c][j] for c in CLASSES)), float(t["alks"][j])
        out["ev_reach45_m2"], out["ev_beyond45_m2"] = (float(x) for x in d["side"]["merge2"])
        out["alks_past_ex"], out["alks_past_in"] = (float(x) for x in d["side"]["alks_past"])
    for k in BRAKE_KEYS:
        if k in out:
            out[f"{k}_km"], out[f"{k}_vs"] = per_kvkm(out[k], km10), per_kvs(out[k], vs10)
    return out


def records(study: str) -> list:
    f = SCRATCH / f"{study}.jsonl"
    if not f.is_file():
        raise SystemExit(f"{f} is missing: run `metrics.py extract {study}` first")
    return [json.loads(x) for x in f.open()]


def table(study: str, tol: float = TOL, recs: list | None = None) -> dict:
    """(cell, arm) -> seed -> values; a duplicate stops the reading."""
    T = defaultdict(dict)
    for d in recs if recs is not None else records(study):
        k = key_of(study, d)
        if d["seed"] in T[k]:
            raise SystemExit(f"duplicate row {d['name']} {d['seed']}")
        T[k][d["seed"]] = flat(d, tol)
    return dict(T)


def readers() -> tuple:
    """The original readers, imported unchanged."""
    for p in ("planb", "v505", "c1"):
        if str(ROOT / "analysis" / p) not in sys.path:
            sys.path.insert(0, str(ROOT / "analysis" / p))
    import read6
    import read_c1
    import read_cf
    return read_c1, read_cf, read6


def readers2() -> tuple:
    """V505's M2 reader and the merge V&V reader, imported unchanged."""
    readers()
    p = str(ROOT / "analysis" / "vv")
    if p not in sys.path:
        sys.path.insert(0, p)
    import read_m2
    import read_vv
    return read_m2, read_vv


_G = {} # set before a pool forks, read by its workers


def pmap(fn, items: list, workers: int) -> list:
    if workers <= 1:
        return [fn(x) for x in items]
    with mp.get_context("fork").Pool(min(workers, MAX_WORKERS)) as p:
        return p.map(fn, items, chunksize=1)


def write(step: str, res: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / f"metrics_{step}.json"
    used = ("analysis/planb/read6.py", "analysis/c1/read_c1.py", "analysis/c1/read_cf.py", "v5b2/freeway/evaluate.py", "analysis/audit1/metrics.py",
            "analysis/v505/read_m2.py", "analysis/vv/read_vv.py", "analysis/conf3/decide3.py", "analysis/conf3/common.py")
    code = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in used}
    f.write_text(json.dumps({"label": LABEL, "tolerance_m_s2": TOL, "runs_root": str(RUNS), "code_sha256": code} | res, indent=1, default=float) + "\n")
    print("wrote", f, f"{f.stat().st_size / 1e3:.0f} kB", flush=True)


# coverage

COVER = [("conf3", "baseline_v3/conf3/eval_primary.jsonl"), ("conf3", "baseline_v3/conf3/eval_map.jsonl"), ("conf3", "baseline_v3/conf3/eval_map_x.jsonl"),
         ("conf3b", "baseline_v3/conf3b/eval_x2.jsonl"),
         ("round 1", "round1_remote/out/val/validation.jsonl"), ("round 1", "round1_remote/out/test/test.jsonl"), ("round 1", "round1_remote/out/test/band.jsonl"),
         ("round 2", "round2_evalremote/val/rows_6c49e7e.jsonl"), ("round 2", "round2_evalremote/test/rows_6c49e7e.jsonl"), ("round 2", "round2_evalremote/band/rows_6c49e7e.jsonl"),
         ("round 2 measure", "measure_s01_remote/rows_test.jsonl"), ("round 2 measure", "measure_s01_remote/rows_band.jsonl"), ("round 2 measure", "measure_s01_remote/rows_s1.jsonl"),
         ("Plan B S5", "planb_s56_remote/s5/a/s6_rows.jsonl"), ("Plan B S6", "planb_s56_remote/s6/s6_rows.jsonl"),
         *(("C1", f"c1_remote/c1_{s}/s6_rows.jsonl") for s in ("ident", "gate", "checks", "rate", "pilot", "screen")),
         ("CF", "cf_remote/cf_ident/s6_rows.jsonl"), ("CF", "cf_remote/cf_screen/s6_rows.jsonl"),
         *(("V505", f"v505_remote/{s}/s6_rows.jsonl") for s in ("ev_gate", "ev_size", "m2_ident", "m2_pick")),
         *(("merge V&V", f"vv_remote/vv_{s}/s6_rows.jsonl") for s in ("replay", "trace", "screen")),
         *(("T1116", f"baseline_v6/eval_all/b_{i}.jsonl") for i in range(28)),
         *(("plant sweep", f"plant_v1/sweep/stage_{s}.jsonl") for s in ("a", "b", "c", "d", "d2", "d3"))]
ST_DIRS = {"planb_s56_remote/s6/s6_rows.jsonl": "planb_s56_remote/jobs/st_rebuilt"}


def _cover(a: tuple) -> dict:
    study, rows = a
    f = RUNS / rows
    st = RUNS / ST_DIRS.get(rows, str(Path(rows).parent / "st"))
    c = defaultdict(int)
    for line in f.open():
        r = json.loads(line)
        c["rows"] += 1
        c["b45_step_or_b45_net"] += "b45_step" in r or "b45_net" in r
        c["b449_b451"] += "b451" in r
        c["pack"] += "m_peak_car" in r
        sf = st / r["m_st_file"] if r.get("m_st_file") else None
        if sf is not None and sf.is_file() and sf.stat().st_size:
            with np.load(sf) as z:
                c["side_file_with_events"] += "brk" in z.files or sum(r[f"m_events_{k}"] for k in CLASSES) == 0
    out = {"study": study, "rows_file": rows, "side_files": str(st.relative_to(RUNS)) if st.is_dir() else None} | {k: int(c[k]) for k in ("rows", "b45_step_or_b45_net", "b449_b451", "pack", "side_file_with_events")}
    out["event_recount_possible"] = out["side_file_with_events"]
    out["needs_simulation_for_events"] = out["rows"] - max(out["side_file_with_events"], out["b449_b451"])
    return out


def coverage(workers: int) -> dict:
    files = pmap(_cover, COVER, workers)
    by = defaultdict(lambda: defaultdict(int))
    for x in files:
        for k in ("rows", "b45_step_or_b45_net", "b449_b451", "pack", "side_file_with_events", "needs_simulation_for_events"):
            by[x["study"]][k] += x[k]
    return {"per_study": {k: dict(v) for k, v in by.items()}, "per_file": files,
            "note": "side_file_with_events: rows whose side file holds the per-event peaks; b449_b451: rows that carry the two 1-Hz limits "
                    "themselves (T1116). A row with neither needs a new simulation for a rounding-proof recount."}


# arm tables: counted shares, 1 Hz against 10 Hz, sampling phase, collisions, censoring, waiting exposure

def arm_row(A: dict, raw: dict | None = None) -> dict:
    """A: seed -> flat values of one arm in one cell; raw: seed -> compact record, for the side-file counts."""
    v = lambda k: np.array([val(x, k, s) for s, x in A.items()], float)
    ratio = lambda a, b: float(v(a).sum() / v(b).sum()) if v(b).sum() > 0 else None
    med = lambda a, b: float(np.median(v(a)[v(b) > 0] / v(b)[v(b) > 0])) if (v(b) > 0).any() else None
    out = {"runs": len(A), "brake_net/b3_step": [ratio("brake_net", "b3_step"), med("brake_net", "b3_step")],
           "b45_net/b45_step": [ratio("b45_net", "b45_step"), med("b45_net", "b45_step")],
           "ttc_half/ttc_net": [ratio("ttc_half", "ttc_net"), med("ttc_half", "ttc_net")],
           "collisions_total": float(v("collisions").sum()), "runs_with_collision": int((v("collisions") > 0).sum()),
           "finished_pct": [float(np.median(v("finished_pct"))), float(v("finished_pct").min())],
           "waiting_share_of_N": float(v("pending_vs").sum() / v("N").sum()),
           "medians": {k: float(np.median(v(k))) for k in ("all_delay", "ttc_net", "b3_step", "b45_step", "alks_b45_step", "b45_net", "brake45", "passed")}}
    if any("b449" in x for x in A.values()): # T1116 rows; v() raises if a run of the arm lacks it
        out["counted_share_1hz"] = float((v("b45_1hz").sum() - v("b451").sum()) / (v("b449").sum() - v("b451").sum()))
        out["alks_counted_share_step"] = float((v("alks_b45_step").sum() - v("alks_b451_step").sum()) / (v("alks_b449_step").sum() - v("alks_b451_step").sum()))
        out["alks_b451/alks_b451_step"] = [ratio("alks_b451", "alks_b451_step"), med("alks_b451", "alks_b451_step")]
        out["alks_b449/alks_b449_step"] = [ratio("alks_b449", "alks_b449_step"), med("alks_b449", "alks_b449_step")]
        out["medians"] |= {k: float(np.median(v(k))) for k in ("b449", "b451", "alks_b449_step", "alks_b451_step")}
    if raw is not None and all("side" in d for d in raw.values()):
        out["counted_share"] = shares(raw.values())
    return out


def shares(recs) -> dict:
    """Per class over the given runs: the float32 counts as thread 3 measured them, and the same with the two classes."""
    out = {}
    recs = list(recs)
    for c in CLASSES:
        x = np.sum([d["side"]["x32"][c] for d in recs], axis=0)
        t = np.sum([d["side"]["tol"][f"{TOL:g}"][c][:2] for d in recs], axis=0)
        ge = sum(sum(d["pk"][c][3:]) for d in recs)
        out[c] = {"events": int(x[0]), "peak_eq_-4.5": int(x[1]), "peak_lt_-4.5": int(x[2]), "stored_ge45": int(ge),
                  "share_at_cap_of_le_-4.5": float(x[1] / (x[1] + x[2])) if x[1] + x[2] else None,
                  "counted_share_float32": float((ge - x[2]) / x[1]) if x[1] else None,
                  "reach45": int(t[0]), "beyond45": int(t[1]), "counted_share": counted_share(ge, t[0], t[1]),
                  "at_cap_not_eq_-4.5": int(x[6]), "peak_eq_-4.0": int(x[3]), "peak_eq_-4.51": int(x[8]), "peak_eq_-9.0": int(x[9]), "peak_lt_-9.0": int(x[10]),
                  "stored_le_-9.0": int(sum(d["pk"][c][8] for d in recs))}
    return out


def by_arm(study: str, recs: list) -> dict:
    T, R = table(study, recs=recs), defaultdict(dict)
    for d in recs:
        R[key_of(study, d)][d["seed"]] = d
    return {f"{c}|{a}": arm_row(A, R[(c, a)]) for (c, a), A in sorted(T.items())}


def arms(workers: int) -> dict:
    out = {}
    for study in ("s6", "c1", "cf", "conf3", "t1116"):
        recs = records(study)
        if study == "t1116": # the nominal plant and, pooled, the twelve stress conditions
            nom = [d for d in recs if d["name"].startswith("nominal|")]
            out["t1116_nominal"] = by_arm(study, nom)
            pooled = defaultdict(dict)
            for d in recs:
                if not d["name"].startswith("nominal|"):
                    pooled[d["name"].split("|")[2]][d["name"]] = flat(d)
            out["t1116_stress_pooled"] = {a: arm_row(A) for a, A in sorted(pooled.items())}
        else:
            out[study] = by_arm(study, recs)
    return out


# B1 reproduction of thread 3, tolerance bands, truck cap

def repro() -> dict:
    recs = records("s6")
    by = defaultdict(dict)
    for d in recs:
        by[d["name"]][d["seed"]] = d
    first = range(7_480_400, 7_480_425)
    arms_ = ("nc", "p333", "w0u250", "3E-C_TRUCK")
    out = {"thread3": {"cars": {"nc": 15.2, "p333": 14.0, "w0u250": 12.5, "3E-C_TRUCK": 12.4}, "alks": {"nc": 59.0, "p333": 54.4, "w0u250": 49.0, "3E-C_TRUCK": 49.4},
                       "share_at_cap_nc": {"car": 99.7, "alks": 92.7}, "alks_cap_peaked": {"nc": 22133, "w0u250": 19248}, "alks_counted": {"nc": 13810, "w0u250": 10635}}}
    for lab, seeds in (("first_25_seeds", first), ("all_240_seeds", range(*SEEDS["s6"]))):
        out[lab] = {a: shares(by[f"TRUCK|{a}"][s] for s in seeds) for a in arms_}
    order = lambda lab, c: [a for a in sorted(arms_, key=lambda a: -out[lab][a][c]["counted_share_float32"])]
    out["reproduced"] = {lab: {"share_at_cap_within_1_point": bool(abs(100 * out[lab]["nc"]["car"]["share_at_cap_of_le_-4.5"] - 99.7) <= 1.0 and abs(100 * out[lab]["nc"]["alks"]["share_at_cap_of_le_-4.5"] - 92.7) <= 1.0),
                               "nc_highest_cars": order(lab, "car")[0] == "nc", "nc_highest_alks": order(lab, "alks")[0] == "nc",
                               "order_cars": order(lab, "car"), "order_alks": order(lab, "alks")} for lab in ("first_25_seeds", "all_240_seeds")}
    out["first_25_alks_example"] = {"cap_peaked": {a: out["first_25_seeds"][a]["alks"]["peak_eq_-4.5"] for a in ("nc", "w0u250")},
                                    "counted": {a: out["first_25_seeds"][a]["alks"]["stored_ge45"] - out["first_25_seeds"][a]["alks"]["peak_lt_-4.5"] for a in ("nc", "w0u250")}}
    tol = {}
    for study in ("s6", "c1", "cf"):
        rs = recs if study == "s6" else records(study)
        tol[study] = {f"{t:g}": {c: {"reach45": int(sum(d["side"]["tol"][f"{t:g}"][c][0] for d in rs)), "beyond45": int(sum(d["side"]["tol"][f"{t:g}"][c][1] for d in rs))}
                                 for c in CLASSES} for t in TOLS}
        tol[study]["events"] = {c: int(sum(d["side"]["x32"][c][0] for d in rs)) for c in CLASSES}
        tol[study]["peak_eq_-4.5"] = {c: int(sum(d["side"]["x32"][c][1] for d in rs)) for c in CLASSES}
        tol[study]["at_cap_not_eq_-4.5"] = {c: int(sum(d["side"]["x32"][c][6] for d in rs)) for c in CLASSES}
        tol[study]["peak_eq_-4.51"] = {c: int(sum(d["side"]["x32"][c][8] for d in rs)) for c in CLASSES}
        tol[study]["peak_eq_-9.0"] = {c: int(sum(d["side"]["x32"][c][9] for d in rs)) for c in CLASSES}
        tol[study]["peak_lt_-9.0"] = {c: int(sum(d["side"]["x32"][c][10] for d in rs)) for c in CLASSES}
        tol[study]["stored_le_-9.0"] = {c: int(sum(d["pk"][c][8] for d in rs)) for c in CLASSES}
        tol[study]["alks_past"] = {"stored": int(sum(sum(d["pk"]["alks"][4:8]) for d in rs)), "without_-9.0": int(sum(d["side"]["alks_past"][0] for d in rs)),
                                   "with_-9.0": int(sum(d["side"]["alks_past"][1] for d in rs))}
        tol[study]["truck_peak_eq_-4.0_share"] = float(sum(d["side"]["x32"]["truck"][3] for d in rs) / max(sum(d["side"]["x32"]["truck"][0] for d in rs), 1))
        tol[study]["rows"] = len(rs)
    out["tolerance"] = tol
    out["rounding_by_speed"] = rounding_by_speed()
    return out


# readings: C1

def _c1_read(a: tuple) -> dict:
    opp, key, tol = a
    rc = _G["rc"]
    T = _G["T"][tol]
    return rc.reading(rc.learner_diffs(T, "E30", opp, key, _G["seeds"]), _G["idx"])


def c1(workers: int) -> dict:
    rc, _, r6 = readers()
    recs = records("c1")
    seeds = list(range(*SEEDS["c1"]))
    n = len(seeds)
    stored = json.loads((RUNS / "c1_remote/c1_screen/screen.json").read_text())
    _G.update(rc=rc, seeds=seeds, T={t: table("c1", t, recs) for t in TOLS}, idx=np.random.default_rng(r6.RNG).integers(0, n, (r6.B, n)).astype(np.int32))
    opp = "3E-C_TRUCK"
    jobs = [(o, k, TOL) for o, k in rc.MEASURES.values() if k != "jams"]
    jobs += [(opp, k, TOL) for k in STAND_INS] + [(opp, f"{k}{s}", TOL) for k in BRAKE_KEYS for s in ("_km", "_vs")]
    jobs += [(opp, k, t) for t in TOLS if t != TOL for k in STAND_INS[:4]]
    jobs += [(opp, f"{k}{s}", TOL) for k in ("ttc_net", "ttc_away") for s in ("_km", "_vs")]
    jobs += [("p333", k, TOL) for k in ("all_delay_cls", "all_delay_cap", "delay", "finished_pct")]
    jobs = list(dict.fromkeys(jobs))
    R = dict(zip(jobs, pmap(_c1_read, jobs, workers)))
    keys = ("pt", "lo", "hi", "lo95", "hi95")
    for name, (o, k) in rc.MEASURES.items():
        if k != "jams":
            must_match(f"C1 {name}", R[(o, k, TOL)], stored["readings"][name], keys)
    x0 = {"void": [], "p0": stored["p0"]["pass"], "p333_stuck": stored["drain"]["p333"]["stuck_fail"], "else_readable": stored["else_readability"]["readable"], **stored["readings"]}
    if rc.decide(x0)["outcome"] != stored["decision"]["outcome"]:
        raise RuntimeError("C1: the stored readings do not give the stored outcome")
    veto = lambda x: bool(x["hi95"] < 0)
    cost0, ev0 = rc.r_cost(R[(opp, "b45_step", TOL)]), veto(R[(opp, "events_ge45", TOL)])
    out = {"n": n, "stored_outcome": stored["decision"]["outcome"], "cost": {"stored_field": "b45_step", "reading": R[(opp, "b45_step", TOL)], "label": cost0, "stand_ins": {}},
           "ev45": {"stored_field": "events_ge45", "reading": R[(opp, "events_ge45", TOL)], "veto": ev0, "stand_ins": {}}}
    for k in STAND_INS:
        x = R[(opp, k, TOL)]
        out["cost"]["stand_ins"][k] = {"reading": x, "label": rc.r_cost(x), "changes": rc.r_cost(x) != cost0,
                                       "outcome_if_read_as_cost": rc.decide(x0 | {"cost": x})["outcome"]}
    for k in ("ev_reach45", "ev_beyond45"):
        x = R[(opp, k, TOL)]
        out["ev45"]["stand_ins"][k] = {"reading": x, "veto": veto(x), "changes": veto(x) != ev0}
    out["tolerance"] = {f"{t:g}": {k: {"reading": R[(opp, k, t)], "cost_label": rc.r_cost(R[(opp, k, t)]), "veto": veto(R[(opp, k, t)])} for k in STAND_INS[:4]} for t in TOLS}
    out["tolerance_proof"] = {k: len({(v[k]["cost_label"], v[k]["veto"]) for v in out["tolerance"].values()}) == 1 for k in STAND_INS[:4]}
    # B2
    rate = lambda name, key, lab: {s: {"reading": R[(opp, f"{key}{s}", TOL)], "label": lab(R[(opp, f"{key}{s}", TOL)])} for s in ("_km", "_vs")}
    edge_lab = lambda x: "lo > 0" if x["lo"] > 0 else "K1 or not resolvable"
    out["rates"] = {"edge": {"count": {"reading": R[(opp, "ttc_net", TOL)], "label": edge_lab(R[(opp, "ttc_net", TOL)])}} | rate("edge", "ttc_net", edge_lab),
                    "else": {"count": {"reading": R[(opp, "ttc_away", TOL)], "label": rc.r_else(R[(opp, "ttc_away", TOL)])}} | rate("else", "ttc_away", rc.r_else),
                    "cost": {"count": {"reading": R[(opp, "b45_step", TOL)], "label": cost0}} | rate("cost", "b45_step", rc.r_cost)
                    | {f"{k}{s}": {"reading": R[(opp, f"{k}{s}", TOL)], "label": rc.r_cost(R[(opp, f"{k}{s}", TOL)])} for k in STAND_INS for s in ("_km", "_vs")},
                    "ev45": {"count": {"reading": R[(opp, "events_ge45", TOL)], "veto": ev0}}
                    | {f"{k}{s}": {"reading": R[(opp, f"{k}{s}", TOL)], "veto": veto(R[(opp, f"{k}{s}", TOL)])} for k in ("events_ge45", "ev_reach45", "ev_beyond45") for s in ("_km", "_vs")}}
    for part in out["rates"].values():
        ref = part["count"].get("label", part["count"].get("veto"))
        for k, x in part.items():
            x["changes"] = x.get("label", x.get("veto")) != ref
    # B4: delay reference and censoring
    out["delay"] = {"stored": {"reading": R[("p333", "all_delay", TOL)], "label": rc.r_delay(R[("p333", "all_delay", TOL)])}}
    for k in ("all_delay_cls", "all_delay_cap"):
        Ta = {ka: {s: v | {"all_delay": v[k]} for s, v in A.items()} for ka, A in _G["T"][TOL].items()}
        pz = rc.p0(Ta, "E30", seeds, _G["idx"])
        x = R[("p333", k, TOL)]
        lab = rc.r_delay(x)
        out["delay"][k] = {"reading": x, "label": lab, "changes": lab != out["delay"]["stored"]["label"], "p0": {a: pz[a]["pt"] for a in ("3E-C_TRUCK", "p333")}, "p0_pass": pz["pass"],
                           "outcome_if_read_as_delay": rc.decide(x0 | {"delay": x, "p0": pz["pass"]})["outcome"]}
    out["censoring"] = {"per_vehicle_delay_vs_p333": R[("p333", "delay", TOL)], "finished_pct_vs_p333": R[("p333", "finished_pct", TOL)],
                        "note": "the finished_pct reading is -(P - O) / median(O) x 100: positive = fewer learner vehicles finish"}
    return out


def _check_a(k: str | None) -> dict:
    T, F = _G["T"], _G["F"]
    if k is not None:
        T = {ka: {s: v | {"b45_merge2": F[ka][s][k]} for s, v in A.items()} for ka, A in T.items()}
    return _G["rc"].check_a(T, _G["seeds"])


def c1_checks(workers: int) -> dict:
    """§6 (a) with b45_merge2 replaced by the events whose peak is on 4a or ramp 2."""
    rc, _, _ = readers()
    rows = RUNS / STUDIES["c1_checks"][0][0]
    seeds = list(range(*SEEDS["c1_checks"]))
    stored = json.loads((RUNS / "c1_remote/c1_checks/checks.json").read_text())["a"]
    alts = ("ev_reach45_m2", "ev_beyond45_m2")
    _G.update(rc=rc, seeds=seeds, T=rc.load([rows]), F=table("c1_checks"))
    a0, *res = pmap(_check_a, [None, *alts], workers)
    for k, x in stored["tests"].items():
        if isinstance(x, dict):
            must_match(f"C1 checks {k}", {"pt": a0["tests"][k]["pt"], "lo": a0["tests"][k]["ci"][0], "hi": a0["tests"][k]["ci"][1]}, {"pt": x["pt"], "lo": x["ci"][0], "hi": x["ci"][1]}, ("pt", "lo", "hi"))
    if a0["label"] != stored["label"]:
        raise RuntimeError("C1 checks (a): the stored label is not reproduced")
    out = {"stored": {"label": a0["label"], "null_rate": a0.get("label_null_rate"), "tests": {k: (v if isinstance(v, str) else {"pt": v["pt"], "ci": v["ci"], "sensitive": v["sensitive"]}) for k, v in a0["tests"].items()}}}
    for k, a in zip(alts, res):
        tests = {t: (v if isinstance(v, str) else {"pt": v["pt"], "ci": v["ci"], "sensitive": v["sensitive"]}) for t, v in a["tests"].items() if t.endswith("b45_merge2")}
        out[k] = {"label": a["label"], "null_rate": a.get("label_null_rate"), "tests": tests, "changes": a["label"] != a0["label"],
                  "tests_changed": [t for t, v in tests.items() if isinstance(v, str) != isinstance(a0["tests"][t], str) or (isinstance(v, dict) and v["sensitive"] != a0["tests"][t]["sensitive"])]}
    return out


# readings: CF

def _cf_edge(a: tuple) -> dict:
    arm, key = a
    x = _G["rcf"].edge(arm, key)
    x.pop("_D")
    return x


def _cf_null(a: tuple) -> dict:
    i, arm, key = a
    rcf = _G["rcf"]
    return rcf.null_check(rcf.edge(arm, key)["_D"], 20261100 + 2 * i)


def cf(workers: int) -> dict:
    rc, rcf, r6 = readers()
    recs = records("cf")
    seeds = list(range(*SEEDS["cf"]))
    n = len(seeds)
    stored = json.loads((RUNS / "cf_remote/cf_screen/screen.json").read_text())
    Ts = {t: table("cf", t, recs) for t in TOLS}
    arms_ = sorted(a for (_, a) in Ts[TOL])
    rules = [a for a in arms_ if a not in V3W]
    base = ("all_delay", "ttc_net", "ttc_away", "b45_step", "events_ge45")
    alt = STAND_INS + tuple(f"{k}{s}" for k in BRAKE_KEYS + ("ttc_net",) for s in ("_km", "_vs")) + ("all_delay_cls", "all_delay_cap", "delay", "finished_pct")
    rcf.ARR.clear()
    for a in arms_:
        for k in base + alt:
            rcf.ARR[(a, k)] = np.array([val(Ts[TOL][("E30", a)][s], k, f"E30|{a} {s}") for s in seeds])
        for t in TOLS:
            for k in STAND_INS[:4]:
                rcf.ARR[(a, f"{k}@{t:g}")] = np.array([Ts[t][("E30", a)][s][k] for s in seeds])
    rcf.CTX.update(idx=np.random.default_rng(r6.RNG).integers(0, n, (r6.B, n)).astype(np.int32), pct=rcf.MAIN["pct"], lv=rcf.MAIN)
    _G.update(rcf=rcf)
    jobs = [(a, k) for a in rules for k in base + alt] + [(a, f"{k}@{t:g}") for a in rules for t in TOLS if t != TOL for k in STAND_INS[:4]]
    R = dict(zip(jobs, pmap(_cf_edge, jobs, workers)))
    keys = ("pt", "lo", "hi", "lo95", "hi95")
    for a in rules:
        for lab, k in (("D", "all_delay"), ("E", "ttc_net"), ("away", "ttc_away"), ("brake", "b45_step"), ("ev45", "events_ge45")):
            must_match(f"CF {a} {lab}", R[(a, k)], stored["readings"][a][lab], keys)
    comp = [a for a in rules if R[(a, "all_delay")]["lo"] <= rcf.COMPETE_MARGIN or a == "p333"]
    if comp != stored["competitors"]:
        raise RuntimeError("CF: the competitor set is not reproduced")
    out = {"n": n, "stored_outcome": stored["decision"]["outcome"], "competitors": comp, "braking_shown": {"stored_field": "b45_step", "stored": stored["braking_shown"],
           "lower_bounds": {a: R[(a, "b45_step")]["lo"] for a in comp}, "stand_ins": {}}}
    nulls = []
    for k in STAND_INS + tuple(f"{b}{s}" for b in BRAKE_KEYS for s in ("_km", "_vs")) + tuple(f"{k}@{t:g}" for t in TOLS if t != TOL for k in STAND_INS[:4]):
        lo = {a: R[(a, k)]["lo"] for a in comp}
        all_pos = all(v > 0 for v in lo.values())
        out["braking_shown"]["stand_ins"][k] = {"lower_bounds": lo, "all_lower_bounds_above_0": all_pos, "not_above_0": [a for a, v in lo.items() if v <= 0]}
        if all_pos and not k.endswith(("_km", "_vs")): # spec §3: no null is recomputed for a rate
            nulls += [(len(comp) + j, a, k) for j, a in enumerate(comp)]
    null_res = dict(zip([(a, k) for _, a, k in nulls], pmap(_cf_null, nulls, workers)))
    for k, x in out["braking_shown"]["stand_ins"].items():
        if x["all_lower_bounds_above_0"] and (comp[0], k) in null_res:
            x["nulls"] = {a: null_res[(a, k)] for a in comp}
            x["shown"] = all(v["ok"] for v in x["nulls"].values())
        elif x["all_lower_bounds_above_0"]:
            x["shown"], x["null"] = True, "not recomputed for a rate: shown on the intervals alone"
        else:
            x["shown"] = False
        x["changes"] = x["shown"] != stored["braking_shown"]
    out["tolerance"] = {f"{t:g}": {k: {"not_above_0": [a for a in comp if R[(a, k if t == TOL else f"{k}@{t:g}")]["lo"] <= 0]} for k in STAND_INS[:4]} for t in TOLS}
    out["tolerance_proof"] = {k: len({tuple(v[k]["not_above_0"]) for v in out["tolerance"].values()}) == 1 for k in STAND_INS[:4]}
    out["ev45_per_rule"] = {a: {k: {"pt": R[(a, k)]["pt"], "lo": R[(a, k)]["lo"], "hi": R[(a, k)]["hi"], "label": sign_label(R[(a, k)]["lo"], R[(a, k)]["hi"])} for k in ("events_ge45", "ev_reach45", "ev_beyond45")} for a in rules}
    out["ev45_changes"] = {k: [a for a in rules if out["ev45_per_rule"][a][k]["label"] != out["ev45_per_rule"][a]["events_ge45"]["label"]] for k in ("ev_reach45", "ev_beyond45")}
    wide = tuple(f"{k}@{TOL_WIDE:g}" for k in STAND_INS[:4])
    out["brake_per_rule"] = {a: {k: {"pt": R[(a, k)]["pt"], "lo": R[(a, k)]["lo"], "hi": R[(a, k)]["hi"], "label": sign_label(R[(a, k)]["lo"], R[(a, k)]["hi"])} for k in ("b45_step", "events_ge45") + STAND_INS + wide} for a in rules}
    out["brake_changes"] = {k: [a for a in rules if out["brake_per_rule"][a][k]["label"] != out["brake_per_rule"][a]["b45_step"]["label"]] for k in STAND_INS + wide}
    out["ev45_changes"] |= {k: [a for a in rules if out["brake_per_rule"][a][k]["label"] != out["brake_per_rule"][a]["events_ge45"]["label"]] for k in wide[:2]}
    # B2: the E test on rates; the null is the stored one of the count (flagged)
    null_ok = {a: stored["nulls"][f"E {a}"]["ok"] for a in comp}
    test = lambda a, k: rcf.read_test(R[(a, k)] | {"null_ok": null_ok[a]}, R[(a, "all_delay")])
    out["E_rates"] = {a: {k: {"pt": R[(a, k)]["pt"], "lo": R[(a, k)]["lo"], "hi": R[(a, k)]["hi"], "read": test(a, k)} for k in ("ttc_net", "ttc_net_km", "ttc_net_vs")} for a in comp}
    out["E_rate_changes"] = {k: [a for a in comp if out["E_rates"][a][k]["read"] != out["E_rates"][a]["ttc_net"]["read"]] for k in ("ttc_net_km", "ttc_net_vs")}
    out["E_rates_note"] = "the null of each rate was not recomputed: the stored null of the count is used"
    # B4: delay reference, competitor set, censoring
    out["delay_reference"] = {}
    for k in ("all_delay_cls", "all_delay_cap"):
        cset = [a for a in rules if R[(a, k)]["lo"] <= rcf.COMPETE_MARGIN or a == "p333"]
        out["delay_reference"][k] = {"competitors": cset, "added": [a for a in cset if a not in comp], "removed": [a for a in comp if a not in cset],
                                     "D": {a: {"pt": R[(a, k)]["pt"], "lo": R[(a, k)]["lo"], "hi": R[(a, k)]["hi"], "stored_pt": R[(a, "all_delay")]["pt"], "stored_lo": R[(a, "all_delay")]["lo"]} for a in rules},
                                     "delay_vs_p333_label": rc.r_delay(R[("p333", k)]), "stored_label": rc.r_delay(R[("p333", "all_delay")])}
    out["censoring"] = {a: {"per_vehicle_delay": {x: R[(a, "delay")][x] for x in ("pt", "lo", "hi")}, "all_delay": {x: R[(a, "all_delay")][x] for x in ("pt", "lo", "hi")},
                            "finished_pct": {x: R[(a, "finished_pct")][x] for x in ("pt", "lo", "hi")}} for a in comp}
    return out


# readings: S6

def _s6_eff(a: tuple) -> dict:
    opp, key, sign = a
    r6, st = _G["r6"], _G["st"]
    P, O = _G["P"][key], _G["O"][opp][key]
    e, b = st.eff(P, O, sign)
    return {"effect": e, "ci95": r6.ci(b, r6.P95), "ci_m": r6.ci(b, r6.level(2)), "median_P": float(np.median(P)), "median_O": float(np.median(O))}


def s6(workers: int, cell: str = "TRUCK") -> dict:
    _, _, r6 = readers()
    recs = [d for d in records("s6") if d["name"].startswith(cell + "|")]
    seeds = list(range(*SEEDS["s6"]))
    full = json.loads((RUNS / "planb_s6_read_v23/read6_v23.json").read_text())
    cfg = json.loads((RUNS / "planb_s56_remote/jobs/read6_config.json").read_text())
    if cell in full["cells"]:
        stored, opps = full["cells"][cell], cfg["opponents"][cell] + [cfg["nc"]]
    else: # cell S: read6 maps it (spec §9.2) and decides nothing there
        stored = full[cell]
        opps = [o for o in stored["map_report_only"] if o != cfg["nc"]] + [cfg["nc"]]
    if stored["n_seeds"] != len(seeds) or stored["dropped_seeds"]:
        raise RuntimeError(f"S6 {cell}: {stored['n_seeds']} seeds read, {stored['dropped_seeds']} dropped")
    for o in opps[:-1]: # v1's map repeats on b45_step what map_report_only holds
        if diff_tree(*({k: m[o]["b45_step"][k] for k in ("effect", "ci95", "ci_m")} for m in (stored["map"], stored["map_report_only"]))):
            raise RuntimeError(f"S6 {cell} {o}: map and map_report_only differ on b45_step")
    Ts = {t: table("s6", t, recs) for t in TOLS}
    keys = ("all_delay", "ttc_net", "b45_step", "events_ge45", "delay", "finished_pct", "alks_past", "alks_past_ex", "alks_past_in") + STAND_INS + tuple(f"{k}{s}" for k in BRAKE_KEYS + ("ttc_net",) for s in ("_km", "_vs")) + ("all_delay_cls", "all_delay_cap")
    col = lambda T, a, k: np.array([val(T[(cell, a)][s], k, f"{cell}|{a} {s}") for s in seeds])
    P = {k: np.mean([col(Ts[TOL], w, k) for w in cfg["learners"]], axis=0) for k in keys}
    O = {o: {k: col(Ts[TOL], o, k) for k in keys} for o in opps}
    for t in TOLS:
        for k in STAND_INS[:4]:
            P[f"{k}@{t:g}"] = np.mean([col(Ts[t], w, k) for w in cfg["learners"]], axis=0)
            for o in opps:
                O[o][f"{k}@{t:g}"] = col(Ts[t], o, k)
    _G.update(r6=r6, st=r6.Stat(len(seeds)), P=P, O=O)
    jobs = [(o, k, -1) for o in opps for k in P]
    R = dict(zip([(o, k) for o, k, _ in jobs], pmap(_s6_eff, jobs, workers)))
    for o in opps:
        for k, sk in (("b45_step", "b45_step"), ("events_ge45", "events_ge45"), ("alks_past", "alks_past_limit")):
            x, s = R[(o, k)], stored["map_report_only"][o][sk]
            if s.get("effect") is None:
                continue
            must_match(f"S6 {cell} {o} {k}", {"e": x["effect"], "lo": x["ci95"][0], "hi": x["ci95"][1], "lm": x["ci_m"][0], "hm": x["ci_m"][1]},
                       {"e": s["effect"], "lo": s["ci95"][0], "hi": s["ci95"][1], "lm": s["ci_m"][0], "hm": s["ci_m"][1]}, ("e", "lo", "hi", "lm", "hm"))
        if o != cfg["nc"]:
            for lab, k in (("delay", "all_delay"), ("cf", "ttc_net")):
                ref = stored["comparisons"][o][lab] if "comparisons" in stored else (stored["map"][o][lab]["effect"], *stored["map"][o][lab]["ci_m"])
                must_match(f"S6 {cell} {o} {lab}", {"e": R[(o, k)]["effect"], "lo": R[(o, k)]["ci_m"][0], "hi": R[(o, k)]["ci_m"][1]}, dict(zip(("e", "lo", "hi"), ref)), ("e", "lo", "hi"))
    lab = lambda x: sign_label(*x["ci95"])
    pick = lambda o, k: {"effect": R[(o, k)]["effect"], "ci95": R[(o, k)]["ci95"], "ci_m": R[(o, k)]["ci_m"], "label": lab(R[(o, k)]), "median_P": R[(o, k)]["median_P"], "median_O": R[(o, k)]["median_O"]}
    out = {"cell": cell, "n": len(seeds), "stored_outcome": stored.get("outcome"), "opponents": opps, "report_map": {}} # cell S has no outcome
    for field, alts in (("b45_step", STAND_INS + tuple(f"{k}{s}" for k in ("b45_step",) + STAND_INS for s in ("_km", "_vs"))),
                        ("events_ge45", ("ev_reach45", "ev_beyond45") + tuple(f"{k}{s}" for k in ("events_ge45", "ev_reach45", "ev_beyond45") for s in ("_km", "_vs"))),
                        ("alks_past", ("alks_past_ex", "alks_past_in"))):
        per = {o: {"stored": pick(o, field)} | {k: pick(o, k) for k in alts} for o in opps}
        out["report_map"][field] = {"per_opponent": per, "changed": {k: [o for o in opps if per[o][k]["label"] != per[o]["stored"]["label"]] for k in alts},
                                    "labels_stored": {o: per[o]["stored"]["label"] for o in opps}}
    tolk = lambda k, t: k if t == TOL else f"{k}@{t:g}"
    out["tolerance"] = {k: {f"{t:g}": {o: lab(R[(o, tolk(k, t))]) for o in opps} for t in TOLS} for k in STAND_INS[:4]}
    out["tolerance_proof"] = {k: all(len({v[o] for v in x.values()}) == 1 for o in opps) for k, x in out["tolerance"].items()}
    # B2: W's close-following line on rates (lo of the m = 2 interval above 0); B4: W's delay line on the class references
    wl = lambda x: bool(x["ci_m"][0] > 0)
    line = lambda field, alts: {"per_opponent": {o: {k: {"effect": R[(o, k)]["effect"], "ci_m": R[(o, k)]["ci_m"], "ci95": R[(o, k)]["ci95"], "lo_above_0": wl(R[(o, k)])} for k in (field,) + alts} for o in opps[:-1]},
                                "changed": {k: [o for o in opps[:-1] if wl(R[(o, k)]) != wl(R[(o, field)])] for k in alts}}
    out["cf_rates"] = line("ttc_net", ("ttc_net_km", "ttc_net_vs"))
    out["delay_reference"] = line("all_delay", ("all_delay_cls", "all_delay_cap"))
    harm = lambda x: bool(x["effect"] < r6.HARM_DELAY and x["ci95"][1] < 0)
    out["delay_reference"]["harm"] = {k: [o for o in opps[:-1] if harm(R[(o, k)])] for k in ("all_delay", "all_delay_cls", "all_delay_cap")}
    out["censoring"] = {o: {"per_vehicle_delay": pick(o, "delay"), "all_delay": pick(o, "all_delay"), "finished_pct": pick(o, "finished_pct")} for o in opps}
    return out


# readings: T1116

M16 = {"delay": ("all_delay", -1), "TTC < 3 s": ("ttc_net", -1), "served": ("passed", 1), "braking harder than the limit": ("b451", -1),
       "squared acceleration": ("a2v", -1), "jerk": ("jerkv", -1)}
ALT16 = {"TTC < 3 s": ("ttc_net_km", "ttc_net_vs"), "braking harder than the limit": ("b451_km", "b451_vs", "b449", "b45_net"), "delay": ("all_delay_cls", "all_delay_cap")}
DRL16, OPP16, MPC16, LEARNERS16 = ("V0", "M5"), ("lr400_16_1", "3ex1", "3ex2", "MPC-F2", "nc"), "MPC-F2", 5
B16, SEED16, LEVEL16, MIN_EVENTS16 = 10_000, 20261119, 99.0, 20.0


def _t16(a: tuple) -> dict:
    p, o, key, sg, totals = a
    P = _G["A"][p][key]
    return effect16(P, _G["A"][o][key][:, 0], sg, _G["idx5"] if P.shape[1] > 1 else _G["idx1"], totals, LEVEL16)


def t1116(workers: int) -> dict:
    recs = [d for d in records("t1116") if d["name"].startswith("nominal|")]
    seeds = list(range(*SEEDS["t1116"]))
    T = table("t1116", recs=recs)
    reading = json.loads((RUNS / "baseline_v6/reading/reading.json").read_text())
    stored = reading["nominal"]
    far = ("b7_step", "b7_net") # braking harder than 7 m/s², at step resolution and once per second: no cap lies on this limit
    far += ("alks_b451_step", "alks_b449_step", "alks_b45_step") # the ALKS seconds at step resolution, in the three ways the rows count them
    keys = sorted({k for k, _ in M16.values()} | {k for v in ALT16.values() for k in v} | {"collisions", "delay", "delay_p95", "finished_pct", *far})
    arm = lambda a: {k: np.array([[val(T[("nominal", a)][s], k, f"nominal|{a} {s}")] for s in seeds]) for k in keys}
    A = {o: arm(o) for o in OPP16}
    for t in DRL16:
        L = [arm(f"{t}c{i}") for i in range(LEARNERS16)]
        A[t] = {k: np.concatenate([x[k] for x in L], axis=1) for k in keys}
    rng = np.random.default_rng(SEED16)
    n = len(seeds)
    _G.update(A=A, idx5=draw16(n, LEARNERS16, B16, rng), idx1=draw16(n, 1, B16, rng))
    pairs = [(t, o) for t in DRL16 for o in OPP16] + [(MPC16, o) for o in OPP16 if o != MPC16]
    counts = ("TTC < 3 s", "braking harder than the limit")
    jobs = []
    for p, o in pairs:
        for m, (k, sg) in M16.items():
            low = lambda key: m in counts and float(np.median(A[o][key])) < MIN_EVENTS16
            # a rate is read in its count's mode; another count in its own
            jobs += [(p, o, k, sg, low(k))] + [(p, o, ak, sg, low(k if ak.endswith(("_km", "_vs")) else ak)) for ak in ALT16.get(m, ())]
        jobs += [(p, o, k, -1, False) for k in ("delay", "delay_p95")] + [(p, o, "finished_pct", 1, False)]
        jobs += [(p, o, k, -1, float(np.median(A[o][k])) < MIN_EVENTS16) for k in far]
    R = dict(zip([j[:3] for j in jobs], pmap(_t16, jobs, workers)))
    coll = lambda a: float(np.mean(A[a]["collisions"].sum(0)))
    out = {"n": n, "pairs": {}, "deciding_measures": {m: k for m, (k, _) in M16.items()} | {"collisions": "totals"}}
    for p, o in pairs:
        name = f"{p} vs {o}"
        per = {m: R[(p, o, k)] for m, (k, _) in M16.items()}
        for m in M16:
            must_match(f"T1116 {name} {m}", per[m], stored[name]["per"][m], ("e", "lo", "hi"))
        failed = [m for m in M16 if not line16(m, per[m])] + (["collisions"] if coll(p) > coll(o) else [])
        if failed != stored[name]["failed"]:
            raise RuntimeError(f"T1116 {name}: failed lines {failed}, stored {stored[name]['failed']}")
        alt = {}
        for m, ks in ALT16.items():
            for k in ks:
                x = R[(p, o, k)]
                alt[k] = {"replaces": m, "e": x["e"], "lo": x["lo"], "hi": x["hi"], "totals": x["totals"], "line_ok": line16(m, x), "stored_line_ok": line16(m, per[m]),
                          "changes": line16(m, x) != line16(m, per[m])}
        out["pairs"][name] = {"verdict": stored[name]["verdict"], "failed": failed, "per": per, "alternatives": alt, "far_class": {k: R[(p, o, k)] for k in far},
                              "censoring": {k: {x: R[(p, o, k)][x] for x in ("e", "lo", "hi")} for k in ("delay", "delay_p95", "finished_pct")}}
    out["changed_lines"] = {k: [n_ for n_, v in out["pairs"].items() if v["alternatives"][k]["changes"]] for ks in ALT16.values() for k in ks}
    ts = [json.loads(x)["coll_trace"][0]["t"] for x in (RUNS / "baseline_v6/collisions/traced.jsonl").open()]
    out["collisions_trace"] = {"events": len(ts), "before_300_s": int(sum(t < 300.0 for t in ts)), "earliest_s": float(min(ts))}
    # a lane's limit changes only in scenarios with a slowdown, so only there can a step brake at 4.51 m/s² for a limit ahead
    slow = {d["seed"]: d["slowdown"] for d in recs if d["name"].endswith("|nc")}
    if any(d["slowdown"] != slow[d["seed"]] for d in recs):
        raise RuntimeError("T1116: the arms of a scenario disagree on its slowdown")
    out["slowdown_split"] = {}
    for lab, ids in (("with a slowdown", [i for i, x in enumerate(seeds) if slow[x]]), ("no slowdown", [i for i, x in enumerate(seeds) if not slow[x]])):
        out["slowdown_split"][lab] = {"n": len(ids), "medians": {a: {k: float(np.median(A[a][k][ids])) for k in ("b451", "b449", "b45_net", "b7_step")} for a in A},
                                      "means": {a: {k: float(np.mean(A[a][k][ids])) for k in ("b451", "b449", "b45_net", "b7_step")} for a in A},
                                      "stored_reading_braking_line": {name: reading["regimes"][lab][name]["per"]["braking harder than the limit"] for name in out["pairs"]},
                                      "stored_verdicts": {name: [reading["regimes"][lab][name]["verdict"], reading["regimes"][lab][name]["failed"]] for name in out["pairs"]}}
    out["rounding_by_speed"] = rounding_by_speed()
    out["fleet_share_assumption"] = "all_delay_cls and all_delay_cap use the fleet shares for the class shares of distance (no class distances in these rows)"
    return out


# readings: V505 and merge V&V (spec §8.1, §8.2)

WIDE = tuple(f"{k}@{TOL_WIDE:g}" for k in STAND_INS[:4])
VARIANTS = ("b45_step",) + STAND_INS + WIDE + ("b45_step_km", "b45_step_vs") # each also with the prefix alks_ for ALKS
RATES = VARIANTS[-2:]
M2_NULL_ARMS = ("p333", "3E-D_TRUCK", "lr1000_16_2", "os0_10_10") # the S6 rules read_m2.brake_null reads


def stand_ins(d: dict) -> dict:
    """One pack record's value of every variant, for all vehicles and (prefix alks_) for ALKS; the record must have a side file."""
    if "side" not in d:
        raise ValueError(f"{d['name']} {d['seed']}: no side file, so no stand-in")
    f, w = flat(d), flat(d, TOL_WIDE)
    out = {}
    for k in ("b45_step",) + STAND_INS:
        out[k], out[f"alks_{k}"] = f[k], f[f"alks_{k}"]
    for k in STAND_INS[:4]:
        out[f"{k}@{TOL_WIDE:g}"], out[f"alks_{k}@{TOL_WIDE:g}"] = w[k], w[f"alks_{k}"]
    out["b45_step_km"], out["b45_step_vs"] = f["b45_step_km"], f["b45_step_vs"]
    out["alks_b45_step_km"], out["alks_b45_step_vs"] = per_kvkm(f["alks_b45_step"], d["dist_c"]["alks"]), per_kvs(f["alks_b45_step"], DT * d["n_c"]["alks"])
    return out


def swap(T: dict, SI: dict, key: str) -> dict:
    """The rows with b45_step and alks_b45_step replaced by one variant's values; every other field is the row's own."""
    return {ka: {s: r | {"b45_step": SI[ka][s][key], "alks_b45_step": SI[ka][s][f"alks_{key}"]} for s, r in A.items()} for ka, A in T.items()}


def diff_tree(got, stored, path: str = "") -> list:
    """Where got and stored differ: numbers within 1e-9 relative, everything else exactly; a tuple equals a list."""
    if isinstance(stored, dict):
        if not isinstance(got, dict) or set(got) != set(stored):
            return [path or "/"]
        return [p for k in stored for p in diff_tree(got[k], stored[k], f"{path}/{k}")]
    if isinstance(stored, list):
        if not isinstance(got, (list, tuple)) or len(got) != len(stored):
            return [path or "/"]
        return [p for i, (a, b) in enumerate(zip(got, stored)) for p in diff_tree(a, b, f"{path}/{i}")]
    if stored is None or isinstance(stored, (str, bool)):
        return [] if got == stored else [path or "/"]
    return [] if same(got, stored) else [path or "/"]


def peaks_at_limit(recs: list) -> dict:
    """Per class: events with float32 peak equal to -4.51, and events beyond at the 0.01 margin."""
    return {c: {"peak_eq_-4.51": int(sum(d["side"]["x32"][c][8] for d in recs)), "beyond45": int(sum(d["side"]["tol"][f"{TOL:g}"][c][1] for d in recs))} for c in CLASSES}


def _m2_pick(key: str) -> dict:
    T = _G["T"] if key == "raw" else swap(_G["T"], _G["SI"], key)
    return _G["rm"].pick(T, _G["seeds"])


def _m2_null(key: str) -> dict:
    return _G["rm"].brake_null(swap(_G["S6"], _G["SI6"], key))


def m2_other_fails(x: dict, rm) -> list:
    """What makes one level and arm of the M2 pick not eligible, apart from braking."""
    out = [k for k, bad in (("full_ub", x["full_ub"] > rm.FULL_UB), ("coll_excess", x["coll_excess"] > rm.COLL_EXCESS), ("stuck_rows", x["stuck_rows"] > 0)) if bad]
    out += [f"drain_excess {k}" for k, v in x["drain_excess"].items() if v > rm.DRAIN_VEH]
    return out + (["cut_lb95 below the binding bar"] if x["cut_lb95"] < rm.BIND_LB else [])


def v505(workers: int) -> dict:
    """Spec §8.1: EV part 2 never ran on data; the M2 pick and its braking null on every variant."""
    rm, _ = readers2()
    base = RUNS / "v505_remote"
    part2 = sorted(p.name for p in base.iterdir() if p.is_dir() and p.name.startswith(("ev_tune", "ev_eval", "ev_va", "ev_smoke2")))
    gate = json.loads((base / "ev_gate/gate.json").read_text())["outcome"]
    if part2 or gate != "VOID":
        raise RuntimeError(f"EV part-2 folders {part2}, gate {gate}: ev2.py's reading has data and must be recomputed")
    out = {"ev2_read": {"gate_outcome": gate, "part2_folders": part2, "status_tail": (base / "status.txt").read_text().splitlines()[-3:],
                        "reading": "none: the EV gate is VOID, so ev2.py read (line 236) never ran on data"}}
    rows = RUNS / STUDIES["m2_pick"][0][0]
    seeds, void = rm.usable(list(range(*SEEDS["m2_pick"])), rm.drops_of(rows))
    if void:
        raise RuntimeError("M2 pick: more than 3 seeds dropped")
    stored = json.loads((rows.parent / "pick.json").read_text())
    recs = records("m2_pick")
    SI, S6, SI6 = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    for d in recs:
        SI[key_of("m2_pick", d)][d["seed"]] = stand_ins(d)
    for d in records("s6"):
        k = key_of("s6", d)
        if k[0] == "S" and k[1] in M2_NULL_ARMS:
            S6[k][d["seed"]], SI6[k][d["seed"]] = {}, stand_ins(d)
    _G.update(rm=rm, T=rm.load(rows), SI=dict(SI), seeds=seeds, S6=dict(S6), SI6=dict(SI6))
    picks = dict(zip(("raw",) + VARIANTS, pmap(_m2_pick, ["raw", *VARIANTS], workers)))
    counts = [k for k in VARIANTS if k not in RATES] # spec §8.1: no null for a rate
    nulls = dict(zip(counts, pmap(_m2_null, counts, workers)))
    keep = ("levels", "a", "kind", "cut", "n")
    for k in ("raw", "b45_step"):
        bad = diff_tree({x: picks[k][x] for x in keep}, {x: stored[x] for x in keep})
        if bad:
            raise RuntimeError(f"M2 pick ({k}): the stored fields do not reproduce pick.json at {bad[:5]}")
    bad = diff_tree(nulls["b45_step"], stored["brake_null"])
    if bad:
        raise RuntimeError(f"M2 braking null: the stored fields do not reproduce pick.json at {bad[:5]}")
    ref = picks["b45_step"]
    cells = [(a, arm) for a in ref["levels"] for arm in ("nc", "p333")]
    lv = lambda p: {f"{a}|{arm}": {k: p["levels"][a][arm][k] for k in ("brake_ratio", "brake_fail", "safe")} for a, arm in cells}
    out["m2_pick"] = {"n": len(seeds), "rows": len(recs), "stored": {"a": ref["a"], "kind": ref["kind"], "levels": lv(ref), "null": nulls["b45_step"]},
                      "not_eligible_apart_from_braking": {f"{a}|{arm}": m2_other_fails(ref["levels"][a][arm], rm) for a, arm in cells},
                      "peaks_at_-4.51": peaks_at_limit(recs), "variants": {}}
    for k in VARIANTS[1:]:
        p = picks[k]
        out["m2_pick"]["variants"][k] = {"levels": lv(p), "a": p["a"], "kind": p["kind"], "pick_changes": (p["a"], p["kind"]) != (ref["a"], ref["kind"]),
                                         "brake_fail_changed": [f"{a}|{arm}" for a, arm in cells if p["levels"][a][arm]["brake_fail"] != ref["levels"][a][arm]["brake_fail"]],
                                         "bound_changed": [f"{a}|{arm}" for a, arm in cells if bool(p["levels"][a][arm]["brake_fail"]) != bool(ref["levels"][a][arm]["brake_fail"])],
                                         "safe_changed": [f"{a}|{arm}" for a, arm in cells if p["levels"][a][arm]["safe"] != ref["levels"][a][arm]["safe"]],
                                         "null": nulls.get(k, "not recomputed for a rate")}
    return out


def _vv_edge(a: tuple) -> dict:
    cell, key, opp = a
    rv = _G["rv"]
    return rv.strip(rv.edge(_G["cells"][(cell, key)].D(opp, key), _G["idx"], rv.P95))


def vv(workers: int) -> dict:
    """Spec §8.2: read_vv's printed b45_step entries on the stored field and on every variant."""
    _, rv = readers2()
    rows = RUNS / STUDIES["vv"][0][0]
    dropped = set(rv.rc.drops_of(rows))
    seeds = [s for s in range(*SEEDS["vv"]) if s not in dropped]
    stored = json.loads((rows.parent / "v3.json").read_text())
    if stored["n"] != len(seeds):
        raise RuntimeError(f"merge V&V: {len(seeds)} seeds here, {stored['n']} in v3.json")
    recs = records("vv")
    SI = defaultdict(dict)
    for d in recs:
        SI[key_of("vv", d)][d["seed"]] = stand_ins(d)
    arms_, opps, cl = rv.V3W + rv.RULES + rv.REFS, rv.RULES + rv.REFS, (("L300", "printed_300"), ("L600", "printed_600"))
    cells = {}
    for cell, _ in cl:
        for k in VARIANTS:
            c = rv.Cell.__new__(rv.Cell) # the reader's own D() on arrays of one variant
            c.a = {(arm, k): np.array([SI[(cell, arm)][s][k] for s in seeds]) for arm in arms_}
            cells[(cell, k)] = c
    n = len(seeds)
    _G.update(rv=rv, cells=cells, idx=np.random.default_rng(rv.RNG).integers(0, n, (rv.B, n)))
    jobs = [(cell, k, o) for cell, _ in cl for k in VARIANTS for o in opps]
    R = dict(zip(jobs, pmap(_vv_edge, jobs, workers)))
    for cell, lab in cl:
        for o in opps:
            bad = diff_tree(R[(cell, "b45_step", o)], stored[lab][o]["b45_step"])
            if bad:
                raise RuntimeError(f"merge V&V {cell} {o}: the stored field does not reproduce {lab} at {bad}")
    label = lambda x: sign_label(x["lo95"], x["hi95"])
    out = {"n": n, "stored_readings": {"V3a": stored["v3a"]["replication"]["reading"], "V3b": stored["v3b"]["reading"]},
           "deciding": "none: read_vv prints b45_step (printed_300, printed_600) and no V&V reading uses it", "peaks_at_-4.51": peaks_at_limit(recs), "cells": {}}
    for cell, lab in cl:
        per = {o: {k: {x: R[(cell, k, o)][x] for x in ("pt", "lo95", "hi95")} | {"label": label(R[(cell, k, o)])} for k in VARIANTS} for o in opps}
        out["cells"][cell] = {"stored_entry": lab, "per_opponent": per, "changed": {k: [o for o in opps if per[o][k]["label"] != per[o]["b45_step"]["label"]] for k in VARIANTS[1:]}}
    return out


# jerk per second of exposure (spec §8.3)

def jerk_rates(d: dict) -> dict:
    """The step sum of |change of acceleration| over vehicle-seconds (the 1-Hz count `vs`, and with the pack 0.1 x its vehicle-steps),
    and the 1-Hz sum over `vs`. Both sums and both exposures cover the post-warm-up window."""
    vs = need(d, "vs")
    if vs <= 0:
        raise ValueError(f"{d.get('name')} {d.get('seed')}: no exposure, vs = {d.get('vs')}")
    out = {"jerk_step": float(d["jerk_step"]), "vs": vs, "jerk_step/vs": float(d["jerk_step"]) / vs, "jerk/vs": float(d["jerk"]) / vs}
    if "n_c" in d:
        vs10 = DT * sum(d["n_c"].values())
        if vs10 <= 0:
            raise ValueError(f"{d.get('name')} {d.get('seed')}: no vehicle-steps in the pack")
        out["jerk_step/vs10"], out["vs/vs10"] = float(d["jerk_step"]) / vs10, vs / vs10
    return out


def flips(a: dict, b: dict) -> list:
    """Pairs of keys that a and b order differently; a tie in either orders nothing."""
    ks = sorted(a)
    return [(x, y) for i, x in enumerate(ks) for y in ks[i + 1:] if np.sign(a[x] - a[y]) * np.sign(b[x] - b[y]) < 0]


def jerk_medians(recs: list, study: str) -> dict:
    """(cell, arm) -> median of each jerk quantity over the arm's runs."""
    by = defaultdict(list)
    for d in recs:
        by[key_of(study, d)].append(jerk_rates(d))
    return {k: {q: float(np.median([x[q] for x in v])) for q in v[0]} for k, v in by.items()}


def order_of(M: dict, q: str) -> list:
    return sorted(M, key=lambda a: M[a][q])


def jerk(workers: int) -> dict:
    users = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "analysis").rglob("*.py") if "audit1" not in p.parts and "jerk" in p.read_text(errors="replace"))
    out = {"readers_with_jerk": users, "t1116": f"read16 reads jerk / vs (deciding measure 'jerk' is {M16['jerk'][0]} = jerk / vs here)"}
    tab = list(csv.DictReader((RUNS / "baseline_v3/conf3/decide3_table.csv").open()))
    M = jerk_medians(records("conf3"), "conf3")
    out["decide3_table"] = {}
    for cell in sorted({r["cell"] for r in tab}):
        rows = [r for r in tab if r["cell"] == cell]
        A = {r["name"]: M[(f"{cell}@{float(r['q']):.0f}", r["name"])] for r in rows}
        bad = [r["name"] for r in rows if abs(round(A[r["name"]]["jerk_step"], 1) - float(r["jerk_step"])) > 1e-6]
        if bad:
            raise RuntimeError(f"decide3 table {cell}: the stored jerk_step medians are not reproduced for {bad}")
        col = lambda q: {a: A[a][q] for a in A}
        out["decide3_table"][cell] = {"arms": len(A), "medians": A, "order_stored": order_of(A, "jerk_step"), "order_per_vs": order_of(A, "jerk_step/vs"),
                                      "order_1hz_per_vs": order_of(A, "jerk/vs"), "pairs": len(A) * (len(A) - 1) // 2,
                                      "flipped_per_vs": flips(col("jerk_step"), col("jerk_step/vs")), "flipped_1hz_per_vs": flips(col("jerk_step"), col("jerk/vs"))}
    out["pack_studies"] = {}
    for study in ("s6", "c1", "cf"):
        M = jerk_medians(records(study), study)
        res = {}
        for cell in sorted({c for c, _ in M}):
            A = {a: M[(c, a)] for c, a in M if c == cell}
            col = lambda q: {a: A[a][q] for a in A}
            res[cell] = {"arms": len(A), "medians": A, "pairs": len(A) * (len(A) - 1) // 2, "flipped_per_vs10": flips(col("jerk_step"), col("jerk_step/vs10")),
                         "vs/vs10_range": [min(x["vs/vs10"] for x in A.values()), max(x["vs/vs10"] for x in A.values())]}
        out["pack_studies"][study] = res
    out["note"] = "no reader decides on jerk outside T1116; decide3 prints the median jerk_step per arm"
    return out


# printed outputs on rows with side files (spec §9)

PRINTED = STAND_INS + WIDE
C1_OPPS = ("3E-C_TRUCK", "p333", "nc")
BONF = (2.5 / 26, 100.0 - 2.5 / 26) # spec §9.1: two-sided, over the 26 rules


def variants(study: str) -> dict:
    """(cell, arm) -> seed -> stand-ins, with the side file's per-road-group class counts."""
    SI = defaultdict(dict)
    for d in records(study):
        SI[key_of(study, d)][d["seed"]] = stand_ins(d) | {"road": d["side"]["road"]}
    return dict(SI)


def swap_c1(rc, T: dict, SI: dict, key: str) -> dict:
    """read_c1's rows with the braking fields of one variant: b45_step, events_ge45 and alks_b45_step, and the group means of its kind."""
    j = ROAD_VARIANTS.index(key) if key in ROAD_VARIANTS else None
    gk = "g_ge45" if key.startswith("ev_") else "g_b45"
    def row(x: dict, r: dict) -> dict:
        new = {"b45_step": x[key], "events_ge45": x[key], "alks_b45_step": x[f"alks_{key}"]}
        if j is not None:
            new[gk] = rc.by_group({g: v[j] for g, v in x["road"].items()})
        return r | new
    return {ka: {s: row(SI[ka][s], r) for s, r in A.items()} for ka, A in T.items()}


def _c1_printed(key: str | None) -> dict:
    rc = _G["rc"]
    T = _G["T"] if key is None else swap_c1(rc, _G["T"], _G["SI"], key)
    with mock.patch.object(rc, "MEASURES", {k: rc.MEASURES[k] for k in ("cost", "ev45")}):
        p = rc.printed(T, "E30", _G["seeds"], _G["idx"])
    return {"cost": p["cost"], "ev45": p["ev45"], "g_b45": p["groups_mean"]["g_b45"], "g_ge45": p["groups_mean"]["g_ge45"],
            "alks_b45_step": {a: p["side_means"][a]["alks_b45_step"] for a in p["side_means"]}}


def below(means: dict, learners, opps) -> dict:
    """Whether the learners' mean (over the five) is below each opponent's."""
    m = float(np.mean([means[w] for w in learners]))
    return {o: bool(m < means[o]) for o in opps}


def c1_printed(rc, r6, workers: int) -> dict:
    """read_c1 printed (screen.json): cost and ev45, groups_mean g_b45 and g_ge45, side_means alks_b45_step."""
    T = rc.load([RUNS / p for p, _ in STUDIES["c1"]]) # derive() without side files: no jams, which nothing here reads
    stored = json.loads((RUNS / "c1_remote/c1_screen/screen.json").read_text())
    seeds = rc.seeds_of(T, "E30", rc.V3W + C1_OPPS, list(range(*SEEDS["c1"])))
    if stored["n"] != len(seeds) or stored["dropped"]:
        raise RuntimeError(f"C1 printed: {len(seeds)} seeds here, {stored['n']} stored, dropped {stored['dropped']}")
    n = len(seeds)
    _G.update(rc=rc, T=T, SI=variants("c1"), seeds=seeds, idx=np.random.default_rng(r6.RNG).integers(0, n, (r6.B, n)))
    P = dict(zip((None,) + PRINTED, pmap(_c1_printed, [None, *PRINTED], workers)))
    sp = stored["printed"]
    ref = {"cost": sp["cost"], "ev45": sp["ev45"], "g_b45": sp["groups_mean"]["g_b45"], "g_ge45": sp["groups_mean"]["g_ge45"],
           "alks_b45_step": {a: sp["side_means"][a]["alks_b45_step"] for a in sp["side_means"]}}
    bad = diff_tree(P[None], ref)
    if bad:
        raise RuntimeError(f"C1 printed: the stored fields do not reproduce screen.json at {bad[:5]}")
    lab = lambda p: {"pooled": sign_label(*p["pooled"][1:]), "four_against_one": {w: sign_label(*x[1:]) for w, x in p["four_against_one"].items()},
                     "learners_positive": sum(x > 0 for x in p["learners"].values())}
    out = {"n": n, "stored": {"cost": P[None]["cost"] | {"labels": lab(P[None]["cost"])}, "ev45": P[None]["ev45"] | {"labels": lab(P[None]["ev45"])}}, "variants": {}}
    # a group an arm never braked in is absent from its mean, and counts 0, as read_c1.printed reads it
    grp = lambda gk, p: {g: below({a: p[gk][a].get(g, 0.0) for a in p[gk]}, rc.V3W, C1_OPPS) for g in sorted({g for a in p[gk] for g in p[gk][a]})}
    out["stored"]["groups_below"] = {gk: grp(gk, P[None]) for gk in ("g_b45", "g_ge45")}
    out["stored"]["alks_b45_step_below"] = below(P[None]["alks_b45_step"], rc.V3W, C1_OPPS)
    for k in PRINTED:
        p, field = P[k], "ev45" if k.startswith("ev_") else "cost"
        x = {"printed": p["cost"], "labels": lab(p["cost"]), "compared_with": field}
        s = out["stored"][field]["labels"]
        x["pooled_changes"] = x["labels"]["pooled"] != s["pooled"]
        x["four_against_one_changed"] = [w for w in rc.V3W if x["labels"]["four_against_one"][w] != s["four_against_one"][w]]
        if k in ROAD_VARIANTS:
            gk = "g_ge45" if k.startswith("ev_") else "g_b45"
            gb = grp(gk, p)
            x["groups"] = {"field": gk, "means": p[gk], "below": gb,
                           "changed": [f"{g}|{o}" for g in gb for o in C1_OPPS if gb[g][o] != out["stored"]["groups_below"][gk].get(g, {}).get(o)]}
        ab = below(p["alks_b45_step"], rc.V3W, C1_OPPS)
        x["alks_b45_step"] = {"means": p["alks_b45_step"], "below": ab, "changed": [o for o in C1_OPPS if ab[o] != out["stored"]["alks_b45_step_below"][o]]}
        out["variants"][k] = x
    return out


def c1_check_b_printed() -> dict:
    """read_c1 check (b)'s printed b45_step medians [50 %, this share] for nc and p333, on the stand-ins."""
    recs = records("c1_checks")
    F = {t: table("c1_checks", t, recs) for t in (TOL, TOL_WIDE)}
    stored = json.loads((RUNS / "c1_remote/c1_checks/checks.json").read_text())["b"]
    seeds = list(range(*SEEDS["c1_checks"]))
    def med(c: str, a: str, k: str) -> float:
        T, k = (F[TOL_WIDE], k.split("@")[0]) if "@" in k else (F[TOL], k)
        return float(np.median([val(T[(c, a)][s], k, f"{c}|{a} {s}") for s in seeds]))
    out = {}
    for sh in ("SH30", "SH70"):
        for a in ("nc", "p333"):
            got = [med("S", a, "b45_step"), med(sh, a, "b45_step")]
            if diff_tree(got, stored[sh]["printed"][a]["b45_step"]):
                raise RuntimeError(f"C1 checks (b) {sh} {a}: the stored field does not reproduce the printed b45_step medians")
            sign = lambda m: int(np.sign(m[1] - m[0]))
            x = {"stored": {"medians": got, "sign_of_change": sign(got)}}
            for k in PRINTED:
                m = [med("S", a, k), med(sh, a, k)]
                x[k] = {"medians": m, "sign_of_change": sign(m), "changes": sign(m) != sign(got)}
            out[f"{sh}|{a}"] = x
    return out


def cf_arm_medians(rcf, rules: list, keys) -> list:
    """read_cf.screen's arm_medians: the median per arm, v3w as the per-seed mean of the five learners, sorted by delay."""
    return sorted(({"arm": a, **{k: float(np.median(np.mean([rcf.col(w, k) for w in rcf.V3W], axis=0) if a == "v3w" else rcf.col(a, k))) for k in keys}}
                   for a in ["v3w"] + rules), key=lambda d: d["all_delay"])


def _cf_printed(key: str | None) -> dict:
    rcf, arms_ = _G["rcf"], _G["arms"]
    saved = {a: rcf.ARR[(a, "b45_step")] for a in arms_}
    try:
        if key is not None:
            for a in arms_:
                rcf.ARR[(a, "b45_step")] = rcf.ARR[(a, key)]
        p = rcf.printed(_G["rules"])
    finally:
        rcf.ARR.update({(a, "b45_step"): x for a, x in saved.items()})
    return {part: {k: v for k, v in p[part].items() if k.endswith("|b45_step")} for part in ("pooled", "four_against_one")}


def cf_printed(rc, rcf, r6, workers: int) -> dict:
    """read_cf screen.json: printed (pooled b45_step per rule, four against one), arm_medians, and the per-rule ev45 at a Bonferroni level."""
    recs = records("cf")
    seeds = list(range(*SEEDS["cf"]))
    n = len(seeds)
    stored = json.loads((RUNS / "cf_remote/cf_screen/screen.json").read_text())
    Ts = {t: table("cf", t, recs) for t in (TOL, TOL_WIDE)}
    arms_ = sorted(a for (_, a) in Ts[TOL])
    rules = [a for a in arms_ if a not in V3W]
    base = ("all_delay", "ttc_net", "b45_step", "events_ge45", "passed", "N")
    rcf.ARR.clear()
    for a in arms_:
        for k in base + STAND_INS:
            rcf.ARR[(a, k)] = np.array([val(Ts[TOL][("E30", a)][s], k, f"E30|{a} {s}") for s in seeds])
        for k in STAND_INS[:4]:
            rcf.ARR[(a, f"{k}@{TOL_WIDE:g}")] = np.array([val(Ts[TOL_WIDE][("E30", a)][s], k, f"E30|{a} {s}") for s in seeds])
    rcf.CTX.update(idx=np.random.default_rng(r6.RNG).integers(0, n, (r6.B, n)).astype(np.int32), pct=rcf.MAIN["pct"], lv=rcf.MAIN)
    _G.update(rcf=rcf, arms=arms_, rules=rules)
    P = dict(zip((None,) + PRINTED, pmap(_cf_printed, [None, *PRINTED], workers)))
    bad = diff_tree(P[None], {part: {k: v for k, v in stored["printed"][part].items() if k.endswith("|b45_step")} for part in ("pooled", "four_against_one")})
    if bad:
        raise RuntimeError(f"CF printed: the stored fields do not reproduce screen.json at {bad[:5]}")
    am0 = cf_arm_medians(rcf, rules, base)
    if diff_tree(am0, stored["arm_medians"]):
        raise RuntimeError("CF arm_medians: the stored fields do not reproduce screen.json")
    plab = lambda p: {k.split("|")[0]: sign_label(*v["ci"]) for k, v in p["pooled"].items()}
    flab = lambda p: {k.split("|")[0]: sign_label(*v["ci95"]) for k, v in p["four_against_one"].items()}
    out = {"n": n, "printed": {"stored": {"pooled": plab(P[None]), "four_against_one": flab(P[None])}, "variants": {}}}
    for k in PRINTED:
        pl, fl = plab(P[k]), flab(P[k])
        out["printed"]["variants"][k] = {"pooled": {a: {"pt": P[k]["pooled"][f"{a}|b45_step"]["pt"], "ci": P[k]["pooled"][f"{a}|b45_step"]["ci"], "label": pl[a]} for a in rules},
                                         "pooled_changed": [a for a in rules if pl[a] != out["printed"]["stored"]["pooled"][a]],
                                         "four_against_one": {w: {**P[k]["four_against_one"][f"{w}|b45_step"], "label": fl[w]} for w in V3W},
                                         "four_against_one_changed": [w for w in V3W if fl[w] != out["printed"]["stored"]["four_against_one"][w]]}
    # arm medians: how many of the 26 rules brake less and more than v3w on each measure
    am = {m["arm"]: m for m in cf_arm_medians(rcf, rules, ("all_delay", "b45_step", "events_ge45") + PRINTED)}
    rank = lambda k: {"v3w": am["v3w"][k], "rules_below_v3w": sorted(a for a in rules if am[a][k] < am["v3w"][k]), "rules_above_v3w": sorted(a for a in rules if am[a][k] > am["v3w"][k])}
    out["arm_medians"] = {"per_arm": am, "v3w_against_rules": {k: rank(k) for k in ("b45_step", "events_ge45") + PRINTED}}
    # verification.md:32: the per-rule ev45 at a Bonferroni level over 26
    rcf.CTX["pct"] = BONF
    try:
        ev = ("events_ge45", "ev_reach45", "ev_beyond45", f"ev_reach45@{TOL_WIDE:g}", f"ev_beyond45@{TOL_WIDE:g}")
        B = {k: {a: {x: v for x, v in rcf.edge(a, k).items() if x in ("pt", "lo", "hi")} for a in rules} for k in ev}
    finally:
        rcf.CTX["pct"] = rcf.MAIN["pct"]
    worse = {k: sorted(a for a in rules if sign_label(B[k][a]["lo"], B[k][a]["hi"]) == "worse") for k in ev}
    better = {k: sorted(a for a in rules if sign_label(B[k][a]["lo"], B[k][a]["hi"]) == "better") for k in ev}
    out["ev45_bonferroni"] = {"percentiles": BONF, "reproduces_only_3ex1_worse": worse["events_ge45"] == ["3ex1"], "worse": worse, "better": better, "per_rule": B}
    if not out["ev45_bonferroni"]["reproduces_only_3ex1_worse"]: # spec §9.1: no class reading without the stored one
        out["ev45_bonferroni"] = {k: out["ev45_bonferroni"][k] for k in ("percentiles", "reproduces_only_3ex1_worse")} | {"worse": {"events_ge45": worse["events_ge45"]}}
    return out


def printed(workers: int) -> dict:
    """Spec §9.2: the printed outputs of read_c1 and read_cf on rows with side files, on the stored field and on every stand-in."""
    rc, rcf, r6 = readers()
    return {"c1_screen": c1_printed(rc, r6, workers), "c1_checks_b": c1_check_b_printed(), "cf_screen": cf_printed(rc, rcf, r6, workers),
            "not_recomputable": {"analysis/round2/measure2.py:205": "round 2 measurement pack: its side files hold no event array",
                                 "analysis/c1/read_c1.py:89-93": "a row identity check, not a reading", "analysis/c1/c1.py:46": "a row identity key, not a reading",
                                 "analysis/planb/read6_regress.py:15": "compares two read6 outputs field by field"}}


# thread 1 Moderate 3

def model() -> dict:
    by = defaultdict(list)
    for d in records("s6"):
        if d["name"].endswith("|nc"):
            by[d["name"].split("|")[0]].append(d)
    out = {}
    for cell, rs in by.items():
        x = {c: np.sum([d["side"]["x32"][c] for d in rs], axis=0) for c in CLASSES}
        t = {c: np.sum([d["side"]["tol"][f"{TOL:g}"][c] for d in rs], axis=0) for c in CLASSES}
        km = {c: sum(d["dist_c"][c] for d in rs) / 1000.0 for c in CLASSES}
        out[cell] = {"runs": len(rs), "arm": "no control"} | {c: {"vehicle_km": km[c], "events": int(x[c][0]), "reach45": int(t[c][0]), "beyond45": int(t[c][1]),
                     "events_per_1000_km": 1000.0 * x[c][0] / km[c], "reach45_per_1000_km": 1000.0 * t[c][0] / km[c], "beyond45_per_1000_km": 1000.0 * t[c][1] / km[c],
                     "at_cap_events": int(x[c][4]), "at_cap_share_multiple_of_0.5_s": float(x[c][5] / x[c][4]) if x[c][4] else None,
                     "all_events_share_multiple_of_0.5_s": float(x[c][7] / x[c][0]) if x[c][0] else None} for c in CLASSES}
    return out


# plant score with and without its `hard` part (b45_net)

def plant() -> dict:
    from v5b2.freeway import evaluate as ev
    d = RUNS / "plant_v1/sweep"
    no_hard = tuple(m for m in ev.METRICS if m[0] != "hard")
    out = {"metrics": [m[0] for m in ev.METRICS], "stages": {}}
    for s in ("a", "b", "c", "d", "d2", "d3"):
        rows = [json.loads(x) for x in (d / f"stage_{s}.jsonl").open()]
        full = ev.score(rows)
        with mock.patch.object(ev, "METRICS", no_hard):
            part = ev.score(rows)
        f = d / f"stage_{s}_score.json"
        if f.is_file():
            st = json.loads(f.read_text())
            bad = [k for k in st if not same(st[k]["S"], full[k]["S"])]
            if bad:
                raise RuntimeError(f"plant stage {s}: stored scores not reproduced for {bad[:5]}")
        names = [k for k in full if k != "base"]
        rank = lambda sc: sorted(names, key=lambda k: -sc[k]["S"])
        pos_f, pos_p = {k for k in names if full[k]["S"] > 0}, {k for k in names if part[k]["S"] > 0}
        out["stages"][s] = {"rows": len(rows), "settings": len(names), "stored_scores_reproduced": f.is_file(),
                            "improving_with_hard": len(pos_f), "improving_without_hard": len(pos_p), "improving_only_with_hard": sorted(pos_f - pos_p), "improving_only_without_hard": sorted(pos_p - pos_f),
                            "top5_with_hard": rank(full)[:5], "top5_without_hard": rank(part)[:5], "top1_same": rank(full)[:1] == rank(part)[:1],
                            "hard_part": {k: full[k].get("hard") for k in rank(full)[:5]}, "S_with": {k: full[k]["S"] for k in rank(full)[:5]}, "S_without": {k: part[k]["S"] for k in rank(full)[:5]}}
    return out


def delay_ref() -> dict:
    """The class reference values, and the fleet-share assumption checked on S6 rows (ALKS share 50 %)."""
    T = table("s6")
    arms_ = ("nc", "p333", "w0u250", "3E-C_TRUCK")
    out = {"inverse_speed_s_per_m": H, "reference_speed_m_s": {k: {c: 1.0 / v for c, v in x.items()} for k, x in H.items()}, "fleet_shares": {"truck": TRUCK_SHARE, "alks_s6": 0.5}}
    out["s6_distance_shares"] = {f"{c}|{a}": {"truck": float(np.median([x["truck_dist_share"] for x in T[(c, a)].values()])), "alks": float(np.median([x["alks_dist_share"] for x in T[(c, a)].values()])),
                                              "ratio_cls_to_stored": float(np.median([x["all_delay_cls"] / x["all_delay"] for x in T[(c, a)].values()])),
                                              "ratio_cap_to_stored": float(np.median([x["all_delay_cap"] / x["all_delay"] for x in T[(c, a)].values()])),
                                              "ratio_fleet_share_to_class_distances": float(np.median([class_delay(x["N"], fleet_dist(x["dist_step"], 0.5), H["desired"]) / x["all_delay_cls"] for x in T[(c, a)].values()]))}
                                 for c in ("S", "TRUCK") for a in arms_}
    return out


STEPS = {"coverage": coverage, "arms": arms, "c1": c1, "c1_checks": c1_checks, "cf": cf, "s6": s6, "s6_S": lambda w: s6(w, "S"), "t1116": t1116, "v505": v505,
         "vv": vv, "jerk": jerk, "printed": printed}
PLAIN = {"repro": repro, "model": model, "plant": plant, "delay_ref": delay_ref}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("extract", *STEPS, *PLAIN))
    ap.add_argument("study", nargs="?")
    ap.add_argument("--workers", type=int, default=MAX_WORKERS)
    x = ap.parse_args(argv)
    if x.step == "extract":
        extract(x.study, x.workers)
    elif x.step in STEPS:
        write(x.step, STEPS[x.step](min(x.workers, MAX_WORKERS)))
    else:
        write(x.step, PLAIN[x.step]())
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main(sys.argv[1:]))
