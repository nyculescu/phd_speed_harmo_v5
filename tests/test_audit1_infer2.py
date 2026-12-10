"""Audit 1 inference, wave 2 (analysis/audit1/spec_infer.md section 6, post hoc): the tracked inputs, cell3 against both versions of
decide3.read_cell, the D4 variants of round 2's validation, the lane-length study's nulls and two-way intervals, and the benchmark's
effects in six forms with intervals. Synthetic data with known answers, the registered readers as oracles, and step-0 reproductions when
the stored rows are present."""
import ast
import hashlib
import importlib.util
import json
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from audit1 import infer as I # noqa: E402

RESULTS = ROOT / "analysis/audit1/results"
NEEDLE = "/".join(("docs", "local")) # spelled in parts so that this file does not name the folder itself


def need(*paths):
    return pytest.mark.skipif(not all(Path(p).exists() for p in paths), reason="stored rows not on this machine")


def docs_local_strings(path: Path) -> list:
    """Lines of the string constants of a Python file that name the git-ignored folder, docstrings left out."""
    tree = ast.parse(path.read_text())
    doc = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
           and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and NEEDLE in n.value and id(n) not in doc]


# 6.1 inputs

def test_the_scan_sees_a_path_and_skips_a_docstring(tmp_path):
    f = tmp_path / "a.py"
    f.write_text(f'"""Reads {NEEDLE}/x."""\nfrom pathlib import Path\nP = Path("{NEEDLE}/research/o.json")\n')
    assert docs_local_strings(f) == [3]


@pytest.mark.parametrize("rel", ["analysis/audit1/infer.py", "analysis/audit1/infer2.py", "tests/test_audit1_infer.py"])
def test_no_code_names_the_ignored_folder(rel):
    assert docs_local_strings(ROOT / rel) == []


def test_round_readers_load_the_tracked_opponents():
    assert I.OPPONENTS == ROOT / "analysis/data/research/baseline_v3/opponents.json"
    sums = dict(reversed(line.split(None, 1)) for line in (ROOT / "analysis/data/SHA256SUMS").read_text().splitlines())
    assert hashlib.sha256(I.OPPONENTS.read_bytes()).hexdigest() == sums["./research/baseline_v3/opponents.json"]


# 6.2 cell3 and the D9 fix

def arm(n, ttc, delay, seed):
    rng = np.random.default_rng(seed)
    return {"all_delay": delay + rng.normal(0, 1.0, n), "ttc_net": ttc + rng.normal(0, 5.0, n), "passed": np.full(n, 2000.0), "b3_step": np.full(n, 100.0),
            "alks_full_moving": np.zeros(n), "collisions": np.zeros(n), "sev3": np.zeros(n)}


def planted_d9(n=20):
    """Rows on which the two versions of read_cell differ: the copy rule meets the delay filter without being a form, and the counting
    rule p333 has more close-following than the single rule, so the interval of the adaptation share lies below 0."""
    a = {"p333": (1000.0, 1000.0), "slow": (600.0, 1030.0), "nc": (1400.0, 1300.0), "single": (800.0, 1100.0), "copy": (1100.0, 1000.0)}
    X = {(f"X1|{k}", I.Q): arm(n, t, d, seed=i + 1) for i, (k, (t, d)) in enumerate(a.items())}
    X |= {(f"X1|d{i}", I.Q): arm(n, 700.0, 1000.0, seed=10 + i) for i in range(5)}
    o = {"cells": {"X1": {"forms": {"uniform": "p333", "own": "slow"}, "delay_opponent": "p333"}}, "single_rule": "single"}
    return X, o


def as_rows(a: dict) -> dict:
    return {s: {k: float(v[s]) for k, v in a.items()} for s in range(len(a["all_delay"]))}


