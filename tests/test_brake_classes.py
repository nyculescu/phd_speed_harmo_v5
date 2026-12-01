"""T1116 braking classes from the measurement pack and the step trace (pre-run note B1_benchmark_pack.md): the reader on constructed
events, rows and side files, end to end on a synthetic replay folder, and R0 on the stored rows. No simulation runs."""
import contextlib
import copy
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
PATH = [str(p) for p in (ROOT, ROOT / "analysis" / "t1116", ROOT / "analysis" / "t1107")] # as the tools' commands set it
MODS = ("study", "read8", "read16", "brake_classes", "replay_health", "evaluate_slice")
BASE = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6")
stored = pytest.mark.skipif(not (BASE / "eval_all" / "b_0.jsonl").exists() or not (BASE / "reading" / "reading.json").exists(),
                            reason="the benchmark's stored rows and reading are not on this machine")
LIMIT = -4.5100000001 # below -4.51; the side file stores it as float32(-4.51) and the trace rounds it to -4.510
PEAKS = (-3.2, -4.2, -4.495, -4.5, LIMIT, -4.52, -4.6, -5.5, -9.0)
MILD = PEAKS[:6] # no event beyond 4.55 and no step below -5.0
ROADS = ("1", "2", "3", "ramp1", "junction")
MEASURE = "/machine/out/st"
SMALL = {"b": 60, "b8": 40, "b8_small": 20}


@contextlib.contextmanager
def imported():
    """The two tools as their commands import them; other studies' tests leave their own `study` in sys.modules."""
    for m in MODS:
        sys.modules.pop(m, None)
    before = list(sys.path)
    sys.path[:0] = PATH
    try:
        yield SimpleNamespace(bc=__import__("brake_classes"), rh=__import__("replay_health"))
    finally:
        sys.path[:] = before
        for m in MODS:
            sys.modules.pop(m, None)


@pytest.fixture
def mods():
    with imported() as m:
        yield m


@pytest.fixture
def bc(mods):
    return mods.bc


def health() -> dict:
    return {"status": "WARN", "codes": {"H-E1": ["WARN", 1]}, "fatal": [], "first_fail": [], "identities_end": {"I1": 0, "I2_plain": 0, "I2_minus_teleporting": 0, "teleporting": 0},
            "sumo_errors": 0, "sumo_stats": {"teleports": 0}, "teleports_step": 0, "time_to_teleport": "-1", "stuck_max": 0, "stuck_end": 0}


def added(n: int) -> float:
    """n steps of 0.1 s, added one by one as the plant's counters are."""
    x = 0.0
    for _ in range(n):
        x += 0.1
    return x


def record(bc, t: float, a: float, period: str = "rest", cap_age: float = 999.0) -> list:
    r = dict.fromkeys(bc.FIELDS) | {"t": round(t, 2), "veh": "main.7", "a": round(a, 3), "v": 20.0, "road": "1", "lane": 0, "to_end": 100.0, "tau": 1.6,
                                    "tau_rise_age": 999.0, "tau_fall_age": 999.0, "bound": False, "unbound_age": 999.0, "bound_age": 999.0, "level": 1,
                                    "lead_cls": "none", "lead_since": 0.3, "lead_lc_age": 999.0, "own_lc_age": 999.0, "cap_drop_age": cap_age, "over_allowed": -0.5, "period": period}
    return [r[k] for k in bc.FIELDS]


def period(bc, seed: int, t: float) -> str:
    w = bc.slowdown(seed)
    if w is None:
        return "rest"
    return "before" if t < w[0] else "taper" if t < w[0] + 20.0 else "hold" if t < w[1] else "after"


def draw_events(bc, seed: int, arm: str, rng, n: int = 40, limit: bool = True) -> list:
    """Events as (class index, peak, steps, peak time, lane position, road group). 3ex2 gets none beyond 4.55. With `limit`, a
    slowdown brings one automated car's event at the limit step inside its hold."""
    peaks = MILD if arm == "3ex2" else PEAKS
    ev = list(zip(rng.choice(3, n, p=(0.5, 0.35, 0.15)).tolist(), rng.choice(peaks, n).tolist(), rng.integers(1, 8, n).tolist(),
                  np.round(300.1 + 0.1 * rng.integers(0, 14990, n), 1).tolist(), rng.uniform(0.0, 500.0, n).tolist(), rng.choice(ROADS, n).tolist()))
    w = bc.slowdown(seed)
    if w is not None and limit:
        ev.append((1, LIMIT, 3, round(w[0] + 30.0, 1), 50.0, "3"))
    return ev


def trace_of(bc, seed: int, ev: list) -> list:
    """One record per step of every automated car's event beyond 4.51, each at the event's peak."""
    return [record(bc, tp + 0.1 * i, pk, period(bc, seed, tp + 0.1 * i)) for c, pk, n, tp, _, _ in ev if c == 1 and pk < -4.51 for i in range(n)]


def stored_row(bc, seed: int, arm: str, rng, ev: list) -> dict:
    """A stored row: what the registered reader takes, and the plant's counters of these events."""
    tr = trace_of(bc, seed, ev)
    return {"name": f"nominal|{seed}|{arm}", "cfg": {"geom": "r2m3", "ctrl": {"env": {"perturb": {"kind": "random"}}}, "share": 0.3}, "q": 4600.0 + seed % 7, "seed": seed,
            "passed": 2000 + int(rng.integers(0, 60)), "all_delay": 120000.0 + float(rng.normal(0.0, 4000.0)), "delay_p95": 90.0 + float(rng.normal(0.0, 5.0)),
            "ttc_net": float(rng.integers(500, 700)), "ttc2": float(rng.integers(100, 200)), "brake_net": float(rng.integers(1500, 2500)), "b449": float(rng.integers(800, 1100)),
            "b451": float(rng.integers(25, 45)), "jerk": float(rng.uniform(1.8e5, 2e5)), "vs": 500000.0, "a2": float(rng.uniform(2e5, 2.2e5)), "fuel_km": float(rng.uniform(60.0, 70.0)),
            "b45_net": float(rng.integers(900, 1200)), "alks_b449_step": float(rng.uniform(50.0, 80.0)), "collisions": 0, "teleports": 0.0, "pert_log": [],
            "b3_step": added(sum(e[2] for e in ev)), "alks_b3_step": added(sum(e[2] for e in ev if e[0] == 1)), "b45_step": added(sum(e[2] for e in ev if e[1] <= -4.5)),
            "alks_b451_step": added(len(tr)), "alks_b451": float(sum(float(r[0]).is_integer() for r in tr))}


def pack_of(name: str, q: float, seed: int, ev: list, st: Path) -> dict:
    """The pack's row fields for these events; the side file is written to `st` with the pack's array names and types."""
    from v5b2.freeway import measures as me
    row = {}
    for i, c in enumerate(me.CLASSES):
        mine = [e for e in ev if e[0] == i]
        ah, peak = [0] * me.A_N, [0] * (len(me.PEAK_EDGES) - 1)
        for _, pk, n, *_ in mine:
            ah[me.a_bin(pk)] += n
            peak[me.bin_of(pk, me.PEAK_EDGES)] += 1
        row |= {f"m_vh_{c}": [0] * me.V_N, f"m_ah_{c}": ah, f"m_peak_{c}": peak, f"m_events_{c}": len(mine), f"m_event_s_{c}": sum(0.1 * e[2] for e in mine), f"m_cascade_{c}": 0}
    arrays = {"v": np.zeros((3, 4), np.float32), "n": np.ones((3, 4), np.float32)}
    if ev:
        arrays["brk"] = np.array([(c, pk, 0.1 * n, tp, x) for c, pk, n, tp, x, _ in ev], np.float32)
        arrays["brk_road"] = np.array([g for *_, g in ev])
    if not name.endswith("|nc"):
        arrays |= {"dec_ids": np.array(["main.1", "main.2"]), "dec": np.zeros((2, 6), np.int32), "dec_level_s": np.zeros((2, 5), np.int32)}
    f = f"{name.replace('|', '__')}__{q:.0f}__{seed}.npz"
    st.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(st / f, **arrays)
    return row | {"m_st_shape": [3, 4], "m_st_dx": 50.0, "m_st_dt": 10.0, "m_st_file": f}


def fresh_row(bc, old: dict, ev: list, st: Path, measure: str = MEASURE) -> dict:
    """The stored row as a run with both instruments on gives it back."""
    new = copy.deepcopy(old) | {"health": health()} | pack_of(old["name"], old["q"], old["seed"], ev, st) | {"over_trace": trace_of(bc, old["seed"], ev)}
    new["cfg"] |= {"measure": measure, "trace_over": True}
    return new


def write(f: Path, rows) -> None:
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))


def table(m, seeds, limit=lambda seed, arm: True) -> tuple:
    """Stored rows and each run's events, for every arm on these seeds."""
    rng = np.random.default_rng(1)
    old, events = {}, {}
    for s in seeds:
        for a in m.rh.bench_arms():
            ev = draw_events(m.bc, s, a, rng, limit=limit(s, a))
            r = stored_row(m.bc, s, a, rng, ev)
            old[r["name"]], events[r["name"]] = r, ev
    return old, events


