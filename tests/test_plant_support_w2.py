"""Wave 2 of the v5b2 audit (2026-11-26), batch plant_support: F3, F8 (disturbances), A7, HANDOFFS 16 and 38, B4 (pack fields).

Old behaviour is read from commit BASE with `git show`, so each comparison is against the code that made the stored rows.
Network builds run netconvert into a temporary cache (no simulation); the stored cache is only read."""
import ast
import dataclasses
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from v5b2.bottleneck import incidents
from v5b2.freeway import disturbances as pt, environments as be, measures as me, merge_bind_check as bm, network as corridor
from v5b2.freeway import reference_day as rd, vehicles as fl
from v5b2.sim.paths import NET_CACHE

ROOT = Path(__file__).resolve().parent.parent
BASE = "07cb891"
STORED_CODES = ("0936835b03fc", "3ce70e0a5a33", "b2846b912e4b", "8293e362dbd0") # code_id values in stored day and bind outputs
M32_LANES = {"1_0": 3000.0, "2_0": 498.3, "3a_0": 294.72, "3_0": 1196.0, "4_0": 1000.0, "4_1": 1000.0, "5_0": 500.0}
R2M3_LANES = {"1_0": 3000.0, "2_0": 498.3, "3a_0": 294.72, "3_0": 1194.3, "4a_0": 294.72, "4_0": 996.0, "4_1": 996.0, "5_0": 500.0}


def old_module(name: str, path: str, tmp_path: Path):
    """The module at BASE, loaded under its own name; its imports resolve to today's packages."""
    r = subprocess.run(["git", "-C", str(ROOT), "show", f"{BASE}:{path}"], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"commit {BASE} is not in this clone")
    f = tmp_path / f"old_{name}.py"
    f.write_text(r.stdout)
    spec = importlib.util.spec_from_file_location(f"old_{name}", f)
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m # dataclasses look their module up while the class is built
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def plant_settings(monkeypatch):
    """bm.setup writes module settings of `vehicles`; they are put back after the test."""
    for k in ("HDV_TAU_SCALE", "HDV_ASL_SCALE", "INCIDENT_TAU_FACTOR", "B_ALKS_SHARE", "ALKS_EXPLICIT"):
        monkeypatch.setattr(fl, k, getattr(fl, k))
    monkeypatch.setattr(fl, "CAV_MODELS", dict(fl.CAV_MODELS))


# F3: code_id

def copy_tree(dst: Path) -> Path:
    root = ROOT / "v5b2"
    for d in rd.CODE_DIRS:
        (dst / d).mkdir(parents=True)
        for p in (root / d).glob("*.py"):
            shutil.copy(p, dst / d / p.name)
    return dst


def test_code_id_hashes_the_sources_of_the_packages_runs_import():
    empty = hashlib.sha1().hexdigest()[:12]
    assert empty == "da39a3ee5e6b"
    assert rd.code_id() != empty
    h = hashlib.sha1()
    for d in rd.CODE_DIRS:
        files = sorted((ROOT / "v5b2" / d).glob("*.py"))
        assert files, d
        for p in files:
            h.update(f"{d}/{p.name}".encode() + b"\0" + p.read_bytes())
    assert rd.code_id() == h.hexdigest()[:12]
    assert {"reference_day.py", "merge_bind_check.py", "vehicles.py"} <= {p.name for p in (ROOT / "v5b2/freeway").glob("*.py")}


def test_every_v5b2_module_a_day_or_bind_run_loads_is_hashed():
    """A fresh process imports both entry points; each v5b2 module it loads lies in CODE_DIRS, except the package's own
    __init__, which holds a docstring and __version__ only."""
    code = ("import sys, v5b2.freeway.reference_day, v5b2.freeway.merge_bind_check\n"
            "for n, m in sorted(sys.modules.items()):\n"
            "    if (n == 'v5b2' or n.startswith('v5b2.')) and getattr(m, '__file__', None):\n"
            "        print(m.__file__)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT,
                       env={**os.environ, "PYTHONPATH": str(ROOT)}, check=True)
    files = [Path(x).resolve().relative_to(ROOT / "v5b2") for x in r.stdout.splitlines()]
    assert len(files) > 10 and {f.as_posix() for f in files if f.parts[0] not in rd.CODE_DIRS} == {"__init__.py"}
    body = ast.parse((ROOT / "v5b2/__init__.py").read_text()).body
    assert len(body) == 2 and isinstance(body[0], ast.Expr) and [t.id for t in body[1].targets] == ["__version__"]


