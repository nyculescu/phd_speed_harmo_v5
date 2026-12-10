"""Audit 1, C5 part a (analysis/audit1/calib_null.py, post hoc): the null generator, the events and the readings on constructed data
with known answers, the registered reader as the oracle of the unflipped interval, and the tracked inputs against the stored rows
when these are present."""
import hashlib
import itertools
import json
import sys
from fractions import Fraction as F
from math import comb
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from audit1 import calib_null as A # noqa: E402
from audit1 import infer as I # noqa: E402

TRACKED = ROOT / "analysis/audit1/results" / A.INPUTS
ROWS = [I.RUNS / s for s in A.SOURCES.values()]


def need(*paths):
    return pytest.mark.skipif(not all(Path(p).exists() for p in paths), reason="stored rows not on this machine")


def make_inputs(seed: int = 0) -> dict:
    """Two policies; opponent `near` has their distribution and `far` lies well above them."""
    rng = np.random.default_rng(seed)
    out = {"label": I.LABEL, "q": I.Q, "measures": list(A.MEASURES), "n": {}}
    for n in (20, 40):
        arm = lambda up: {"ttc_net": rng.normal(500 + up, 30, n).round(1).tolist(), "all_delay": rng.normal(1000 + up, 20, n).tolist()}
        arms = {"X1": {a: arm(300.0 if a == "far" else 0.0) for a in ("far", "near", "p0", "p1")}, "X2": {a: arm(0.0) for a in ("near", "p0", "p1")}}
        arms["X2"]["p0"]["ttc_net"][0] = arms["X2"]["near"]["ttc_net"][0]
        out["n"][str(n)] = {"source": "constructed", "sha256": "0" * 64, "seeds": list(range(n)), "policies": ["p0", "p1"],
                            "opponents": {"X1": ["far", "near"], "X2": ["near"]}, "arms": arms}
    return out


def events(bt, x) -> tuple:
    q = A.bounds(bt, x)
    return q[:4] > 0, q[:3:-1] < 0


def tail(n: int, k: int) -> float:
    return sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n


class Count:
    """A stand-in bootstrap: every draw is the number of positive values minus k - 0.5, so a bound is above 0 exactly when at least
    k signs are positive."""

    def __init__(self, k: int):
        self.k = k

    def median(self, x):
        return np.full(50, float((x > 0).sum()) - self.k + 0.5)


# the null generator and its events

def test_signs_follow_the_seed_rule():
    S = A.signs(20, 3, 50)
    assert np.array_equal(S, np.random.default_rng([20271201, 20, 3]).choice((-1.0, 1.0), (50, 20)))
    assert np.array_equal(S, A.signs(20, 3, 50)) and set(np.unique(S)) == {-1.0, 1.0}
    assert not np.array_equal(S, A.signs(20, 4, 50)) and not np.array_equal(S, A.signs(40, 3, 50)[:, :20])
    assert A.SIGN_SEED == 20271201 and A.PCT == (2.5 / 6, 0.625, 1.25, 2.5, 97.5, 98.75, 99.375, 100 - 2.5 / 6)


def test_a_known_false_rate_is_a_binomial_tail():
    n, k, m = 20, 15, 4000
    r = A.rates(np.ones(n), Count(k), m, n, 3)
    S = A.signs(n, 3, m)
    for lv in A.LEVELS:
        assert abs(r[lv]["lower_above_0"] - tail(n, k)) <= 4 * A.se_one(tail(n, k), m)
        assert r[lv]["lower_above_0"] == ((S > 0).sum(1) >= k).mean() and r[lv]["upper_below_0"] == ((S > 0).sum(1) < k).mean()
        assert r[lv]["both"] == (r[lv]["lower_above_0"] + r[lv]["upper_below_0"]) / 2 == 0.5


def test_a_bound_equal_to_0_is_no_event():
    """The events are strict: with every difference 0 each bound is exactly 0 and nothing counts."""
    for n in (20, 40):
        bt = I.Boot(n, 2000, 3)
        assert np.array_equal(A.bounds(bt, np.zeros(n)), np.zeros(8))
        r = A.rates(np.zeros(n), bt, 50, n, 0)
        assert list(r) == list(A.LEVELS)
        assert all(r[lv] == {"lower_above_0": 0.0, "upper_below_0": 0.0, "both": 0.0, "events": [0, 0]} for lv in A.LEVELS)


