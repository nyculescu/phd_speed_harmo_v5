"""Audit 1 inference re-analysis (analysis/audit1/spec_infer.md, post hoc): the estimators on synthetic data with known answers, the
registered readers as oracles on synthetic input, and the step-0 reproductions when the stored rows are present."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from audit1 import infer as I # noqa: E402

RESULTS = ROOT / "analysis/audit1/results"
STUDIES = ("conf3", "conf3b", "round1", "round2", "s2", "s6", "c1", "cf", "t1116")


def need(*paths):
    return pytest.mark.skipif(not all(Path(p).exists() for p in paths), reason="stored rows not on this machine")


def reader(folder: str, name: str):
    """A registered reader, as an oracle; skipped where it cannot import."""
    sys.path.insert(0, str(ROOT / "analysis" / folder))
    return pytest.importorskip(name)


def plain_idx(n: int, b: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, n, (b, n))


# estimators

@pytest.mark.parametrize("n,b", [(20, 300), (21, 300), (40, 4500), (241, 4500)])
def test_boot_median_and_mean_equal_the_registered_form(n, b):
    x = np.random.default_rng(n + b).normal(size=n).round(1) # rounding makes ties
    idx = plain_idx(n, b, 77)
    bt = I.Boot(n, b, 77)
    assert np.array_equal(bt.median(x), np.median(x[idx], axis=1))
    assert np.array_equal(bt.mean(x), np.mean(x[idx], axis=1))
    assert np.array_equal(bt.C.sum(1), np.full(b, n))


def test_three_points_on_a_skewed_sample():
    O = np.full(5, 10.0)
    P = O + np.array([-1.0, -1.0, -1.0, 0.0, 12.0])
    t = I.three_points(P, O)
    assert t["mpd"] == pytest.approx(10.0) and t["mean"] == pytest.approx(-18.0) and t["dom"] == pytest.approx(10.0)
    assert t["gap_mean"] == pytest.approx(-28.0) and t["sign_differs_mean"] and not t["sign_differs_dom"]
    assert I.per_run(O, P) == pytest.approx(1.0) and I.per_run(O, P, "mean") == pytest.approx(-1.8) and I.per_run(O, P, "dom") == pytest.approx(1.0)


def test_draws_follow_their_point():
    rng = np.random.default_rng(3)
    O, P = rng.normal(100, 5, 60), rng.normal(97, 5, 60)
    bt = I.Boot(60, 3000, 5)
    idx = plain_idx(60, 3000, 5)
    den = float(np.median(O))
    assert np.allclose(I.draws(P, O, bt, -1, "mean"), np.mean((-(P - O) / den * 100)[idx], axis=1))
    assert np.allclose(I.draws(P, O, bt, -1, "dom"), -(np.median(P[idx], axis=1) - np.median(O[idx], axis=1)) / den * 100)


def test_two_way_equals_seed_only_for_identical_learners():
    rng = np.random.default_rng(1)
    p, o = rng.normal(95, 4, 40), rng.normal(100, 4, 40)
    bt = I.Boot(40, 4000, 9)
    for kind in ("mpd", "mean", "dom"):
        assert np.allclose(I.draws_two_way(np.tile(p, (5, 1)), o[None], bt, 9, -1, kind), I.draws(p, o, bt, -1, kind))


def test_two_way_spread_is_the_learner_spread_when_seeds_carry_none():
    c = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    PL = 100.0 + np.tile(c[:, None], (1, 30))
    O = np.full((1, 30), 100.0)
    bt = I.Boot(30, 20000, 4)
    assert np.std(I.draws(PL.mean(0), O[0], bt)) == 0.0
    two = I.draws_two_way(PL, O, bt, 4)
    assert np.std(two) == pytest.approx(np.sqrt(np.var(c) / 5), rel=0.03) # a mean of 5 draws from 5 offsets
    assert np.mean(two) == pytest.approx(0.0, abs=0.02)


def test_one_sign_per_learner_understates_the_null_spread_of_identical_learners():
    """Five identical learners: with one sign per seed the mean statistic has variance sum(d^2)/n^2; with independent signs per
    learner it is 5 times smaller, so a bound that holds 2.5 % under the true null is never passed."""
    d = np.random.default_rng(2).normal(0, 1, 400)
    D = [d] * 5
    c = 1.959964 * np.sqrt((d ** 2).sum()) / len(d)
    seen = {True: [], False: []}

    def test_for(mode):
        def test(F):
            t = float(np.mean([f.mean() for f in F]))
            seen[mode].append(t)
            return [t > c]
        return test
    seed_rate = I.flip_null(D, test_for(True), 4000, 11, per_seed=True)[0]
    learner_rate = I.flip_null(D, test_for(False), 4000, 11, per_seed=False)[0]
    assert 0.015 < seed_rate < 0.035
    assert learner_rate == 0.0
    assert np.std(seen[True]) / np.std(seen[False]) == pytest.approx(np.sqrt(5), rel=0.06)


def test_flip_null_draws_signs_in_the_registered_order():
    rng = np.random.default_rng(8)
    D = [rng.normal(size=12) for _ in range(3)]
    got = []
    I.flip_null(D, lambda F: got.append([f.copy() for f in F]) or [0], 4, 21, per_seed=False)
    ref = np.random.default_rng(21)
    for F in got:
        for d, f in zip(D, F):
            assert np.array_equal(f, d * ref.choice((-1.0, 1.0), 12))
    got.clear()
    I.flip_null(D, lambda F: got.append([f.copy() for f in F]) or [0], 4, 21, per_seed=True)
    ref = np.random.default_rng(21)
    for F in got:
        s = ref.choice((-1.0, 1.0), 12)
        assert all(np.array_equal(f, d * s) for d, f in zip(D, F))


def test_events_limit_cannot_fail_on_rare_counts():
    n = 40
    P = np.zeros(n)
    P[:12] = 3.0 # 0.9 extra events per run, on 30 % of the seeds
    O = np.zeros(n)
    bt = I.Boot(n, 5000, 1)
    assert I.events_limit(P, O) and I.events_limit(P, O, "a") and not I.events_limit(P, O, "b", bt)
    assert not I.events_can_fail(P)
    often = np.full(n, 8.0)
    assert not I.events_limit(often, O) and not I.events_limit(often, O, "a") and I.events_can_fail(often)
    a = I.events_audit({}, [("rare", {"alks_full_moving": P}, {"alks_full_moving": O}), ("often", {"alks_full_moving": often}, {"alks_full_moving": O})])
    assert (a["applications"], a["could_fail"], a["reg_fail"], a["b_fail"]) == (2, 1, 1, 2)


def test_registered_events_limit_passes_a_planted_excess():
    """M2 on the registered code: decide3's limit passes rare counts with a mean excess of 0.9 events per run."""
    reader("conf3", "common")
    d3 = reader("conf3", "decide3")
    rows = lambda ev: {s: {"all_delay": 100.0, "passed": 2000.0, "b3_step": 50.0, "alks_full_moving": float(e), "collisions": 0.0} for s, e in enumerate(ev)}
    ev = [3.0] * 6 + [0.0] * 14
    assert d3.limits(rows(ev), rows([0.0] * 20))["events"] is True
    assert not I.events_limit(np.array(ev), np.zeros(20), "b", I.Boot(20, 5000, 1))


