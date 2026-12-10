"""Plant c4, stages 0 and 1: cells, arms, configurations and jobs; the stage-0 judges and the stage-1 reader on planted inputs. No simulation."""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
C4 = ROOT / "analysis" / "c4"
SHARED = ("study", "evaluate_slice", "checks", "s01", "checks01", "read01", "read01_b", "retest01")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, C4 / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def mods():
    """s01 imports T1116's `study` by that name; other tests load T1107's under the same name, so both are cleared around this module."""
    keep = list(sys.path)
    for m in SHARED:
        sys.modules.pop(m, None)
    s01 = _load("s01")
    yield s01, _load("checks01"), _load("read01")
    for m in SHARED:
        sys.modules.pop(m, None)
    sys.path[:] = keep


@pytest.fixture(scope="module")
def s01(mods):
    return mods[0]


@pytest.fixture(scope="module")
def ck(mods):
    return mods[1]


@pytest.fixture(scope="module")
def rd(mods):
    return mods[2]


def run_kw(c: dict) -> dict:
    """The environment options evaluate.run_one builds for configuration c."""
    from v5b2.freeway import evaluate as ev
    ctrl = c.get("ctrl", {})
    kw = {"cav": True, "decision": 5.0} if set(ev.RULE_KEYS) & set(ctrl) else {"zones": True, "decision": 10.0, "w_change": 0.1}
    kw |= ctrl.get("env", {})
    if "pt" in ctrl:
        from v5b2.freeway.train_per_cav import act_env
        kw |= act_env(ctrl["pt"])
    return kw


def test_cells_and_arms(s01):
    cs = s01.cells()
    ids = [c["id"] for c in cs]
    assert len(cs) == 22 and len(set(ids)) == 22
    assert ids[0] == "R295-05-05-t05" and "R445-23-10-t05" in ids and ids[-2:] == ["R295-15-15-t20", "R445-15-15-t20"]
    assert sum(c["rate"] == 0.2 for c in cs) == 2 and sum(c["ramp"] == [15, 15] for c in cs) == 4
    low = [c["id"] for c in s01.cells(17)]
    assert "R445-17-17-t05" in low and not any("-23-" in i for i in low)
    fall = [c["id"] for c in s01.cells(15)]     # the twin cells are map cells
    assert len(fall) == len(set(fall)) == 20 and fall[-2:] == ["R295-15-15-t20", "R445-15-15-t20"]
    assert len(s01.ARMS) == 14 and len(set(s01.ARMS)) == 14


def test_stage1_jobs(s01):
    js = s01.stage1_jobs(23, "/tmp/rd")
    names = [j[0] for j in js]
    assert len(js) == 22 * 40 * 14 == 12_320 and len(set(names)) == len(names)
    assert s01.parse("R445-23-05-t05|7528003|3E-L") == ("R445-23-05-t05", 7_528_003, "3E-L")
    by = {j[0]: j for j in js}
    a, b = by["R295-05-05-t05|7528007|nc"], by["R445-23-23-t05|7528007|LP-F"]
    assert a[1]["share"] == b[1]["share"] and a[2] == b[2] and a[3] == b[3] == 7_528_007     # one scenario per seed in every cell
    x = s01.scenario(7_528_007)
    assert a[1]["ramp"] == [x["start"], x["end"]] and 0.25 <= x["share"] <= 0.5 and 4500 <= x["start"] <= 6000


def test_every_configuration_passes_the_run_guards(s01):
    from v5b2.freeway import evaluate as ev
    pol = [s01.s16.s8.RUNS / f for f in s01.POLICIES.values()]
    x = s01.scenario(7_528_000)
    for ce in (s01.cell("R295", 5, 23, 0.05), s01.cell("R445", 23, 5, 0.05), s01.twin("R445", 0.2)):
        for a in s01.ARMS:
            c = s01.c4_cfg(a, ce, x)
            ev.check_cfg(c, a)
            if "pt" in c["ctrl"] and not all(p.exists() for p in pol):
                continue
            ev.geometry_guard(c, run_kw(c))