def decide3_at(tmp_path, rev: str | None):
    """decide3 as committed at rev (git show), or as it is in the tree; both import today's conf3/common.py."""
    sys.path.insert(0, str(ROOT / "analysis/conf3"))
    pytest.importorskip("common")
    src = ROOT / "analysis/conf3/decide3.py"
    if rev is not None:
        try:
            text = subprocess.run(["git", "-C", str(ROOT), "show", f"{rev}:analysis/conf3/decide3.py"], check=True, capture_output=True, text=True).stdout
        except (OSError, subprocess.CalledProcessError):
            pytest.skip(f"no git history with {rev}")
        src = tmp_path / f"decide3_{rev}.py"
        src.write_text(text)
    spec = importlib.util.spec_from_file_location(src.stem + "_oracle", src)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cell3_mirrors_read_cell_at_07cb891_and_follows_todays_on_request(tmp_path):
    X, o = planted_d9()
    T = {k: as_rows(v) for k, v in X.items()}
    old, new = I.cell3(X, "X1", o), I.cell3(X, "X1", o, rule="current")
    head, today = decide3_at(tmp_path, "07cb891").read_cell(T, "X1", o), decide3_at(tmp_path, None).read_cell(T, "X1", o)
    assert I.differs(old, head, I.CELL3_FIELDS) == [] and I.differs(new, today, I.CELL3_FIELDS) == []
    assert old["counts"] == ["p333"] and new["counts"] == ["p333", "copy"] and old["copy_counts"] and new["copy_counts"]
    assert old["adaptation"]["share_closed"] is None and new["adaptation"]["share_closed"] is not None
    assert old["adaptation"]["per_condition_vs_single"][2] < 0
    with pytest.raises(ValueError):
        I.cell3(X, "X1", o, rule="newest")


def test_cell3_current_rule_counts_the_copy_by_the_variants_filter():
    X, o = planted_d9()
    assert I.cell3(X, "X1", o, I.Var(counting="none"), rule="current")["counts"] == ["p333", "slow", "copy"]
    ctx = {"tune": {"X1": {"p333": True, "slow": False, "copy": False}}}
    assert I.cell3(X, "X1", o, I.Var(counting="tune"), ctx, rule="current")["counts"] == ["p333"]
    assert I.cell3(X, "X1", o, I.Var(counting="tune"), ctx)["counts"] == ["p333"]


# 6.3 D4 at round 2's validation stage

def planted_round2(n=40):
    """Round 2's validation arms in X1 and X2: every candidate's learners at TTC 700, the incumbent v3w at 760, p333 at 1000 and a strong
    rule `slow` (TTC 690, delay 3 % over p333) that the registered filter leaves out; the tail candidate is weaker (TTC 800)."""
    X = {}
    for c in I.PRIMARY:
        for name, (t, d) in {"p333": (1000.0, 1000.0), "slow": (690.0, 1030.0), "nc": (1400.0, 1300.0), I.RULE: (900.0, 1000.0)}.items():
            X[(f"{c}|{name}", I.Q)] = arm(n, t, d, seed=zlib.crc32(f"{c}|{name}".encode()))
        for k in [*I.ORDER2, "v3w"]:
            p = I.PREFIX2[k]
            ttc = 800.0 if k == "tail" else 760.0 if k == "v3w" else 700.0
            for i in range(5):
                for nm in ([f"{p}{i}"] if k == "tail" else [f"{p}{i}u{u}" for u in (250, 500)]):
                    X[(f"{c}|{nm}", I.Q)] = arm(n, ttc, 1000.0 if "u500" in nm or k == "tail" else 1001.0, seed=zlib.crc32(f"{c}|{nm}".encode()))
    o2 = {"cells": {c: {"forms": {"uniform": "p333", "own": "slow"}, "delay_opponent": "p333"} for c in I.PRIMARY}, "single_rule": "p333"}
    return X, o2