def test_code_id_changes_with_every_hashed_source(tmp_path):
    t = copy_tree(tmp_path / "v5b2")
    h0 = rd.code_id(t)
    seen = {h0}
    for f in (t / "sim/runner.py", t / "freeway/vehicles.py", t / "bottleneck/plant.py"):
        f.write_bytes(f.read_bytes() + b"\n# changed\n")
        seen.add(rd.code_id(t))
    assert len(seen) == 4
    (t / "freeway/vehicles.py").rename(t / "freeway/vehicles2.py") # the path is hashed, not only the bytes
    assert rd.code_id(t) not in seen


def test_code_id_refuses_a_package_without_sources(tmp_path):
    t = copy_tree(tmp_path / "v5b2")
    for p in (t / "bottleneck").glob("*.py"):
        p.unlink()
    with pytest.raises(RuntimeError, match="no source in"):
        rd.code_id(t)


def test_a_resume_of_the_stored_form_refuses_every_stored_output():
    """The removed V234 guard compared a stored output's code with code_id(); no stored output carries today's value, nor the
    constant one that the empty folders gave."""
    now = rd.code_id()
    assert all(c != now for c in STORED_CODES + ("da39a3ee5e6b",))


# A7: the bind check

def test_bind_check_refuses_plants_it_does_not_instrument():
    bm.check_plant("m32")
    for g in ("r2m3", "ramp32", "r1m2"):
        with pytest.raises(ValueError, match="built for m32"):
            bm.check_plant(g)
    with pytest.raises(ValueError, match="300-m acceleration lanes"):
        bm.check_plant("m32", (600.0, 300.0))


def test_bind_check_job_stops_on_an_unknown_key_or_another_plant(monkeypatch):
    calls = []
    monkeypatch.setattr(bm, "run", lambda *a: calls.append(a))
    job = {"seed": 7_400_010, "share": 0.5, "q": 4000.0, "step": 0.1, "arm": "NC", "out": "/nonexistent/x.json"}
    with pytest.raises(SystemExit, match="unknown key"):
        bm.main(["--job", json.dumps({**job, "geom": "r2m3"})])
    with pytest.raises(ValueError, match="built for m32"):
        bm.main(["--job", json.dumps({**job, "plant": "r2m3"})])
    assert calls == []
    bm.main(["--job", json.dumps({**job, "f": 0.83, "plant": "m32"})]) # the stage runner's jobs carried f
    assert len(calls) == 1


# A7: the incident module

def test_incident_module_keeps_only_the_window():
    assert not hasattr(incidents, "Incident")
    assert "lane changing is disabled" not in incidents.__doc__
    for seed in (7_400_000, 7_400_123):
        r = np.random.default_rng(seed + 3301)
        assert incidents.incident_window(seed, 300.0, 900.0) == (float(r.uniform(300.0, 600.0)), float(r.uniform(120.0, 480.0)))


# A7: the network cache key

def test_netconvert_version_is_the_binarys():
    import importlib.metadata
    assert corridor.netconvert_version() == importlib.metadata.version("eclipse-sumo")


def test_cache_key_names_the_netconvert_version(tmp_path, monkeypatch):
    monkeypatch.setattr(corridor, "NET_CACHE", tmp_path)
    monkeypatch.setattr(corridor, "netconvert_version", lambda: "1.27.1")
    a = corridor.build(fl.LIMIT, corridor.R2M3)
    monkeypatch.setattr(corridor, "netconvert_version", lambda: "another")
    b = corridor.build(fl.LIMIT, corridor.R2M3)
    assert a != b and json.loads((b / "spec.json").read_text())["netconvert"] == "another"
    s = corridor.build_straight("inc2", fl.LIMIT)
    monkeypatch.setattr(corridor, "netconvert_version", lambda: "1.27.1")
    assert corridor.build(fl.LIMIT, corridor.R2M3) == a and corridor.build_straight("inc2", fl.LIMIT) != s