def folder(m, tmp: Path, seeds, limit=lambda seed, arm: True) -> SimpleNamespace:
    """A replay folder as `run --pack` leaves it, the stored rows it replays, and each run's events."""
    out, src = tmp / "out", tmp / "stored.jsonl"
    old, events = table(m, seeds, limit)
    fresh = {n: fresh_row(m.bc, r, events[n], out / "st") for n, r in old.items()}
    write(out / "fresh.jsonl", fresh.values())
    write(src, old.values())
    (out / "pack.json").write_text(json.dumps({"measure": MEASURE, "trace_over": True}) + "\n")
    (out / "cpu.txt").write_text("AMD EPYC test\n")
    (out / "wall.jsonl").write_text(json.dumps({"runs": len(fresh), "seconds": 360.0, "workers": 29}) + "\n")
    return SimpleNamespace(out=out, src=src, stored=old, fresh=fresh, events=events, seeds=list(seeds))


def brk(events: list) -> np.ndarray:
    return np.array([(c, pk, d, tp, 10.0) for c, pk, d, tp in events], np.float32).reshape(-1, 5)


# the classes

def test_event_classes_by_the_stored_float32_peak(bc):
    peaks = np.array([-4.5, -4.51, -4.4999, -4.45, -4.52, -4.56, -9.0, -4.44], np.float32)
    P = {k: v.tolist() for k, v in bc.peak_classes(peaks).items()}
    assert P["reach449"] == [True, True, True, False, True, True, True, False] # -4.5 reaches the cap
    assert P["beyond451"] == [False, True, False, False, True, True, True, False] # and is not beyond it; float32(-4.51) is
    assert P["at451"] == [False, True, False, False, False, False, False, False]
    assert P["beyond455"] == [False, False, False, False, False, True, True, False] # the -4.51 step is not in the wide class
    assert P["reach445"] == [True, True, True, False, True, True, True, False] # float32(-4.45) is above -4.45 as a float64
    assert bc.peak_classes(np.float32(LIMIT))["at451"] and not bc.peak_classes(-4.51)["beyond451"] # a float64 -4.51 is no stored peak
    assert bc.AT_PEAK == -4.510000228881836 and bc.AT_PEAK < -4.51
    # the stored float32 of an edge's decimal is not the decimal: each falls on the side its float64 value has
    edge = lambda x, k: bool(bc.peak_classes(np.float32(x))[k])
    assert float(np.float32(-4.49)) == -4.489999771118164 and not edge(-4.49, "reach449") # above -4.49: does not reach
    assert float(np.float32(-4.55)) == -4.550000190734863 and edge(-4.55, "beyond455") # below -4.55: beyond
    assert float(np.float32(-4.45)) == -4.449999809265137 and not edge(-4.45, "reach445")
    assert edge(-4.51, "beyond451") and edge(-4.51, "at451") and edge(-4.5, "reach449") and not edge(-4.5, "beyond451") # float32(-4.5) is -4.5
    lo, hi = np.nextafter(np.float32(-4.51), np.float32(-10.0)), np.nextafter(np.float32(-4.51), np.float32(0.0))
    assert lo < np.float32(-4.51) < hi and hi - lo < 1e-6 and not edge(lo, "at451") and not edge(hi, "at451") # its float32 neighbours are not at -4.51
    assert edge(lo, "beyond451") and not edge(hi, "beyond451") and edge(hi, "reach449")


def test_events_per_class_keep_trucks_apart(bc):
    ev = bc.events(brk([(0, -3.2, 0.5, 400.0), (0, -4.51, 0.2, 500.0), (1, -4.51, 0.3, 600.0), (1, -4.6, 1.0, 700.0), (1, -9.0, 0.1, 710.0), (2, -4.2, 2.0, 800.0), (2, -4.52, 0.4, 900.0)]))
    assert {c: ev[c]["n"] for c in ev} == {"car": 2, "alks": 3, "truck": 2, "all": 7}
    assert ev["car"] | {"s": 0} == {"n": 2, "s": 0, "reach449": 1, "reach445": 1, "beyond451": 1, "beyond455": 0, "at451": 1}
    assert (ev["alks"]["at451"], ev["alks"]["beyond451"], ev["alks"]["beyond455"]) == (1, 3, 2)
    assert (ev["truck"]["at451"], ev["truck"]["beyond451"], ev["truck"]["beyond455"], ev["truck"]["reach449"]) == (0, 1, 0, 1)
    assert ev["all"]["beyond451"] == 5 and ev["all"]["at451"] == 2 and ev["all"]["s"] == pytest.approx(4.5) and ev["truck"]["s"] == pytest.approx(2.4)
    none = bc.events(np.zeros((0, 5), np.float32))
    assert none["all"] == {"n": 0, "s": 0.0, "reach449": 0, "reach445": 0, "beyond451": 0, "beyond455": 0, "at451": 0}
    with pytest.raises(ValueError, match="class index outside"):
        bc.events(brk([(3, -4.0, 0.1, 400.0)]))


def test_a_share_is_the_ratio_of_sums_with_the_learners_range(bc):
    assert bc.pooled([3], [12]) == {"num": 3, "den": 12, "share": 0.25} # a single arm has no range
    x = bc.pooled([1, 0, 6, 2, 1], [10, 5, 10, 0, 25])
    assert x == {"num": 10, "den": 50, "share": 0.2, "range": [0.0, 0.6]} # not the mean of the learners' ratios; a learner with no denominator has no ratio
    assert bc.pooled([0], [0]) == {"num": 0, "den": 0, "share": None} # no event beyond the limit gives no value, not 0
    assert bc.pooled([0, 0], [0, 0]) == {"num": 0, "den": 0, "share": None, "range": None}


# one run

def test_the_side_file_binds_to_its_row_only(bc, tmp_path):
    ev = [(0, -3.2, 5, 400.0, 1.0, "1"), (0, LIMIT, 2, 500.0, 1.0, "2"), (1, -4.6, 4, 600.0, 1.0, "3"), (2, -4.2, 3, 700.0, 1.0, "1"), (1, -4.495, 1, 800.0, 1.0, "1")]
    row = stored_row(bc, 7_526_004, "nc", np.random.default_rng(0), ev) | pack_of("nominal|7526004|nc", 4600.0, 7_526_004, ev, tmp_path)
    arrays = bc.side(tmp_path, row)
    assert {k: (v.dtype.str, v.shape) for k, v in arrays.items()} == {"v": ("<f4", (3, 4)), "n": ("<f4", (3, 4)), "brk": ("<f4", (5, 5)), "brk_road": ("<U1", (5,))}
    b, roads = bc.brk_of(row, arrays)
    assert bc.bind(row, bc.events(b)) == [] and roads.tolist() == ["1", "2", "3", "1", "1"] and bc.event_seconds(row) == []
    other = [(0, -3.2, 5, 400.0, 1.0, "1"), (1, -4.6, 4, 600.0, 1.0, "3"), (1, -4.6, 2, 650.0, 1.0, "3"), (2, -4.2, 3, 700.0, 1.0, "1"), (1, -4.495, 1, 800.0, 1.0, "1")]
    theirs = bc.events(brk([(c, pk, 0.1 * n, tp) for c, pk, n, tp, _, _ in other])) # another run with as many events
    why = bc.bind(row, theirs)
    assert len(why) == 6 and why[:2] == ["car: 1 events in the side file, 2 in the row", "car: the row counts 1 events at or beyond 4.5, outside [0, 0]"]
    assert why[2].startswith("car: 0.5 s of events in the side file, 0.7") and why[5].startswith("alks: 0.7") and why[5].endswith(" s of events in the side file, 0.5 in the row")
    assert why[3:5] == ["alks: 3 events in the side file, 2 in the row", "alks: the row counts 1 events at or beyond 4.5, outside [2, 3]"]
    mine = bc.events(b)
    assert bc.bind(row | {"m_event_s_truck": 0.3005}, mine) == [] and bc.bind(row | {"m_event_s_truck": 0.4}, mine)[0].startswith("truck: 0.3")
    assert row["b45_step"] == pytest.approx(0.6) and bc.bind(row | {"b45_step": 1.2}, mine) == ["b45_step 1.2 outside the histogram bounds [0.0, 1.0]"] # 1.0 s of steps below -4.0
    assert bc.event_seconds(row | {"b3_step": row["b3_step"] + 1e-5})[0].startswith("event seconds of all classes")
    assert bc.event_seconds(row | {"alks_b3_step": row["alks_b3_step"] - 1e-5})[0].startswith("event seconds of automated cars")
    assert bc.event_seconds(row | {"b3_step": row["b3_step"] + 1e-9}) == []


def test_an_absent_brk_is_zero_events_only_if_the_row_counts_none(bc, tmp_path):
    row = stored_row(bc, 7_526_004, "nc", np.random.default_rng(0), []) | pack_of("nominal|7526004|nc", 4600.0, 7_526_004, [], tmp_path)
    arrays = bc.side(tmp_path, row)
    assert "brk" not in arrays
    b, roads = bc.brk_of(row, arrays)
    assert b.shape == (0, 5) and len(roads) == 0 and bc.events(b)["all"]["n"] == 0
    with pytest.raises(ValueError, match="the side file has no brk, the row counts events"):
        bc.brk_of(row | {"m_events_truck": 1}, arrays)
    with pytest.raises(ValueError, match=r"brk has shape \(2, 5\) with 1 road groups"):
        bc.brk_of(row, {"brk": np.zeros((2, 5), np.float32), "brk_road": np.array(["1"])})