def test_the_flip_rate_matches_the_rate_over_every_sign_vector():
    n, m = 10, 4000
    d = np.random.default_rng(1).normal(0.5, 2.0, n)
    bt = I.Boot(n, 2000, 99)
    E = [events(bt, np.array(s) * d) for s in itertools.product((-1.0, 1.0), repeat=n)]
    lo, hi = np.mean([e[0] for e in E], axis=0), np.mean([e[1] for e in E], axis=0)
    assert len(E) == 1024 and np.array_equal(lo, hi) and lo[-1] > 0 # the null is symmetric: both tails have one rate
    r = A.rates(d, bt, m, n, 7)
    for i, lv in enumerate(A.LEVELS):
        assert abs(r[lv]["lower_above_0"] - lo[i]) <= 4 * A.se_one(lo[i], m) and abs(r[lv]["upper_below_0"] - hi[i]) <= 4 * A.se_one(hi[i], m)
        assert abs(r[lv]["both"] - lo[i]) <= 4 * A.se_both(lo[i], m)


def test_a_swap_of_the_arms_and_a_positive_factor_give_the_events_of_the_sign_flip():
    n = 20
    rng = np.random.default_rng(2)
    P, O = rng.normal(490, 30, n), rng.normal(500, 30, n)
    d = -(P - O) / I.den_of(O) * 100.0
    bt = I.Boot(n, 3000, 5)
    seen = 0
    for s in A.signs(n, 0, 300):
        Ps, Os = np.where(s > 0, P, O), np.where(s > 0, O, P)
        flip, swap, scaled = events(bt, s * d), events(bt, -(Ps - Os) / I.den_of(Os) * 100.0), events(bt, 3.7 * s * d)
        assert all(np.array_equal(a, b) and np.array_equal(a, c) for a, b, c in zip(flip, swap, scaled))
        seen += int(flip[0].any()) + int(flip[1].any())
    assert seen >= 5


@pytest.mark.parametrize("n", [20, 40])
def test_the_lower_event_on_x_is_the_upper_event_on_minus_x(n):
    rng = np.random.default_rng(n)
    bt = I.Boot(n, 4500, 11)
    seen = 0
    for _ in range(200):
        x = (rng.normal(0.4, 1.0, n) * rng.choice((-1.0, 1.0), n)).round(1) # rounding makes ties and zeros
        lo, hi = events(bt, x)
        lo_m, hi_m = events(bt, -x)
        assert np.array_equal(lo, hi_m) and np.array_equal(hi, lo_m) and not (lo & hi).any()
        seen += int(lo.any()) + int(hi.any())
    assert seen >= 5


def test_the_unflipped_interval_is_the_registered_one():
    sys.path.insert(0, str(ROOT / "analysis" / "conf3"))
    common = pytest.importorskip("common")
    inputs = make_inputs()
    rows = {r["c"]: r for r in A.run_n(inputs, 20, 2)["per_comparison"]}
    for x in A.comparisons(inputs, 20):
        arm = lambda a: {s: {x["measure"]: v} for s, v in enumerate(inputs["n"]["20"]["arms"][x["cell"]][a][x["measure"]])}
        ref = common.raw(arm(x["P"]), arm(x["O"]), x["measure"], -1, (1.25, 98.75))
        assert (rows[x["c"]]["point"], rows[x["c"]]["lo"], rows[x["c"]]["hi"]) == ref


# rates, standard errors and readings

def test_the_two_standard_errors_on_hand_values():
    assert A.se_one(0.015, 520_000) == pytest.approx(1.6856e-4, rel=1e-4) and A.se_both(0.015, 520_000) == pytest.approx(1.1828e-4, rel=1e-4)
    assert A.se_one(0.015, 600_000) == pytest.approx(1.5693e-4, rel=1e-4) and A.se_one(0.015, 2000) == pytest.approx(2.718e-3, rel=1e-3)
    x = np.array([0.5] * 30 + [0.0] * 970) # 12 lower events and 18 upper ones never fall on the same dataset
    assert A.se_both(x.mean(), len(x)) == pytest.approx(np.sqrt(np.var(x) / len(x)), rel=1e-12)