def test_collision_gate_forms():
    C = {"collisions": np.array([1.0] * 16 + [0.0] * 24), "contact_steps": np.zeros(40)}
    S = {"collisions": np.zeros(40), "contact_steps": np.zeros(40)}
    assert I.collision_gate(C, S) and I.collision_gate(C, S, "a") and not I.collision_gate(C, S, "b", I.Boot(40, 5000, 1))
    C2 = {"collisions": np.full(40, 2.0), "contact_steps": np.zeros(40)}
    assert not I.collision_gate(C2, S) and not I.collision_gate(C2, S, "a")


def test_family_bounds_and_levels():
    f = I.family(234, 0.0125)
    assert f["union_bound"] == 1.0 and f["independent"] == pytest.approx(1 - 0.9875 ** 234) and f["bonferroni_alpha"] == pytest.approx(0.0125 / 234)
    g = I.family(2, 0.025)
    assert g["union_bound"] == pytest.approx(0.05) and g["independent"] == pytest.approx(0.049375)
    assert I.level(I.L95, 46) == (2.5 / 46, 100 - 2.5 / 46) and I.level(I.L975) == I.L975


def test_close_and_differs():
    assert I.close({"a": [1.0, (2.0, None)], "b": "x"}, {"a": [1.0 + 1e-12, [2.0, None]], "b": "x"})
    assert not I.close([1.0], [1.001]) and not I.close(True, 1.0) and I.close(float("nan"), float("nan"))
    assert I.differs({"a": 1, "b": 2}, {"a": 1, "b": 3}, ("a", "b")) == ["b"]


def test_sensitivity_marks_changed_fields_and_ranges():
    def read(v):
        return {"verdict": {"won": v.kind != "dom", "n": 1}, "numbers": {"x": v.kind}, "bounds": {"lo": float(v.seed or 0)}}
    s = I.sensitivity(read, {"C4 dom": I.Var(kind="dom"), "C5 seed 1": I.Var(seed=1), "C5 seed 3": I.Var(seed=3), "C5 B 10": I.Var(b=10)})
    assert s["changed_under"] == {"C4 dom": ["won"]}
    assert s["C5_bounds_over_seeds"]["lo"] == {"registered": 0.0, "min": 1.0, "max": 3.0}
    assert "numbers" not in s["variants"]["C5 seed 1"] and s["variants"]["C4 dom"]["numbers"] == {"x": "dom"}