def test_c4_keys(s01):
    x = s01.scenario(7_528_000)
    keep = copy.deepcopy(s01.s16.s8.TRAINING_SLOWDOWNS)
    r295, r445 = s01.c4_cfg("ZR2", s01.cell("R295", 5, 23, 0.05), x), s01.c4_cfg("ZR2", s01.cell("R445", 5, 23, 0.05), x)
    assert s01.s16.s8.TRAINING_SLOWDOWNS == keep     # the stored slowdown spec is not written into
    assert r295["ramp_shares"] == [0.05, 0.23] and r295["tau_rise"] == 0.05 and r295["x_built"] and r295["fix_x"]
    assert "accel_len" not in r295 and "x_remap" not in r295
    assert r445["accel_len"] == r445["accel2_len"] == 450.0 and r445["x_remap"]
    assert r445["ctrl"]["env"]["perturb"] == {"kind": "random", "geometry": "built"}
    assert "x_remap" not in s01.c4_cfg("f08", s01.cell("R445", 5, 23, 0.05), x) and "x_remap" not in s01.c4_cfg("AP", s01.cell("R445", 5, 23, 0.05), x)
    assert s01.c4_cfg("na", s01.twin(), x)["share"] == 0.0
    assert s01.twin(rate=0.2)["ramp"] == [15, 15] and 15 / 100.0 == 0.15     # the twin cell writes the stored split exactly


def test_fixed_gap_arms_are_the_stored_rules(s01):
    from v5b2.freeway.environments import HEADWAYS_S
    climb = lambda a: [(s01.FIXED[a][1] or HEADWAYS_S)[min(k, s01.FIXED[a][0])] for k in range(4)]
    for mid, lo, hi in (("f09", "f08", "f10"), ("f11", "f10", "f12")):     # the middle arm is on the line at every step
        assert climb(mid) == pytest.approx([(a + b) / 2 for a, b in zip(climb(lo), climb(hi))])
    x = s01.scenario(7_528_000)
    arm = lambda n: s01.s16.s8.arm_cfg(n, x["share"], (x["start"], x["end"]))
    assert s01.old_cfg("f12", x) == arm("p111") and s01.old_cfg("f10", x) == arm("p222") and s01.old_cfg("f08", x) == arm("p333")
    for a, gap in (("f11", 1.1), ("f09", 0.9)):
        c = s01.old_cfg(a, x)
        lev, hw = c["ctrl"]["cav_rule"][0], c["ctrl"]["env"]["headways"]
        assert [i for i in range(4) if hw[i] != HEADWAYS_S[i]] == [lev] and hw[lev] == gap
    assert s01.old_cfg("LA", x) == arm("lr400_16_1") and s01.old_cfg("LP-F", x) == arm("V0c0") and s01.old_cfg("LP-R", x) == arm("M5c0")


def test_the_event_clock_arms_build_their_environment(s01, tmp_path):
    from v5b2.freeway import environments as be
    x = s01.scenario(7_528_000)
    ap = s01.c4_cfg("AP", s01.twin(), x)
    assert ap["ctrl"]["approach"] == {"th": 2.0, "long": 1, "base": 3}
    for c in (ap, s01.on_clock(s01.c4_cfg("f08", s01.twin(), x))):
        kw = {k: v for k, v in run_kw(c).items() if k != "perturb"}
        env = be.make(run_dir=str(tmp_path), **kw)
        assert env.clock is not None and env.hold == 2.0 and env.decision == 2.0
    assert "hold" in s01.c4_cfg("f08", s01.twin(), x)["ctrl"]["env"]     # on_clock copies: the 10-s arm keeps its hold


def test_stage0_jobs(s01):
    plain, traced = s01.stage0_jobs("/tmp/rd")
    names = [j[0] for j in plain + traced]
    assert len(set(names)) == len(names)
    count = lambda js, p: sum(j[0].startswith(p) for j in js)
    assert count(plain, "nominal|") == 24 and count(plain, "C2|") == 8 and count(plain, "C5|old|") == 4 and count(plain, "C6|") == 320
    assert count(plain, "C6b|") == 80 and count(plain, "C8|") == 6 and count(plain, "C11|") == 42 and len(plain) == 484
    assert {n.split("|")[2] for n in names if n.split("|")[0] in ("C2", "C5", "C7", "C9", "C10")} == {"7528900", "7528902"}
    assert {n.split("|")[2] for n in names if n.split("|")[0] in ("C8", "C11")} == {"7528902"}
    assert count(traced, "C5|") == 8 and count(traced, "C7|") == 4 and count(traced, "C9|") == 2 and count(traced, "C10|") == 4 and len(traced) == 18
    by = {j[0]: j[1] for j in plain}
    w, a = by["C2|R295-15-15-t05|7528900|f08"], by["C2|R295-15-15-t05|7528900|f08~absent"]
    assert {k: v for k, v in w.items() if k != "ramp_shares"} == a
    stored = {r["name"] for r in json.loads(s01.C1_ROWS.read_text())["rows"]}
    assert stored == {n for n in names if n.startswith("nominal|")}
    assert all(c.get("measure") is True for n, c in by.items() if n.startswith("C6|"))