def counted(events: list, m: int) -> dict:
    lo, hi = events
    return {lv: {"lower_above_0": lo / m, "upper_below_0": hi / m, "both": (lo / m + hi / m) / 2, "events": [lo, hi]} for lv in A.LEVELS}


def plant(groups: dict, m: int = 2000) -> list:
    """Rows with planted rates: {(cell, O): [rate of each comparison]}; the two tails carry the same rate."""
    return [{"cell": c, "O": o, "P": f"p{i}", "measure": A.MEASURES[i % 2], "contains_0": i % 3 > 0, "rates": counted([round(p * m)] * 2, m)}
            for (c, o), ps in groups.items() for i, p in enumerate(ps)]


def test_the_pooled_rate_and_its_two_standard_errors():
    rows = plant({("X1", "a"): [0.010, 0.014], ("X1", "b"): [0.016, 0.020], ("X2", "a"): [0.030, 0.030]})
    x = A.pooled(rows, "1.25", 2000, True)
    assert x["comparisons"] == 6 and x["N"] == 12_000
    assert [x[k]["events"] for k in A.KINDS] == [240, 240, 480] and A.exact(x) == F(480, 24_000) == F("0.02")
    for k in A.KINDS:
        assert x[k]["rate"] == 0.02 and x[k]["groups"] == 3
        assert x[k]["se_groups"] == pytest.approx(np.std([0.012, 0.018, 0.030], ddof=1) / np.sqrt(3))
    assert x["both"]["se_mc"] == pytest.approx(np.sqrt(0.02 * 0.96 / 24_000)) and x["lower_above_0"]["se_mc"] == pytest.approx(np.sqrt(0.02 * 0.98 / 12_000))
    assert A.se_star(x["both"]) == x["both"]["se_groups"] > x["both"]["se_mc"]
    assert A.se_star({"se_mc": 0.002, "se_groups": 0.001}) == 0.002 and A.se_star({"se_mc": 0.002, "se_groups": None}) == 0.002
    assert A.pooled([], "1.25", 2000) == {"comparisons": 0, "N": 0}


def test_reading_1_uses_the_larger_standard_error():
    rows = plant({("X1", "a"): [0.0125] * 10, ("X1", "b"): [0.0125] * 10, ("X2", "a"): [0.0200] * 10}, 20_000)
    x = A.pooled(rows, "1.25", 20_000)["both"]
    assert x["rate"] - 2 * x["se_mc"] > 0.0125 > x["rate"] - 2 * x["se_groups"]
    r = A.readings(x["rate"], A.se_star(x), None, None)
    assert r["1_against_nominal"]["20"]["reading"] == "For these stored comparisons and the registered index matrix, the mean false rate is not told apart from nominal"
    assert A.readings(x["rate"], x["se_mc"], None, None)["1_against_nominal"]["20"]["reading"].endswith("is above nominal")