def test_a_side_file_that_is_not_named_missing_or_cut_does_not_load(bc, tmp_path):
    ev = [(1, -4.6, 4, 600.0, 1.0, "3")]
    row = stored_row(bc, 7_526_004, "nc", np.random.default_rng(0), ev) | pack_of("nominal|7526004|nc", 4600.0, 7_526_004, ev, tmp_path)
    f = tmp_path / row["m_st_file"]
    cut = f.read_bytes()[:60]
    for spoil in (lambda: f.write_bytes(cut), lambda: f.write_bytes(b""), lambda: f.write_bytes(b"not an archive"), f.unlink):
        spoil()
        with pytest.raises(bc.SIDE_ERRORS):
            bc.side(tmp_path, row)
    with pytest.raises(bc.SIDE_ERRORS, match="no m_st_file in the row"):
        bc.side(tmp_path, {k: v for k, v in row.items() if k != "m_st_file"})
    with pytest.raises(bc.SIDE_ERRORS, match="is not a file name"):
        bc.side(tmp_path, row | {"m_st_file": "../x.npz"})


def test_an_absent_key_raises_and_is_not_read_as_zero(bc):
    ev = [(1, -4.6, 4, 600.0, 1.0, "3")]
    row = stored_row(bc, 7_526_004, "nc", np.random.default_rng(0), ev) | {"m_ah_car": [0] * 30, "m_ah_alks": [4] + [0] * 29, "m_ah_truck": [0] * 30, "over_trace": [],
                                                                           "m_event_s_car": 0.0, "m_event_s_alks": 0.4, "m_event_s_truck": 0.0}
    assert bc.s_below5(row) == {"all": pytest.approx(0.4), "alks": pytest.approx(0.4)}
    for key, f in (("m_ah_truck", bc.s_below5), ("over_trace", bc.trace), ("alks_b451_step", lambda r: bc.trace_bound(r, 0)), ("b3_step", bc.event_seconds), ("m_event_s_car", bc.event_seconds)):
        with pytest.raises(KeyError, match=f"nominal.7526004.nc: no {key} in the row"):
            f({k: v for k, v in row.items() if k != key})
    with pytest.raises(KeyError, match="no b45_step"):
        bc.bind({k: v for k, v in row.items() if k != "b45_step"} | {f"m_{k}_{c}": x for c in bc.CLASSES for k, x in (("peak", [0] * 9), ("event_s", 0.0), ("events", 0))}, bc.events(brk([])))


def test_step_seconds_below_5_are_the_histograms_first_ten_bins(bc):
    ah = lambda bins: [bins.get(i, 0) for i in range(30)]
    row = {"name": "x", "m_ah_car": ah({0: 2, 9: 3, 10: 50}), "m_ah_alks": ah({4: 7, 11: 9}), "m_ah_truck": ah({9: 1, 12: 4})}
    assert bc.s_below5(row) == {"all": pytest.approx(1.3), "alks": pytest.approx(0.7)}


def test_the_trace_counts_steps_at_the_limit_value_and_its_background(bc):
    recs = [record(bc, 400.0, -4.51, "hold", 0.4), record(bc, 400.1, -4.5104, "taper"), record(bc, 400.2, -4.511, "hold"), record(bc, 401.0, -4.52, "rest"), record(bc, 402.0, -4.5204, "rest"),
            record(bc, 402.1, -4.521, "rest"), record(bc, 403.0, -6.0, "after"), record(bc, 404.5, -4.51, "rest", 1.0), record(bc, 405.0, -4.5149, "before", 0.0)]
    t = bc.trace({"name": "x", "over_trace": recs})
    assert t == {"steps": 9, "at": 3, "background": 4, "whole": 5, "period": {"hold": 1, "taper": 1, "rest": 1}, "in_slowdown": 2, "cap_drop": 1} # -4.5149 rounds to -4.515; an age of 1.0 s is not under 1 s
    assert bc.trace({"name": "x", "over_trace": []}) == {"steps": 0, "at": 0, "background": 0, "whole": 0, "period": {}, "in_slowdown": 0, "cap_drop": 0}
    count = lambda *a: bc.trace({"name": "x", "over_trace": [record(bc, 400.0 + i, x, "hold") for i, x in enumerate(a)]})
    assert list(bc.BACKGROUND) == list(range(-4520, -4510)) and count(-4.511, -4.520, -4.521)["background"] == 2 # the ten values end at -4.520
    assert [count(x)["background"] for x in (-4.51, -4.511, -4.512, -4.519, -4.52, -4.521, -4.6)] == [0, 1, 1, 1, 1, 0, 0] and count(-4.512)["at"] == 0 == count(-4.512)["in_slowdown"]
    assert count(-4.51, -4.512)["in_slowdown"] == 1
    assert len(recs[0]) == len(bc.FIELDS) == 26 and (bc.T, bc.A, bc.CAP_AGE, bc.PERIOD) == (0, 2, 23, 25)


def test_a_bad_trace_record_names_its_row(bc):
    good = record(bc, 400.0, -4.6, "hold")
    spoil = lambda k, v: [v if i == k else x for i, x in enumerate(good)]
    for bad in (good[:5], spoil(bc.A, None), spoil(bc.T, "400.0"), spoil(bc.PERIOD, None), spoil(bc.CAP_AGE, None), spoil(bc.A, True), {"t": 400.0}):
        row = {"name": "nominal|7526000|nc", "over_trace": [good, bad], "alks_b451_step": 0.2, "alks_b451": 1.0}
        with pytest.raises(ValueError, match="nominal.7526000.nc: bad trace, record 1 is "):
            bc.trace(row)
        look = bc.first_look(row | {"b3_step": 0.0, "alks_b3_step": 0.0} | {f"m_event_s_{c}": 0.0 for c in bc.CLASSES}, None)
        assert list(look) == ["side file", "trace"] and look["trace"].startswith("nominal|7526000|nc: bad trace, record 1 is ")
    with pytest.raises(ValueError, match="x: bad trace, record 0 is"):
        bc.trace({"name": "x", "over_trace": {"rows": []}})


def test_the_trace_binds_to_the_step_counter_exactly(bc):
    row = lambda s: {"name": "x", "alks_b451_step": s}
    assert added(225) != 22.5 and bc.trace_bound(row(added(225)), 225) is None # a repeated float sum, never the exact product
    assert bc.trace_bound(row(added(1168)), 1168) is None and bc.trace_bound(row(0.0), 0) is None
    assert bc.trace_bound(row(added(225)), 224) == f"224 traced steps, alks_b451_step {added(225)}" # off by one record, either way
    assert bc.trace_bound(row(added(225)), 226) is not None and bc.trace_bound(row(0.0), 1) is not None
    assert bc.trace_bound(row(22.5 + 5e-7), 225) is None and bc.trace_bound(row(22.5 + 2e-6), 225) is not None # float noise passes, a damaged value does not
    assert bc.trace_bound(row(22.54), 225) is not None and bc.trace_bound(row(22.46), 225) is not None # rounds to 225 steps, and is not their sum


def test_the_slowdown_window_is_the_seed_s_draw(bc, tmp_path, monkeypatch):
    assert bc.slowdown(7_526_004) is None and bc.slowdown(7_526_000) == pytest.approx((495.7733324499942, 626.740089438347))
    spec = bc.s8.random_slowdown(7_526_000)
    assert bc.slowdown(7_526_000) == (spec["times"][0], spec["times"][0] + spec["dur"]) and spec["kind"] == "slowdown"
    monkeypatch.setattr(bc.s8, "random_slowdown", lambda seed: {"kind": "slowdown", "edge": "4", "limit_kmh": 40.0, "dur": 100.0, "times": [500.0], "taper": 20.0} if seed == 1 else {"kind": "none"})
    assert bc.slowdown(1) == (500.0, 600.0) and bc.slowdown(2) is None
    ev = [(1, LIMIT, 1, 499.9, 1.0, "2"), (1, LIMIT, 1, 500.0, 1.0, "3"), (0, LIMIT, 1, 599.9, 1.0, "3"), (2, LIMIT, 1, 600.0, 1.0, "junction"), (1, -4.6, 1, 550.0, 1.0, "3")]
    for seed, inside in ((1, 2), (2, None)): # [t0, t1): the on time is inside, the off time is not; a harder event is not at -4.51
        row = stored_row(bc, seed, "nc", np.random.default_rng(0), ev) | pack_of(f"nominal|{seed}|nc", 4600.0, seed, ev, tmp_path) | {"over_trace": trace_of(bc, seed, ev)}
        x = bc.run_values(row, tmp_path)
        assert x["at_in_window"] == inside and x["at_place"] == {"alks|2": 1, "alks|3": 1, "car|3": 1, "truck|junction": 1}
        assert x["bind"] == [] and x["unbound"] is None and x["trace"]["steps"] == 3 and x["trace"]["at"] == 2 and x["ev"]["all"]["at451"] == 4