def test_c1_rows_are_the_baseline(s01):
    t = json.loads(s01.C1_ROWS.read_text())
    assert len(t["rows"]) == 24 and len(t["files"]) == 4
    assert {r["seed"] for r in t["rows"]} == set(s01.SEEDS_C1)


class FakeEnv:
    def __init__(self, clock=None):
        from types import SimpleNamespace
        self.sim, self.plant, self.alks_all = SimpleNamespace(t=1.0), {"tau_rise": 0.05}, {"a", "b"}
        self.on, self.lvl, self.clock, self.due_now = {"a"}, {"a": 3}, clock, set()


def test_trace_reads_gaps_and_decisions(s01, monkeypatch):
    import libsumo
    taus = {"a": 0.8, "b": 1.0, "h": 1.5}
    monkeypatch.setattr(libsumo.vehicle, "getIDList", lambda: ["a", "b", "h"])
    monkeypatch.setattr(libsumo.vehicle, "getTau", lambda v: taus[v])
    T, env = s01.Trace(), FakeEnv()
    T.second(env)
    taus |= {"a": 0.85, "b": 1.2}
    env.sim.t = 2.0
    T.second(env)
    T.second(env)     # the same second again is not read twice
    s = T.summary()
    assert (s["alks_s"], s["bound_s"], s["n_rise"], s["n_over"]) == (4, 2, 2, 1) and s["max_rise"] == pytest.approx(0.2)
    assert s["hist"] == {"3:0.800": 1, "3:0.850": 1} and s["rate"] == 0.05
    T.observed(env, (["a", "b"], None, None, np.array([True, False])))
    clocked = FakeEnv(clock=object())
    clocked.sim.t, clocked.due_now = 4.0, {"b"}
    T.observed(clocked, (["a", "b"], None, None, np.array([True, True])))
    assert T.summary()["cars"] == {"a": {"first": 2.0, "last": 4.0, "dec": [2.0]}, "b": {"first": 2.0, "last": 4.0, "dec": [4.0]}}
    assert (s["n_s"], s["veh_s"], T.summary()["lag"]) == (2, 6, 2.0)


def test_install_reads_after_the_environment(s01, monkeypatch):
    import libsumo
    from v5b2.freeway import environments as be
    calls = []
    for cls, tag in ((be.MergeEnv, "m"), (be.ZoneEnv, "z"), (be.CavEnv, "c")):
        monkeypatch.setattr(cls, "_v2v", lambda self, tag=tag: calls.append(tag))
    monkeypatch.setattr(be.CavEnv, "_obs", lambda self: (["a"], None, None, np.array([True])))
    monkeypatch.setattr(be.CavEnv, "_apply", lambda self, action: self.lvl.update({v: self.lvl.get(v, 0) + 1 for v in action}))
    monkeypatch.setattr(libsumo.vehicle, "getIDList", lambda: ["a"])
    monkeypatch.setattr(libsumo.vehicle, "getTau", lambda v: 0.8)
    T, env = s01.Trace(), FakeEnv()
    s01.install(T)
    be.CavEnv._v2v(env)
    env.sim.t = 2.0
    be.ZoneEnv._v2v(env)
    o = be.CavEnv._obs(env)
    be.CavEnv._apply(env, {"a": 1, "x": 1})
    assert calls == ["c", "z"] and T.alks_s == 2 and o[0] == ["a"] and T.dec == {"a": [2.0]} and T.max_move == 1 and env.lvl == {"a": 4, "x": 1}


# Stage-0 judges on planted inputs


def test_c1_c2_c8_identity(ck):
    old = [{"name": f"nominal|{s}|nc", "a": 1.0, "b": [1, 2]} for s in range(24)]
    new = {r["name"]: dict(r, health={"ok": 1}) for r in old}
    assert ck.c1(new, old)["pass"] and ck.c1(new, old)["added"] == ["health"]
    new["nominal|3|nc"]["b"] = [1, 3]
    assert ck.c1(new, old)["differ"] == {"nominal|3|nc": ["b"]}
    del new["nominal|4|nc"]
    assert not ck.c1(new, old)["pass"]
    rows = {f"C2|c|{s}|{a}{t}": {"name": "x", "cfg": t, "q": 1.0} for s in (1, 2) for a in ("nc", "f08") for t in ("", "~absent")}
    assert ck.c2(rows, "c", (1, 2))["pass"]
    rows["C2|c|2|f08"]["q"] = 2.0
    assert not ck.c2(rows, "c", (1, 2))["pass"]
    c8 = {"C8|c|1|nc": {"name": "C8|c|1|nc", "v": 1}, "C8|c|1|nc~2": {"name": "C8|c|1|nc~2", "v": 1}}
    assert ck.c8(c8, ["C8|c|1|nc"])["pass"]
    c8["C8|c|1|nc~2"]["w"] = 0
    assert not ck.c8(c8, ["C8|c|1|nc"])["pass"]


