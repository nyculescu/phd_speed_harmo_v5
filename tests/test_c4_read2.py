"""Plant c4, stage 2's reader (v5b5_s2.md §5, B4) on planted rows, and its agreement with the second reader written from the rules alone."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
C4 = ROOT / "analysis" / "c4"
SHARED = ("study", "evaluate_slice", "checks", "s01", "checks01", "s2", "search2", "cma2", "read2", "read2_b")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, C4 / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def mods():
    keep = list(sys.path)
    for m in SHARED:
        sys.modules.pop(m, None)
    _load("s01")
    s2 = _load("s2")
    yield s2, _load("read2"), _load("read2_b")
    for m in SHARED:
        sys.modules.pop(m, None)
    sys.path[:] = keep


SLOW = {"nc": 25.0, "p222": 6.0, "3ex1": 2.7, "na": -30.0}     # planted delay change against f08, in %


def planted(s2, seed: int = 3) -> dict:
    """A row for every name of the main job: delay with the planted change and seed noise; counts drawn per row; some optional
    counts absent; block R rows with steps and counts."""
    rng = np.random.default_rng(seed)
    rows = {}
    for n, c, q, s, _ in [j for v in s2.main_jobs("rd").values() for j in v]:
        if n.startswith("R|"):
            rows[n] = {"name": n, "q": q, "seed": s, "steps": 3600, "brake3": float(rng.integers(0, 40)), "E30": float(rng.integers(0, 80)), "N": float(rng.integers(200, 400))}
            continue
        ce, s_, a = n.rsplit("|", 2)
        base = 100.0 + (hash(ce) % 7) + 0.5 * (s % 11)
        r = {"name": n, "seed": s, "q": q, "all_delay": base * (1 + SLOW.get(a, 0.0) / 100.0) + rng.normal(0, 0.5), "b451": float(rng.integers(0, 60)),
             "ttc2": float(rng.integers(0, 20)), "ttc3_s_hi": float(rng.integers(0, 40)), s2.QUEUE: [float(x) for x in rng.integers(0, 5, 4)]}
        if rng.random() > 0.05:
            r["ttc3"] = float(rng.integers(0, 120))
        rows[n] = r
    return rows


def close(x, y, path="") -> list:
    """Paths where two JSON-like values differ by more than 1e-9."""
    if isinstance(x, dict) and isinstance(y, dict):
        if set(x) != set(y):
            return [f"{path}: keys {sorted(set(x) ^ set(y))[:5]}"]
        return [p for k in x for p in close(x[k], y[k], f"{path}/{k}")]
    if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)):
        if len(x) != len(y):
            return [f"{path}: lengths {len(x)} {len(y)}"]
        return [p for i, (a, b) in enumerate(zip(x, y)) for p in close(a, b, f"{path}/{i}")]
    if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool) and not isinstance(y, bool):
        return [] if abs(x - y) <= 1e-9 else [f"{path}: {x} {y}"]
    return [] if x == y else [f"{path}: {x!r} {y!r}"]


def test_planted_effects(mods):
    s2, r2, _ = mods
    res = r2.reading(planted(s2), set())
    for ce, x in res["o1"].items():
        assert set(x["worse"]) >= {"nc", "p222", "3ex1"} and "na" not in x["worse"], ce
        assert "3ex1" not in x["set"] and {"p333", "3E-L", "MPC-F2"} <= set(x["set"]) and not set(r2.REPORTED) & set(x["set"])
        assert x["effects"]["nc"]["e"] == pytest.approx(25.0, abs=1.0)
    assert {"nc", "p222", "3ex1"} <= set(res["equal_delay"]["worse"])
    assert len(res["o1l"]["rules"]) == 16 and res["o1l"]["pick"] in res["o1l"]["rules"]
    assert set(res["r"]) == {c["id"] for c in s2.TUNE} and all(len(v) == 7 for sh in res["r"].values() for v in sh.values())


def test_dropped_scenario_leaves_the_cell(mods):
    s2, r2, _ = mods
    ce = s2.TUNE[0]["id"]
    res = r2.reading(planted(s2), {f"{ce}|{s2.SEEDS_T[3]}"})
    assert len(res["o1"][ce]["kept"]) == 39 and s2.SEEDS_T[3] not in res["equal_delay"]["kept"] and r2.void_cells(res) == []
    res = r2.reading(planted(s2), {f"{ce}|{s}" for s in s2.SEEDS_T[:5]})
    assert r2.void_cells(res) == [ce]


def test_two_readers_agree(mods):
    s2, r2, rb = mods
    for seed, drop in ((3, set()), (5, {f"{s2.TUNE[2]['id']}|{s2.SEEDS_T[7]}", f"{s2.R445['id']}|{s2.SEEDS_T[0]}"})):
        rows = planted(s2, seed)
        a, b = r2.reading(rows, drop), rb.reading(rows, drop)
        assert close(json.loads(json.dumps(a, sort_keys=True)), json.loads(json.dumps(b, sort_keys=True))) == []