def test_the_three_readings_at_each_side_of_each_limit():
    one = lambda r, s: A.readings(r, s, r, s)["1_against_nominal"]["40"]["reading"].removeprefix(A.READ1 + " ")
    assert [one(0.0136, 0.0005), one(0.0134, 0.0005), one(0.0116, 0.0005), one(0.0114, 0.0005)] == [
        "above nominal", "not told apart from nominal", "not told apart from nominal", "below nominal"]
    two = lambda a, b: A.readings(F(a), 0.0, F(b), 0.0)["2_against_thread_3"]
    assert all(two(a, b)["reading"] == "thread 3's figures hold" for a, b in (("0.013", "0.011"), ("0.018", "0.015"), ("0.0155", "0.013")))
    assert all(two(a, b)["reading"] == "differ" for a, b in (("0.01299", "0.013"), ("0.01801", "0.013"), ("0.015", "0.01099"), ("0.015", "0.01501")))
    t = two("0.02", "0.013")
    assert t["rates"] == {"20": 0.02, "40": 0.013} and t["ranges"] == {"20": [0.013, 0.018], "40": [0.011, 0.015]}
    assert t["caveat"] == "Its method is unknown, so a difference says nothing about which is right."
    three = lambda r: A.readings(F(r), 0.0, F(r), 0.0)["3_against_the_bar"]
    assert three("0.01875")["20"]["reading"] == three("0.01875")["40"]["reading"] == "within" and three("0.018751")["40"]["reading"] == "over"
    assert three("0.01")["bar"] == 0.01875 and (A.NOMINAL, A.BAR) == (F(1, 80), F(3, 160)) and A.THREAD3 == {20: (F(13, 1000), F(18, 1000)), 40: (F(11, 1000), F(15, 1000))}
    half = A.readings(0.014, 0.001, None, None)
    assert half["2_against_thread_3"] is None and list(half["1_against_nominal"]) == ["20"] and "40" not in half["3_against_the_bar"]


def test_readings_2_and_3_hold_exactly_at_a_pooled_count_on_each_limit():
    """The pooled rate is the fraction of its event counts: a count exactly on a limit is inside, one event beyond it is outside."""
    def at(events: int, rows: int = 5) -> F:
        x = A.pooled([{"cell": "X1", "O": f"o{i}", "P": "p", "measure": "ttc_net", "contains_0": True, "rates": counted([events if i == 0 else 0, 0], 200)} for i in range(rows)], "1.25", 200)
        assert x["both"]["events"] == events and x["both"]["rate"] == float(A.exact(x)) and A.exact(x) == F(events, 2 * 200 * rows)
        return A.exact(x)
    assert (at(26), at(36), at(22), at(30)) == (F("0.013"), F("0.018"), F("0.011"), F("0.015")) # of 2,000 dataset tails
    two = lambda a, b: A.readings(at(a), 0.0, at(b), 0.0)["2_against_thread_3"]["reading"]
    assert {two(a, b) for a in (26, 36) for b in (22, 30)} == {"thread 3's figures hold"}
    assert {two(a, b) for a, b in ((25, 22), (37, 22), (26, 21), (26, 31))} == {"differ"}
    three = lambda k: A.readings(at(k, 4), 0.0, None, None)["3_against_the_bar"]["20"]
    assert at(30, 4) == F("0.01875") and three(30) == {"rate": 0.01875, "reading": "within", "bracket_one_tail": A.bracket(20)} and three(31)["reading"] == "over"
    assert F(0.013) != F("0.013") # the float nearest a limit is not the limit


def test_the_brackets_stand_beside_reading_3():
    r = A.readings(0.014, 0.001, 0.013, 0.001)["3_against_the_bar"]
    assert r["20"]["bracket_one_tail"] == [tail(20, 16), tail(20, 15)] and r["40"]["bracket_one_tail"] == [tail(40, 28), tail(40, 27)]
    assert [round(100 * v, 2) for v in r["20"]["bracket_one_tail"]] == [0.59, 2.07] and [round(100 * v, 2) for v in r["40"]["bracket_one_tail"]] == [0.83, 1.92]
    assert r["said_before"] == ('Said before the numbers: reading 3 is expected "within"; the count of positive signs alone caps a one-tail rate at 1.92 % for '
                                "n = 40 and 2.07 % for n = 20.") and A.bracket(10) is None