# planted rows for confirmatory 3's reading

def arm(n, ttc, delay, ev=0.0, seed=0):
    rng = np.random.default_rng(seed)
    return {"all_delay": delay + rng.normal(0, 1.0, n), "ttc_net": ttc + rng.normal(0, 5.0, n), "passed": np.full(n, 2000.0), "b3_step": np.full(n, 100.0),
            "alks_full_moving": np.full(n, ev), "collisions": np.zeros(n), "sev3": np.zeros(n)}


def planted(n=20):
    """p333 at TTC 1000; a slow strong rule `slow` (TTC 600, delay 3 % over p333 on these rows); policies at TTC 700."""
    X = {("X1|p333", I.Q): arm(n, 1000.0, 1000.0, seed=1), ("X1|slow", I.Q): arm(n, 600.0, 1030.0, seed=2), ("X1|nc", I.Q): arm(n, 1400.0, 1300.0, seed=3)}
    X |= {(f"X1|d{i}", I.Q): arm(n, 700.0, 1000.0, seed=10 + i) for i in range(5)}
    o = {"cells": {"X1": {"forms": {"uniform": "p333", "own": "slow"}, "delay_opponent": "p333"}}, "single_rule": "p333"}
    return X, o


def test_counting_filter_variants_on_planted_rows():
    X, o = planted()
    names = [f"d{i}" for i in range(5)]
    t = lambda counting, ctx=None: I.tuned3(X, "X1", o, names, I.L975, I.Var(counting=counting), ctx)
    reg = t("reg")
    assert reg["counts"] == ["p333"] and reg["won"]
    none = t("none")
    assert none["counts"] == ["p333", "slow"] and not none["won"] and all(b == {"slow": ["margin", "ci", "per run"]} for b in none["blocked"])
    ctx = {"tune": {"X1": {"p333": True, "slow": True}}, "val": {"X1": {"p333": True, "slow": False}}}
    assert not t("tune", ctx)["won"] and t("val", ctx)["won"]
    unknown = {"tune": {"X1": {"p333": True, "slow": None}}}
    assert t("tune", unknown)["counts"] == ["p333"] and t("tune+3e", unknown)["counts"] == ["p333", "slow"]


def test_cell3_and_harm3_run_on_planted_rows():
    X, o = planted()
    r = I.cell3(X, "X1", o)
    assert r["tuned"] == 5 and r["tuned_won"] and r["counts"] == ["p333"] and r["excluded"] == ["slow"] and r["copy_cleared"] is None
    assert I.cell3(X, "X1", o, I.Var(events="b"))["tuned"] == 5 # no events on either side


# registered readers as oracles on synthetic input

def as_rows(a: dict) -> dict:
    return {s: {k: float(v[s]) for k, v in a.items()} for s in range(len(a["all_delay"]))}


def test_eff3_equals_conf3_raw():
    common = reader("conf3", "common")
    X, _ = planted(20)
    P, O = X[("X1|d0", I.Q)], X[("X1|slow", I.Q)]
    for key, sign, pct in (("ttc_net", -1, I.L975), ("all_delay", -1, I.L95), ("passed", 1, (0.625, 99.375))):
        assert I.eff3(P, O, key, sign, pct) == common.raw(as_rows(P), as_rows(O), key, sign, pct)


def test_fails3_equals_decide3_and_decide1():
    reader("conf3", "common")
    d3 = reader("conf3", "decide3")
    X, _ = planted(20)
    for i in range(5):
        P, O = X[(f"X1|d{i}", I.Q)], X[("X1|slow", I.Q)]
        assert I.fails3(P, O, 10.0) == d3.fails(as_rows(P), as_rows(O), 10.0)
        assert I.anchored3(P, X[("X1|p333", I.Q)]) == d3.anchored(as_rows(P), as_rows(X[("X1|p333", I.Q)]))


def test_comparison6_equals_read6():
    r6 = reader("planb", "read6")
    rng = np.random.default_rng(6)
    n = 60
    mk = lambda shift: {"all_delay": rng.normal(1000 + shift, 30, n), "ttc_net": rng.normal(500 + 5 * shift, 40, n), "passed": rng.normal(2000, 10, n),
                        "robust_rate": rng.normal(50, 5, n), "collisions": rng.integers(0, 2, n).astype(float), "alks_full_moving": rng.integers(0, 3, n).astype(float)}
    PL, O = [mk(-10) for _ in range(5)], mk(0)
    P = {k: np.mean([x[k] for x in PL], axis=0) for k in O}
    mine = I.comparison6(PL, O, I.L975, I.Boot(n, r6.B, r6.RNG))
    assert I.close(json.loads(json.dumps(mine)), json.loads(json.dumps(r6.comparison(r6.Stat(n), P, O, I.L975))), 1e-12)


