"""Gap level by speed: bins, the row check and the reading. No simulation: runs are replaced by made-up rows."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODS = ("study", "evaluate_slice", "checks", "replay_health", "brake_classes")


@pytest.fixture(scope="module")
def sl():
    for m in MODS:
        sys.modules.pop(m, None)
    spec = importlib.util.spec_from_file_location("speed_levels_v5b3", ROOT / "analysis" / "v5b3" / "speed_levels.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    yield m
    for p in (ROOT / "analysis" / "t1107", ROOT / "analysis" / "t1116", ROOT):
        while str(p) in sys.path:
            sys.path.remove(str(p))
    for m in MODS:
        sys.modules.pop(m, None)


def test_bins(sl):
    assert sl.speed_bin(0.0) == 0 and sl.speed_bin(9.9 / 3.6) == 0 and sl.speed_bin(10.0 / 3.6 + 1e-9) == 1
    assert sl.speed_bin(100.0 / 3.6 + 1e-9) == 10 and sl.speed_bin(200.0 / 3.6) == sl.N_SPEED - 1
    assert [sl.gap_bin(t) for t in (0.8, 1.0, 1.2, 1.4, 1.6)] == [0, 2, 4, 6, 8]
    assert sl.gap_bin(0.5) == 0 and sl.gap_bin(2.0) == 8


def test_r157_table(sl):
    assert sl.r157_min(0.0) == 1.0 and sl.r157_min(7.2) == 1.0 and sl.r157_min(10.0) == 1.1
    assert sl.r157_min(55.0) == 1.5 and sl.r157_min(60.0) == 1.6


def test_lv_per_level(sl):
    assert sl.lv_per_level([1, 2, 3, 4, 10, 20, 30, 40, 100, 200, 300, 400]) == [111, 222, 333, 444]


def row(name, lv, h=None, **extra):
    r = {"name": name, "seed": int(name.split("|")[1]), "q": 5000.0, "cfg": {"ctrl": {}}, "all_delay": 1.5, "lv": lv} | extra
    if h is not None:
        r["spd_lv"] = h
    return r


def hist(sl, per_level, speed_bin=8):
    h = sl.empty()
    h["cmd"][speed_bin] = list(per_level)
    h["app"][speed_bin][0] = sum(per_level)     # all applied at 0.8 s; only the totals are checked
    return h


def test_check_row(sl):
    lv = [0, 0, 0, 5, 0, 1, 0, 7, 0, 0, 2, 3]
    old = row("nominal|7526000|V0c0", lv)
    good = row("nominal|7526000|V0c0", lv, hist(sl, [0, 1, 2, 15]), health={"fatal": []})
    assert sl.check_row(good, old) == []
    assert sl.check_row(row("nominal|7526000|V0c0", lv), old) == ["no spd_lv"]
    moved = row("nominal|7526000|V0c0", lv, hist(sl, [0, 1, 2, 15]), all_delay=1.6)
    assert any(p.startswith("all_delay") for p in sl.check_row(moved, old))
    miscount = row("nominal|7526000|V0c0", lv, hist(sl, [0, 1, 2, 14]))
    assert any("differs from lv" in p for p in sl.check_row(miscount, old))
    added = row("nominal|7526000|V0c0", lv, hist(sl, [0, 1, 2, 15]), extra_key=1)
    assert any(p.startswith("extra_key") for p in sl.check_row(added, old))


def test_group(sl):
    assert [sl.group(a) for a in ("V0c3", "M5c0", "lr400_16_1", "3ex1", "3ex2", "MPC-F2")] == ["LP-F", "LP-R", "LA", "ZR1", "ZR2", "PRS"]


def test_pick_drops_no_control(sl):
    rows = [row(f"nominal|{s}|{a}", []) for s in (7526000, 7526001, 7526002) for a in sl.rh.bench_arms()]
    p = sl.pick(rows, 2)
    arms = {sl.rh.parts(r["name"])[2] for r in p}
    assert "nc" not in arms and len(arms) == len(sl.rh.bench_arms()) - 1
    assert {r["seed"] for r in p} == {7526000, 7526001}


def test_reading_and_compare(sl, tmp_path):
    lv = [0, 0, 0, 6, 0, 0, 0, 0, 0, 0, 0, 0]
    picked = [row("nominal|7526000|V0c0", lv), row("nominal|7526000|lr400_16_1", lv)]
    h1 = sl.empty()
    h1["cmd"][3] = [0, 0, 0, 2]     # 30-40 km/h
    h1["cmd"][9] = [0, 0, 0, 4]     # 90-100 km/h
    h1["app"][3] = [2, 0, 0, 0, 0, 0, 0, 0, 0]
    h1["app"][9] = [4, 0, 0, 0, 0, 0, 0, 0, 0]
    fresh = {"nominal|7526000|V0c0": row("nominal|7526000|V0c0", lv, h1),
             "nominal|7526000|lr400_16_1": row("nominal|7526000|lr400_16_1", lv, hist(sl, [0, 0, 0, 5]))}     # 5 != lv's 6: left out
    res = sl.reading(picked, fresh)
    assert set(res) == {"LP-F"}
    r = res["LP-F"]
    assert r["bound"] == 6 and r["rows"] == 1
    assert r["share_08_at_or_below_60"] == pytest.approx(2 / 6) and r["share_08_80_and_above"] == pytest.approx(4 / 6)
    assert r["applied_below_r157_table_share_of_bound"] == pytest.approx(2 / 6)
    assert r["applied_below_0.9_at_80_and_above_share_of_bound"] == pytest.approx(4 / 6)
    assert r["by_speed"][3]["levels"] == [0.0, 0.0, 0.0, 1.0]
    (tmp_path / "stored.jsonl").write_text("".join(json.dumps(x) + "\n" for x in picked))
    (tmp_path / "fresh.jsonl").write_text("".join(json.dumps(x) + "\n" for x in fresh.values()))
    c = sl.compare(tmp_path)
    assert c["exact"] == 1 and not c["ok"] and "nominal|7526000|lr400_16_1" in c["failed"]
