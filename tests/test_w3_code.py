"""Wave 3 of the v5b2 audit (2026-11-28), code left open by waves 1-2: F2's last run_one callers, st_cells in the row comparisons,
A7's module names in comments and the bottleneck cache key, and the incident-zone test's network cache (RULES rule 1).
No simulation: run_one is replaced in this process, and netconvert builds only into temporary folders."""
import ast
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "analysis/planb", ROOT / "analysis/v505"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

WELL = {"status": "PASS", "codes": {}, "fatal": [], "first_fail": []}
SICK = {"status": "FAIL", "codes": {"H-R1": ["FAIL", 1]}, "fatal": ["H-R1"], "first_fail": [["H-R1", 600.0, "vehicles lost"]], "log": "/rd/r_1.sumo.log"}


def load(rel: str, name: str):
    """A script by its path, under its own module name."""
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def fake_run(health):
    """run_one replaced: a row of the job, with this health (None: no field, as before rows carried it)."""
    def run_one(a):
        row = {"name": a[0], "q": a[2], "seed": a[3]}
        return row if health is None else row | {"health": dict(health)}
    return run_one


# F2: the run_one callers left outside evaluate.matrix

@pytest.fixture
def ps(monkeypatch):
    from v5b2.freeway import environments as be, evaluate, vehicles as fl
    monkeypatch.syspath_prepend(str(ROOT / "analysis/conf3")) # demand_osc imports conf3's common
    monkeypatch.setattr(fl, "FleetDemand", fl.FleetDemand) # demand_osc.job replaces it
    monkeypatch.setattr(be, "make", be.make) # rerun.job wraps it
    return evaluate


def test_demand_osc_stops_on_a_fatal_health_code(ps, monkeypatch):
    m = load("analysis/conf3/demand_osc.py", "w3_demand_osc")
    a = ("S|nc", {}, 7_440_200, "peak", "/rd")
    monkeypatch.setattr(ps, "run_one", fake_run(WELL))
    assert m.job(a)["profile"] == "peak"
    monkeypatch.setattr(ps, "run_one", fake_run(SICK))
    with pytest.raises(RuntimeError, match=r"HEALTH FAIL S\|nc 4800.0 7440200 peak: \['H-R1'\].*r_1\.sumo\.log"):
        m.job(a)


def test_conf3_rerun_stops_on_a_fatal_health_code(ps, monkeypatch):
    m = load("analysis/conf3/rerun/rerun.py", "w3_rerun")
    a = ("X2|nc", {}, 7_440_200, "/rd", False)
    monkeypatch.setattr(ps, "run_one", fake_run(WELL))
    assert m.job(a)["extra"] == {}
    monkeypatch.setattr(ps, "run_one", fake_run(SICK))
    with pytest.raises(RuntimeError, match=r"HEALTH FAIL X2\|nc 5300.0 7440200: \['H-R1'\].*r_1\.sumo\.log"):
        m.job(a)


def test_the_conf3_callers_still_run_code_from_before_rows_carried_health(ps, monkeypatch):
    """Control (passes before the change too): rerun.py runs frozen code d2b2ecc, whose evaluate has no health_fatal and whose rows
    have no health."""
    monkeypatch.delattr(ps, "health_fatal")
    monkeypatch.setattr(ps, "run_one", fake_run(None))
    assert load("analysis/conf3/demand_osc.py", "w3_demand_osc").job(("S|nc", {}, 7_440_200, "step", "/rd"))["profile"] == "step"
    assert load("analysis/conf3/rerun/rerun.py", "w3_rerun").job(("X2|nc", {}, 7_440_200, "/rd", False))["long"] is False


def gates2_row(health) -> dict:
    import gates2
    row = {k: 1.0 for k in gates2.KEEP} | {"name": "TRUCK|nc", "m_minute": {k: [0, 1] for k in ("ramp1_pending", "ramp2_pending", "ramp1_queue", "ramp2_queue", "other")}}
    return row if health is None else row | {"health": dict(health)}


def test_gates2_full_row_stops_on_a_fatal_health_code(ps, monkeypatch):
    """gates2's reading is not touched: full_row is the S2 runner's worker, and a healthy row keeps exactly keep_of's fields."""
    import gates2
    a = ("TRUCK|nc", {}, 5300.0, 7_480_010, "/rd")
    for h in (WELL, None):
        monkeypatch.setattr(ps, "run_one", lambda x, h=h: gates2_row(h))
        assert gates2.full_row(a) == gates2.keep_of(gates2_row(h)) and "health" not in gates2.full_row(a)
    monkeypatch.setattr(ps, "run_one", lambda x: gates2_row(SICK))
    with pytest.raises(RuntimeError, match=r"HEALTH FAIL TRUCK\|nc 5300.0 7480010: \['H-R1'\].*r_1\.sumo\.log"):
        gates2.full_row(a)


# Plant_env hand-off 2: st_cells (written under x_built only) in the row comparisons