def test_outcome6_ladder_and_s6_reading_on_planted_arms():
    rng = np.random.default_rng(16)
    n = 80
    base = {"all_delay": rng.normal(1000, 30, n), "ttc_net": rng.normal(800, 40, n)}

    def mk(delay, cf, coll=0.0):
        return {"all_delay": base["all_delay"] * delay + rng.normal(0, 2, n), "ttc_net": base["ttc_net"] * cf + rng.normal(0, 5, n), "passed": np.full(n, 2000.0),
                "collisions": np.full(n, coll), "alks_full_moving": np.zeros(n), "robust_rate": np.full(n, 50.0), "stuck_n": np.zeros(n), "pending_end": np.zeros(n),
                "b3_step": np.full(n, 100.0)}
    cfg = {"m": 2, "learners": [f"w{i}" for i in range(5)], "opponents": {"X": ["a", "b"]}, "drain_cap": {"X": 10.0}, "nc": "nc", "p333": "a"}
    D = {f"w{i}": mk(0.95, 0.7) for i in range(5)} | {"a": mk(1.0, 1.0), "b": mk(1.0, 1.0), "nc": mk(1.3, 1.5), "_seeds": list(range(n))}
    r = I.read_s6(D, cfg, cell="X")
    assert r["verdict"] == {"outcome": "W", "study": "PASS"} and r["n_learner_signs"] == 5 and not r["harm"]
    D["b"] = mk(0.95, 1.0) # an opponent with the arm's delay: the delay bound does not clear 0
    assert I.read_s6(D, cfg, cell="X")["verdict"]["outcome"] == "T"
    D["b"] = mk(0.90, 1.0) # an opponent 5 % faster: clearly worse on delay
    r = I.read_s6(D, cfg, cell="X")
    assert r["verdict"]["outcome"] == "L" and r["harm"] == {"b": ["delay"]}
    D["b"] = mk(1.0, 1.0)
    for i in range(5):
        D[f"w{i}"]["collisions"] = np.full(n, 1.0) # one collision more per run than any opponent
    assert I.read_s6(D, cfg, cell="X")["verdict"]["outcome"] == "metric win, gate failure"
    fam = I.harm_family_null(D, cfg, "X", swaps=200, nb=300)
    assert fam["comparisons"] == 4 and 0.0 <= fam["single_rate"] <= fam["family_rate"] <= 4 * fam["single_rate"] + 1e-12


def learners(n=50, seed=4):
    rng = np.random.default_rng(seed)
    base = rng.normal(0, 3, n)
    return [base + rng.normal(0.4, 2, n) for _ in range(5)]


def test_null_c1_equals_swap_rates():
    rc = reader("c1", "read_c1")
    D = learners()
    idx = plain_idx(50, 200, 20261109)
    assert I.null_c1(D, False, nb=200, swaps=60) == rc.swap_rates(D, idx, 60)


def test_null_rate_cf_equals_read_cf():
    rf = reader("c1", "read_cf")
    D = learners(seed=5)
    assert I.null_rate_cf(D, 20261100, False, 60, 200) == rf.null_rate(D, 60, 200, I.L975, 20261100)
    assert I.null_rate_cf(D, 20261100, True, 60, 200) != rf.null_rate(D, 60, 200, I.L975, 20261100)


def test_chord_and_reading_equal_read_cf():
    rf = reader("c1", "read_cf")
    rng = np.random.default_rng(12)
    n, b = 48, 3000
    D = {a: {"all_delay": rng.normal(1000 + s, 20, n), "ttc_net": rng.normal(500 - 2 * s, 30, n)} for a, s in (("q", -15), ("r", 20))}
    D |= {w: {"all_delay": rng.normal(1004, 20, n), "ttc_net": rng.normal(430, 30, n)} for w in I.V3W}
    D["_seeds"] = list(range(n))
    rf.ARR.clear()
    rf.ARR.update({(a, k): v for a, x in D.items() if a != "_seeds" for k, v in x.items()})
    rf.CTX.update(idx=plain_idx(n, b, 3), pct=I.L975)
    bt = I.Boot(n, b, 3)
    ref, mine = rf.chord("q", "r"), I.chord_cf(D, "q", "r", bt)
    assert 0.0 < mine["w"] < 1.0
    for k in ("pt", "lo", "hi", "lo95", "hi95", "se", "w", "w_ci"):
        assert I.close(mine[k], ref[k], 1e-12), k
    assert all(np.array_equal(a, c) for a, c in zip(mine["_D"], ref["_D"]))
    e = rf.edge("q", "ttc_net")
    assert I.close(I.reading_c(D, "q", "ttc_net", bt), {k: e[k] for k in ("pt", "lo", "hi", "lo95", "hi95", "se")}, 1e-12)


