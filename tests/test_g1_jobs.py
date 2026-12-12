"""G1's job lists (v5b6_g1.md §4.1), offline."""
import importlib.util
import json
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
    assert len(js) == 41 * 10 * 320 == 131_200 and len({j[0] for j in js}) == len(js)
    assert len(g1.t_jobs("rd")) == 640 and sum(map(g1.first_seed, js)) == 2 * 41 * 10
    halves = [{j[0] for j in g1.g_jobs("rd", b, **KW)} for b in g1.BLOCKS_G]
    assert [len(h) for h in halves] == [65_600] * 2 and halves[0] | halves[1] == {j[0] for j in js}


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


def recorder(g1, monkeypatch, results: list) -> list:
    """s01.run_jobs replaced: each call is recorded and answers with the next of results."""
    calls = []

    def fake(todo, f, w, fn, state):
        calls.append({"n": len(todo), "first": all(map(g1.first_seed, todo)), "f": f.name, "state": state.name, "w": w})
        return {"failed_once": [], "lost": results[len(calls) - 1]}
    monkeypatch.setattr(g1.s01, "run_jobs", fake)
    monkeypatch.setattr(g1.s01, "pinned", lambda: [])
    monkeypatch.setattr(g1, "lpr_pinned", lambda: [])
    return calls


def test_t_runs_the_first_seed_batch_then_all(g1, monkeypatch, tmp_path):
    calls = recorder(g1, monkeypatch, [[], ["R295-10-10-t05|7528103|M5c0", "R295-20-10-t05|7528103|V0c0", "R295-10-10-t05|7528101|V0c0"]])
    assert g1.main(["t", str(tmp_path / "t"), "7"]) == 0
    assert calls == [{"n": 16, "first": True, "f": "t.jsonl", "state": "runs_t.json", "w": 7},
                     {"n": 640, "first": False, "f": "t.jsonl", "state": "runs_t.json", "w": 7}]
    d = json.loads((tmp_path / "t" / "drops_t.json").read_text())
    assert d["dropped_scenarios"] == [7_528_101, 7_528_103] and len(d["lost"]) == 3


def test_a_loss_in_the_first_batch_stops_the_job(g1, monkeypatch, tmp_path):
    calls = recorder(g1, monkeypatch, [["R295-10-10-t05|7528100|V0c0"], []])
    assert g1.main(["t", str(tmp_path), "3"]) == 1 and len(calls) == 1
    assert json.loads((tmp_path / "drops_t.json").read_text())["stopped"] == "first batch"


def test_g_needs_its_policy_files_and_runs_its_setup(g1, monkeypatch, tmp_path):
    calls = recorder(g1, monkeypatch, [[]] * 4)
    pt = tmp_path / "pt"
    pt.mkdir()
    st = tmp_path / "setup.json"
    st.write_text(json.dumps({**KW, "pt_dir": str(pt), "clocks": {}}))
    for i in range(4):
        (pt / f"C{i}_final.pt").write_bytes(b"")
    assert g1.main(["g", str(tmp_path / "g"), str(st), "5"]) == 1 and not calls and not (tmp_path / "g").exists()     # C4 is absent
    (pt / "C4_final.pt").write_bytes(b"")
    monkeypatch.setattr(g1, "lpr_pinned", lambda: ["train_M5/C2_final.pt"])
    assert g1.main(["g", str(tmp_path / "g"), str(st), "5"]) == 1 and not calls
    monkeypatch.setattr(g1, "lpr_pinned", lambda: [])
    assert g1.main(["g", str(tmp_path / "g"), str(st), "5"]) == 0
    assert [(c["n"], c["first"], c["f"], c["state"]) for c in calls] == [(820, True, "g.jsonl", "runs_g.json"), (131_200, False, "g.jsonl", "runs_g.json")]
    assert json.loads((tmp_path / "g" / "setup_g.json").read_text())["pt_dir"] == str(pt)
    assert json.loads((tmp_path / "g" / "drops_g.json").read_text()) == {"failed_once": [], "lost": [], "dropped_scenarios": []}
    assert g1.main(["g", str(tmp_path / "g1"), str(st), "5", "1"]) == 0 and [c["n"] for c in calls[2:]] == [410, 65_600]


def test_setup_gives_each_opponent_its_better_clock_on_t(g1, tmp_path):
    """f08: delay 100, ttc3 10, b451 20. O1-L's event clock has the lower ttc3 at equal delay; O2's has it too, but 2 % slower."""
    eff = {"p333": (0.0, 0.0), "L400_16_1": (0.0, -1.0), "O1L~clock": (0.0, -2.0), "O2": (0.0, -1.0), "O2~clock": (2.0, -3.0)}
    rows = [{"name": f"{ce['id']}|{s}|{a}", "all_delay": 100.0 + d, "ttc3": 10.0 + c, "b451": 20.0}
            for ce in g1.s2.TUNE for s in g1.s2.SEEDS_T for a, (d, c) in eff.items()]
    for d in ("main", "picks", "pr"):
        (tmp_path / d).mkdir()
    main_rows = [r for r in rows if r["name"].split("|")[2] in ("p333", "L400_16_1")]
    (tmp_path / "main" / "s2.jsonl").write_text("\n".join(map(json.dumps, main_rows)) + "\n")
    (tmp_path / "main" / "drops.json").write_text(json.dumps({"failed_once": [], "lost": []}))
    (tmp_path / "picks" / "picks.jsonl").write_text("\n".join(json.dumps(r) for r in rows if r not in main_rows) + "\n")
    (tmp_path / "picks" / "drops_picks.json").write_text(json.dumps({"failed_once": [], "lost": [], "o2": KW["o2_zones"], "o1l": "L400_16_1"}))
    (tmp_path / "pr" / "pick_pr.json").write_text(json.dumps({"pick": "PR_l0_b3_c3", "fallback": False}))
    out = tmp_path / "setup.json"
    assert g1.main(["setup", str(out), "/runs/pt", str(tmp_path / "pr"), str(tmp_path / "main"), str(tmp_path / "picks")]) == 0
    st = json.loads(out.read_text())
    assert {k: st[k] for k in g1.ARGS} == {"pt_dir": "/runs/pt", "pr_pick": "PR_l0_b3_c3", "o1l": "L400_16_1", "o1l_clock": True,
                                           "o2_zones": KW["o2_zones"], "o2_clock": False}
    assert st["clocks"]["O1L"]["rules"]["O1L~clock"]["C"] == pytest.approx(-20.0) and st["clocks"]["O2"]["rules"]["O2~clock"]["D"] == pytest.approx(2.0)
    assert len(g1.arms(**{k: st[k] for k in g1.ARGS})) == 41