def net_body(d: Path) -> str:
    """net.xml after netconvert's header comment, which holds the build folder and the time."""
    t = (d / "net.xml").read_text()
    return t[t.index("-->") + 3:]


def build_args(spec: dict) -> tuple:
    x = {n: v for n, v, _ in spec["nodes"]}
    a1 = x["ae"] - 3500.0
    a2 = x["e2"] - x["d"] if spec["name"] == corridor.R2M3 else 300.0
    return spec["speed"], spec["name"], a1, a2


@pytest.mark.skipif(not NET_CACHE.is_dir(), reason="the stored network cache is not on this machine")
def test_rebuilt_networks_equal_the_cached_ones(tmp_path, monkeypatch):
    """Under the new key every network is built again once; with this netconvert each rebuild equals its cached network in
    every lane, junction, connection and loop. A cached spec today's code no longer writes is skipped."""
    monkeypatch.setattr(corridor, "NET_CACHE", tmp_path)
    same, other = [], []
    for d in sorted(NET_CACHE.iterdir()):
        if d.name.split("_")[0] not in corridor.NETS or not (d / "spec.json").exists():
            continue
        old = json.loads((d / "spec.json").read_text())
        new_d = corridor.build(*build_args(old))
        new = json.loads((new_d / "spec.json").read_text())
        drop = lambda s: {k: v for k, v in s.items() if k not in ("lane_lengths", "tls", "netconvert")}
        if json.loads(json.dumps(drop(new))) != drop(old):
            other.append(d.name)
            continue
        assert new_d.name != d.name and new["netconvert"] == corridor.netconvert_version()
        assert new["lane_lengths"] == old["lane_lengths"] and new["tls"] == old["tls"], d.name
        assert net_body(new_d) == net_body(d), d.name
        assert (new_d / "add.xml").read_text() == (d / "add.xml").read_text(), d.name
        same.append(d.name)
    assert {"r2m3_096c8f0288", "m32_242b95105c"} <= set(same), (same, other)
    print("equal:", same, "older specs:", other)


# A7: module names in comments

def test_owned_files_name_current_modules():
    old = re.compile(r"\b(b_env|plant_sweep|corridor\.py|fleet\.py|day\.py|b_merge|vv_merge|p1c)\b")
    files = ("vehicles", "disturbances", "network", "reference_day", "merge_bind_check", "merge_instruments", "measures")
    hits = [f"{f}:{i}" for f in files for i, line in enumerate((ROOT / f"v5b2/freeway/{f}.py").read_text().splitlines(), 1)
            if old.search(line)]
    assert hits == []
    from v5b2.freeway import merge_instruments as vm
    assert vm.TRAIN_LEN_OF == be.TRAIN_LEN


# F8: disturbance positions

def env_of(geom: str):
    return SimpleNamespace(cfg=SimpleNamespace(geom=geom), warm=300.0, plant={})


ORACLE = {"kind": "slowdown", "edge": "4", "limit_kmh": 25, "dur": 120.0, "times": [600.0], "oracle": {"d": 500.0, "cap_kmh": 60}}
HW_ORACLE = {**{k: v for k, v in ORACLE.items() if k != "oracle"}, "hw_oracle": {"d": 500.0, "level": 1, "after": 60.0}}
BRAKE = {"kind": "brake", "factor": 0.95, "hold": 1.0, "period": 180.0}
TRUCK = {"kind": "truck", "cap_kmh": 50, "period": 300.0, "first": 360.0}


def test_fixed_geometry_keeps_the_old_positions(tmp_path):
    old = old_module("disturbances", "v5b2/freeway/disturbances.py", tmp_path)
    for g in ("m32", "r2m3"):
        for spec in (ORACLE, HW_ORACLE):
            for s in (spec, {**spec, "geometry": "fixed"}):
                p, q = pt.Perturb(env_of(g), dict(s)), old.Perturb(env_of(g), dict(spec))
                for t in (100.0, 585.0, 595.0): # before the slowdown itself, which needs a simulation
                    p.step(t), q.step(t)
                    assert (p.oracle_now, p.hw_now) == (q.oracle_now, q.hw_now)
        assert pt.Perturb(env_of(g), BRAKE).brake_pos == old.BRAKE_POS == 500.0