def test_validation2_reads_the_counting_set_of_a_variant():
    X, o2 = planted_round2()
    reg = I.validation2(X, o2, False)
    assert reg == I.validation2(X, o2, False, I.REG, None)
    none = I.validation2(X, o2, False, I.Var(counting="none"))
    for k in I.ORDER2:
        assert reg["results"][k]["count"] == 10 and none["results"][k]["count"] == 0
        assert {c: x["tuned"] for c, x in reg["results"][k]["cells"].items()} == {"X1": 5, "X2": 5}
    assert none["finalists"] == reg["finalists"] # the count orders the finalists; it does not decide who advances
    ctx = {"tune": {c: {"p333": True, "slow": True} for c in I.PRIMARY}}
    assert I.validation2(X, o2, False, I.Var(counting="tune"), ctx)["results"]["sw"]["count"] == 0


# infer2 is imported inside the tests, so that on a tree without it each earlier test still fails for its own reason

def J():
    from audit1 import infer2
    return infer2


# 6.6 the six forms

def test_six_forms_on_constant_learner_offsets():
    c = np.array([-10.0, -1.0, 0.0, 1.0, 20.0]) # median 0, mean 2
    O = np.full(30, 100.0)
    P = O[:, None] + c[None, :]
    pts = J().forms_points(P, O, -1)
    want = {"read16": 0.0, "mean_of_5": -2.0, "learner_medians": -2.0, "mean": -2.0, "dom_pooled": 0.0, "dom_mean_of_5": -2.0}
    assert pts == pytest.approx(want)
    dr = J().forms_draws(P, O, -1, I.draw16(30, 5, 400, np.random.default_rng(2)), seeds_only=True)
    assert all(np.allclose(dr[f], want[f]) for f in J().FORMS) # scenarios carry no spread; learners fixed


def test_forms_draws_equal_plain_numpy_on_every_draw():
    rng = np.random.default_rng(5)
    n, b = 12, 60
    O = rng.gamma(4.0, 50.0, n)
    P = O[:, None] * rng.uniform(0.7, 1.2, (n, 5)) + rng.normal(0, 10, (n, 5))
    si, li = I.draw16(n, 5, b, rng)
    got = J().forms_draws(P, O, -1, (si, li), chunk=7)
    den, dm = np.median(O), O.mean()
    for j in range(b):
        Pb, Ob = P[si[j]][:, li[j]], O[si[j]]
        Db = Pb - Ob[:, None]
        want = {"read16": np.median(Db) / den, "mean_of_5": np.median(Pb.mean(1) - Ob) / den, "learner_medians": np.mean(np.median(Db, axis=0)) / den,
                "mean": Db.mean() / dm, "dom_pooled": (np.median(Pb) - np.median(Ob)) / den, "dom_mean_of_5": (np.median(Pb.mean(1)) - np.median(Ob)) / den}
        assert all(got[f][j] == pytest.approx(-100.0 * want[f], rel=1e-12, abs=1e-12) for f in J().FORMS)


def test_read16_form_equals_the_registered_effect():
    rng = np.random.default_rng(8)
    O = rng.gamma(3.0, 100.0, 50)
    P = O[:, None] * rng.uniform(0.8, 1.1, (50, 5))
    idx = I.draw16(50, 5, 2000, rng)
    reg = I.effect16(P, O, -1, idx, False)
    lo, hi = J().interval(J().forms_draws(P, O, -1, idx)["read16"])
    assert J().forms_points(P, O, -1)["read16"] == pytest.approx(reg["e"], rel=1e-12) and (lo, hi) == pytest.approx((reg["lo"], reg["hi"]), rel=1e-12)


def test_seeds_only_draws_equal_the_two_level_ones_for_identical_learners():
    rng = np.random.default_rng(4)
    O = rng.gamma(3.0, 100.0, 40)
    P = np.tile((O * 0.9 + rng.normal(0, 5, 40))[:, None], (1, 5))
    idx = I.draw16(40, 5, 500, rng)
    a, b = J().forms_draws(P, O, -1, idx), J().forms_draws(P, O, -1, idx, seeds_only=True)
    assert all(np.allclose(a[f], b[f]) for f in J().FORMS)