def test_c3_lanes(ck):
    r295 = {"2_0": 500.0, "3a_0": 294.72, "3a_1": 294.72, "3_0": 1196.0, "4a_0": 294.72, "4_0": 996.0}
    r445 = dict(r295, **{"3a_0": 444.72, "3a_1": 444.72, "4a_0": 444.72})
    assert ck.c3({"R295": r295, "R445": r445})["pass"]
    assert not ck.c3({"R295": r295, "R445": dict(r445, **{"4a_0": 444.0})})["pass"]
    assert not ck.c3({"R295": r295, "R445": dict(r445, **{"3_0": 1196.5})})["pass"]
    assert not ck.c3({"R295": r295, "R445": dict(r445, **{"3a_0": 600.0, "4a_0": 600.0})})["pass"]


def test_c4_shares(ck):
    pairs = sorted({f"{a}-{b}" for h in (23, 20, 17, 15) for a in (5, 10, h) for b in (5, 10, h)})
    counts = {k: {"ramp": int(k.split("-")[0]) * 1000, "ramp2": int(k.split("-")[1]) * 1000} for k in pairs}
    for k, c in counts.items():
        c["main"] = 100_000 - c["ramp"] - c["ramp2"]
    inp = {"counts": counts, "lists": {k: ["h1", "h2"] for k in pairs}}
    assert ck.c4(inp)["pass"]
    assert not ck.c4({"counts": counts, "lists": {k: v for k, v in inp["lists"].items() if k != "20-20"}})["pass"]
    bad = copy.deepcopy(inp)
    bad["counts"]["5-5"]["ramp"] += 400
    bad["counts"]["5-5"]["main"] -= 400
    assert not ck.c4(bad)["pass"]
    bad = copy.deepcopy(inp)
    bad["lists"]["5-5"] = ["h1", "h3"]
    assert not ck.c4(bad)["pass"]


def test_c5_c9_c10_traces(ck):
    seeds, arms = (1, 2), ("f08", "LP-F")
    cells, rates = {"new": "n", "old": "o"}, {"new": 0.05, "old": 0.2}
    rows, tr = {}, {}
    for s in seeds:
        for a in arms:
            for ce, r in (("n", 0.05), ("o", 0.2)):
                rows[f"C5|{ce}|{s}|{a}"] = {"name": "x", "cfg": ce, "v": s}
                tr[f"C5|{ce}|{s}|{a}"] = {"n_over": 0, "n_rise": 10, "max_rise": r if s == 1 else r / 2, "rate": r}
            rows[f"C5|old|{s}|{a}"] = {"name": "y", "cfg": "old", "v": s}
        rows[f"C2|t|{s}|f08"] = {"name": "z", "cfg": "t", "v": s}
    c5 = lambda: ck.c5(rows, tr, cells, rates, seeds, arms, "t")
    assert c5()["pass"]
    for key, bad in (("n_over", 1), ("rate", None), ("rate", 0.2)):
        keep = tr["C5|n|1|f08"][key]
        tr["C5|n|1|f08"][key] = bad
        assert not c5()["pass"], (key, bad)
        tr["C5|n|1|f08"][key] = keep
    for n in ("C5|n|1|f08", "C5|n|1|LP-F"):     # no gap rose at the rate
        tr[n]["max_rise"] = 0.02
    assert not c5()["pass"]
    for n in ("C5|n|1|f08", "C5|n|1|LP-F"):
        tr[n]["max_rise"] = 0.05
    rows["C5|n|2|f08"]["v"] = 9     # the traced row differs from the untraced one
    assert not c5()["pass"] and c5()["read_only"] == {"C5|n|2|f08": ["v"]}
    rows["C5|n|2|f08"]["v"] = 2
    rows["C5|o|2|LP-F"]["v"] = 9
    assert not c5()["pass"]
    c9 = {"na1": {"all_delay": 5.0}, "nc1": {"all_delay": 6.0}}
    assert ck.c9(c9, {"na1": {"alks_s": 0, "n_s": 1800, "veh_s": 90000}}, [("na1", "nc1")])["pass"]
    assert not ck.c9(c9, {"na1": {"alks_s": 3, "n_s": 1800, "veh_s": 90000}}, [("na1", "nc1")])["pass"]
    assert not ck.c9(c9, {"na1": {"alks_s": 0, "n_s": 0, "veh_s": 0}}, [("na1", "nc1")])["pass"]     # a dead trace
    good = {"hist": {"3:0.900": 990, "3:1.000": 10, "0:1.600": 500}}
    r = ck.c10({"t": good}, {"t": "f09"})
    assert r["pass"] and r["at_level"]["t"] == pytest.approx(1000 / 1500, abs=1e-4)
    assert not ck.c10({"t": {"hist": {"3:0.900": 970, "3:1.000": 30}}}, {"t": "f09"})["pass"]
    assert not ck.c10({"t": {"hist": {"2:0.900": 1000}}}, {"t": "f09"})["pass"]     # the old target level
    assert ck.c10({"t": {"hist": {"2:1.100": 100}}}, {"t": "f11"})["pass"]
    assert not ck.c10({"t": {"hist": {"1:1.200": 100}}}, {"t": "f11"})["pass"]