def test_built_geometry_places_the_brake_and_refuses_misplaced_oracles(monkeypatch):
    lanes = {"m32": M32_LANES, "r2m3": R2M3_LANES, "m32_600": {**M32_LANES, "3a_0": 594.72}}
    monkeypatch.setattr(pt, "built_lanes", lambda cfg: lanes[cfg.geom])
    routes = fl.routes
    monkeypatch.setattr(pt.fl, "routes", lambda g: routes(g.split("_")[0]))
    built = lambda s: {**s, "geometry": "built"}
    assert pt.Perturb(env_of("m32"), built(BRAKE)).brake_pos == 500.0
    assert pt.Perturb(env_of("r2m3"), built(BRAKE)).brake_pos == 498.0
    pt.Perturb(env_of("r2m3"), built(TRUCK))
    for spec in (ORACLE, HW_ORACLE):
        p = pt.Perturb(env_of("m32"), built(spec))
        p.step(590.0)
        assert (p.oracle_now or p.hw_now)[0] == pt.EDGE4_X - 500.0
        for g in ("r2m3", "m32_600"):
            with pytest.raises(ValueError, match="oracle caps on"):
                pt.Perturb(env_of(g), built(spec))
    with pytest.raises(ValueError, match="perturbation geometry"):
        pt.Perturb(env_of("m32"), {**BRAKE, "geometry": "built-in"})


def test_built_geometry_takes_the_oracle_caps_where_the_plant_key_x_built_places_them(monkeypatch):
    """With x_built the environment places the capped vehicles from the built lanes, in the frame where edge 4 starts at
    EDGE4_X; the hw_oracle window then ends with the built edge 4. Without the key the caps stay refused."""
    lanes = {"r2m3": R2M3_LANES, "m32_600": {**M32_LANES, "3a_0": 594.72}}
    monkeypatch.setattr(pt, "built_lanes", lambda cfg: lanes[cfg.geom])
    routes = fl.routes
    monkeypatch.setattr(pt.fl, "routes", lambda g: routes(g.split("_")[0]))
    env = lambda g, **plant: SimpleNamespace(cfg=SimpleNamespace(geom=g), warm=300.0, plant=plant)
    for g, l4 in (("r2m3", 996.0), ("m32_600", 1000.0)):
        with pytest.raises(ValueError, match="set the plant key x_built"):
            pt.Perturb(env(g), {**ORACLE, "geometry": "built"})
        p, q = (pt.Perturb(env(g, x_built=True), {**s, "geometry": "built"}) for s in (ORACLE, HW_ORACLE))
        p.step(590.0), q.step(590.0)
        assert p.oracle_now == (pt.EDGE4_X - 500.0, 60 / 3.6)
        assert q.hw_now == (pt.EDGE4_X - 500.0, pt.EDGE4_X + l4, 1)
    q = pt.Perturb(env("r2m3", x_built=True), dict(HW_ORACLE))
    q.step(590.0)
    assert q.hw_now[1] == pt.EDGE4_X + pt.EDGE4_LEN


def test_edge4_start_agrees_with_the_other_tables():
    assert pt.edge4_start(M32_LANES, "m32") == pytest.approx(pt.EDGE4_X, abs=1e-9)
    assert pt.edge4_start(R2M3_LANES, "r2m3") == pytest.approx(be.ZonePattern.X_FIX["4"], abs=1e-9)


@pytest.mark.skipif(not (NET_CACHE / "r2m3_096c8f0288" / "spec.json").exists(), reason="the stored network cache is not on this machine")
def test_built_lanes_reads_the_network_spec(monkeypatch):
    monkeypatch.setattr(pt.fl, "build_net", lambda cfg: NET_CACHE / "r2m3_096c8f0288")
    got = pt.built_lanes(SimpleNamespace(geom="r2m3"))
    assert {k: round(got[k], 2) for k in R2M3_LANES} == R2M3_LANES


# HANDOFFS 38: FleetDemand.vehicles after a burst

def route_rows(path: Path) -> list:
    return [(float(d), v, r) for v, r, d in re.findall(r'<vehicle id="([^"]+)" type="[^"]+" route="([^"]+)" depart="([^"]+)"', path.read_text())]


