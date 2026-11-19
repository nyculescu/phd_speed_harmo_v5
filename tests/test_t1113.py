"""T1113: the condition plumbing (off by default), the read-back, the study's arms and scenarios, the smoke rule and the reader. No simulation."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from v5b2.freeway import evaluate as ps, vehicles as fl
from v5b2.freeway.readback import KEY, Readback

ROOT = Path(__file__).resolve().parents[1]
A13 = ROOT / "analysis" / "t1113"


@pytest.fixture
def st():
    spec = importlib.util.spec_from_file_location("study_t1113", A13 / "study.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def mods(st, monkeypatch):
    monkeypatch.setitem(sys.modules, "study", st)
    monkeypatch.syspath_prepend(str(ROOT / "analysis" / "t1107"))     # checks.py, as on the job's path
    monkeypatch.syspath_prepend(str(A13))
    for k in ("gain", "screen", "checks", "tbcheck"):
        sys.modules.pop(k, None)
    import gain
    import screen
    yield st, gain, screen
    for k in ("gain", "screen", "checks", "tbcheck"):
        sys.modules.pop(k, None)


def test_scripts_load_under_this_study():
    # the job's path: this study first, then T1107's scripts
    env = os.environ | {"PYTHONSAFEPATH": "1", "PYTHONPATH": os.pathsep.join(str(p) for p in (ROOT, A13, ROOT / "analysis" / "t1107"))}
    code = "import study, checks, evaluate_slice, tbcheck, gain, screen, null_g; assert study.RUNS.name == 't1113' and checks.arm_cfg is study.s8.arm_cfg"
    r = subprocess.run([sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]


def test_study_arms_conditions_and_scenarios(st):
    assert len(st.RULES) == 27 and "nc" in st.RULES and "3E-L" in st.RULES and len(st.arm_names()) == 32 and len(set(st.arm_names())) == 32
    assert len(st.FAST) == 21 and st.BASE in st.FAST and not set(st.SLOW) & set(st.FAST) and set(st.SLOW) < set(st.RULES)
    assert list(st.CONDITIONS)[0] == "nominal" and st.CONDITIONS["nominal"] == {} and len(st.CONDITIONS) == 6
    sc = st.load_scenarios()
    assert len(sc) == 240 and len({x["id"] for x in sc}) == 240 and {x["seed"] for x in sc} == set(range(7_522_000, 7_522_040))
    one = {x["cond"]: x for x in sc if x["seed"] == 7_522_003}
    assert len({(x["share"], x["start"], x["end"]) for x in one.values()}) == 1 and all(0.25 <= x["share"] <= 0.5 for x in sc)     # same draws under every condition
    assert st.load_scenarios(["rain"])[0]["id"] == "rain|7522000"
    for a in st.arm_names():
        base = st.s8.arm_cfg(a, 0.4, (5000.0, 5500.0))
        assert st.cond_cfg(a, "nominal", 0.4, (5000.0, 5500.0)) == base     # the nominal row is the stored arm, so stored rows reproduce
        for c, add in st.CONDITIONS.items():
            got = st.cond_cfg(a, c, 0.4, (5000.0, 5500.0))
            assert {k: v for k, v in got.items() if k not in add} == base and all(got[k] == v for k, v in add.items())
    assert st.cond_cfg("nc", "rain", 0.4, None, readback=True)["readback"] is True
    j = st.jobs(st.load_scenarios(["bold"])[:2], ["nc", "M5c0"], "/x")
    assert [x[0] for x in j] == ["bold|7522000|nc", "bold|7522000|M5c0", "bold|7522001|nc", "bold|7522001|M5c0"] and j[0][1]["hdv_tune"] == {"lcAssertive": 2.0}
    assert j[1][1]["ctrl"]["pt"].endswith("t1108/train_M5/C0_final.pt") and j[0][3] == 7_522_000
    assert "hdv_tune" not in json.dumps(st.s8.arm_cfg("nc", 0.4, None))     # a condition never reaches the stored arm


def test_condition_would_not_overwrite_an_arm(st, monkeypatch):
    monkeypatch.setitem(st.CONDITIONS, "bad", {"lcAssertive": 2.0})
    with pytest.raises(ValueError):
        st.cond_cfg("nc", "bad", 0.4, None)


def test_plant_keys_are_off_by_default(st, monkeypatch):
    c = st.s8.arm_cfg("3ex2", 0.4, None)
    p = ps.to_plant(c)
    assert "weather" not in p and "truck_share" not in p and p["hdv"] == {}
    p = ps.to_plant(c | {"weather": "heavy", "truck_share": 0.133, "hdv_tune": {"lcAssertive": 2.0}, "tau_scale": 0.7})
    assert p["weather"] == "heavy" and p["truck_share"] == 0.133 and p["hdv"] == {"lcAssertive": 2.0} and p["tau_scale"] == 0.7 and p["lc"] == {"lcAssertive": 1.4}
    for k in ("WEATHER", "B_TRUCK_SHARE", "HDV_TAU_SCALE", "HDV_ASL_SCALE", "HDV_SIGMA_SCALE", "VTYPE_TUNE", "ACCEL_LEN", "ACCEL2_LEN"):
        monkeypatch.setattr(fl, k, getattr(fl, k))     # restored after the test
    fl.tune(ps.to_plant(c))
    assert fl.WEATHER == "dry" and fl.B_TRUCK_SHARE == 0.075
    fl.tune(p)
    assert fl.WEATHER == "heavy" and fl.B_TRUCK_SHARE == 0.133 and fl.HDV_TAU_SCALE == 0.7 and fl.VTYPE_TUNE["hdv"] == {"lcAssertive": 2.0}


def fleet(monkeypatch, n=6000, **knobs):
    for k, v in ({"B_ALKS_SHARE": 0.4, "HDV_TAU_SCALE": 0.8, "HDV_ASL_SCALE": 0.5, "WEATHER": "dry", "B_TRUCK_SHARE": 0.075, "VTYPE_TUNE": {}} | knobs).items():
        monkeypatch.setattr(fl, k, v)
    return fl.sample(n, 7_522_000, 3, [float(i) for i in range(n)])


def test_fleet_under_each_condition(monkeypatch):
    nom = fleet(monkeypatch)
    cars = [v for v in nom if v.cls == "hdv_car"]
    assert abs(sum(v.cls == "truck" for v in nom) / len(nom) - 0.075) < 0.01 and abs(sum(v.cls == "alks" for v in nom) / len(nom) - 0.4) < 0.02
    rain = fleet(monkeypatch, WEATHER="heavy")
    for a, b in zip(nom, rain):     # the same vehicles; humans slower and with longer gaps, automated vehicles untouched
        assert a.cls == b.cls and a.sf == b.sf
        if a.cls == "hdv_car":
            assert b.tau == round(1.23 * a.tau, 3) and b.max_speed == round(0.930 * a.desired, 3)
        elif a.cls == "truck":
            assert b.tau == 1.23 and b.max_speed == round(0.930 * a.desired, 3)
        else:
            assert b.tau == a.tau and b.max_speed is None
    close = [v for v in fleet(monkeypatch, HDV_TAU_SCALE=0.7) if v.cls == "hdv_car"]
    assert abs(np.mean([v.tau for v in close]) / np.mean([v.tau for v in cars]) - 0.875) < 0.02
    more = fleet(monkeypatch, B_TRUCK_SHARE=0.133)
    assert abs(sum(v.cls == "truck" for v in more) / len(more) - 0.133) < 0.012 and abs(sum(v.cls == "alks" for v in more) / len(more) - 0.4) < 0.02
    monkeypatch.setattr(fl, "VTYPE_TUNE", {"lc": {"lcAssertive": 1.4}, "hdv": {"lcAssertive": 2.0}})
    car, truck, alks = (next(v for v in nom if v.cls == k) for k in ("hdv_car", "truck", "alks"))
    monkeypatch.setattr(fl, "ALKS_EXPLICIT", None)
    assert 'lcAssertive="2.0"' in car.vtype_xml() and 'lcAssertive="1.4"' in truck.vtype_xml() and 'lcAssertive="1.4"' in alks.vtype_xml()


def test_readback_counts_and_differences():
    spec = {"h1": SimpleNamespace(cls="hdv_car", truck_body=False, tau=0.9, max_speed=25.0, desired=27.0),
            "h2": SimpleNamespace(cls="hdv_car", truck_body=False, tau=1.1, max_speed=None, desired=28.0),
            "t1": SimpleNamespace(cls="truck", truck_body=False, tau=None, max_speed=None, desired=24.0),
            "a1": SimpleNamespace(cls="alks", truck_body=False, tau=1.6, max_speed=None, desired=27.8)}
    held = {"h1": (0.9, 25.0, "2"), "h2": (1.3, 55.0, "2"), "t1": (1.0, 25.0, "1.4"), "a1": (0.8, 20.0, "1.4")}
    veh = SimpleNamespace(getTau=lambda v: held[v][0], getMaxSpeed=lambda v: held[v][1], getParameter=lambda v, k: held[v][2] if k == KEY else None)
    ls = SimpleNamespace(vehicle=veh, simulation=SimpleNamespace(getDepartedIDList=lambda: ["h1", "h2", "t1", "a1", "ghost"]))
    S = {}
    from collections import defaultdict
    S = defaultdict(float)
    Readback(ls, SimpleNamespace(dem=SimpleNamespace(by_id=spec)), S).step()
    assert S["rb_n_hdv_car"] == 2 and S["rb_n_truck"] == 1 and S["rb_n_alks"] == 1 and S["rb_lc_hdv_car"] == 4.0 and S["rb_lc_alks"] == 1.4
    assert S["rb_bad_tau"] == 1 and S["rb_tau_hdv_car"] == pytest.approx(2.2) and "rb_tau_alks" not in S     # h2 holds 1.3 against 1.1; the truck's default 1.0 is right
    assert S["rb_capped_hdv_car"] == 1 and S["rb_bad_cap"] == 0 and S["rb_cap_ratio_hdv_car"] == pytest.approx(25.0 / 27.0)


def rb_row(n=(3000, 400, 1600), lc=1.4, tau=0.92, capped=0, ratio=0.0, bad=0.0):
    return {"rb_n_hdv_car": n[0], "rb_n_truck": n[1], "rb_n_alks": n[2], "rb_lc_hdv_car": lc * n[0], "rb_lc_truck": 1.4 * n[1], "rb_lc_alks": 1.4 * n[2],
            "rb_tau_hdv_car": tau * n[0], "rb_bad_tau": bad, "rb_capped_hdv_car": capped, "rb_cap_ratio_hdv_car": ratio * capped}


def test_smoke_rule_per_condition(mods):
    _, _, screen = mods
    nom = rb_row()
    good = {"nominal": nom, "close": rb_row(tau=0.92 * 0.875), "rain": rb_row(tau=0.92 * 1.23, capped=3000, ratio=0.930), "bold": rb_row(lc=2.0), "shy": rb_row(lc=1.0),
            "trucks": rb_row(n=(2700, 665, 1635))}
    for c, r in good.items():
        assert all(ok for ok, _ in screen.smoke_checks(c, r, nom)), (c, screen.smoke_checks(c, r, nom))
    for c, r in {"close": nom, "rain": rb_row(tau=0.92 * 1.23), "bold": nom, "shy": nom, "trucks": nom, "nominal": rb_row(bad=3.0)}.items():
        assert not all(ok for ok, _ in screen.smoke_checks(c, r, nom)), c     # a condition that did not reach SUMO fails
    assert not all(ok for ok, _ in screen.smoke_checks("nominal", rb_row(capped=5, ratio=0.93), nom))


BASE_ROW = {"all_delay": 1e5, "ttc_net": 400.0, "b449": 900.0, "b451": 60.0, "collisions": 0.0}


def write_rows(st, d: Path, plant: dict, noise=(0.01, 0.3, 0.05, 0.2), seed=5, collide=None) -> None:
    """Every arm equal up to noise; plant[(condition, arm)] = {key: factor}. The per-scenario level is shared by the arms, as in paired runs."""
    rng = np.random.default_rng(seed)
    for c in st.CONDITIONS:
        with (d / f"c_{c}_0.jsonl").open("w") as f:
            for x in st.load_scenarios([c]):
                lvl = 1.0 + (x["start"] + x["end"] - 9000.0) / 6000.0
                for a in st.arm_names():
                    r = {k: v * lvl * (1.0 + s * rng.standard_normal()) for (k, v), s in zip(list(BASE_ROW.items())[:4], noise)} | {"collisions": 0.0}
                    for k, fac in plant.get((c, a), {}).items():
                        r[k] *= fac
                    if collide == c and a == "nc":
                        r["collisions"] = 1.0
                    f.write(json.dumps({"name": f"{x['id']}|{a}", **r}) + "\n")


def test_reader_noise_reads_kill(mods, tmp_path, capsys):
    st, _, screen = mods
    write_rows(st, tmp_path, {})
    res = screen.read(tmp_path)
    assert not any(any(g["pass"]) for g in res.values())
    assert "KILL: no measure reaches its bar in any condition" in capsys.readouterr().out
    assert json.loads((tmp_path / "reading.json").read_text())["n"] == 40


def test_reader_finds_a_planted_adaptive_gain_and_only_that(mods, tmp_path, capsys):
    st, _, screen = mods
    # an adaptation gain needs a crossing: the rule that suits one condition is worse in the others, or it would be the single pick
    others = lambda c: [x for x in st.CONDITIONS if x != c]
    plant = {("rain", "lr400_16_1"): {"ttc_net": 0.5}} | {(c, "lr400_16_1"): {"ttc_net": 1.2} for c in others("rain")}     # the gain to find
    plant |= {("bold", "nc"): {"ttc_net": 0.3, "all_delay": 1.2}}     # no control is not among the fast arms
    plant |= {("shy", "os1_15_10"): {"ttc_net": 0.5, "all_delay": 1.04}} | {(c, "os1_15_10"): {"ttc_net": 1.2} for c in others("shy")}     # bought with 4 % delay
    plant |= {("close", "p333"): {"all_delay": 0.95}} | {(c, "p333"): {"all_delay": 1.02} for c in others("close")}     # a delay gain of 5 %
    write_rows(st, tmp_path, plant, noise=(0.01, 0.15, 0.05, 0.2))
    res = screen.read(tmp_path)
    conds = list(st.CONDITIONS)
    assert [c for c, ok in zip(conds, res["TTC<3"]["pass"]) if ok] == ["rain"] and res["TTC<3"]["G"][conds.index("rain")] > 30.0
    assert [c for c, ok in zip(conds, res["delay"]["pass"]) if ok] == ["close"]
    shy = conds.index("shy")
    assert res["TTC<3"]["G"][shy] > 10.0 and res["TTC<3"]["delay"][shy] < -1.0 and not res["TTC<3"]["pass"][shy]
    assert not any(res["at limit"]["pass"]) and not any(res["over limit"]["pass"])
    out = capsys.readouterr().out
    assert "SURVIVE" in out and "TTC<3 in rain" in out and "delay in close" in out
    assert screen.read(tmp_path, guard=False)["TTC<3"]["pass"][shy]


def test_reader_voids_a_condition_with_collisions(mods, tmp_path, capsys):
    st, _, screen = mods
    plant = {("rain", "lr400_16_1"): {"ttc_net": 0.5}} | {(c, "lr400_16_1"): {"ttc_net": 1.2} for c in st.CONDITIONS if c != "rain"}
    write_rows(st, tmp_path, plant, noise=(0.01, 0.15, 0.05, 0.2), collide="rain")
    res = screen.read(tmp_path)
    out = capsys.readouterr().out
    assert res["TTC<3"]["pass"][list(st.CONDITIONS).index("rain")] and "void conditions: ['rain']" in out and "KILL" in out


def test_one_rule_better_in_one_condition_and_equal_elsewhere_is_no_adaptation_gain(mods, tmp_path):
    st, _, screen = mods
    write_rows(st, tmp_path, {("rain", "lr400_16_1"): {"ttc_net": 0.5}}, noise=(0.01, 0.15, 0.05, 0.2))
    res = screen.read(tmp_path)
    assert res["TTC<3"]["single_all"] == "lr400_16_1" and not any(res["TTC<3"]["pass"])     # it is simply the best single rule


def test_identity_requires_rules_and_notes_policies(mods, tmp_path, capsys):
    st, _, screen = mods
    write_rows(st, tmp_path, {})
    stored = tmp_path / "stored.jsonl"
    lines = [json.loads(x) for x in (tmp_path / "c_nominal_0.jsonl").read_text().splitlines()]
    keep = [r | {"name": "T|" + r["name"].split("|", 1)[1], "cfg": {"other": 1}} for r in lines if r["name"].rsplit("|", 1)[1] in st.STORED]
    stored.write_text("".join(json.dumps(r) + "\n" for r in keep))
    assert screen.identity(tmp_path, stored) == 0
    keep[next(i for i, r in enumerate(keep) if r["name"].endswith("|M5c2"))]["ttc_net"] += 1.0
    stored.write_text("".join(json.dumps(r) + "\n" for r in keep))
    assert screen.identity(tmp_path, stored) == 0 and "NOTE nominal M5c2" in capsys.readouterr().out
    keep[next(i for i, r in enumerate(keep) if r["name"].endswith("|p333"))]["all_delay"] += 1.0
    stored.write_text("".join(json.dumps(r) + "\n" for r in keep))
    assert screen.identity(tmp_path, stored) == 1