def compares():
    import pr24
    import s1
    import v5
    return {"s1.diff": s1.diff, "pr24.row_differs": pr24.row_differs, "v5.same_row": lambda a, b: v5.same_row(a, b)}


def test_st_cells_counts_only_when_both_rows_carry_it():
    from v5b2.freeway.evaluate import WIDE_BRAKE
    stored = {"name": "S|p333", "q": 5300.0, "seed": 7_480_000, "st_n": [1, 2], "st_v": [3, 4], "cfg": {}, "m_st_file": "a.npz"}
    fresh = stored | {"m_st_file": "b.npz", "health": dict(WELL), "st_cells": 65} | dict.fromkeys(WIDE_BRAKE, 0.0)
    for name, f in compares().items():
        assert f(stored, fresh) == [] and f(fresh, stored) == [], name
        assert f(fresh, fresh | {"st_cells": 68}) == ["st_cells"], name
        assert f(stored, fresh | {"st_n": [1, 3]}) == ["st_n"], name


def test_measure2_same_skips_st_cells_as_a_new_key():
    sys.path.insert(0, str(ROOT / "analysis/round2"))
    import measure2
    stored = {"name": "X1|nc", "cfg": {"a": 1}, "passed": 7000.0, "st_n": [1]}
    new = stored | {"cfg": {"a": 1, "measure": "st"}, "health": dict(WELL), "st_cells": 65}
    assert measure2.same(stored, new) == []
    assert measure2.same(stored | {"st_cells": 65}, new | {"st_cells": 68}) == ["st_cells"] # a stored key is still compared
    assert measure2.same(stored, new | {"other": 1}) == ["+other"]


# A7: module names in comments, and the bottleneck networks' cache key

OLD_NAMES = re.compile(
    r"\b(b_env|plant_sweep|b_merge|vv_merge|planb_ctrl|b_train|c_train|sumo_runner|p1c)\b"
    r"|\b(control|crash|perturb|calib|incident|measure|v505|corridor|day|smoke|merge|fleet|guard|watch|config)(\.py\b|\.[A-Za-z_]+)"
    r"|\b(fleet|d1|d2|p1c)/")
COMMENTED = ("evaluate", "merge_variants", "environments", "smoke_check", "supervisory", "train_per_cav")


def comments(path: Path) -> list:
    """(line, text) of every comment and docstring."""
    out, prev = [], None
    for tok in tokenize.generate_tokens(io.StringIO(path.read_text()).readline):
        doc = tok.type == tokenize.STRING and prev in (tokenize.INDENT, tokenize.NEWLINE, tokenize.DEDENT, None)
        if tok.type == tokenize.COMMENT or doc:
            out += [(tok.start[0] + i, line) for i, line in enumerate(tok.string.splitlines())]
        if tok.type not in (tokenize.NL, tokenize.COMMENT):
            prev = tok.type
    return out


def test_comments_name_the_modules_of_the_renamed_tree():
    """Plant_support hand-off 3 (9 rows, 10 places) and environments.py's docstring (control.command): the names from before 3fc3ed4."""
    hits = [f"{f}.py:{i}: {line.strip()[:80]}" for f in COMMENTED for i, line in comments(ROOT / f"v5b2/freeway/{f}.py") if OLD_NAMES.search(line)]
    assert hits == []


def defines(rel: str, *names: str) -> bool:
    """The file defines names[0] at module level, and names[1] inside it."""
    tree = ast.parse((ROOT / rel).read_text())
    top = {getattr(n, "name", None) for n in tree.body} | {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    if len(names) == 1:
        return names[0] in top
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == names[0])
    return names[1] in {getattr(n, "name", None) for n in cls.body}


def test_the_names_the_comments_now_give_exist():
    F = "v5b2/freeway/"
    assert defines(F + "vehicles.py", "VehSpec", "vtype_xml") and defines(F + "disturbances.py", "Perturb", "_slowdown")
    assert defines(F + "environments.py", "CavEnv", "_v2v") and defines("v5b2/bottleneck/episode.py", "_mean")
    assert defines(F + "measures.py", "QUEUE_V") and defines(F + "measures.py", "policy_probs") and defines(F + "evaluate.py", "run_one")
    assert defines(F + "train_merge_coordinator.py", "matrix") and defines(F + "controllers.py", "command")
    assert (ROOT / F / "network.py").is_file() and (ROOT / F / "reference_day.py").is_file()


class Built(Exception):
    pass


def no_netconvert(cmd, **kw):
    raise Built(cmd[cmd.index("-o") + 1])


def folder_for(plant, monkeypatch, version: str, cfg) -> str:
    """The cache folder build_net picks under a given netconvert version; netconvert itself is replaced, so nothing is built."""
    monkeypatch.setattr(plant, "netconvert_version", lambda: version, raising=False)
    monkeypatch.setattr(plant.subprocess, "run", no_netconvert)
    with pytest.raises(Built) as e:
        plant.build_net(cfg)
    return Path(e.value.args[0]).parent.name


