"""G1's job lists (v5b6_g1.md §4.1), offline."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
KW = {"pt_dir": "/runs/g1_pt", "pr_pick": "PR_l1_b3_c2", "o1l": "L400_16_1", "o1l_clock": True,
      "o2_zones": [{"th": 0, "crowd": 0, "level": 0, "free": 3}] * 5, "o2_clock": False}


@pytest.fixture(scope="module")
def g1():
    keep = list(sys.path)
    spec = importlib.util.spec_from_file_location("g1_jobs", ROOT / "analysis" / "g1" / "g1.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    yield m
    sys.path[:] = keep


def test_counts_and_names(g1):
    a = g1.arms(**KW)
    assert len(a) == 5 + 1 + 5 + 28 + 2 == 41 and "na" not in a and "nc" in a and "p333" in a and "MPC-F2" in a
    js = g1.g_jobs("rd", **KW)
    assert len(js) == 41 * 10 * 160 == 65_600 and len({j[0] for j in js}) == len(js)
    assert len(g1.t_jobs("rd")) == 640 and sum(map(g1.first_seed, js)) == 41 * 10


def test_configs_equal_the_stored_ones(g1):
    from v5b2.freeway import evaluate as ev
    x = g1.s01.scenario(7_529_000)
    a = g1.arms(**KW)
    for ce in g1.CELLS:
        assert a["M5c0"](ce, x) == g1.s01.c4_cfg("LP-R", ce, x)
        assert a["M5c3"](ce, x)["ctrl"]["pt"].endswith("train_M5/C3_final.pt")
        assert a["PR"](ce, x) == g1.pr.cfg("PR_l1_b3_c2", ce, x)
        assert a["3E-L"](ce, x) == g1.s2.cfg("3E-L", ce, x)
        assert a["O1L"](ce, x) == g1.s01.on_clock(g1.s2.cfg("L400_16_1", ce, x))
        p = a["PTc2"](ce, x)
        assert p["ctrl"]["pt"] == "/runs/g1_pt/C2_final.pt" and "hold" not in p["ctrl"]["env"]
        assert bool(p.get("x_remap")) == (ce is g1.s2.R445) and p.get("accel_len") == (450.0 if ce is g1.s2.R445 else None)
        for n in ("PTc0", "PR", "M5c1", "O1L", "O2", "p333"):
            ev.check_cfg(a[n](ce, x), n)