def test_the_per_comparison_range_and_its_noise_sentence():
    m = 2000
    v = np.random.default_rng(4).binomial(m, 0.015, 300) / m
    x = A.spread(v, m, "lower_above_0")
    assert (x["min"], x["median"], x["max"]) == (v.min(), np.median(v), v.max())
    assert x["sd_binomial"] == pytest.approx(np.sqrt(np.mean(v * (1 - v) / m))) and x["sd_binomial"] == pytest.approx(A.se_one(0.015, m), rel=0.05)
    assert x["sd_excess"] == pytest.approx(np.sqrt(max(0.0, np.var(v, ddof=1) - np.mean(v * (1 - v) / m))))
    assert x["sd_excess"] < x["sd_binomial"] and x["note"] == "the range is mostly Monte Carlo noise"
    wide = np.concatenate([v, v + 0.05])
    y = A.spread(wide, m, "lower_above_0")
    assert "note" not in y and y["sd_excess"] == pytest.approx(0.025, rel=0.05) and y["sd_excess"] > y["sd_binomial"]
    assert y["sd_excess"] == pytest.approx(np.sqrt(np.var(wide, ddof=1) - np.mean(wide * (1 - wide) / m)), rel=1e-12)
    assert A.spread(v, m, "both")["sd_binomial"] == pytest.approx(np.sqrt(np.mean(v * (1 - 2 * v) / (2 * m))))
    assert A.pooled(plant({("X1", "a"): [0.01, 0.02]}), "2.5", m, True)["both"]["per_comparison"]["max"] == 0.02