def test_bottleneck_cache_key_names_the_netconvert_version(tmp_path, monkeypatch):
    from v5b2.bottleneck import plant
    monkeypatch.setattr(plant, "NET_CACHE", tmp_path)
    cfg = plant.Config()
    a, b = folder_for(plant, monkeypatch, "1.27.1", cfg), folder_for(plant, monkeypatch, "1.28.0", cfg)
    assert a != b and a.startswith("p1c_bn4_zip20_") and b.startswith("p1c_bn4_zip20_")
    assert folder_for(plant, monkeypatch, "1.27.1", cfg) == a


def net_body(d: Path) -> str:
    """net.xml after netconvert's header comment, which holds the build folder and the time."""
    t = (d / "net.xml").read_text()
    return t[t.index("-->") + 3:]


def test_rebuilt_bottleneck_networks_equal_the_cached_ones(tmp_path, monkeypatch):
    """Under the new key each stored network today's code requests is built again, into a temporary cache: every input file, lane
    length, loop and the net.xml body equal the stored ones, so the key change moves no geometry. The stored cache is only read."""
    from v5b2.bottleneck import plant
    from v5b2.freeway import network, vehicles # noqa: F401 (on import it adds bn4x, ld32 and ld43, which today's code requests)
    from v5b2.sim.paths import NET_CACHE
    assert {"bn4x", "ld32", "ld43"} <= set(plant.GEOMS) # the set checked must not hang on which test imported vehicles first
    monkeypatch.setattr(plant, "NET_CACHE", tmp_path)
    same, older = [], []
    for d in sorted(NET_CACHE.glob("p1c_*")):
        old = json.loads((d / "spec.json").read_text())
        if old.get("geom") not in plant.GEOMS or json.loads(json.dumps(plant.GEOMS[old["geom"]])) != old["g"] or old["v"] != 3 or old["period"] != plant.LOOP_PERIOD:
            older.append(d.name)
            continue
        monkeypatch.setattr(plant, "SPEED", old["speed"])
        new_d = plant.build_net(plant.Config(geom=old["geom"], merge=old["merge"]))
        new = json.loads((new_d / "spec.json").read_text())
        built_under_this_key = old.get("netconvert") == network.netconvert_version() # a folder only the new key names
        assert new_d.parent == tmp_path and (new_d.name == d.name) is built_under_this_key and new["netconvert"] == network.netconvert_version(), d.name
        assert {k: v for k, v in new.items() if k != "netconvert"} == {k: v for k, v in old.items() if k != "netconvert"}, d.name
        for f in ("nod.xml", "edg.xml", "con.xml", "add.xml"):
            assert (new_d / f).read_text() == (d / f).read_text(), (d.name, f)
        assert net_body(new_d) == net_body(d), d.name
        same.append(d.name)
    if not same:
        pytest.skip(f"no stored bottleneck network that today's code requests in {NET_CACHE}")
    print("equal:", same, "older specs:", older)


# RULES rule 1: the incident-zone test and the stored network cache

PROBE = '''
import dataclasses
import os

from v5b2.freeway import incident_zone, vehicles as fl
from v5b2.freeway.smoke_check import CFG


def run_one(seed, f, road, crash_lane, zone, run_dir, *a, **kw):
    """incident_zone.run_one's network build, without the run."""
    d = fl.build_net(dataclasses.replace(fl.apply_plant("v188", CFG), geom=road))
    with open(os.environ["W3_BUILT"], "a") as o:
        o.write(f"{d}\\n")
    return {"t_crash": 600.0, "slowed": int(f > 1.0), "collisions": 0, "sumo_errors": 0, "discharge_vph": 1.0 if f > 1.0 else 2.0}


incident_zone.run_one = run_one
'''


def test_the_incident_zone_test_builds_its_network_into_a_temporary_cache(tmp_path):
    """The test runs in its own pytest process with run_one replaced by its network build, and V5B1_RUNS at an empty folder
    that stands for the stored runs."""
    (tmp_path / "probe").mkdir()
    (tmp_path / "probe" / "w3_incident_probe.py").write_text(PROBE)
    runs, built = tmp_path / "runs", tmp_path / "built.txt"
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"} | {
        "OMP_NUM_THREADS": "1", "V5B1_RUNS": str(runs), "W3_BUILT": str(built), "PYTHONPATH": f"{tmp_path / 'probe'}{os.pathsep}{ROOT}"}
    test = str(ROOT / "tests/test_freeway_incident_zone.py")
    cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "w3_incident_probe", "--basetemp", str(tmp_path / "bt"), test]
    r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    folders = [Path(x) for x in built.read_text().split()]
    assert len(folders) == 2 and all((tmp_path / "bt") in d.parents for d in folders), folders
    assert not (runs / "_netcache").exists()