def test_c6_high_level(ck):
    seeds, heavy, highs = range(20), set(range(7)), (23, 20, 17, 15)
    cell_of = lambda r, a, b: f"{r}-{a}-{b}"

    def rows_with(above: dict) -> dict:
        """above: level -> seeds over the bar on every road and high ramp."""
        rows = {}
        for r in ("A", "B"):
            for h in highs:
                for k, (p1, p2) in ((1, (h, 10)), (2, (10, h))):
                    for s in seeds:
                        worst = 20.0 if s in above.get(h, ()) else 0.0
                        rows[f"C6|{cell_of(r, p1, p2)}|{s}|nc"] = {"m_minute": {f"ramp{k}_pending": [0.0, worst * 60.0], f"ramp{3 - k}_pending": [0.0]}}
        return rows

    c6 = lambda rows: ck.c6(rows, cell_of, ("A", "B"), highs, seeds, heavy)
    r = c6(rows_with({23: (0, 1, 2), 20: (0, 1)}))     # 23 % has 3 heavy scenarios above, 20 % has 2
    assert r["pass"] and r["high"] == 20
    assert c6(rows_with({23: (0, 1, 2), 17: (12,)}))["high"] == 15     # a light scenario above fails 17 %, so 20 % does not count
    assert not c6(rows_with({15: (0, 1, 2)}))["pass"]
    rows = rows_with({})
    for k in [k for k in rows if "-15-" in k]:
        del rows[k]     # missing rows count as above the bar
    assert not c6(rows)["pass"]


def test_c6b_and_c11(ck):
    names = [f"C6b|R295-05-05-t05|{s}|nc" for s in range(3)]
    rows = {n: {"m_main_pending_min": [0.0, 60.0 * (5 + 5 * i)]} for i, n in enumerate(names[:2])}
    r = ck.c6b(rows, names)
    assert r["pass"] and r["report"] and r["table"]["R295-05-05-t05"] == {"median": 10.0, "max": 10.0, "above": 0, "n": 2}
    row = {"all_delay": 1.0, "b451": 3.0, "lv": [1, 0, 0, 0] * 3, "tau_on_n": 4, "tau_on_match": 4, "health": {"fatal": []}}
    rows = {"C11|c|1|f08": row, "C11|c|1|nc": {"all_delay": 2.0, "b451": 1.0}}
    assert ck.c11(rows, list(rows))["pass"]
    assert not ck.c11(rows, [*rows, "C11|c|1|AP"])["pass"]
    rows["C11|c|1|f08"] = dict(row, health={"fatal": ["NAN"]})
    assert not ck.c11(rows, list(rows))["pass"]


def test_c7_decisions(ck):
    ok = {"max_move": 1, "lag": 8.0, "cars": {"a": {"first": 300.0, "last": 330.0, "dec": [300.0, 304.0, 314.0, 324.0]}, "b": {"first": 300.0, "last": 305.0, "dec": []}}}
    rows = {"r1": {"lv": [0, 1, 0, 3] * 3}, "r2": {"lv": [0, 0, 0, 4] * 3}}
    r = ck.c7({"t": ok}, ["t"], rows, {"r1": "r2"}, ["t"])
    assert r["pass"] and r["longest"] == 10.0 and r["early"] == {"t": round(1 / 3, 4)}
    assert ck.level_shares(rows["r1"]) == [0.0, 0.25, 0.0, 0.75]
    assert not ck.c7({"t": dict(ok, lag=12.0)}, ["t"], rows, {}, [])["pass"]
    empty = dict(ok, cars={"b": {"first": 300.0, "last": 305.0, "dec": []}})
    assert not ck.c7({"t": empty}, ["t"], rows, {}, [])["pass"]
    tick = dict(ok, cars={"a": {"first": 300.0, "last": 330.0, "dec": [300.0, 310.0, 320.0]}})
    assert ck.c7({"t": tick}, ["t"], rows, {}, [])["pass"] and not ck.c7({"t": tick}, ["t"], rows, {}, ["t"])["pass"]     # no event in AP
    assert not ck.c7({}, ["t"], rows, {}, [])["pass"]