# 6.4 and 6.5 the lane-length study

def planted_vv(n=40, spread=0.0, seed=0):
    """Two lane lengths; the five learners 20 % under both rules at 300 m, learner j shifted by spread * (j - 2) %."""
    rng = np.random.default_rng(seed)
    V = {"_seeds": list(range(n)), "_drops": []}
    for c, lvl in (("L300", 1000.0), ("L600", 100.0)):
        base = rng.gamma(20.0, lvl / 20.0, n)
        V[c] = {}
        for a in (*J().VV_RULES, *J().VV_REFS):
            x = base * rng.uniform(0.95, 1.05, n)
            V[c][a] = {k: x.copy() for k in J().VV_KEYS}
        for j, w in enumerate(I.V3W):
            x = base * (0.8 if c == "L300" else 1.0) * (1 + spread * (j - 2) / 100) * rng.uniform(0.97, 1.03, n)
            V[c][w] = {k: x.copy() for k in J().VV_KEYS}
    return V


def test_vv_reading_needs_its_null_to_show():
    V = planted_vv()
    bt = I.Boot(40, 400, 3)
    r = J().vv_read(V, bt, False, {})
    assert r["replication"]["lr400_16_1"]["lo"] > 0 and r["replication"]["lr400_16_1"]["null"] == "needed, not computed"
    assert r["verdict"]["V3a replication"] == "NOT REPLICATED"
    ok = {f"{m} {x}": {"rate": 0.01, "ok": True} for m in ("replication", "main_lane") for x in J().VV_RULES}
    assert J().vv_read(V, bt, False, ok)["verdict"]["V3a replication"] == "REPLICATED"
    bad = ok | {"replication grid_lr400_13_1": {"rate": 0.03, "ok": False}}
    assert J().vv_read(V, bt, False, bad)["verdict"]["V3a replication"] == "NOT REPLICATED"
    assert {j[0] for j in J().vv_null_jobs(V, r, True)} == set(ok) and all(j[3] for j in J().vv_null_jobs(V, r, True))


def test_vv_two_way_equals_seed_only_for_identical_learners_and_widens_with_spread():
    V = planted_vv()
    for c in ("L300", "L600"):
        for w in I.V3W:
            V[c][w] = V[c][I.V3W[0]]
    bt = I.Boot(40, 400, 3)
    a, b = J().vv_read(V, bt, False, {}), J().vv_read(V, bt, True, {})
    assert I.close(J().comparable(a), J().comparable(b))
    for m, k in (("merge1", "end_stop"), ("merge2", "end_stop2")):
        assert np.allclose(J().cut_draws(V, bt, "v3w", k, True)[1], J().cut_draws(V, bt, "v3w", k, False)[1])
    V2 = planted_vv(spread=10.0)
    s, t = J().vv_read(V2, bt, False, {}), J().vv_read(V2, bt, True, {})
    assert t["replication"]["lr400_16_1"]["se"] > s["replication"]["lr400_16_1"]["se"]


def test_vv_null_job_follows_the_registered_rules(monkeypatch):
    calls = []

    def fake(Dl, seed, per_seed, swaps, nb, pct):
        calls.append((seed, per_seed, swaps, nb, pct))
        return 0.025 if swaps == 2000 else 0.015 if nb == 1000 else 0.009
    monkeypatch.setattr(I, "null_rate_cf", fake)
    hold = J().vv_null_job(("replication lr400_16_1", [np.zeros(3)], 100, True, False))
    assert calls == [(100, True, 2000, 1000, I.L975), (100 + 7_919, True, 20000, 1000, I.L975)] and hold["re_rate"] == 0.015 and hold["ok"]
    calls.clear()
    w = J().vv_null_job(("worse_600 lr400_16_1", [np.zeros(3)], 200, False, True))
    assert calls == [(200, False, 20000, 4000, J().P9875)] and w["ok"] and "re_rate" not in w
    monkeypatch.setattr(I, "null_rate_cf", lambda *a: 0.0095)
    assert not J().vv_null_job(("worse_600 x", [np.zeros(3)], 1, False, True))["ok"]