def test_decisions_equal_the_registered_ones():
    rc, rf = reader("c1", "read_c1"), reader("c1", "read_cf")
    rng = np.random.default_rng(13)
    seen = set()
    for _ in range(400):
        def r():
            pt, w = rng.normal(0, 6), abs(rng.normal(0, 4))
            return {"pt": pt, "lo": pt - w, "hi": pt + w, "lo95": pt - 0.85 * w, "hi95": pt + 0.85 * w}
        x = {"void": [], "p0": rng.random() > 0.05, "p333_stuck": rng.random() < 0.05, "else_readable": rng.random() > 0.1} | {k: r() for k in ("edge", "delay", "cost", "else", "ev45", "jams")}
        a, b = I.decide_c1(x), rc.decide(x)
        assert a["outcome"] == b["outcome"] and a.get("vetoes") == b.get("vetoes")
        seen.add(a["outcome"])
        t = lambda: r() | {"null_ok": rng.random() > 0.1}
        y = {"void": [], "p0": True, "competitors": {f"c{i}": {"E": t(), "D": r()} for i in range(2)}, "chords": [t() | {"q": "a", "r": f"b{i}"} for i in range(2)]}
        assert I.decide_cf(y) == rf.decide(y)
    assert len(seen) >= 8


def cf_rows(n=40, seed=0):
    rng = np.random.default_rng(seed)

    def mk(d, t):
        return {"all_delay": rng.normal(1000 + d, 15, n), "ttc_net": rng.normal(500 + t, 30, n), "ttc_away": rng.normal(200, 10, n),
                "b45_step": rng.normal(50, 5, n), "events_ge45": rng.normal(20, 3, n)}
    D = {"p333": mk(-5, 80), "a": mk(10, 30), "b": mk(-12, 120), "c": mk(3, 60), "nc": mk(300, 200)}
    return D | {w: mk(0, -40) for w in I.V3W} | {"_seeds": list(range(n))}


def test_read_cf_raises_on_a_missing_null_unless_allowed(monkeypatch):
    """A CF test with no null fails loudly; with allow_missing it reads as passing and the reading is marked provisional. A chord
    that keeps its registered name but not its paired differences (under C4 its weight comes from the variant's points) has no null
    either, and the provisional names are the tests cf_variant_nulls computes."""
    D, base = cf_rows(), I.Var(b=600)
    empty = {"drain": {"v3w": {"fail": False}}, "nulls": {}, "chords": []}
    with pytest.raises(ValueError, match="have no null"):
        I.read_cf(D, empty, base, nulls={})
    r = I.read_cf(D, empty, base, nulls={}, allow_missing=True)
    n = 2 * len(r["competitors"]) + len(r["chords"])
    assert n > 2 and r["provisional"]["tests_without_null"] == r["numbers"]["tests_without_null"] == len(r["provisional"]["tests"]) == n
    assert "infer_cf_nulls.json" in r["provisional"]["why"]
    full = {k: True for k in r["provisional"]["tests"]}
    f = I.read_cf(D, empty, base, nulls=full)
    assert "provisional" not in f and f["numbers"]["tests_without_null"] == 0 and f["verdict"] == r["verdict"]
    with pytest.raises(ValueError, match="have no null"):
        I.read_cf(D, empty, base, nulls={k: x for k, x in full.items() if k != r["provisional"]["tests"][-1]})
    ref = I.read_cf(D, empty, base, nulls=full, keep_d=True)
    stored = empty | {"nulls": {f"{t} {a}": {"ok": True, "rate": 0.0} for a in ref["competitors"] for t in ("E", "brake")},
                      "chords": [{"q": c["q"], "r": c["r"], "null": {"ok": True}} for c in ref["chords"]]}
    assert "provisional" not in I.read_cf(D, stored, base)
    mean = I.Var(kind="mean", b=600)
    with pytest.raises(ValueError, match="have no null"):
        I.read_cf(D, stored, mean)
    m = I.read_cf(D, stored, mean, keep_d=True, allow_missing=True)
    p, names = m["provisional"], {f"chord {c['q']}~{c['r']}" for c in ref["chords"]}
    moved = set(p["tests"]) & names
    assert moved and p["chords_moved"] == len(moved) and p["tests_without_null"] == len(p["tests"])
    assert all(c["w"] != I.chord_w0_cf(D, c["q"], c["r"]) for c in m["chords"] if f"chord {c['q']}~{c['r']}" in moved)
    monkeypatch.setattr(I, "null_check_cf", lambda a: {"name": a[0], "seed": a[2], "rate": 0.0, "ok": True})
    x = I.cf_variant_nulls(D, stored, {"mean": mean}, base=base)["mean"]
    assert set(x["computed_seeds"]) == set(p["tests"]) and x["tests_without_null"] == 0 and x["verdict"] == m["verdict"]
    own = {f"chord {c['q']}~{c['r']}": c["_D"] for c in m["chords"] if f"chord {c['q']}~{c['r']}" in p["tests"]}
    nulls = {k: True for k in names | set(p["tests"]) | set(stored["nulls"])}
    assert "provisional" not in I.read_cf(D, stored, mean, nulls=nulls, null_d=own)
    with pytest.raises(ValueError, match="have no null"):
        I.read_cf(D, stored, mean, nulls=nulls, null_d={k: d for k, d in own.items() if k not in sorted(moved)[:1]})


