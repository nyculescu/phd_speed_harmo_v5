"""Plant c4, stage 2 (v5b5_s2.md): cells, arms, configurations and jobs, and the smoke judges on planted rows. No simulation."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
C4 = ROOT / "analysis" / "c4"
SHARED = ("study", "evaluate_slice", "checks", "s01", "checks01", "s2")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, C4 / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def s2():
    """As test_c4_s01: T1116's `study` is loaded by that name, so the shared names are cleared around this module."""
    keep = list(sys.path)
    for m in SHARED:
        sys.modules.pop(m, None)
    _load("s01")
    yield _load("s2")
    for m in SHARED:
        sys.modules.pop(m, None)
    sys.path[:] = keep


def test_counts(s2):
    """§5.1: O1 10,440, O1-L 5,120, references 1,920 (R445-20-10 kept), O1 in R445-20-10 1,160, block R 3,360."""
    assert s2.counts() == {"o1": 10440, "o1l": 5120, "refs": 1920, "r445": 1160, "r": 3360, "main": 22000, "smoke": 181, "b6": 24}


def test_cells(s2):
    ids = [c["id"] for c in s2.ROOM]
    assert ids == ["R295-05-20-t05", "R295-10-05-t05", "R295-10-10-t05", "R295-10-20-t05", "R295-20-05-t05", "R295-20-10-t05", "R295-20-20-t05",
                   "R295-15-15-t05", "R295-15-15-t20"]
    assert s2.FLAGGED < set(ids) and s2.R445["id"] == "R445-20-10-t05"
    other = [c["id"] for c in s2.other_cells()]
    assert len(other) == 12 and not set(other) & (set(ids) | {s2.R445["id"]})


def test_seed_blocks(s2):
    """§9 (V877): sizes and no overlap with each other or with stages 0-1."""
    blocks = [s2.SEEDS_T, s2.SEEDS_K, s2.SEEDS_S, s2.SEEDS_K2, s2.SEEDS_R, s2.SEEDS_SMOKE]
    assert [len(b) for b in blocks] == [40, 40, 640, 160, 20, 10]
    used = set(range(7_528_000, 7_528_080)) | set(range(7_528_900, 7_528_920))
    seen = set()
    for b in blocks:
        assert not set(b) & (seen | used)
        seen |= set(b)
    assert s2.SMOKE_SEED in s2.SEEDS_SMOKE and s2.s8.random_slowdown(s2.SMOKE_SEED)["kind"] == "slowdown"


def test_same_configuration_as_stage_1(s2):
    """The arms stage 1 ran have the configuration they had there, on both roads, apart from the queue counter."""
    s01 = s2.s01
    x = s01.scenario(s2.SEEDS_T[0])
    pairs = {"nc": "nc", "na": "na", "p333": "f08", "p222": "f10", "lr400_16_1": "LA", "3ex1": "ZR1", "3ex2": "ZR2", "3E-L": "3E-L"}
    for ce in (s2.TUNE[0], s2.R445):
        for a, b in pairs.items():
            c = s2.cfg(a, ce, x)
            assert c.pop("main_queue") is True
            assert c == s01.c4_cfg(b, ce, x), (a, ce["id"])


def test_guards_and_remap(s2):
    """Every configuration passes the key check and the run guard; on R445 x_remap is set exactly where the guard refuses the arm
    without it: 18 of the 27 stored arms and MPC-F2 (§3)."""
    from v5b2.freeway import evaluate as ev
    x = s2.s01.scenario(s2.SEEDS_T[0])
    arms = [*s2.O1, *(s2.lname(*g) for g in s2.GRID_L)]
    for ce in (*s2.ROOM, s2.R445, *s2.other_cells()):
        for a in arms:
            c = s2.cfg(a, ce, x)
            ev.check_cfg(c, a)
            ev.geometry_guard(c, c.get("ctrl", {}).get("env", {}))
    remapped = sorted(a for a in s2.O1 if s2.cfg(a, s2.R445, x).get("x_remap"))
    assert len(remapped) == 19 and s2.MPC2 in remapped and "lr400_16_1" not in remapped and "p333" not in remapped
    assert not any(s2.cfg(a, s2.TUNE[0], x).get("x_remap") for a in s2.O1)