@need(I.RUNS / "vv_remote/vv_screen/s6_rows.jsonl")
def test_vv_seed_only_readings_reproduce_the_stored_reading():
    V = J().load_vv()
    bt = I.Boot(len(V["_seeds"]), J().VV_B, J().VV_SEED)
    mine = J().comparable(J().vv_read(V, bt, False, {}))
    want = J().stored_view(json.loads((J().VV_DIR / "v3.json").read_text()))
    for name in ("replication", "main_lane", "holds_600", "worse_600"):
        for r in J().VV_RULES:
            assert I.close({k: x for k, x in mine[name][r].items() if k != "null"}, {k: x for k, x in want[name][r].items() if k != "null"}), (name, r)
            assert ("null" in mine[name][r]) == ("null" in want[name][r])
    assert all(I.close(mine[k], want[k]) for k in ("v2", "change", "cut"))


# result files

def result(name: str) -> dict:
    p = RESULTS / f"infer2_{name}.json"
    if not p.exists():
        pytest.skip("results not written yet")
    return json.loads(p.read_text())


def test_d9_result_changes_no_verdict_and_gives_x1_its_share():
    d = result("d9")
    assert d["reproduction"]["ok"] and d["label"] == I.LABEL
    for s in ("conf3", "conf3b"):
        x = d["studies"][s]
        assert x["changed_by_rule_under"] == {} and all(v["07cb891_equals_wave1"] for v in x["variants"].values())
    reg = d["studies"]["conf3"]["variants"]["registered"]["cells"]["X1"]
    assert reg["07cb891"]["share_closed"] is None and reg["current"]["share_closed"] == -1.61


def test_d4val_result_keeps_the_finalists():
    d = result("d4val")
    assert d["reproduction"]["ok"] and d["registered"]["finalists"] == ["tail", "sw"]
    assert d["registered"]["candidates"]["tail"]["count"] == 9 and d["registered"]["candidates"]["sw"]["count"] == 7
    for x in d["variants"].values():
        assert not x["finalist_set_changed"] and x["equals_wave1_test_stage_variant"]


def test_vv_result_reproduces_and_reads_both_variants():
    d = result("vv")
    assert d["reproduction"]["ok"] and d["n"] == 480
    rates = d["C1_null"]["rates"]
    assert set(rates) == {f"{m} {r}" for m in ("replication", "main_lane") for r in J().VV_RULES} | {"worse_600 lr400_16_1"}
    stored = json.loads((J().VV_DIR / "v3.json").read_text()) if (J().VV_DIR / "v3.json").exists() else None
    if stored is not None:
        assert rates["replication lr400_16_1"]["per_learner"]["rate"] == stored["v3a"]["replication"]["lr400_16_1"]["null"]["rate"]
        assert rates["worse_600 lr400_16_1"]["per_learner"]["rate"] == stored["v3b"]["worse"]["lr400_16_1"]["null"]["rate"]
    assert all(x["per_seed"]["per_seed"] and not x["per_learner"]["per_seed"] for x in rates.values())
    assert set(d["C3_intervals"]["verdict"]) == set(d["registered"]["verdict"])


def test_c4_result_reproduces_the_registered_and_printed_points():
    d = result("c4")
    assert d["reproduction"]["ok"] and d["reproduction"]["read16_form_equals_registered_verdict"] and d["reproduction"]["form_differs"] == []
    assert d["printed_c4"]["differs"] == [] and d["changed"]["read16"] == []
    assert len(d["pairs"]) == 10 and all(set(x["verdict"]) == set(J().FORMS) for x in d["pairs"].values())