def test_chord_weight_and_mix_equal_chord_cf():
    D, bt = cf_rows(seed=3), I.Boot(40, 300, 9)
    for kind in ("mpd", "mean", "dom"):
        c = I.chord_cf(D, "b", "a", bt, I.Var(kind=kind))
        assert c["w"] == I.chord_w0_cf(D, "b", "a", kind) and 0.0 < c["w"] < 1.0
        assert all(np.array_equal(x, y) for x, y in zip(c["_D"], I.chord_mix_cf(D, "b", "a", c["w"])[2]))


def test_cf_variant_nulls_compute_what_a_variant_adds(monkeypatch):
    """A variant's tests with no stored null, or with other paired differences, get the registered null with the seed rule on the
    variant's list; a failing one turns PASS into UNRESOLVED. Stored nulls of unchanged tests are kept."""
    D, base = cf_rows(), I.Var(b=600)
    empty = {"drain": {"v3w": {"fail": False}}, "nulls": {}, "chords": []}
    ref = I.read_cf(D, empty, base, nulls={}, keep_d=True, allow_missing=True)
    assert ref["verdict"]["outcome"] == "PASS" and ref["chords"]
    stored = empty | {"nulls": {f"{t} {a}": {"ok": True, "rate": 0.0} for a in ref["competitors"] for t in ("E", "brake")},
                      "chords": [{"q": c["q"], "r": c["r"], "null": {"ok": True}} for c in ref["chords"]]}
    monkeypatch.setattr(I, "null_check_cf", lambda a: {"name": a[0], "seed": a[2], "rate": 0.5, "ok": False})
    mean = I.Var(kind="mean", b=600)
    r = I.cf_variant_nulls(D, stored, {"same": base, "mean": mean, "seed": I.Var(b=600, seed=5)}, base=base)
    assert r["same"]["computed"] == 0 and r["same"]["verdict"] == ref["verdict"] and r["same"]["tests"] == len(stored["nulls"]) + len(ref["chords"])
    x = r["mean"]
    assert x["computed"] > 0 and x["verdict_without"]["outcome"] == "PASS" and x["verdict"]["outcome"] == "UNRESOLVED" and x["tests_without_null"] == 0
    jobs = {j[0]: j[2] for j in I.cf_null_jobs(D, I.read_cf(D, stored, mean, keep_d=True, allow_missing=True), False)}
    assert x["computed_seeds"] == {k: jobs[k] for k in x["computed_seeds"]} and set(x["computed_failed"]) == set(x["computed_seeds"])
    assert all(k.startswith("chord ") for k in x["computed_seeds"]) # competitor tests keep their paired differences
    s = r["seed"]
    assert (s["verdict"] == s["verdict_without"]) == (s["computed"] == 0)


def test_effect16_known_answers():
    n = 30
    o = np.linspace(100, 200, n)
    P = np.stack([o - 5.0 + j for j in range(5)], 1) # learner j sits 5 - j under the opponent
    rng = np.random.default_rng(1)
    idx = I.draw16(n, 5, 2000, rng)
    e = I.effect16(P, o, -1, idx, False)
    assert e["e"] == pytest.approx(3.0 / np.median(o) * 100) and e["lo"] < e["e"] < e["hi"]
    s = I.effect16(P, o, -1, idx, False, I.Var(two_way=True)) # seeds only: every scenario carries the same differences
    assert s["lo"] == pytest.approx(s["e"]) and s["hi"] == pytest.approx(s["e"])
    t = I.effect16(P, o, -1, idx, True, I.Var(two_way=True))
    assert t["totals"] and t["e"] == pytest.approx(3.0 * n / o.sum() * 100)
    ok = {m: {"e": 6.0, "lo": 1.0, "hi": 9.0} for m in I.T16_RULE}
    assert I.decide16(ok, 1.0, 1.0) == {"verdict": "win", "failed": []}
    assert I.decide16(ok, 1.2, 1.0) == {"verdict": "no win", "failed": ["collisions"]}
    assert I.decide16(ok | {"delay": {"e": -3.0, "lo": -4.0, "hi": -2.0}}, 0.0, 0.0)["verdict"] == "loss"