# Stage-1 reader on planted rows

PLAIN = {"all_delay": 1000.0, "ttc3": 100.0, "ttc2": 40.0, "b451": 30.0, "ttc3_s_hi": 50.0, "alks_b451_step": 10.0, "end_stop": 5.0, "end_stop2": 50.0}


FIXED_ARMS = ("f08", "f09", "f10", "f11", "f12")


def planted(rd, cells: list, room_cells: set, off_cells: set, drop: dict, delay_only: set = frozenset(), braking: dict | None = None) -> tuple:
    """Rows with noise. Room cells: f08 cuts delay by 20 % and nc has 30 % more high-speed close-following than f08. delay_only: the
    delay cut alone. braking: cell -> f08's excess over nc on b451, given to every fixed arm and LA, with the delay cut. Off cells:
    f09's b451 sits 10 % of f08's below the line between f08 and f10. nc has no ttc2 key in four seeds; na rows have no
    alks_b451_step, as runs write them."""
    rng, braking = np.random.default_rng(1), braking or {}
    rows, dropped = {}, []
    for c in cells:
        ce = c["id"]
        for s in rd.SEEDS:
            if s - rd.SEEDS[0] < drop.get(ce, 0):
                dropped.append(f"{ce}|{s}")
                continue
            for a in rd.ARMS:
                r = {m: x * (1 + 0.01 * rng.standard_normal()) for m, x in PLAIN.items()}
                if (ce in room_cells or ce in delay_only or ce in braking) and a in FIXED_ARMS:
                    r["all_delay"] *= 0.8
                if ce in room_cells and a == "nc":
                    r["ttc3_s_hi"] *= 1.3
                if ce in braking and a in (*FIXED_ARMS, "LA"):
                    r["b451"] += braking[ce]
                if ce in off_cells and a == "f09":
                    r["b451"] -= 3.0
                if a not in ("nc", "na"):
                    r["lv"] = [1, 2, 3, 4] * 3
                if a == "nc" and s % 10 == 3:
                    del r["ttc2"]
                if a == "na":
                    del r["alks_b451_step"]
                rows[f"{ce}|{s}|{a}"] = r | {"name": f"{ce}|{s}|{a}"}
    return {"high": 23, "cells": cells}, rows, set(dropped)


@pytest.fixture(scope="module")
def plant(s01, rd):
    cells = s01.cells()
    ids = [c["id"] for c in cells]
    room, off = {ids[0], ids[1], ids[2]}, {ids[0], ids[1]}
    return planted(rd, cells, room, off, {ids[5]: 5, ids[6]: 4}, {ids[7]}, {ids[8]: 6.0, ids[9]: 4.0}), ids


def test_room_rule(rd, plant):
    (meta, rows, dropped), ids = plant
    res = rd.reading(meta, rows, dropped)
    c = res["cells"]
    assert [i for i in ids if c[i]["room"]] == [*ids[:3], ids[8]]
    assert c[ids[5]]["void"] and not c[ids[6]]["void"] and c[ids[6]]["kept"] == 36
    assert [c[i]["label"] for i in ids[3:10]] == ["no room", "no room", "void", "no room", "room not shown", "room", "room not shown"]
    k = c[ids[0]]
    assert k["K0"]["holds"] and k["K0"]["e"] == pytest.approx(-20.0, abs=2.0) and k["K1"]["readings"] == ["ttc3_s_hi"] and k["K2"]["holds"]
    assert k["K1"]["ttc3_s_hi"]["nc"]["e"] == pytest.approx(30.0, abs=3.0) and k["K1"]["ttc3_s_hi"]["nc"]["lo"] > 0
    assert k["K1"]["ttc3_s_hi"]["f08_floor"] == pytest.approx(50.0, abs=1.0) and k["K1"]["b451"]["f08_floor"] == pytest.approx(0.0, abs=1.0)
    b, n = c[ids[8]], c[ids[9]]     # f08 brakes over the limit 6 and 4 more times than nc
    assert b["K1"]["readings"] == ["b451"] and b["K1"]["b451"]["f08_floor"] == pytest.approx(6.0, abs=0.5) and b["K2"]["LA_floor"]["b451"] >= 5
    assert n["K1"]["b451"]["f08_floor"] == pytest.approx(4.0, abs=0.5) and n["K1"]["b451"]["nc"]["e"] <= -10 and not n["K1"]["holds"]
    assert not c[ids[3]]["K0"]["holds"] and not c[ids[3]]["K1"]["holds"]
    g = res["line09"]
    assert (g["cells_with_room"], g["open"], g["needed"], g["counting"], g["off"]) == (4, True, 2, ids[:2], True)
    assert g["by_reading"]["b451"]["minus"] == ids[:2] and g["by_reading"]["b451"]["plus"] == []
    assert c[ids[2]]["line09"]["b451"]["sign"] == 0 and "line09" not in c[ids[3]]
    assert c[ids[0]]["levels"]["f08"] == [0.1, 0.2, 0.3, 0.4] and "nc" not in c[ids[0]]["levels"]
    assert set(res["rate"]) == {"R295", "R445"} and len(res["lane"]) == 11 - 1     # one R295 cell is void (ids[5])
    assert rd.reading(meta, rows, dropped) == res     # fixed resampling seed