def test_fresh_rows_are_read_one_at_a_time_and_the_last_line_of_a_name_holds(bc, tmp_path):
    f = tmp_path / "fresh.jsonl"
    write(f, [{"name": "a", "x": 1}, {"name": "b", "x": 2}, {"name": "a", "x": 3}])
    F = bc.Fresh(f)
    assert len(F) == 2 and "a" in F and "c" not in F and F["a"] == {"name": "a", "x": 3} and F.get("b") == {"name": "b", "x": 2} and F.get("c") is None
    assert len(bc.Fresh(tmp_path / "none.jsonl")) == 0 and F.cut is None and bc.Fresh(tmp_path / "none.jsonl").cut is None
    whole = f.read_text()
    f.write_text(whole + '{"name": "c", "x": [1, 2') # a killed run's last line: no row, and named
    F = bc.Fresh(f)
    assert F.cut == "c" and "c" not in F and len(F) == 2 and F.get("c") is None and F["a"] == {"name": "a", "x": 3}
    f.write_text(whole + '{"name": "a", "x": 9') # the last complete line of a name holds
    assert bc.Fresh(f).cut == "a" and bc.Fresh(f)["a"] == {"name": "a", "x": 3}
    f.write_text(whole + '{"na')
    assert bc.Fresh(f).cut == "" and len(bc.Fresh(f)) == 2
    f.write_text(whole + "\n")
    assert bc.Fresh(f).cut is None and len(bc.Fresh(f)) == 2
    f.write_text('{"name": "a", "x": 1}\n{"name": "b", "x"\n{"name": "c", "x": 3}\n')
    with pytest.raises(ValueError, match="line 2 does not parse and is not the last"):
        bc.Fresh(f)
    write(tmp_path / "rows.jsonl", [{"name": "nominal|1|nc", "x": 1}, {"name": "bursts|1|nc", "x": 2}])
    assert bc.stored_rows(tmp_path / "rows.jsonl") == {"nominal|1|nc": {"name": "nominal|1|nc", "x": 1}}
    with pytest.raises(SystemExit, match="no stored rows at"):
        bc.stored_rows(tmp_path / "empty")


# the readings on constructed runs