# step 0 on the stored rows

@need(I.RUNS / "conf3" / "eval_primary.jsonl", I.RUNS / "conf3b" / "eval_x2.jsonl")
def test_reproduces_conf3_and_conf3b():
    X, o = I.load_conf3()
    mine, stored = I.read_conf3(X, o), I.stored_conf3()
    assert all(I.differs(mine["cells"][c], stored[c], I.CELL3_FIELDS) == [] for c in I.PRIMARY)
    assert mine["harm"] == stored["harm"] == []
    assert mine["verdict"] == {"X1.tuned_won": False, "X2.tuned_won": True, "harm_any": False}
    mb, sb = I.read_conf3(I.load_conf3b(), o, harm=False), I.stored_conf3b()
    assert I.differs(mb["cells"]["X2"], sb["X2"], I.CELL3_FIELDS) == [] and mb["verdict"] == {"X2.tuned_won": False}


@need(I.R1 / "test" / "test.jsonl", I.OPPONENTS)
def test_reproduces_round1():
    D = I.load_round1()
    sv, st = json.loads((I.R1 / "val" / "validation.json").read_text()), json.loads((I.R1 / "test" / "test_result.json").read_text())
    assert I.differs(json.loads(json.dumps(I.validation1(D["val"], list(sv["chosen"])))), sv, ("incumbent_chosen", "chosen", "results", "finalists")) == []
    mine = json.loads(json.dumps(I.read_round1(D)))
    for c in I.PRIMARY:
        assert all(I.close(mine["cells"][c][k], st["finalists"]["v3w"][c][k]) for k in ("T1", "T2", "T2_incumbent_chosen"))
    assert I.close(mine["band"], st["band"]["v3w"]) and I.close(mine["pct"], st["pct"])


@need(I.R2 / "test" / "rows_6c49e7e.jsonl", I.OPPONENTS)
def test_reproduces_round2():
    D = I.load_round2()
    sv, st = json.loads((I.R2 / "val" / "validation.json").read_text()), json.loads((I.R2 / "test_result.json").read_text())
    mv = json.loads(json.dumps(I.validation2(D["val"], D["o2"], sv["importance"]["killed"])))
    assert I.differs(mv, sv, ("chosen", "finalists")) == [] and all(I.close(mv["results"][k], sv["results"][k]) for k in I.ORDER2)
    mine = json.loads(json.dumps(I.read_round2(D, sv)))
    for k, r in mine["arms"].items():
        assert all(I.close(r[f], st["arms"][k][f]) for f in ("T2", "T2_old_grid", "t2_cells"))
        assert all(I.close(r["T1"][c], st["arms"][k]["T1"][c]) for c in I.PRIMARY if "T1" in r)
    assert I.differs(mine, st, ("pct_T1", "pct_T2", "closing")) == [] and st["follows"]["incumbent"] == "v3w" and mine["verdict"]["follows_v3w"]


@need(I.S2_DIR / "s2_runs.jsonl")
def test_reproduces_s2():
    mine = json.loads(json.dumps(I.read_s2(I.load_s2())))
    for f in ("s2.json", "s2_v486.json"):
        st = json.loads((I.S2_DIR / f).read_text())
        assert I.differs(mine, st, ("placebo", "null_broken")) == []
        for c, x in mine["cells"].items():
            assert all(I.close(x[k], st["cells"][c][k]) for k in ("G1", "G1_pass", "G2", "G2_pass")) and x["collisions_pass"] == st["cells"][c]["G4"]["collisions_pass"]


@need(I.S6_ROWS, I.S6_CFG)
def test_reproduces_s6():
    D, cfg = I.load_s6()
    mine = json.loads(json.dumps(I.read_s6(D, cfg)))
    stored = json.loads((I.RUNS / "planb_s6_read" / "read6.json").read_text())
    assert I.differs(mine, stored["cells"]["TRUCK"], I.S6_FIELDS) == []
    assert mine["verdict"] == {"outcome": "T", "study": "NULL"} and stored["study"] == "NULL" and len(mine["comparisons"]) == 23


@need(I.C1_DIR / "c1_screen" / "s6_rows.jsonl")
def test_reproduces_c1():
    D = I.load_c1()
    stored = json.loads((I.C1_DIR / "c1_screen" / "screen.json").read_text())
    mine = json.loads(json.dumps(I.read_c1(D, stored)))
    assert all(I.close(mine["readings"][k], stored["readings"][k]) for k in I.MEAS_C1)
    assert mine["decision"]["outcome"] == stored["decision"]["outcome"] == "NOT RESOLVABLE (delay)"
    assert I.close(mine["else_readability"], stored["else_readability"])
    k, (opp, key) = "delay", I.MEAS_C1["delay"]
    assert I.close(I.null_c1(I.learner_d(D, opp, key), False), stored["nulls"][k]) # the registered null: 2,000 swaps