def test_grid_holds_the_stored_members(s2):
    """§5.3: the five stored local-speed rules are grid points with the stored configuration."""
    x = s2.s01.scenario(s2.SEEDS_T[0])
    members = {"lr400_16_1": (400, 16, 1), "lr400_13_2": (400, 13, 2), "lr1000_10_1": (1000, 10, 1), "lr1000_16_2": (1000, 16, 2), "grid_lr400_13_1": (400, 13, 1)}
    assert len(set(s2.GRID_L)) == 16
    for a, g in members.items():
        assert g in s2.GRID_L
        assert s2.cfg(s2.lname(*g), s2.TUNE[0], x) == s2.cfg(a, s2.TUNE[0], x)


def test_block_r(s2):
    """§5.4: no control, constant levels, three shares, no slowdowns, plant c4 in the 8 tuning cells."""
    jobs = s2.block_r("rd")
    assert len(jobs) == 3360 and {j[2] for j in jobs} == set(s2.LEVELS_R)
    for n, c, q, seed, _ in jobs[:: 97]:
        assert "ramp" not in c and "perturb" not in c.get("ctrl", {}).get("env", {}) and c["share"] in s2.SHARES_R
        assert c["tau_rise"] == 0.05 and c["x_built"] and c["main_queue"] and seed in s2.SEEDS_R
        assert n.startswith("R|R295-") and n.endswith(f"|{q:.0f}|{seed}")


def test_first_seed_batch(s2):
    """Every cell and arm of the main job, and every block R slot, has a run in the first batch."""
    m = s2.main_jobs("rd")
    jobs = [j for v in m.values() for j in v]
    first = [j for j in jobs if s2.first_seed(j)]
    cell_arm = {(n.split("|")[0], n.rsplit("|", 1)[1]) for n, *_ in jobs if not n.startswith("R|")}
    assert cell_arm == {(n.split("|")[0], n.rsplit("|", 1)[1]) for n, *_ in first if not n.startswith("R|")}
    assert len([j for j in first if j[0].startswith("R|")]) == 8 * 7 * 3
    assert len({j[0] for j in jobs}) == len(jobs)
    assert all(j[1]["main_queue"] for j in jobs)


def test_b6(s2):
    """B6: 24 arms, names equal to the stored rows shipped with the code."""
    names = [n for n, *_ in s2.b6_jobs("rd")]
    stored = json.loads(s2.B6_ROWS.read_text())["rows"]
    assert len(names) == 24 and sorted(names) == sorted(r["name"] for r in stored)
    assert not any(c.get("main_queue") for _, c, *_ in s2.b6_jobs("rd"))


def test_b1_identity_judge(s2):
    base = f"B1|{s2.TUNE[-1]['id']}|{s2.SMOKE_SEED}"
    rows = {}
    for a in ("nc", "p333"):
        r0 = {"name": f"{base}|{a}", "cfg": {}, "delay": 10.0, "ttc_net": 3}
        rows[r0["name"]] = r0
        rows[r0["name"] + "~q"] = {**r0, "name": r0["name"] + "~q", "cfg": {"main_queue": True}, s2.QUEUE: [0.0, 3.0]}
        rows[r0["name"] + "~m"] = {**r0, "name": r0["name"] + "~m", "x": 1, s2.QUEUE: [0.0, 3.0]}
    assert all(v["pass"] for v in s2.b1_identity(rows).values())
    rows[f"{base}|nc~q"]["delay"] = 10.5
    assert not s2.b1_identity(rows)["nc"]["pass"]
    rows[f"{base}|nc~q"]["delay"] = 10.0
    rows[f"{base}|p333~m"][s2.QUEUE] = [0.0, 2.0]
    assert not s2.b1_identity(rows)["p333"]["pass"]


def test_picks_jobs(s2):
    """§5.1: 1,200 runs; the event-clock versions differ from their 10-s ones only in the clock; O2 and O1-L's pick on R445 pass the guard."""
    from v5b2.freeway import evaluate as ev
    z = s2.s8.ARMS["rules"]["3e"]["ctrl"]["zone_own_state"]["zones"]
    jobs = s2.picks_jobs(z, "L400_16_1", "rd")
    assert len(jobs) == 1200 and len({j[0] for j in jobs}) == 1200
    byname = {j[0]: j[1] for j in jobs}
    ce, s = s2.TUNE[0]["id"], s2.SEEDS_T[0]
    a, b = byname[f"{ce}|{s}|O2"], byname[f"{ce}|{s}|O2~clock"]
    assert b["ctrl"]["env"].pop("event_clock") and b["ctrl"]["env"].pop("decision") == 2.0 and a["ctrl"]["env"].pop("hold") == 10.0
    assert a == b
    for n, c in byname.items():
        if n.startswith(s2.R445["id"]):
            ev.check_cfg(c, n)
            ev.geometry_guard(c, c["ctrl"].get("env", {}))