def test_the_statistic(rd):
    ref = np.arange(1.0, 41.0)
    c = rd.cmp(ref * 0.9 - ref, ref)
    assert c["e"] == pytest.approx(100.0 * np.median(-0.1 * ref) / np.median(ref)) and c["lo"] <= c["e"] <= c["hi"]
    assert rd.cmp(np.ones(40), np.zeros(40)) == {"e": None, "lo": None, "hi": None}
    assert np.array_equal(rd.index(40), rd.index(40)) and rd.index(40).shape == (10_000, 40)


def test_the_line_needs_two_cells(rd, s01):
    cells = s01.cells()
    ids = [c["id"] for c in cells]
    g = rd.reading(*planted(rd, cells, {ids[0], ids[1], ids[2]}, {ids[0]}, {}))["line09"]
    assert (g["cells_with_room"], g["needed"], g["counting"], g["off"]) == (3, 2, ids[:1], False)
    g = rd.reading(*planted(rd, cells, {ids[0]}, {ids[0]}, {}))["line09"]
    assert (g["cells_with_room"], g["open"], g["off"]) == (1, False, False)


def test_absent_counts_read_as_zero(rd, plant):
    (meta, rows, dropped), ids = plant
    ce = ids[0]
    assert rd.values(rows, ce, [7_528_003, 7_528_004], "nc", "ttc2")[0] == 0.0 and rd.values(rows, ce, [7_528_003], "na", "alks_b451_step")[0] == 0.0
    assert rd.reading(meta, rows, dropped)["cells"][ce]["medians"]["na"]["alks_b451_step"] == 0.0


def test_incomplete_scenarios_stop_the_reading(rd, plant):
    (meta, rows, dropped), ids = plant
    rows = dict(rows)
    del rows[f"{ids[4]}|7528010|AP"]
    with pytest.raises(SystemExit):
        rd.reading(meta, rows, dropped)
    res = rd.reading(meta, rows, dropped, partial=True)
    assert res["cells"][ids[4]]["incomplete"] == [7_528_010] and res["cells"][ids[4]]["kept"] == 39


def _close(x, y) -> bool:
    if isinstance(x, dict):
        return isinstance(y, dict) and list(x) == list(y) and all(_close(x[k], y[k]) for k in x)
    if isinstance(x, list):
        return isinstance(y, list) and len(x) == len(y) and all(_close(a, b) for a, b in zip(x, y))
    if isinstance(x, float) or isinstance(y, float):
        return x is not None and y is not None and abs(x - y) <= 1e-9 * max(1.0, abs(x), abs(y))
    return type(x) is type(y) and x == y