def test_fleet_demand_lists_what_the_route_file_holds(plant_settings, tmp_path):
    old = old_module("vehicles", "v5b2/freeway/vehicles.py", tmp_path)
    cfg = dataclasses.replace(bm.setup(0.5, 0.1), geom="r2m3")
    for k in ("HDV_TAU_SCALE", "HDV_ASL_SCALE", "INCIDENT_TAU_FACTOR", "B_ALKS_SHARE", "ALKS_EXPLICIT", "CAV_MODELS"):
        setattr(old, k, getattr(fl, k))
    for burst in (False, True):
        dems = []
        for m in (fl, old):
            d = m.FleetDemand(7_440_203, [(0.0, 1800.0, 5300.0)], cfg)
            if burst:
                pt.Perturb(SimpleNamespace(cfg=cfg, t_end=1800.0, warm=300.0, plant={}, dem=d), {"kind": "burst", "cycle": 120.0}).demand()
            d.write(tmp_path / f"{m.__name__}_{burst}.rou.xml")
            dems.append(d)
        new, was = dems
        assert (tmp_path / f"{fl.__name__}_{burst}.rou.xml").read_bytes() == (tmp_path / f"old_vehicles_{burst}.rou.xml").read_bytes()
        rows = route_rows(tmp_path / f"{fl.__name__}_{burst}.rou.xml")
        assert [(round(d, 2), v, r) for d, v, r, _ in new.vehicles] == [(round(d, 2), v, r) for d, v, r in rows]
        assert new.depart_times == [v.depart for v in new.veh]
        if burst:
            assert was.vehicles != new.vehicles # 07cb891 kept the times from before the burst
        else:
            assert was.vehicles == new.vehicles and was.depart_times == new.depart_times


# HANDOFFS 16 and B4: the pack's new fields

class _Env:
    def __init__(self):
        self.alks_all = {"a"}
        self.warm, self.t_end = 300.0, 1800.0
        self.dem = SimpleNamespace(veh=[], route_of=[])


class _Ls:
    def __init__(self):
        self.vehicle = self

    def getLeader(self, v, dist):
        return ("", -1.0)

    def getRoadID(self, v):
        return "4a"

    def getLanePosition(self, v):
        return 50.0


CAP_STEP = ((20.0 - 4.5 * 0.1) - 20.0) / 0.1 # a full service-braking step from 20 m/s as SUMO computes it: -4.499999999999993
ACC = { # vehicle -> accelerations at consecutive 0.1-s steps
    "c1": [0, -4.5, 0], "c2": [0, CAP_STEP, 0], "c3": [0, -4.51, 0], "c4": [0, -4.52, 0], "c5": [0, -4.6, -9.0, 0],
    "c6": [-3.5, -3.5, -2.0, -3.5, 0, 0, -3.2, 0], "c7": [0, -4.48, 0],
    "a": [-3.1, -4.5, -4.5, -2.9, -4.56, 0],
    "t1": [0, -4.0, 0], "t2": [0, -4.02, 0], "t3": [0, -4.3, 0], "t4": [0, -4.6, 0],
}


def run_pack(mod, out: Path | None):
    m = mod.Measure(_Env(), {"t1", "t2", "t3", "t4"}, {"main": ("1 2", 1.0, 3)}, lambda e: 1000.0, 0.1)
    ls = _Ls()
    for k in range(max(map(len, ACC.values()))):
        for v, a in ACC.items():
            if k < len(a):
                m.vehicle_step(ls, v, float(a[k]), 20.0, 1000.0, round(301.0 + 0.1 * k, 3))
    return m.finish(302.0, out, "k")