@pytest.mark.parametrize("factor,noise", [(0.99, True), (1.01, False)])
def test_the_noise_sentence_turns_at_an_excess_equal_to_the_binomial_sd(factor, noise):
    """Half the comparisons at p - d and half at p + d, with d solved so that the excess is `factor` times the binomial SD."""
    m, n, p = 2000, 300, 0.015
    c = 1 + factor ** 2
    d = np.sqrt(p * (1 - p) * c / m / (n / (n - 1) + c / m))
    x = A.spread(np.array([p - d] * (n // 2) + [p + d] * (n // 2)), m, "lower_above_0")
    assert x["sd_excess"] == pytest.approx(factor * x["sd_binomial"], rel=1e-9) and ("note" in x) == noise


# the run on constructed inputs

@pytest.fixture(scope="module")
def small():
    inputs = make_inputs()
    return inputs, A.run(inputs, [20, 40], 4)


def test_comparisons_are_ordered_and_carry_the_registered_differences(small):
    inputs, _ = small
    for n in (20, 40):
        cs = A.comparisons(inputs, n)
        keys = [(x["cell"], x["P"], x["O"], x["measure"]) for x in cs]
        assert len(cs) == 12 and keys == sorted(keys) and [x["c"] for x in cs] == list(range(12)) and keys[0] == ("X1", "p0", "far", "all_delay")
        X = inputs["n"][str(n)]["arms"]
        for x in cs:
            P, O = (np.array(X[x["cell"]][a][x["measure"]]) for a in (x["P"], x["O"]))
            assert np.array_equal(x["d"], -1 * (P - O) / max(float(np.median(O)), 1e-9) * 100) and len(x["d"]) == n


def test_the_split_is_by_the_interval_computed_here(small):
    inputs, res = small
    for n in (20, 40):
        bt = I.Boot(n, 20_000, 20261104)
        r, rows = res["n"][str(n)], res["n"][str(n)]["per_comparison"]
        for x, row in zip(A.comparisons(inputs, n), rows):
            lo, hi = np.percentile(bt.median(x["d"]), (1.25, 98.75))
            assert (row["lo"], row["hi"]) == (lo, hi) and row["contains_0"] == (lo <= 0 <= hi) and row["point"] == np.median(x["d"])
            assert row["rates"] == A.rates(x["d"], bt, 4, n, x["c"])
        assert {row["contains_0"] for row in rows} == {True, False} and all(not row["contains_0"] for row in rows if row["O"] == "far")
        assert [row["zeros"] for row in rows if (row["cell"], row["P"], row["measure"]) == ("X2", "p0", "ttc_net")] == [1] and sum(row["zeros"] for row in rows) == 1
        for lv in A.LEVELS:
            s = r["levels"][lv]["by_interval_computed_here"]
            inside = [row["rates"][lv]["both"] for row in rows if row["contains_0"]]
            assert s["contains_0"]["comparisons"] == len(inside) and s["contains_0"]["comparisons"] + s["excludes_0"]["comparisons"] == 12 == r["comparisons"]
            assert s["contains_0"]["both"]["rate"] == pytest.approx(np.mean(inside)) and s["contains_0"]["N"] == 4 * len(inside)
            assert {k: v["comparisons"] for k, v in r["levels"][lv]["by_measure"].items()} == {"ttc_net": 6, "all_delay": 6}
            assert r["levels"][lv]["both"]["rate"] == pytest.approx(np.mean([row["rates"][lv]["both"] for row in rows])) and r["levels"][lv]["both"]["groups"] == 3
        assert r["N"] == 48 and r["seeds"] == [0, n - 1]


def test_the_splits_pool_the_rows_of_each_part():
    """With enough flips to have events: each split's rate is the events of its own rows over their datasets."""
    m = 150
    r = A.run_n(make_inputs(), 20, m)
    rows = r["per_comparison"]
    seen = 0
    for i, lv in enumerate(A.LEVELS):
        parts = {("by_measure", k): [x for x in rows if x["measure"] == k] for k in A.MEASURES}
        parts |= {("by_interval_computed_here", k): [x for x in rows if x["contains_0"] == (k == "contains_0")] for k in ("contains_0", "excludes_0")}
        for (split, k), part in parts.items():
            got = r["levels"][lv][split][k]
            lo, hi = (sum(x["rates"][lv]["events"][j] for x in part) for j in (0, 1))
            assert (got["comparisons"], got["N"]) == (len(part), len(part) * m) and len(part) > 0
            assert (got["lower_above_0"]["rate"], got["upper_below_0"]["rate"], got["both"]["rate"]) == (lo / (len(part) * m), hi / (len(part) * m), (lo + hi) / (2 * len(part) * m))
            assert got["both"]["se_mc"] == A.se_both(got["both"]["rate"], len(part) * m)
            seen += lo + hi
        assert sum(r["levels"][lv]["by_measure"][k]["both"]["events"] for k in A.MEASURES) == r["levels"][lv]["both"]["events"]
        assert all(x["rates"][lv]["lower_above_0"] == x["rates"][lv]["events"][0] / m for x in rows)
    assert seen > 20 and r["levels"]["2.5"]["by_measure"]["ttc_net"]["both"]["events"] > 0 and r["levels"]["2.5"]["by_measure"]["all_delay"]["both"]["events"] > 0


def test_an_interval_with_both_bounds_at_0_contains_0():
    inputs = make_inputs()
    X = inputs["n"]["20"]["arms"]["X2"]
    X["p1"] = {k: list(v) for k, v in X["near"].items()} # a policy equal to its opponent on every seed
    rows = [x for x in A.run_n(inputs, 20, 30)["per_comparison"] if (x["cell"], x["P"]) == ("X2", "p1")]
    assert len(rows) == 2
    for x in rows:
        assert (x["point"], x["lo"], x["hi"], x["zeros"]) == (0.0, 0.0, 0.0, 20) and x["contains_0"] is True
        assert all(x["rates"][lv] == {"lower_above_0": 0.0, "upper_below_0": 0.0, "both": 0.0, "events": [0, 0]} for lv in A.LEVELS)


def test_the_other_levels_are_printed_without_a_reading(small):
    _, res = small
    assert res["levels_pct_per_tail"] == {"0.4167": 2.5 / 6, "0.625": 0.625, "1.25": 1.25, "2.5": 2.5}
    for n in ("20", "40"):
        for lv in A.LEVELS:
            x = res["n"][n]["levels"][lv]
            assert all({"rate", "events", "se_mc", "se_groups", "per_comparison"} <= set(x[k]) for k in A.KINDS) and "reading" not in json.dumps(x)
    r = res["readings"]
    assert r["level"].startswith("1.25 %") and set(r) == {"level", "nominal", "1_against_nominal", "2_against_thread_3", "3_against_the_bar"}
    head = res["n"]["20"]["levels"]["1.25"]["both"]
    exact = A.exact(res["n"]["20"]["levels"]["1.25"])
    assert float(exact) == head["rate"] == r["3_against_the_bar"]["20"]["rate"] and exact.denominator <= 2 * res["n"]["20"]["N"]
    assert r["1_against_nominal"]["20"] == A.readings(exact, max(head["se_mc"], head["se_groups"]), None, None)["1_against_nominal"]["20"]
    assert "0.625 % and 0.4167 % are the levels round 2's test used" in res["no_reading"] and "carry no reading" in res["no_reading"]


def test_the_result_states_what_the_rates_are_conditional_on(small):
    _, res = small
    assert res["conditional_on"] == ("These rates are for the procedure as registered: one fixed index matrix per n (`default_rng(20261104)`), the stored sizes |d_s|, "
                                     "random signs. They are not the rate of a bootstrap that draws a new matrix for each dataset, nor a rate for other data.")
    assert res["null"] == ("The null is exchangeability of the two arms within a seed. A null with median 0 and unequal sizes of gains and losses is not covered; "
                           "there the false rate of one tail can lie anywhere in the printed bracket.")
    assert res["label"] == I.LABEL and res["flips"] == 4 and res["sign_seed"] == [20271201, "n", "c"] and res["boot"] == {"resamples": 20_000, "seed": 20261104}


def test_two_runs_write_the_same_bytes(tmp_path):
    f = tmp_path / "inputs.json"
    f.write_text(json.dumps(make_inputs(3)))
    for d in ("a", "b"):
        assert A.main(["run", "--flips", "3", "--inputs", str(f), "--out", str(tmp_path / d)]) == 0
    a, b = (tmp_path / "a" / A.OUT).read_bytes(), (tmp_path / "b" / A.OUT).read_bytes()
    res = json.loads(a)
    assert a == b and res["inputs_sha256"] == hashlib.sha256(f.read_bytes()).hexdigest() and list(res["n"]) == ["20", "40"]
    assert A.main(["run", "--flips", "3", "--n", "40", "--inputs", str(f), "--out", str(tmp_path / "c")]) == 0
    one = json.loads((tmp_path / "c" / A.OUT).read_text())
    assert list(one["n"]) == ["40"] and one["n"]["40"] == res["n"]["40"] and one["readings"]["2_against_thread_3"] is None


# the tracked inputs

def test_the_tracked_inputs_give_the_260_and_300_comparisons():
    inputs = json.loads(TRACKED.read_text())
    for n, count, groups, values in ((20, 260, 26, 1440), (40, 300, 30, 3200)):
        cs = A.comparisons(inputs, n)
        keys = [(x["cell"], x["P"], x["O"], x["measure"]) for x in cs]
        assert len(cs) == count and keys == sorted(keys) and len({(x["cell"], x["O"]) for x in cs}) == groups
        X = inputs["n"][str(n)]
        assert X["source"] == A.SOURCES[n] and len(X["seeds"]) == n and X["policies"] == list(A.POLICIES[n])
        assert sum(len(v) for arms in X["arms"].values() for a in arms.values() for v in a.values()) == values
        assert all(set(arms) == set(X["policies"]) | set(X["opponents"][cell]) for cell, arms in X["arms"].items())
    assert inputs["n"]["20"]["seeds"] == list(range(7_440_200, 7_440_220)) and inputs["n"]["40"]["seeds"] == list(range(7_440_840, 7_440_880))


@need(*ROWS)
def test_the_extract_equals_the_rows_and_the_tracked_file(tmp_path):
    assert A.main(["extract", "--out", str(tmp_path)]) == 0
    assert (tmp_path / A.INPUTS).read_bytes() == TRACKED.read_bytes()
    inputs = json.loads(TRACKED.read_text())
    for n, src in A.SOURCES.items():
        X, seen = inputs["n"][str(n)], 0
        assert X["sha256"] == hashlib.sha256((I.RUNS / src).read_bytes()).hexdigest()
        for line in open(I.RUNS / src):
            r = json.loads(line)
            cell, arm = r["name"].split("|", 1)
            if arm in X["arms"][cell]:
                assert r["q"] == 5300 and all(X["arms"][cell][arm][m][X["seeds"].index(r["seed"])] == float(r[m]) for m in A.MEASURES)
                seen += 2
        assert seen == sum(len(v) for arms in X["arms"].values() for a in arms.values() for v in a.values())