@need(I.CF_DIR / "cf_screen" / "s6_rows.jsonl")
def test_reproduces_cf_readings_a_chord_sample_and_a_null():
    D = I.load_cf()
    stored = json.loads((I.CF_DIR / "cf_screen" / "screen.json").read_text())
    bt = I.boot(len(D["_seeds"]), I.B6, I.SEED6)
    rules = sorted(a for a in D if a not in I.V3W and a != "_seeds")
    R = {a: {k: I.reading_c(D, a, key, bt) for k, key in I.CF_KEYS} for a in rules}
    assert all(I.close(R[a][k], stored["readings"][a][k]) for a in rules for k, _ in I.CF_KEYS)
    assert [a for a in rules if R[a]["D"]["lo"] <= 1.0 or a == "p333"] == stored["competitors"]
    f = ("pt", "lo", "hi", "lo95", "hi95", "se", "w", "w_ci")
    worst = min(stored["chords"], key=lambda c: c["lo"])
    for c in stored["chords"][::25] + [worst]:
        m = json.loads(json.dumps({k: x for k, x in I.chord_cf(D, c["q"], c["r"], bt).items() if k in f}))
        assert I.close(m, {k: c[k] for k in f}), (c["q"], c["r"])
    assert min([R[a]["E"]["lo"] for a in stored["competitors"]] + [worst["lo"]]) == pytest.approx(stored["smallest_lower_bound"], rel=1e-9)
    first = stored["competitors"][0]
    assert I.null_rate_cf(I.learner_d(D, first, "ttc_net"), 20261100, False) == stored["nulls"][f"E {first}"]["rate"]


@need(I.T16_DIR / "eval_all" / "b_0.jsonl")
def test_reproduces_t1116_nominal_block():
    mine = json.loads(json.dumps(I.read_t1116(I.load_t1116())))
    stored = json.loads((I.T16_DIR / "reading" / "reading.json").read_text())["nominal"]
    assert set(mine["pairs"]) == set(stored)
    for k, x in mine["pairs"].items():
        assert all(I.close(x["per"][m], stored[k]["per"][m]) for m in I.T16_RULE) and x["verdict"] == stored[k]["verdict"] and x["failed"] == stored[k]["failed"]


@pytest.mark.parametrize("study", STUDIES)
def test_result_files_report_a_full_reproduction(study):
    f = RESULTS / f"infer_{study}.json"
    if not f.exists():
        pytest.skip("results not written yet")
    r = json.loads(f.read_text())
    assert r["label"] == I.LABEL and r["reproduction"]["ok"] and not any(r["reproduction"]["differs"].values())
    assert "sensitivity" in r and set(r["sensitivity"]["registered"]["verdict"]) >= {k for v in r["sensitivity"]["changed_under"].values() for k in v}
    if study == "cf":
        assert r["reproduction"]["null_checks"] == 248 and r["C1_null"]["checks"] == 248


def test_cf_result_marks_every_variant_read_without_a_null_provisional():
    """In infer_cf.json, each variant names exactly the tests that infer_cf_nulls.json had to give a null of their own."""
    f, g = RESULTS / "infer_cf.json", RESULTS / "infer_cf_nulls.json"
    if not (f.exists() and g.exists()):
        pytest.skip("results not written yet")
    sens, full = json.loads(f.read_text())["sensitivity"], json.loads(g.read_text())["variants"]
    assert set(full) == set(sens["variants"]) - {"C1 one sign per seed"} and "provisional" not in sens["variants"]["C1 one sign per seed"]
    assert sens["provisional_variants"] == sorted(k for k, x in full.items() if x["computed"])
    for k, x in full.items():
        y, computed = sens["variants"][k], set(x["computed_seeds"])
        assert x["computed"] == len(computed) and x["tests_without_null"] == 0
        if not computed:
            assert "provisional" not in y
            continue
        p = y["provisional"]
        assert set(p["tests"]) == computed and p["tests_without_null"] == len(p["tests"]) and "infer_cf_nulls.json" in p["why"]
        assert "numbers" not in y or y["numbers"]["tests_without_null"] == len(p["tests"])


def test_cf_nulls_result_reads_every_variant_test_with_a_null():
    f = RESULTS / "infer_cf_nulls.json"
    if not f.exists():
        pytest.skip("results not written yet")
    r = json.loads(f.read_text())
    assert r["label"] == I.LABEL and r["reproduction"]["ok"] and r["reproduction"]["registered"]["computed"] == 0
    assert all(x["tests_without_null"] == 0 and x["kept_stored"] + x["computed"] == x["tests"] for x in r["variants"].values())