def run_x(at=(0, 0, 0), beyond=(0, 0, 0), steps=0, at_steps=0, background=0, in_window=None, unbound=None, per=None, place=None) -> dict:
    """One run's values: events at -4.51 and beyond 4.51 per class (car, alks, truck), and the trace's counts."""
    ev = {c: {"n": b, "s": 0.0, "reach449": b, "reach445": b, "beyond451": b, "beyond455": b - a, "at451": a} for c, a, b in zip(("car", "alks", "truck"), at, beyond)}
    ev["all"] = {k: sum(ev[c][k] for c in ("car", "alks", "truck")) for k in ev["car"]}
    return {"ev": ev, "s_below5": {"all": 0.1 * sum(beyond), "alks": 0.1 * beyond[1]}, "bind": [], "unbound": unbound, "at_place": place or {}, "at_in_window": in_window,
            "trace": {"steps": steps, "at": at_steps, "background": background, "whole": 0, "period": per or {}, "cap_drop": at_steps // 2}}


def test_r1_shares_pool_the_learners_and_their_control_is_a_count(bc):
    w, wo = [7_526_000, 7_526_001], [7_526_004] # two scenarios with a slowdown, one without
    S = bc.sets_of(w + wo)
    assert S == {bc.ALL: w + wo, bc.WITH: w, bc.WITHOUT: wo}
    X = {f"nominal|{s}|{a}": run_x(in_window=0 if s in w else None) for s in w + wo for arms in bc.GROUPS.values() for a in arms}
    for s in w:
        X[f"nominal|{s}|nc"] = run_x(at=(1, 8, 0), beyond=(2, 10, 1), in_window=8, place={"alks|1": 8, "car|2": 1})
        for i in range(5):
            X[f"nominal|{s}|V0c{i}"] = run_x(at=(0, i, 0), beyond=(0, 10, 0), in_window=i, place={"alks|1": i})
    X["nominal|7526004|V0c2"] = run_x(at=(0, 1, 0), beyond=(0, 5, 0))
    X["nominal|7526000|M5c0"] = run_x(at=(0, 0, 1), beyond=(0, 0, 1), in_window=0, place={"truck|4": 1})
    X["nominal|7526004|M5c0"] = run_x(at=(0, 0, 0), beyond=(3, 0, 0))
    r = bc.r1(X, S)
    assert r["share"][bc.ALL]["nc"]["all"] == {"num": 18, "den": 26, "share": 18 / 26} and r["share"][bc.ALL]["nc"]["truck"] == {"num": 0, "den": 2, "share": 0.0}
    assert r["share"][bc.WITHOUT]["nc"]["all"] == {"num": 0, "den": 0, "share": None} # no event beyond the limit: no value
    assert r["share"][bc.WITH]["V0"]["alks"] == {"num": 20, "den": 100, "share": 0.2, "range": [0.0, 0.4]}
    assert r["share"][bc.ALL]["V0"]["alks"] == {"num": 21, "den": 105, "share": 0.2, "range": [0.0, 0.4]} # learner 2: 5 of 25
    assert r["share"][bc.WITHOUT]["V0"]["all"] == {"num": 1, "den": 5, "share": 0.2, "range": [0.2, 0.2]}
    assert r["share"][bc.ALL]["3ex1"]["all"] == {"num": 0, "den": 0, "share": None}
    c = r["control"]
    assert c["nc"] == {"at451_per_run_with": 9.0, "at451_per_run_without": 0.0, "supported": True, "reads": "the share that is the -4.51 step"}
    assert c["V0"]["at451_per_run_with"] == 2.0 and c["V0"]["at451_per_run_without"] == 0.2 and not c["V0"]["supported"] and c["V0"]["reads"] == "events peaking at -4.51" # 0.2 is over 1 % of 2.0
    assert c["M5"]["at451_per_run_with"] == 0.1 and c["M5"]["supported"] # 0 without, above 0 with
    assert not c["3ex1"]["supported"] and c["3ex1"]["at451_per_run_with"] == 0.0 # none with a slowdown either: not supported
    X["nominal|7526004|nc"] = run_x(at=(0, 0, 0), beyond=(0, 4, 0))
    assert bc.r1(X, S)["control"]["nc"]["supported"] and bc.r1(X, S)["share"][bc.WITHOUT]["nc"]["all"]["share"] == 0.0
    t = r["trace"]
    assert t["nc"] == {"at451": 18, "in_window": 16, "share_in_window": 16 / 18, "by_class_and_road": {"alks|1": 16, "car|2": 2}}
    assert t["V0"]["at451"] == 20 == t["V0"]["in_window"] and t["M5"] == {"at451": 1, "in_window": 0, "share_in_window": 0.0, "by_class_and_road": {"truck|4": 1}}
    assert t["3ex1"] == {"at451": 0, "in_window": 0, "share_in_window": None, "by_class_and_road": {}}
    only = bc.r1({n: x for n, x in X.items() if "|7526004|" not in n}, bc.sets_of(w))["control"]["nc"]
    assert only["at451_per_run_without"] is None and not only["supported"] # no scenario without a slowdown left: no control


def test_r1_s_control_holds_at_exactly_one_percent(bc):
    w, wo = [7_526_000, 7_526_001], [7_526_004, 7_526_010]
    S = bc.sets_of(w + wo)
    X = {f"nominal|{s}|{a}": run_x(in_window=0 if s in w else None) for s in w + wo for arms in bc.GROUPS.values() for a in arms}
    for s in w:
        X[f"nominal|{s}|nc"] = run_x(at=(0, 100, 0), beyond=(0, 100, 0), in_window=100)
    for s, k in zip(wo, (1, 1)):
        X[f"nominal|{s}|nc"] = run_x(at=(0, k, 0), beyond=(0, k, 0))
    c = bc.r1(X, S)["control"]["nc"]
    assert (c["at451_per_run_with"], c["at451_per_run_without"], c["supported"]) == (100.0, 1.0, True) # exactly 1 %: at most 1 %
    X["nominal|7526010|nc"] = run_x(at=(0, 2, 0), beyond=(0, 2, 0))
    c = bc.r1(X, S)["control"]["nc"]
    assert (c["at451_per_run_with"], c["at451_per_run_without"], c["supported"], c["reads"]) == (100.0, 1.5, False, "events peaking at -4.51") # 1.5 %


def test_r1b_shares_and_the_control_s_number(bc):
    w, wo = [7_526_000], [7_526_004, 7_526_010]
    S = bc.sets_of(w + wo)
    X = {f"nominal|{s}|{a}": run_x() for s in w + wo for arms in bc.GROUPS.values() for a in arms}
    X["nominal|7526000|nc"] = run_x(steps=200, at_steps=60, background=40, per={"hold": 50, "taper": 10})
    X["nominal|7526004|nc"] = run_x(steps=100, at_steps=10, background=20, per={"rest": 10})
    X["nominal|7526010|nc"] = run_x(steps=50, at_steps=2, background=0, per={"rest": 2})
    for i in range(5):
        X[f"nominal|7526000|V0c{i}"] = run_x(steps=100, at_steps=10 * i, background=20, per={"hold": 10 * i})
        X[f"nominal|7526004|V0c{i}"] = run_x(steps=40, at_steps=3, background=10, per={"rest": 3})
    r = bc.r1b(X, S)
    assert r["share"][bc.ALL]["nc"] == {"num": 72, "den": 350, "share": 72 / 350, "at_by_period": {"hold": 50, "rest": 12, "taper": 10}, "at_within_1s_of_cap_drop": 36}
    assert r["share"][bc.WITH]["V0"] == {"num": 100, "den": 500, "share": 0.2, "range": [0.0, 0.4], "at_by_period": {"hold": 100}, "at_within_1s_of_cap_drop": 50}
    assert r["share"][bc.WITHOUT]["V0"]["share"] == pytest.approx(15 / 200) and r["share"][bc.ALL]["3ex1"] == {"num": 0, "den": 0, "share": None, "at_by_period": {}, "at_within_1s_of_cap_drop": 0}
    c = r["control"]
    # nc: N0 = 12, B0 = half of 20 / 10 = 1.0, and 12 <= 2 x 1.0 + 10
    assert c["nc"] == {"N0": 12, "B0": 1.0, "supported": True, "reads": "the share that is the -4.51 step", "N1": 60, "B1": 2.0, "steps_with": 200, "share_with_raw": 0.3, "share_with_net": 0.29}
    assert (c["V0"]["N0"], c["V0"]["B0"]) == (15, 2.5) and c["V0"]["supported"] and c["V0"]["share_with_net"] == pytest.approx((100 - 5.0) / 500) # 15 <= 2 x 2.5 + 10
    assert c["3ex1"] == {"N0": 0, "B0": 0.0, "supported": True, "reads": "the share that is the -4.51 step", "N1": 0, "B1": 0.0, "steps_with": 0, "share_with_raw": None, "share_with_net": None}
    X["nominal|7526010|nc"] = run_x(steps=50, at_steps=3, background=0, per={"rest": 3})
    c = bc.r1b(X, S)["control"]["nc"]
    assert (c["N0"], c["B0"], c["supported"], c["reads"]) == (13, 1.0, False, "steps at -4.51") # 13 > 2 x 1.0 + 10
    X["nominal|7526010|nc"] = run_x(steps=50, at_steps=3, background=10, per={"rest": 3})
    assert bc.r1b(X, S)["control"]["nc"]["supported"] # B0 = 1.5: 13 <= 13


def test_one_unbound_trace_stops_r1b(bc):
    S = bc.sets_of([7_526_000])
    X = {f"nominal|7526000|{a}": run_x(steps=10, at_steps=1) for arms in bc.GROUPS.values() for a in arms}
    X["nominal|7526000|M5c3"] = run_x(steps=10, at_steps=1, unbound="10 traced steps, alks_b451_step 1.1")
    assert bc.r1b(X, S) == {"stopped": "the trace is bad or does not bind to alks_b451_step in 1 runs", "runs": {"nominal|7526000|M5c3": "10 traced steps, alks_b451_step 1.1"}}


def test_r2_medians_and_means_per_run_with_the_stored_medians_beside(bc):
    seeds = [7_526_000, 7_526_001, 7_526_004]
    S = bc.sets_of(seeds)
    X = {f"nominal|{s}|{a}": run_x() for s in seeds for arms in bc.GROUPS.values() for a in arms}
    old = {n: {"name": n, "b449": 900.0, "b451": 10.0, "alks_b451_step": 2.5} for n in X}
    for s, k in zip(seeds, (1, 2, 9)):
        X[f"nominal|{s}|nc"] = run_x(at=(0, k, 0), beyond=(1, 2 * k, 1))
        old[f"nominal|{s}|nc"] |= {"b451": 10.0 * k}
    for i in range(5):
        X[f"nominal|7526004|V0c{i}"] = run_x(beyond=(0, i, 0))
    r = bc.r2(X, S, old)
    nc = r[bc.ALL]["nc"]
    assert nc["runs"] == 3 and nc["beyond451_all"] == {"median": 6.0, "mean": 10.0} and nc["beyond451_alks"] == {"median": 4.0, "mean": 8.0}
    assert nc["beyond455_all"] == {"median": 4.0, "mean": 6.0} and nc["s_below5_alks"] == {"median": pytest.approx(0.4), "mean": pytest.approx(0.8)}
    assert nc["stored_median"] == {"b449": 900.0, "b451": 20.0, "alks_b451_step": 2.5} and set(nc) == {"runs", "stored_median"} | {f"{q}_{c}" for q in bc.R2 for c in ("all", "alks")}
    assert r[bc.WITH]["nc"]["beyond451_all"] == {"median": 5.0, "mean": 5.0} and r[bc.WITHOUT]["nc"]["beyond451_all"] == {"median": 20.0, "mean": 20.0} and r[bc.WITHOUT]["nc"]["runs"] == 1
    assert r[bc.ALL]["V0"]["runs"] == 15 and r[bc.ALL]["V0"]["reach449_all"] == {"median": 0.0, "mean": pytest.approx(10 / 15)} # all the learners' runs
    assert r[bc.WITHOUT]["V0"]["reach449_alks"] == {"median": 2.0, "mean": 2.0}
    with pytest.raises(KeyError, match="no b449 in the row"):
        bc.r2(X, S, {n: {k: v for k, v in x.items() if k != "b449"} for n, x in old.items()})


def test_replacing_b451_changes_that_field_only(bc):
    rows = {"a": {"name": "a", "b451": 15.0, "b449": 900.0, "all_delay": 1.5, "cfg": {"x": 1}}, "b": {"name": "b", "b451": 0.0, "b449": 800.0, "all_delay": 2.5, "cfg": {"x": 1}}}
    X = {"a": run_x(beyond=(1, 4, 2)), "b": run_x(beyond=(0, 1, 0))}
    new = bc.swapped(rows, X, "beyond451")
    assert new == {"a": rows["a"] | {"b451": 7.0}, "b": rows["b"] | {"b451": 1.0}} and rows["a"]["b451"] == 15.0 and all(type(r["b451"]) is float for r in new.values())
    assert bc.swapped(rows, X, "s_below5")["a"]["b451"] == pytest.approx(0.7) and bc.swapped(rows, X, "beyond455")["a"]["b451"] == 7.0
    assert bc.value(X["a"], "beyond451", "alks") == 4 and bc.value(X["a"], "s_below5", "alks") == pytest.approx(0.4)
    assert {key for key, _ in bc.R3.values()} == {"beyond455", "beyond451", "reach449", "s_below5"} and [u for _, u in bc.R3.values()] == ["events per run"] * 3 + ["seconds per run"]


def test_the_totals_rule_in_the_class_s_own_unit(bc):
    """The registered statistic on a class: under 20 per run at the opponent's median it reads totals; an opponent total of 0 is not defined."""
    r16 = bc.r16
    rng = np.random.default_rng(3)
    idx = r16.draw(40, 5, 50, rng)
    P = rng.integers(0, 6, (40, 5)).astype(float)
    for o, totals, unit in ((np.full(40, 30.0), False, 1.0), (np.full(40, 19.0), True, 1.0), (np.full(40, 0.3), True, 0.01)): # 19 events, or 0.3 s, per run: totals
        x = r16.versus({m: P * unit for m in r16.RULE}, {m: o for m in r16.RULE}, idx)[bc.BRAKING]
        e = bc.entry(x, P * unit, o)
        assert x["totals"] is totals and e["mode"] == ("totals" if totals else "medians") and e["den"] == (o.sum() if totals else 30.0)
        assert e["reads"] == "above 0" and e["lower_end_above_-5"] is True and set(e) == {"e", "lo", "hi", "den", "mode", "reads", "lower_end_above_-5"}
    zero = np.zeros(40)
    x = r16.versus({m: P for m in r16.RULE}, {m: zero for m in r16.RULE}, idx)[bc.BRAKING]
    assert bc.entry(x, P, zero) == {"not_defined": "not defined (opponent total 0)", "mode": "totals", "totals": {"first": float(P.sum(0).mean()), "opponent": 0.0}}
    line = lambda lo, hi: bc.entry({"e": (lo + hi) / 2, "lo": lo, "hi": hi, "den": 50.0, "totals": True}, P, zero)
    assert [line(*x)["reads"] for x in ((0.1, 3.0), (-2.0, 2.0), (-9.0, -0.1), (0.0, 1.0), (-1.0, 0.0))] == ["above 0", "includes 0", "below 0", "includes 0", "includes 0"]
    assert [line(*x)["lower_end_above_-5"] for x in ((-4.9, 0.0), (-5.0, 0.0), (-30.0, -20.0))] == [True, False, False]


def test_an_entry_differs_beyond_1e_9_or_in_its_mode(bc):
    per = lambda **k: {"p vs q": {"per": {"m": {"e": 1.0, "lo": 0.5, "hi": 2.0, "den": 10.0, "totals": False} | k}}}
    assert bc.differs(per(), per(), ["m"]) == [] and bc.differs(per(e=1.0 + 5e-10), per(), ["m"]) == [] and bc.worst(per(e=1.0 + 5e-10), per(), ["m"]) == pytest.approx(5e-10)
    assert bc.differs(per(lo=0.5 + 2e-9), per(), ["m"]) == [f"p vs q, m, lo: {0.5 + 2e-9!r} here, 0.5 in the reference"]
    assert bc.differs(per(totals=True), per(), ["m"]) == ["p vs q, m: totals True here, False in the reference"]
    nan = float("nan")
    assert bc.differs(per(e=nan, lo=nan, hi=nan), per(e=nan, lo=nan, hi=nan), ["m"]) == [] and len(bc.differs(per(e=nan), per(), ["m"])) == 1
    assert bc.differs(per() | {"r vs q": {}}, per(), ["m"]) == ["pairs differ: ['r vs q']"] and bc.differs(per(e=9.0), per(), []) == []


# end to end on a synthetic replay folder

@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """129 benchmark seeds (97 with a slowdown, 32 without) under all 15 arms: stored rows, the folder of a run with both
    instruments on, and the registered reader's reading of the stored rows with few resamples."""
    with imported() as m:
        w = folder(m, tmp_path_factory.mktemp("replay"), list(m.bc.SEEDS_BENCH)[:129])
        _, res = m.bc.r16.reading(w.stored, partial=True, b_hold=10, **SMALL)
        w.reading = w.out.parent / "reading.json"
        w.reading.write_text(json.dumps(res))
        return w


def peaks32(ev: list) -> np.ndarray:
    return np.array([e[1] for e in ev], np.float32).astype(np.float64)


def compare(m, w, out: Path, *more) -> int:
    return m.rh.main(["compare", str(out), "--stored", str(w.src), "--scenarios", str(len(w.seeds)), "--pack", *more])


def test_the_reader_end_to_end_on_a_synthetic_replay(mods, world, tmp_path, capsys, monkeypatch):
    bc, w = mods.bc, world
    assert compare(mods, w, w.out, "--first-look", "--price", "0.3") == 0
    text = capsys.readouterr().out
    assert "rows that repeat exactly (every stored key, type and value; no key added but health, m_* and cfg.measure, over_trace and cfg.trace_over): 1935 of 1935" in text
    assert "pack and trace changed no stored value in these runs on this CPU model (1935 runs; AMD EPYC test)" in text and text.rstrip().endswith("FIRST LOOK PASS")
    res = bc.read(w.out, w.src, w.reading, seeds=w.seeds, **SMALL)
    assert res["label"] == "post hoc, report-only" and json.loads(json.dumps(res)) == res
    assert res["scenarios"] == {"read": 129, "left_out": [], "sets": {bc.ALL: 129, bc.WITH: 97, bc.WITHOUT: 32}, "runs": 1935, "label": "n = 129; resampling indices are the registered ones"}
    assert res["R0"]["ran"] and {k: (x["scenarios"], x["pairs"], x["entries"]) for k, x in res["R0"]["sets"].items()} == {bc.ALL: (129, 14, 84), bc.WITH: (97, 14, 84), bc.WITHOUT: (32, 14, 84)}
    assert all(x["max_abs_difference"] <= 1e-9 for x in res["R0"]["sets"].values())
    assert set(res["inputs"]) == {"stored", "stored_sha256", "reading", "reading_sha256", "run", "fresh_sha256", "replay_health_sha256", "pack_sha256", "side_files_sha256", "cpu"}
    assert res["inputs"]["side_files_sha256"]["files"] == 1935 and set(res["code_sha256"]) == {"brake_classes.py", "read16.py", "read8.py"}
    # R1 and R2 against counts made here from the events
    nc = {s: w.events[f"nominal|{s}|nc"] for s in w.seeds}
    at = {s: int((peaks32(ev) == np.float64(np.float32(-4.51))).sum()) for s, ev in nc.items()}
    beyond = {s: int((peaks32(ev) < -4.51).sum()) for s, ev in nc.items()}
    slow = {s for s in w.seeds if bc.slowdown(s) is not None}
    assert res["R1"]["share"][bc.ALL]["nc"]["all"] == {"num": sum(at.values()), "den": sum(beyond.values()), "share": sum(at.values()) / sum(beyond.values())}
    assert res["R1"]["share"][bc.WITHOUT]["nc"]["all"]["num"] == sum(n for s, n in at.items() if s not in slow)
    v0 = res["R1"]["share"][bc.WITH]["V0"]["alks"]
    each = [(sum(1 for s in slow for e in w.events[f"nominal|{s}|V0c{i}"] if e[0] == 1 and e[1] == LIMIT), sum(1 for s in slow for e in w.events[f"nominal|{s}|V0c{i}"] if e[0] == 1 and e[1] <= LIMIT))
            for i in range(5)]
    assert (v0["num"], v0["den"]) == (sum(a for a, _ in each), sum(b for _, b in each)) and v0["range"] == [min(a / b for a, b in each), max(a / b for a, b in each)]
    inside = sum(1 for s in slow for e in nc[s] if e[1] == LIMIT and bc.slowdown(s)[0] <= float(np.float32(e[3])) < bc.slowdown(s)[1])
    assert res["R1"]["trace"]["nc"]["at451"] == sum(at[s] for s in slow) and res["R1"]["trace"]["nc"]["in_window"] == inside >= len(slow)
    assert not res["R1"]["control"]["nc"]["supported"] and res["R1"]["control"]["nc"]["reads"] == "events peaking at -4.51" # the synthetic events peak at -4.51 anywhere
    steps = lambda ok: sum(e[2] for ev in nc.values() for e in ev if e[0] == 1 and ok(e[1]))
    assert res["R1b"]["share"][bc.ALL]["nc"]["num"] == steps(lambda pk: pk == LIMIT) and res["R1b"]["share"][bc.ALL]["nc"]["den"] == steps(lambda pk: pk < -4.51)
    c = res["R1b"]["control"]["nc"]
    n0 = sum(e[2] for s, ev in nc.items() if s not in slow for e in ev if e[0] == 1 and e[1] == LIMIT)
    b0 = 0.5 * sum(e[2] for s, ev in nc.items() if s not in slow for e in ev if e[0] == 1 and e[1] == -4.52) / 10
    assert (c["N0"], c["B0"]) == (n0, b0) and c["supported"] is (n0 <= 2 * b0 + 10) and set(res["R1b"]["share"][bc.WITH]["nc"]["at_by_period"]) <= {"before", "taper", "hold", "after"}
    wide = [int((peaks32(ev) < -4.55).sum()) for ev in nc.values()]
    assert res["R2"][bc.ALL]["nc"]["beyond455_all"] == {"median": float(np.median(wide)), "mean": float(np.mean(wide))} and res["R2"][bc.ALL]["V0"]["runs"] == 645
    assert res["R2"][bc.ALL]["nc"]["stored_median"]["b451"] == float(np.median([w.stored[f"nominal|{s}|nc"]["b451"] for s in w.seeds]))
    assert res["R2"][bc.ALL]["3ex2"]["beyond455_all"] == {"median": 0.0, "mean": 0.0} and res["R2"][bc.ALL]["3ex2"]["s_below5_all"]["mean"] == 0.0
    # R3: 10 pairs x 4 classes x 3 scenario sets, each read in its own mode
    ref = json.loads(w.reading.read_text())
    assert {k: (x["scenarios"], sorted(c for c in x if c != "scenarios")) for k, x in res["R3"].items()} == {k: (n, sorted(bc.R3)) for k, n in ((bc.ALL, 129), (bc.WITH, 97), (bc.WITHOUT, 32))}
    assert all(list(res["R3"][k][c]) == bc.PRINTED and len(bc.PRINTED) == 10 for k in bc.SETS for c in bc.R3) and not any("MPC-F2 vs" in p for p in bc.PRINTED)
    wide3, step3, reach3 = (res["R3"][bc.ALL][c] for c in ("events beyond 4.55 (the wide class)", "step seconds below -5.0", "events reaching 4.49"))
    for x in (wide3, step3):
        assert x["V0 vs 3ex2"]["not_defined"] == "not defined (opponent total 0)" and x["V0 vs 3ex2"]["totals"]["opponent"] == 0.0 and x["V0 vs 3ex2"]["totals"]["first"] > 0
        assert x["V0 vs nc"]["mode"] == "totals" and x["V0 vs nc"]["registered_b451"]["mode"] == "medians" and x["V0 vs nc"]["b451_in_class_mode"]["mode"] == "totals"
        assert x["V0 vs nc"]["b451_in_class_mode"]["den"] == sum(w.stored[f"nominal|{s}|nc"]["b451"] for s in w.seeds)
    assert reach3["V0 vs nc"]["mode"] == "medians" and "b451_in_class_mode" not in reach3["V0 vs nc"] and reach3["V0 vs nc"]["den"] >= 20
    assert (wide3["V0 vs nc"]["unit"], step3["V0 vs nc"]["unit"], step3["V0 vs 3ex2"]["unit"]) == ("events per run", "seconds per run", "seconds per run")
    assert all("b451_same_scenarios" not in e and e["registered_b451"] == bc.line(ref_blk[p]["per"][bc.BRAKING]) for k, ref_blk in ((bc.ALL, ref["nominal"]), (bc.WITHOUT, ref["regimes"][bc.WITHOUT]))
               for c in bc.R3 for p, e in res["R3"][k][c].items())
    # the registered reader itself on stored rows whose b451 is the class, counted here from the events
    swapped = {n: r | {"b451": float((peaks32(w.events[n]) < -4.51).sum())} for n, r in w.stored.items()}
    _, theirs = bc.r16.reading(swapped, partial=True, b_hold=10, **SMALL)
    for k, blk in ((bc.ALL, theirs["nominal"]), (bc.WITH, theirs["regimes"][bc.WITH]), (bc.WITHOUT, theirs["regimes"][bc.WITHOUT])):
        for p in bc.PRINTED:
            assert {q: res["R3"][k]["events beyond 4.51"][p][q] for q in ("e", "lo", "hi", "den", "mode")} == bc.line(blk[p]["per"][bc.BRAKING]), (k, p)
    md = bc.markdown(res)
    assert md.startswith("# Braking classes of the T1116 benchmark\n\n**post hoc, report-only.**") and "Lower end above -5 %: yes or no (report-only; not the registered line; the registered verdicts stand)." in md
    assert "10 pairs x 4 classes x 3 scenario sets = 120 intervals, without multiplicity control beyond that level" in md and "not defined (opponent total 0): totals" in md
    assert sum(x.startswith("| ") and " vs " in x for x in md.splitlines()) == 120 and not any(word in md for word in ("win", "pass", "PASS"))
    tables, last = [], False # every row of a table has its header's cells
    for x in md.splitlines():
        if x.startswith("|"):
            tables.append([x]) if not last else tables[-1].append(x)
        last = x.startswith("|")
    assert len(tables) == 9 and all(len({x.count("|") for x in t}) == 1 and len(t) > 2 and set(t[1]) == set("|-") for t in tables)
    assert "alks on 3 " in md and "alks|" not in md and "car|" not in md and "truck|" not in md and "alks|3" in res["R1"]["trace"]["nc"]["by_class_and_road"]

    def keys(x):
        return {k for k in x} | {k for v in x.values() for k in keys(v)} if isinstance(x, dict) else {k for v in x for k in keys(v)} if isinstance(x, list) else set()
    assert not any(k in ("verdict", "failed") or k.startswith("t1108") for k in keys(res)) and {"reads", "registered_b451", "lower_end_above_-5"} <= keys(res["R3"])
    assert f"| code brake_classes.py | {res['code_sha256']['brake_classes.py']} |" in md and f"| fresh_sha256 | {res['inputs']['fresh_sha256']} |" in md
    assert f"| side_files_sha256 | 1935 files, {res['inputs']['side_files_sha256']['sha256']} |" in md and "| cpu | AMD EPYC test |" in md
    assert all(f"| {g} |" in md for g in bc.GROUPS) and md.count("| nc |") == 12 and md.count(" vs nc |") == 24 # no control is in every table: R1 3 + 1 + 1, R1b 3 + 1, R2 3, R3 its pairs
    # the command writes both files; on a folder that is not the 500 scenarios' it refuses
    with pytest.raises(SystemExit, match="is not the comparison of this fresh.jsonl with the pack and the trace on 500 scenarios"):
        bc.main(["read", str(w.out), "--stored", str(w.src), "--reading", str(w.reading), "--out", str(tmp_path / "x")])
    monkeypatch.setattr(bc, "read", lambda run, old, reading: res)
    assert bc.main(["read", str(w.out), "--stored", str(w.src), "--reading", str(w.reading), "--out", str(tmp_path / "r")]) == 0
    assert json.loads((tmp_path / "r" / "brake_classes.json").read_text()) == res and (tmp_path / "r" / "brake_classes.md").read_text() == md
    with pytest.raises(SystemExit, match="read needs RUN; r0 takes none"):
        bc.main(["read", "--out", str(tmp_path / "r")])
    capsys.readouterr()


def test_a_scenario_with_a_differing_row_leaves_every_reading(mods, world, tmp_path, capsys):
    bc, w = mods.bc, world
    out = tmp_path / "out"
    shutil.copytree(w.out, out)
    gone, name = w.seeds[1], f"nominal|{w.seeds[1]}|M5c2"
    assert bc.slowdown(gone) is not None
    fresh = copy.deepcopy(w.fresh)
    fresh[name]["all_delay"] += 0.5
    write(out / "fresh.jsonl", fresh.values())
    assert compare(mods, w, out) == 1
    verdict = json.loads((out / "replay_health.json").read_text())
    assert verdict["left_out"] == {str(gone): [name]} and verdict["exact"] == 1934 and list(verdict["differing"]) == [name]
    assert f"scenarios left out of the readings (a row differs, is missing, or lacks its pack or trace): 1 ['{gone}']" in capsys.readouterr().out
    res = bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    assert res["R0"] == {"ran": False, "why": "1 scenarios are left out; R0 is a test on all 129"}
    assert res["scenarios"] == {"read": 128, "left_out": [gone], "sets": {bc.ALL: 128, bc.WITH: 96, bc.WITHOUT: 32}, "runs": 1920, "label": "n = 129 - 1; resampling indices are not the registered ones"}
    kept = [s for s in w.seeds if s != gone]
    at = sum(int((peaks32(w.events[f"nominal|{s}|nc"]) == np.float64(np.float32(-4.51))).sum()) for s in kept)
    assert res["R1"]["share"][bc.ALL]["nc"]["all"]["num"] == at and res["R2"][bc.ALL]["nc"]["runs"] == 128 and res["R2"][bc.WITH]["V0"]["runs"] == 480 # under all 15 arms
    assert res["R1b"]["share"][bc.ALL]["nc"]["den"] == sum(e[2] for s in kept for e in w.events[f"nominal|{s}|nc"] if e[0] == 1 and e[1] < -4.51)
    # the b451 line and the class come from one generator state on the 128 scenarios; the registered line is printed as well
    ref = json.loads(w.reading.read_text())
    rest = {n: r for n, r in w.stored.items() if f"|{gone}|" not in n}
    _, same = bc.r16.reading(rest, partial=True, b_hold=10, **SMALL)
    _, theirs = bc.r16.reading({n: r | {"b451": float((peaks32(w.events[n]) < -4.55).sum())} for n, r in rest.items()}, partial=True, b_hold=10, **SMALL)
    wide = "events beyond 4.55 (the wide class)"
    assert res["R3"][bc.ALL]["scenarios"] == 128 and res["R3"][bc.WITH]["scenarios"] == 96
    for k, pick in ((bc.ALL, lambda x: x["nominal"]), (bc.WITH, lambda x: x["regimes"][bc.WITH])):
        for p in bc.PRINTED:
            e = res["R3"][k][wide][p]
            assert e["b451_same_scenarios"] == bc.line(pick(same)[p]["per"][bc.BRAKING]) and e["registered_b451"] == bc.line(pick(ref)[p]["per"][bc.BRAKING]), (k, p)
            if "not_defined" not in e:
                assert {q: e[q] for q in ("e", "lo", "hi", "den", "mode")} == bc.line(pick(theirs)[p]["per"][bc.BRAKING]), (k, p)
    assert res["R3"][bc.ALL][wide]["V0 vs nc"]["b451_same_scenarios"] != res["R3"][bc.ALL][wide]["V0 vs nc"]["registered_b451"]
    md = bc.markdown(res)
    assert "Not run: 1 scenarios are left out; R0 is a test on all 129." in md and "(n = 129 - 1; resampling indices are not the registered ones)" in md and f"[{gone}]" in md
    assert f"| {bc.ALL} (n = 128) | {wide} | V0 vs nc |" in md


def test_too_few_scenarios_of_a_kind_are_not_read(mods, world, tmp_path, capsys):
    """Three scenarios without a slowdown leave 29 of them: under the registered reader's 30, so R3 does not read that set."""
    bc, w = mods.bc, world
    out = tmp_path / "out"
    shutil.copytree(w.out, out)
    gone = [s for s in w.seeds if bc.slowdown(s) is None][:3]
    write(out / "fresh.jsonl", [r for n, r in w.fresh.items() if not any(n == f"nominal|{s}|nc" for s in gone)])
    assert compare(mods, w, out) == 1
    assert json.loads((out / "replay_health.json").read_text())["left_out"] == {str(s): [f"nominal|{s}|nc"] for s in gone} # a missing row leaves its scenario out too
    res = bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    assert res["scenarios"]["sets"] == {bc.ALL: 126, bc.WITH: 97, bc.WITHOUT: 29} and res["R3"][bc.WITHOUT] == {"not_read": "under 30 scenarios, as the registered reader"}
    assert res["R3"][bc.WITH]["scenarios"] == 97 and res["R1"]["share"][bc.WITHOUT]["nc"]["all"]["den"] > 0 and "not read: under 30 scenarios" in bc.markdown(res)
    capsys.readouterr()


def test_an_unbound_trace_stops_r1b_and_a_side_file_of_another_run_stops_the_reader(mods, world, tmp_path, capsys):
    bc, w = mods.bc, world
    out = tmp_path / "out"
    shutil.copytree(w.out, out)
    name = next(n for n, r in w.fresh.items() if len(r["over_trace"]) > 3)
    fresh = copy.deepcopy(w.fresh)
    del fresh[name]["over_trace"][1]
    write(out / "fresh.jsonl", fresh.values())
    assert compare(mods, w, out) == 0 # the identity verdict does not read the trace's content
    assert compare(mods, w, out, "--first-look") == 1
    text = capsys.readouterr().out
    assert "traced steps equal alks_b451_step: 1 rows fail" in text and f"    {name}: {len(fresh[name]['over_trace'])} traced steps, alks_b451_step" in text and text.rstrip().endswith("FIRST LOOK FAILED")
    res = bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    assert res["R1b"]["stopped"] == "the trace is bad or does not bind to alks_b451_step in 1 runs" and list(res["R1b"]["runs"]) == [name]
    assert res["R0"]["ran"] and res["R1"]["share"][bc.ALL]["nc"]["all"]["den"] > 0 and "Not reported: the trace is bad or does not bind to alks_b451_step in 1 runs" in bc.markdown(res)
    # the comparison's file is of another fresh.jsonl: refused
    write(out / "fresh.jsonl", w.fresh.values())
    with pytest.raises(SystemExit, match="is not the comparison of this fresh.jsonl"):
        bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    # a side file that loads and is another run's
    a, b = (out / "st" / w.fresh[f"nominal|{w.seeds[0]}|{arm}"]["m_st_file"] for arm in ("3ex1", "3ex2"))
    shutil.copyfile(b, a)
    assert compare(mods, w, out) == 0
    with pytest.raises(SystemExit, match="1 side files do not bind to their rows; the reader stops"):
        bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    (out / "replay_health.json").unlink()
    with pytest.raises(SystemExit, match="run `replay_health.py compare RUN --pack --scenarios 129` first"):
        bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    capsys.readouterr()


def test_a_bad_trace_record_or_a_cut_last_line_ends_in_no_traceback(mods, world, tmp_path, capsys):
    bc, w = mods.bc, world
    out = tmp_path / "out"
    shutil.copytree(w.out, out)
    name = next(n for n, r in w.fresh.items() if len(r["over_trace"]) > 3)
    fresh = copy.deepcopy(w.fresh)
    fresh[name]["over_trace"][2][bc.A] = None
    write(out / "fresh.jsonl", fresh.values())
    assert compare(mods, w, out, "--first-look") == 1
    text = capsys.readouterr().out
    assert "the row holds over_trace and every record is a trace record: 1 rows fail" in text and f"    {name}: {name}: bad trace, record 2 is [" in text and text.rstrip().endswith("FIRST LOOK FAILED")
    assert compare(mods, w, out) == 0 # 26 fields: the identity verdict does not read them
    res = bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    assert res["R1b"]["stopped"] == "the trace is bad or does not bind to alks_b451_step in 1 runs" and res["R1b"]["runs"][name].startswith(f"{name}: bad trace, record 2 is [")
    assert res["R0"]["ran"] and res["scenarios"]["read"] == 129 and res["R2"][bc.ALL]["nc"]["runs"] == 129
    lines = (out / "fresh.jsonl").read_text().splitlines()
    last = json.loads(lines[-1])["name"]
    (out / "fresh.jsonl").write_text("\n".join(lines[:-1]) + "\n" + lines[-1][:400]) # the run was killed while it wrote its last row
    assert compare(mods, w, out) == 1
    verdict = json.loads((out / "replay_health.json").read_text())
    assert verdict["missing"] == [last] and verdict["cut_last_line"] == last and verdict["left_out"] == {str(w.seeds[-1]): [last]}
    assert f"the last line of fresh.jsonl does not parse and is no row: {last}" in capsys.readouterr().out
    res = bc.read(out, w.src, w.reading, seeds=w.seeds, **SMALL)
    assert res["scenarios"]["read"] == 128 and res["scenarios"]["left_out"] == [w.seeds[-1]] and not res["R0"]["ran"]
    capsys.readouterr()


def test_r0_stops_the_reader_when_a_stored_entry_is_not_reproduced(mods, world, tmp_path, capsys, monkeypatch):
    bc, w = mods.bc, world
    res = bc.run_r0(w.src, w.reading, seeds=w.seeds, **SMALL)
    assert res["mode"] == "R0 on the stored rows" and res["R0"]["ran"] and list(res["R0"]["sets"]) == list(bc.SETS) and "R1" not in res and "## R1" not in bc.markdown(res)
    assert f"| reading_sha256 | {bc.sha(w.reading)} |" in bc.markdown(res) and bc.markdown(res).startswith("# Braking classes of the T1116 benchmark\n\n**post hoc, report-only.**")
    ref = json.loads(w.reading.read_text())
    ref["regimes"][bc.WITHOUT]["M5 vs 3ex1"]["per"]["jerk"]["hi"] += 1e-8
    other = tmp_path / "reading.json"
    other.write_text(json.dumps(ref))
    with pytest.raises(SystemExit, match="R0, no slowdown: 1 entries are not the stored reading's; the reader stops. First: .'M5 vs 3ex1, jerk, hi: "):
        bc.run_r0(w.src, other, seeds=w.seeds, **SMALL)
    ref = json.loads(w.reading.read_text())
    ref["nominal"]["V0 vs nc"]["per"][bc.BRAKING]["lo"] += 1e-8 # the braking line itself is compared
    other.write_text(json.dumps(ref))
    with pytest.raises(SystemExit, match="R0, All scenarios: 1 entries are not the stored reading's; the reader stops. First: .'V0 vs nc, braking harder than the limit, lo: "):
        bc.run_r0(w.src, other, seeds=w.seeds, **SMALL)
    with pytest.raises(SystemExit, match="R0, All scenarios: "): # other resamples than the reading's: not its entries
        bc.run_r0(w.src, w.reading, seeds=w.seeds, b=61, b8=40, b8_small=20)
    few = {n: r for n, r in w.stored.items() if r["seed"] in w.seeds[:96]} # 21 scenarios without a slowdown
    other.write_text(json.dumps(bc.r16.reading(few, partial=True, b_hold=10, **SMALL)[1]))
    with pytest.raises(SystemExit, match="R0: no slowdown has under 30 scenarios and is not read"):
        bc.run_r0(w.src, other, seeds=w.seeds[:96], **SMALL)
    # the reader's own guards: a class that moves another measure, indices that are not the block's, a left-out seed it does not read
    assert compare(mods, w, w.out) == 0
    monkeypatch.setattr(bc, "swapped", lambda rows, X, key: {n: {**r, "b451": float(bc.value(X[n], key)), "passed": r["passed"] + 1} for n, r in rows.items()})
    with pytest.raises(SystemExit, match="R3, All scenarios, events beyond 4.55 .the wide class.: replacing b451 moved [0-9]+ other entries; the reader stops"):
        bc.read(w.out, w.src, w.reading, seeds=w.seeds, **SMALL)
    monkeypatch.undo()
    real = bc.registered

    def other_indices(*a):
        for name, ids, blocks, (idx5, idx1) in real(*a):
            yield name, ids, blocks, ((np.zeros_like(idx5[0]), idx5[1]), idx1)
    monkeypatch.setattr(bc, "registered", other_indices)
    with pytest.raises(SystemExit, match="All scenarios: the reader's own resampling indices are not the block's; the reader stops"):
        bc.run_r0(w.src, w.reading, seeds=w.seeds, **SMALL)
    monkeypatch.undo()
    verdict = json.loads((w.out / "replay_health.json").read_text())
    (w.out / "replay_health.json").write_text(json.dumps(verdict | {"left_out": {"7526400": ["nominal|7526400|nc"]}}))
    with pytest.raises(SystemExit, match=r"left-out scenarios outside the seeds read: \[7526400\]"):
        bc.read(w.out, w.src, w.reading, seeds=w.seeds, **SMALL)
    assert compare(mods, w, w.out) == 0 # the folder's verdict as it was
    capsys.readouterr()


# on the stored benchmark rows

@stored
def test_r0_on_the_stored_rows_is_the_stored_reading(bc):
    """About two minutes: the registered reader's 10,000 resamples on three scenario sets."""
    res = bc.run_r0(BASE / "eval_all", BASE / "reading" / "reading.json")
    assert res["scenarios"] == 500 and res["R0"]["ran"] and res["R0"]["tolerance"] == 1e-9
    assert {k: (x["scenarios"], x["pairs"], x["entries"]) for k, x in res["R0"]["sets"].items()} == {bc.ALL: (500, 14, 84), bc.WITH: (342, 14, 84), bc.WITHOUT: (158, 14, 84)}
    assert all(x["max_abs_difference"] <= 1e-9 for x in res["R0"]["sets"].values())


@stored
def test_the_stored_scenario_sets_and_a_class_equal_to_b451(bc):
    rows = bc.stored_rows(BASE / "eval_all")
    seeds = list(bc.SEEDS_BENCH)
    assert len(rows) == 7500 and {k: len(v) for k, v in bc.sets_of(seeds).items()} == {bc.ALL: 500, bc.WITH: 342, bc.WITHOUT: 158}
    sets = bc.scenario_sets(seeds)
    assert list(sets) == [bc.ALL, *bc.r16.REGIMES] and len(sets[bc.WITH]) == 342 and len(sets[bc.WITHOUT]) == 158 # the registered reader reads all nine regimes
    assert all(bool(rows[f"nominal|{s}|nc"]["pert_log"]) is (bc.slowdown(s) is not None) for s in seeds) # the rows' own logs give the same two sets
    for key in ("b449", "b451", "alks_b451_step", "alks_b451", "b3_step", "alks_b3_step", "b45_step"):
        assert all(key in r for r in rows.values()), key # read without a default
    X = {n: {"ev": {"all": {"beyond451": r["b451"]}}} for n, r in rows.items()}
    assert bc.swapped(rows, X, "beyond451") == rows # the class set to the stored b451 is the stored rows, so its reading is R0's