def test_the_two_readers_agree(rd, plant, tmp_path):
    """B5: the second reader, written from READING.md alone, gives the same reading.json on planted rows, here with a stale
    duplicate line and an arm whose lv is missing in some rows."""
    b = _load("read01_b")
    (meta, rows, dropped), ids = plant
    rows = copy.deepcopy(rows)
    for s in (7_528_001, 7_528_002):
        del rows[f"{ids[0]}|{s}|LA"]["lv"]
    stale = dict(rows[f"{ids[1]}|7528003|nc"], ttc3=1.0)
    (tmp_path / "cells.json").write_text(json.dumps(meta))
    (tmp_path / "s1.jsonl").write_text(json.dumps(stale) + "\n" + "".join(json.dumps(r) + "\n" for r in rows.values()))
    (tmp_path / "drops.json").write_text(json.dumps({"dropped_scenarios": sorted(dropped)}))
    for partial in (False, True):
        a = json.loads(json.dumps(rd.reading(*rd.load(tmp_path), partial)))
        assert _close(a, json.loads(json.dumps(b.reading(tmp_path, partial))))
    rows[f"{ids[2]}|7528011|f10"].pop("b451")     # a required reading is missing: both stop
    (tmp_path / "s1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
    with pytest.raises(SystemExit):
        rd.load(tmp_path)
    with pytest.raises(Exception):
        b.reading(tmp_path, True)


def test_the_readers_agree_with_high_level_15(rd, s01, tmp_path):
    b = _load("read01_b")
    cells = s01.cells(15)
    ids = [c["id"] for c in cells]
    meta, rows, dropped = planted(rd, cells, {ids[0], ids[4]}, {ids[0]}, {ids[1]: 2})
    (tmp_path / "cells.json").write_text(json.dumps(dict(meta, high=15)))
    (tmp_path / "s1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
    (tmp_path / "drops.json").write_text(json.dumps({"dropped_scenarios": sorted(dropped)}))
    a = json.loads(json.dumps(rd.reading(*rd.load(tmp_path))))
    assert len(a["cells"]) == 20 and len(a["lane"]) == 10 and _close(a, json.loads(json.dumps(b.reading(tmp_path))))


def test_reader_writes_both_files(rd, plant, tmp_path):
    (meta, rows, dropped), _ = plant
    (tmp_path / "cells.json").write_text(json.dumps(meta))
    (tmp_path / "s1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
    (tmp_path / "drops.json").write_text(json.dumps({"dropped_scenarios": sorted(dropped)}))
    assert rd.main(tmp_path, False) == 0
    res = json.loads((tmp_path / "reading.json").read_text())
    assert res["line09"]["off"] and "# Plant c4, stage 1" in (tmp_path / "reading.md").read_text()


# Re-test of R445-20-10-t05 (§13)

def test_retest_jobs(s01):
    js = s01.retest_jobs("/tmp/rd")
    names = [j[0] for j in js]
    assert len(js) == 4 * 40 == 160 and len(set(names)) == 160 and all(n.startswith("R445-20-10-t05|") for n in names)
    seeds = {j[3] for j in js}
    assert seeds == set(s01.SEEDS_RETEST) and not seeds & (set(s01.SEEDS_SCAN) | set(s01.SEEDS_SMOKE) | set(s01.SEEDS_C1))
    by = {j[0]: j for j in js}
    x = s01.scenario(7_528_041)
    assert by["R445-20-10-t05|7528041|LA"][1] == s01.c4_cfg("LA", s01.retest_cell(), x)
    assert {s01.parse(n)[2] for n in names} == set(s01.RETEST_ARMS)


def _retest_rows(rt, s01, room: bool, drop: int = 0) -> tuple:
    """With room: f08 cuts delay by 20 % and nc has 30 % more high-speed close-following than f08. Without: LA's high-speed
    close-following is 15, under the floor."""
    rng, ce = np.random.default_rng(2), s01.retest_cell()["id"]
    rows, dropped = {}, []
    for s in s01.SEEDS_RETEST:
        if s - s01.SEEDS_RETEST[0] < drop:
            dropped.append(f"{ce}|{s}")
            continue
        for a in s01.RETEST_ARMS:
            r = {m: x * (1 + 0.01 * rng.standard_normal()) for m, x in PLAIN.items()}
            if a in ("f08", "f12"):
                r["all_delay"] *= 0.8
            if a == "nc":
                r["ttc3_s_hi"] *= 1.3
            if a == "LA" and not room:
                r["ttc3_s_hi"] = 15.0
            if a == "nc" and s % 10 == 3:
                del r["ttc2"]
            rows[f"{ce}|{s}|{a}"] = r | {"name": f"{ce}|{s}|{a}"}
    return rows, set(dropped)


def test_retest_reading(s01, tmp_path):
    rt = _load("retest01")
    res = rt.reading(*_retest_rows(rt, s01, True))
    assert res["label"] == "room" and res["kept"] == 40 and res["agree"] and res["K1"]["readings"] == ["ttc3_s_hi"]
    res = rt.reading(*_retest_rows(rt, s01, False))
    assert res["label"] == "no room" and res["K2"]["LA_floor"]["ttc3_s_hi"] == 15.0 and res["agree"]
    res = rt.reading(*_retest_rows(rt, s01, True, drop=5))
    assert res["label"] == "void" and not res["room"] and res["kept"] == 35
    rows, dropped = _retest_rows(rt, s01, True)
    (tmp_path / "s1r.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
    (tmp_path / "drops.json").write_text(json.dumps({"dropped_scenarios": sorted(dropped)}))
    assert rt.main(tmp_path) == 0 and json.loads((tmp_path / "retest.json").read_text())["label"] == "room"
    del rows["R445-20-10-t05|7528050|f12"]
    with pytest.raises(SystemExit):
        rt.reading(rows, dropped)