def test_pack_keeps_every_old_field_and_adds_the_cap_classes(tmp_path):
    old = old_module("measures", "v5b2/freeway/measures.py", tmp_path)
    a, b = run_pack(old, tmp_path / "old"), run_pack(me, tmp_path / "new")
    assert {k: b[k] for k in a if k != "m_st_file"} == {k: v for k, v in a.items() if k != "m_st_file"}
    added = set(b) - set(a)
    assert added == set(me.cap_keys()) | {f"m_{k}_{c}" for c in me.CLASSES for k in ("split1", "jerk", "jerk_n")}
    with np.load(tmp_path / "old/k.npz") as za, np.load(tmp_path / "new/k.npz") as zb:
        assert set(zb.files) - set(za.files) == {"brk_vid", "brk_t0"}
        for f in za.files:
            assert np.array_equal(za[f], zb[f]), f
        vid, t0, brk = zb["brk_vid"], zb["brk_t0"], zb["brk"]
    assert len(vid) == len(t0) == len(brk) and sorted(set(vid)) == sorted(ACC)
    # reaching: peak <= -4.49; beyond: peak < -4.51 and < -4.55; the 4.0 classes for trucks the same way
    assert (b["m_reach45_car"], b["m_beyond45_car"], b["m_beyondw45_car"]) == (5, 2, 1)
    assert (b["m_reach45_alks"], b["m_beyond45_alks"], b["m_beyondw45_alks"]) == (2, 1, 1)
    assert (b["m_reach40_truck"], b["m_beyond40_truck"], b["m_beyondw40_truck"]) == (4, 3, 2)
    assert (b["m_reach45_truck"], b["m_beyond45_truck"]) == (1, 1)
    assert CAP_STEP > -4.5 and sum(a["m_peak_car"][3:]) == 4 # the stored bins miss the rounded cap step; reaching holds it


def test_one_step_above_the_threshold_splits_an_event_and_is_counted():
    b = run_pack(me, None)
    assert b["m_split1_car"] == 1 and b["m_split1_alks"] == 1 and b["m_split1_truck"] == 0
    assert b["m_events_car"] == 9 # c6 makes three events: one step above -3.0 splits, two steps apart as well


def test_jerk_is_per_second_and_per_step_pair():
    b = run_pack(me, None)
    for c, vs in (("car", [v for v in ACC if v.startswith("c")]), ("alks", ["a"]), ("truck", [v for v in ACC if v.startswith("t")])):
        jump = sum(abs(x - y) for v in vs for x, y in zip(ACC[v][1:], ACC[v][:-1]))
        assert b[f"m_jerk_{c}"] == pytest.approx(jump / 0.1)
        assert b[f"m_jerk_n_{c}"] == sum(len(ACC[v]) - 1 for v in vs)
    # summed over classes and times dt it is evaluate.run_one's jerk_step for the same steps
    assert sum(b[f"m_jerk_{c}"] for c in me.CLASSES) * 0.1 == pytest.approx(sum(abs(x - y) for a in ACC.values() for x, y in zip(a[1:], a[:-1])))


@pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")
def test_a_stored_pack_run_keeps_its_values_and_its_new_fields_bind(tmp_path):
    """One stored run with the pack (E30 no control, seed 7489160, as tests/sim/make_golden.py repeats it): every stored value
    repeats, the cap classes bracket events_ge45, the per-class jerk adds up to jerk_step, and the side file names a vehicle and a
    start for every event."""
    sys.path.insert(0, str(ROOT / "tests" / "sim"))
    import make_golden as mg
    j = next(j for j in mg.jobs() if j["name"].endswith("|nc") and j["seed"] == mg.REPLAY_SEED)
    out = mg.run([j], tmp_path, 1)
    row = out["rows"][mg.key_of(j["name"], j["q"], j["seed"])]
    assert mg.against_stored(row, j["stored"]) == []
    s = me.summary(row)
    for c in me.CLASSES:
        assert row[f"m_beyondw45_{c}"] <= row[f"m_beyond45_{c}"] <= s[f"events_ge45_{c}"] <= row[f"m_reach45_{c}"], c
    assert row["m_beyondw40_truck"] <= row["m_beyond40_truck"] <= row["m_reach40_truck"] <= row["m_events_truck"]
    assert sum(row[f"m_jerk_{c}"] for c in me.CLASSES) * 0.1 == pytest.approx(row["jerk_step"], rel=1e-9)
    with np.load(tmp_path / "st" / row["m_st_file"]) as z:
        assert len(z["brk_vid"]) == len(z["brk_t0"]) == len(z["brk"]) == sum(row[f"m_events_{c}"] for c in me.CLASSES)
        assert (z["brk_t0"] <= z["brk"][:, 3] + 1e-3).all()
