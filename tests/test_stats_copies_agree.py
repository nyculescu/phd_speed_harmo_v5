"""Copies of shared logic in the analysis tracks give the same numbers on the same input.

The paired statistic: sign x median(P - O) / max(median(O), 1e-9) x 100 over paired seeds, with a percentile bootstrap of the median
on one index matrix, rng.integers(0, n, (20000, n)). The copies, each with the seed and level it fixes:

| copy | input | seed | level |
|---|---|---|---|
| conf3 common.raw, effect | rows by seed | 20261104 | argument, default 97.5 % |
| conf3 rerun analyze.eff | rows by seed, a getter | 20261104 | 97.5 %, rounded to 0.1 |
| round 2 report2.gain_ci | rows by seed | 20261104 | 95 %, in samples (not divided by the median), rounded to 0.1 |
| Plan B gates2.eff | arrays | 20261108 | 95 % |
| Plan B read6.Stat.eff, pt, vs95 | arrays | argument, default 20261108 | argument |
| C1 read_c1.diffs, moe, reading | arrays per learner | index matrix passed in | 97.5 % and 95 % |
| CF read_cf.learner_d, moe, single | module arrays per learner | index matrix passed in | argument |
| merge V&V read_vv.Cell.D, edge | arrays per learner | index matrix passed in | argument |
| V505 read_m2.reading | arrays | read6.Stat | 97.5 % and 95 % |

C1, CF and merge V&V read the mean over the five learners of each learner's median; with one learner it is the statistic above.
test2.per_level_vs (round 2, report-only, point values) floors the denominator at 1.0 and not 1e-9, so it is not in this test.

The identity replays' CPU rule exists in three forms. In all three a rule arm that differs from its stored row, or a missing row,
stops the study; they differ in what a learner arm that differs does:

1. read_c1.ident (C1; read_cf.ident calls it with MPC-F read as a learner). The CPU model string is normalised: lower case, "(R)",
   "(TM)", " CPU" and everything from "@" removed, blanks collapsed. If the stored CPU's normalised name is contained in it, the
   mismatch stops the study; on any other string, an empty one included, it is disclosed and the study goes on.
2. vv.ident (merge V&V). The CPU model string, blanks collapsed, must equal the stored one exactly for the mismatch to stop the
   study; any other string, such as the same model with a clock suffix or in another case, counts as another CPU.
3. read_m2.ident (V505 M2). No CPU is read: any learner mismatch moves the verdict to fresh seeds on both plants.

The reference speed of the delay metrics, 100 km/h, is written out in several modules; they must hold one value."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "analysis/round2"), str(ROOT / "analysis/round1"), str(ROOT / "analysis/conf3"), str(ROOT)]
for _p in ("planb", "c1", "vv", "v505"):
    sys.path.insert(0, str(ROOT / "analysis" / _p))

import common as cm # noqa: E402
import gates2 # noqa: E402
import read6 # noqa: E402
import read_c1 as rc # noqa: E402
import read_cf as rf # noqa: E402
import read_m2 as rm # noqa: E402
import read_vv as rv # noqa: E402
import report2 # noqa: E402
import vv # noqa: E402

_spec = importlib.util.spec_from_file_location("conf3_rerun_analyze", ROOT / "analysis/conf3/rerun/analyze.py")
analyze = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(analyze)

B = 20_000
SEED_CONF3, SEED_PLANB = 20261104, 20261108
L975, L95 = (1.25, 98.75), (2.5, 97.5)


def reference(P: np.ndarray, O: np.ndarray, seed: int, pct: tuple, sign: int = -1) -> tuple:
    """The paired statistic, written out once."""
    d = sign * (P - O) / max(float(np.median(O)), 1e-9) * 100.0
    idx = np.random.default_rng(seed).integers(0, len(d), (B, len(d)))
    lo, hi = np.percentile(np.median(d[idx], axis=1), pct)
    return float(np.median(d)), float(lo), float(hi)


def paired(case: int) -> tuple:
    """Random paired data: skewed and noisy, counts with ties, a reference whose median is 0, a small sample."""
    rng = np.random.default_rng(4_000 + case)
    n = (20, 40, 60, 40, 40, 23)[case]
    O = rng.gamma(4.0, 250.0, n)
    P = O * rng.normal(0.9, 0.2, n) + rng.normal(0.0, 30.0, n)
    if case == 3:
        O, P = np.round(O / 100.0), np.round(P / 100.0)
    if case == 4:
        O = np.where(rng.random(n) < 0.7, 0.0, O)
    return P, O


def rows(x: np.ndarray) -> dict:
    return {7_000 + i: {"seed": 7_000 + i, "m": float(v)} for i, v in enumerate(x)}


CASES = range(6)


@pytest.mark.parametrize("case", CASES)
def test_row_copies_with_seed_20261104(case):
    P, O = paired(case)
    A, R = rows(P), rows(O)
    for pct in (L975, L95):
        for sign in (-1, 1):
            assert cm.raw(A, R, "m", sign, pct) == reference(P, O, SEED_CONF3, pct, sign)
            assert cm.effect(A, R, "m", sign, pct) == tuple(round(x, 1) for x in reference(P, O, SEED_CONF3, pct, sign))
    assert cm.raw(A, R, "m") == reference(P, O, SEED_CONF3, L975), "the default level is 97.5 %"
    assert analyze.eff(A, R, lambda r: r["m"]) == tuple(round(x, 1) for x in reference(P, O, SEED_CONF3, L975))
    st = read6.Stat(len(P), B, SEED_CONF3)
    e, b = st.eff(P, O)
    assert (e, *read6.ci(b, L975)) == cm.raw(A, R, "m"), "read6's statistic with conf3's seed is conf3's"


@pytest.mark.parametrize("case", CASES)
def test_gain_in_samples_is_the_same_bootstrap_without_the_denominator(case):
    P, O = paired(case)
    d = O - P
    idx = np.random.default_rng(SEED_CONF3).integers(0, len(d), (B, len(d)))
    boot = np.median(d[idx], axis=1)
    want = [round(float(np.median(d)), 1), round(float(np.percentile(boot, 2.5)), 1), round(float(np.percentile(boot, 97.5)), 1)]
    got = report2.gain_ci(rows(P), rows(O), "m")
    assert got == want
    ref = max(float(np.median(O)), 1e-9)
    pct = cm.raw(rows(P), rows(O), "m", pct=L95)
    assert np.allclose(np.array(pct) * ref / 100.0, got, rtol=0.0, atol=0.05 + 1e-6 * ref), "the % statistic times the reference median, to the rounding"


@pytest.mark.parametrize("case", CASES)
def test_array_copies_with_seed_20261108(case, monkeypatch):
    P, O = paired(case)
    n = len(P)
    st = read6.Stat(n)
    assert np.array_equal(st.idx, np.random.default_rng(SEED_PLANB).integers(0, n, (B, n))) and (read6.B, read6.RNG, gates2.B, gates2.RNG) == (B, SEED_PLANB, B, SEED_PLANB)
    for sign in (-1, 1):
        assert gates2.eff(P, O, sign) == reference(P, O, SEED_PLANB, L95, sign)
        e, b = st.eff(P, O, sign)
        for pct in (L975, L95, read6.level(2), read6.level(23)):
            assert (e, *read6.ci(b, pct)) == reference(P, O, SEED_PLANB, pct, sign)
        assert read6.pt({"m": P}, {"m": O}, "m", sign) == reference(P, O, SEED_PLANB, L95, sign)[0]
    assert read6.vs95(st, {"m": P}, {"m": O}, "m") == reference(P, O, SEED_PLANB, L95)
    assert gates2.P95 == read6.P95 == L95 and rc.L975 == read6.level(2) == L975
    # one learner: the mean of the learners' medians is the statistic itself
    d = rc.diffs(P, O)
    r = rc.reading([d], st.idx)
    assert (r["pt"], r["lo"], r["hi"]) == reference(P, O, SEED_PLANB, L975) and (r["pt"], r["lo95"], r["hi95"]) == reference(P, O, SEED_PLANB, L95)
    m = rm.reading(st, P, O)
    assert (m["e"], *m["ci"]) == reference(P, O, SEED_PLANB, L975) and (m["e"], *m["ci95"]) == reference(P, O, SEED_PLANB, L95) and np.array_equal(m["d"], d)
    monkeypatch.setattr(rf, "ARR", {("a", "m"): P, ("o", "m"): O})
    assert rf.single("a", "o", "m") == r["pt"]


@pytest.mark.parametrize("case", CASES)
def test_learner_copies_agree(case, monkeypatch):
    """C1, CF and merge V&V: five learners against one opponent, on one index matrix."""
    _, O = paired(case)
    rng = np.random.default_rng(9_000 + case)
    L = [O * rng.normal(0.9, 0.2, len(O)) + rng.normal(0.0, 30.0, len(O)) for _ in rc.V3W]
    idx = np.random.default_rng(SEED_PLANB).integers(0, len(O), (B, len(O)))
    D = [rc.diffs(p, O) for p in L]
    monkeypatch.setattr(rf, "ARR", {(w, "m"): p for w, p in zip(rf.V3W, L)} | {("o", "m"): O})
    cell = object.__new__(rv.Cell)
    cell.a = {(w, "m"): p for w, p in zip(rv.V3W, L)} | {("o", "m"): O}
    for other in (rf.learner_d("o", "m"), cell.D("o", "m")):
        assert len(other) == len(D) == 5 and all(np.array_equal(a, b) for a, b in zip(other, D))
    pt, b = rc.moe(D, idx)
    pt2, b2 = rf.moe(D, idx)
    assert pt == pt2 and np.array_equal(b, b2)
    assert pt == float(np.mean([reference(p, O, SEED_PLANB, L95)[0] for p in L])), "the point is the mean of the learners' statistics"
    c1, e = rc.reading(D, idx), rv.edge(D, idx)
    assert {k: c1[k] for k in ("pt", "lo", "hi", "lo95", "hi95", "se")} == {k: e[k] for k in ("pt", "lo", "hi", "lo95", "hi95", "se")}
    assert rf.summary(pt, b, L975) == {k: c1[k] for k in ("pt", "lo", "hi", "lo95", "hi95", "se")}
    monkeypatch.setattr(rf, "CTX", {"idx": idx, "pct": L975})
    cf = rf.edge("o", "m")
    assert {k: cf[k] for k in ("pt", "lo", "hi", "lo95", "hi95", "se")} == rf.summary(pt, b, L975)


def test_zero_reference_median_uses_the_same_floor_everywhere():
    P, O = np.arange(1.0, 21.0), np.zeros(20)
    want = reference(P, O, SEED_PLANB, L95)
    assert want[0] == pytest.approx(-10.5 / 1e-9 * 100.0)
    assert gates2.eff(P, O, -1) == want and read6.pt({"m": P}, {"m": O}, "m") == want[0] and float(np.median(rc.diffs(P, O))) == want[0]
    assert cm.raw(rows(P), rows(O), "m", pct=L95)[0] == want[0] and analyze.eff(rows(P), rows(O), lambda r: r["m"])[0] == round(want[0], 1)


# the identity replays' CPU rule, in its three forms

XEON, XEON_LSCPU = "Xeon Platinum 8163", "Intel(R) Xeon(R) Platinum 8163 CPU @ 2.50GHz"
EPYC = "AMD EPYC 7B13 64-Core Processor"


def c1_case(arm: str):
    ref = {"name": f"S|{arm}", "seed": 1, "all_delay": 5.0}
    other = {"name": "S|nc", "seed": 1, "all_delay": 7.0}
    S6 = {("S|" + arm, 1): ref, ("S|nc", 1): other}
    return [{**ref, "all_delay": 5.1}, other], S6


def test_cpu_rule_1_normalised_and_contained():
    rows_, S6 = c1_case("w0u250")
    assert rc.S6_CPU == XEON
    for cpu in (XEON, XEON_LSCPU, "intel  xeon   platinum 8163", "Intel(R) Xeon(R) Platinum 8163 CPU"):
        r = rc.ident(rows_, S6, cpu)
        assert r["action"] == "stop" and not r["learner_diff_disclosed"], cpu
    for cpu in (EPYC, "Intel(R) Xeon(R) Platinum 8168 CPU @ 2.70GHz", "", "unknown"):
        r = rc.ident(rows_, S6, cpu)
        assert r["action"] == "go" and r["learner_diff_disclosed"] and r["learner_diff"], cpu
    rule_rows, S6 = c1_case("p333")
    assert all(rc.ident(rule_rows, S6, cpu)["action"] == "stop" for cpu in (XEON, EPYC, "")), "a rule arm that differs stops on any CPU"
    assert rc.ident(rows_[:1], {**S6, ("S|w0u250", 1): rows_[0]}, EPYC)["action"] == "go"
    assert rc.ident([{"name": "S|w0u250", "seed": 2}], S6, EPYC)["action"] == "stop", "no stored row to compare with"
    mpc, S6 = c1_case("MPC-F")
    assert rc.ident(mpc, S6, EPYC)["action"] == "stop" and rf.ident(mpc, S6, EPYC)["action"] == "go", "CF reads MPC-F as a learner; C1 reads it as a rule"
    assert rf.ident(mpc, S6, XEON_LSCPU)["action"] == "stop" and rc.V3W == rf.V3W, "and leaves C1's learner list as it was"


def test_cpu_rule_2_exact_after_collapsing_blanks(tmp_path, monkeypatch):
    stored = [{"name": "E30|w0u250", "seed": 1, "all_delay": 5.0}, {"name": "E30|p333", "seed": 1, "all_delay": 6.0}]
    f = tmp_path / "replay.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in stored))
    monkeypatch.setattr(vv, "REPLAY_ROWS", f)
    assert vv.CF_CPU == EPYC
    learner = [{**stored[0], "all_delay": 5.1}, stored[1]]
    for cpu in (EPYC, "AMD  EPYC 7B13   64-Core Processor", " " + EPYC + " "):
        r = vv.ident(learner, cpu)
        assert r["action"] == "stop" and not r["learner_diff_disclosed"], cpu
    for cpu in (EPYC + " @ 2.45GHz", EPYC.lower(), "AMD EPYC 7B13", XEON_LSCPU, ""):
        r = vv.ident(learner, cpu)
        assert r["action"] == "go" and r["learner_diff_disclosed"], cpu
    assert all(vv.ident([stored[0], {**stored[1], "all_delay": 6.1}], cpu)["action"] == "stop" for cpu in (EPYC, XEON_LSCPU, ""))
    assert vv.ident(stored, EPYC)["action"] == "go" and vv.ident(stored[:1], EPYC)["action"] == "stop"


def test_cpu_rule_3_no_cpu_is_read():
    names = [("S", "p333"), ("S", "w0u250")]
    old = {("S", "p333"): {1: {"all_delay": 5.0}}, ("S", "w0u250"): {1: {"all_delay": 4.0}}}
    assert "cpu" not in rm.ident.__code__.co_varnames
    assert rm.ident(old, old, names, [1])["action"] == "go"
    assert rm.ident({**old, ("S", "w0u250"): {1: {"all_delay": 4.1}}}, old, names, [1])["action"] == "fresh_seeds"
    assert rm.ident({**old, ("S", "p333"): {1: {"all_delay": 5.1}}}, old, names, [1])["action"] == "stop"


def test_the_three_rules_differ_on_the_same_cpu_string(tmp_path, monkeypatch):
    """The drift: one learner mismatch, the stored CPU named as lscpu prints it with a clock suffix."""
    rows_, S6 = c1_case("w0u250")
    assert rc.ident(rows_, S6, XEON + " CPU @ 2.50GHz")["action"] == "stop"
    stored = [{"name": "E30|w0u250", "seed": 1, "all_delay": 5.0}]
    f = tmp_path / "replay.jsonl"
    f.write_text(json.dumps(stored[0]) + "\n")
    monkeypatch.setattr(vv, "REPLAY_ROWS", f)
    assert vv.ident([{**stored[0], "all_delay": 5.1}], EPYC + " CPU @ 2.45GHz")["action"] == "go"
    old = {("S", "w0u250"): {1: {"all_delay": 4.0}}}
    assert rm.ident({("S", "w0u250"): {1: {"all_delay": 4.1}}}, old, [("S", "w0u250")], [1])["action"] == "fresh_seeds"


# the reference speed of the delay metrics

def test_reference_speed_has_one_value():
    from v5b2.freeway import environments as be, evaluate, measures, supervisory, train_per_cav, vehicles
    import pb
    assert be.fl is vehicles and train_per_cav.be is be, "train_per_cav's training-mode delay divides by be.fl.LIMIT"
    named = {"evaluate.REF_SPEED": evaluate.REF_SPEED, "read6.REF_SPEED": read6.REF_SPEED, "vehicles.LIMIT": vehicles.LIMIT}
    others = {"measures.REF_SPEED": measures.REF_SPEED, "supervisory.REF_SPEED": supervisory.REF_SPEED, "pb.REF_SPEED": pb.REF_SPEED}
    for k, v in (named | others).items():
        assert v == 100.0 / 3.6, k
    r = {"m_road_vs": {"1": {"rest": 100.0}}, "m_road_dist": {"1": {"rest": 1000.0}}, "m_road_ttc3": {}, "m_robust_road": {}}
    assert read6.location(r)["delay|1|rest"] == 100.0 - 1000.0 / evaluate.REF_SPEED
