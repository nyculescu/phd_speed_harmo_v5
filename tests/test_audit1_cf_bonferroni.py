"""Audit 1, C5 parts b1 and b2 (analysis/audit1/cf_bonferroni.py, post hoc): the continued generator stream, the kept tails, the
copied chord body, the chunked reading against read_cf, its stops, its state and its nulls, and the job file of the 201 nulls, all on
constructed arms; chunk 0 against read_cf's own pieces when the stored rows are present."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from audit1 import cf_bonferroni as C # noqa: E402
from audit1 import infer as I # noqa: E402

RESULTS = ROOT / "analysis/audit1/results"
EMPTY = {"drain": {"v3w": {"fail": False}}, "nulls": {}, "chords": [], "p0": {"pass": True}, "braking_shown": False, "decision": {"outcome": "PASS"}}
TAIL = 64


def need(*paths):
    return pytest.mark.skipif(not all(Path(p).exists() for p in paths), reason="stored rows not on this machine")


def arms(n: int = 40, seed: int = 0, extra: dict | None = None, sd: float = 30.0) -> dict:
    rng = np.random.default_rng(seed)

    def mk(d, t, s=sd, ds=15.0):
        return {"all_delay": rng.normal(1000 + d, ds, n), "ttc_net": rng.normal(500 + t, s, n), "ttc_away": rng.normal(200, 10, n),
                "b45_step": rng.normal(50, 5, n), "events_ge45": rng.normal(20, 3, n)}
    D = {"p333": mk(-5, 80), "a": mk(10, 30), "b": mk(-12, 120), "c": mk(3, 60), "nc": mk(300, 200)}
    D |= {k: mk(*v) for k, v in (extra or {}).items()}
    return D | {w: mk(0, -40) for w in I.V3W} | {"_seeds": list(range(n))}


def step0(D: dict, stored: dict = EMPTY) -> dict:
    return {k: I.read_cf(D, stored, I.Var(bonf=234), allow_missing=True)["numbers"][k] for k in C.STEP0}


def passing(a: tuple) -> dict:
    return {"name": a[0], "seed": a[2], "per_seed": a[3], "nb": a[4], "rate": 0.01, "swaps": 2000, "ok": True}


@pytest.fixture
def no_nulls(monkeypatch):
    monkeypatch.setattr(I, "null_check_cf", passing)


@pytest.fixture(scope="module")
def base():
    D = arms()
    return D, step0(D)


def text(res: dict) -> str:
    return json.dumps(res, indent=1)


def job_file(folder: Path, nb: int = 150) -> Path:
    files = sorted(folder.glob(f"nulls201_nb{nb}_*.jsonl"))
    assert len(files) == 1 and len(files[0].stem.rsplit("_", 1)[1]) == 16
    return files[0]


# the stream and the kept tails

@pytest.mark.parametrize("n,chunk", [(13, 500), (40, 2000), (480, 500), (21, 4500)])
def test_boot_at_continues_the_registered_stream(n, chunk):
    states = C.stream_states(n, chunk, 3, 77)
    parts = [C.BootAt(n, chunk, 77, s) for s in states]
    whole, first = I.Boot(n, 3 * chunk, 77), I.Boot(n, chunk, 77)
    assert np.array_equal(np.concatenate([p.C for p in parts]), whole.C)
    assert np.array_equal(parts[0].C, first.C) and np.array_equal(C.BootAt(n, chunk, 77).C, first.C)
    x = np.random.default_rng(n).normal(size=n).round(1)
    assert np.array_equal(np.concatenate([p.median(x) for p in parts]), whole.median(x)) and np.array_equal(parts[0].median(x), first.median(x))
    idx = np.random.default_rng(77).integers(0, n, (3 * chunk, n))
    assert np.array_equal(np.concatenate([i for p in parts for _, i in p.chunks()]), idx)
    assert not np.array_equal(parts[1].C, parts[0].C)


def fill(x: np.ndarray, tail: int, halves: int, step: int = 37) -> C.Tails:
    t = C.Tails(tail, halves)
    cut = len(x) // halves
    for h in range(halves):
        part = x[h * cut:(h + 1) * cut] if h < halves - 1 else x[h * cut:]
        for i in range(0, len(part), step):
            t.add(part[i:i + step], h)
    return t


@pytest.mark.parametrize("b", [10, 100, 128, 130, 1000, 1001, 20_000])
def test_tail_percentile_equals_np_percentile_on_all_draws(b):
    x = np.random.default_rng(b).normal(3.0, 4.0, b).round(2) # rounding makes ties
    pcts = [(0.005341880341880342, 100 - 0.005341880341880342), (1.25, 98.75), (1.0, 99.0), (0.0, 100.0)] # 1 % of 1,001 draws is position 10 exactly
    for halves in (1, 2):
        t = fill(x, TAIL, halves)
        inside = [pct for pct in pcts if b <= 2 * TAIL or np.ceil((b - 1) * pct[0] / 100) < TAIL]
        assert len(inside) >= 2 and (len(inside) == 4 or b > 1001)
        for pct in inside:
            assert C.tail_percentile(t, b, pct) == tuple(np.percentile(x, pct))
        if halves == 2 and b % 2 == 0:
            for h, part in enumerate((x[:b // 2], x[b // 2:])):
                assert C.tail_percentile(t, b // 2, pcts[0], h) == tuple(np.percentile(part, pcts[0]))
        assert (t.n, t.le0, t.lt5) == (b, int((x <= 0).sum()), int((x < 5).sum())) and t.se() == pytest.approx(np.std(x), rel=1e-9)
        assert all(len(s) == min(TAIL, c) for s, c in zip(t.small, t.cnt))


def test_every_draw_is_kept_up_to_twice_the_tail_and_no_bound_is_read_between_the_tails():
    for b in (TAIL, 2 * TAIL - 1, 2 * TAIL):
        x = np.random.default_rng(b).normal(size=b)
        for halves in (1, 2):
            t = fill(x, TAIL, halves)
            assert C.tail_percentile(t, b, (37.3, 50.0, 81.9)) == tuple(np.percentile(x, (37.3, 50.0, 81.9)))
    x = np.random.default_rng(1).normal(size=1000)
    t = fill(x, TAIL, 2)
    with pytest.raises(ValueError, match="outside"):
        C.tail_percentile(t, 1000, (50.0,))
    with pytest.raises(ValueError, match="outside"):
        C.tail_percentile(t, 1000, (100 * (TAIL - 0.5) / 999,))
    assert C.tail_percentile(t, 1000, (100 * (TAIL - 1) / 999,)) == tuple(np.percentile(x, (100 * (TAIL - 1) / 999,)))
    with pytest.raises(ValueError, match="draws"):
        C.tail_percentile(t, 999, (1.0,))


def test_half_field_names_level_and_worker_limit(capsys):
    assert C.half_names(2_000_000) == ("first_million", "second_million") and C.half_names(6000) == ("first_half", "second_half")
    assert C.PCT == (1.25 / 234, 100 - 1.25 / 234) and C.BONF == 234 and C.SCRATCH == I.RUNS / "audit_v5b2_2026-11-26/scratch/c5"
    for cmd in ("reading", "nulls201"): # refused before any stored file is read
        with pytest.raises(SystemExit):
            C.main([cmd, "--workers", "5"])
        assert "at most 4 worker processes" in capsys.readouterr().err


# the copied chord body

@pytest.mark.parametrize("v", [I.REG, I.Var(kind="mean"), I.Var(kind="dom"), I.Var(two_way=True)])
def test_the_chord_copy_gives_chord_cf(v):
    D, bt = arms(seed=3), I.Boot(40, 600, 9)
    for q, r in (("b", "a"), ("p333", "nc")):
        pt, b, wb, w0, Dl = C.chord_draws_cf(D, q, r, bt, v)
        ref = I.chord_cf(D, q, r, bt, v, C.PCT)
        mine = I.summary_c(pt, b, C.PCT) | {"q": q, "r": r, "w": w0, "w_ci": I.ci(wb, C.PCT)}
        assert mine == {k: x for k, x in ref.items() if k != "_D"} and all(np.array_equal(x, y) for x, y in zip(Dl, ref["_D"]))


def test_chunked_chord_draws_are_the_draws_of_one_boot():
    D = arms(seed=3)
    states = C.stream_states(40, 2000, 3, I.SEED6)
    parts = [C.chord_draws_cf(D, "b", "a", C.BootAt(40, 2000, I.SEED6, s)) for s in states]
    pt, b, wb, w0, _ = C.chord_draws_cf(D, "b", "a", I.Boot(40, 6000, I.SEED6))
    assert np.array_equal(np.concatenate([p[1] for p in parts]), b) and np.array_equal(np.concatenate([p[2] for p in parts]), wb)
    assert {p[0] for p in parts} == {pt} and {p[3] for p in parts} == {w0}


# the chunked reading

def test_the_chunked_reading_equals_read_cf(base, no_nulls, tmp_path):
    D, exp = base
    res = C.reading(D, EMPTY, exp, 6000, 2000, TAIL, 1, tmp_path)
    ref = I.read_cf(D, EMPTY, I.Var(bonf=234, b=6000), allow_missing=True)
    assert res["verdict"]["outcome"] == f"at the corrected level, post hoc: {ref['verdict']['outcome']}" and res["verdict"]["braking_shown"] == ref["verdict"]["braking_shown"]
    assert list(res["tests"]) == list(ref["decision"]["reads"]) and len(res["tests"]) > 6
    assert {k: res["numbers"][k] for k in ref["numbers"] if k != "tests_without_null"} == {k: v for k, v in ref["numbers"].items() if k != "tests_without_null"}
    want = C.reference(ref)
    assert {k: [t["lo"], t["hi"]] for k, t in res["tests"].items()} == want["bounds"]
    assert {k: t["read"] for k, t in res["tests"].items()} == ref["decision"]["reads"]
    assert all(t["pt"] == pytest.approx(x["pt"], rel=1e-12) and t["se"] == pytest.approx(x["se"], rel=1e-9) for t, x in ((res["tests"][f"chord {c['q']}~{c['r']}"], c) for c in ref["chords"]))
    assert res["step0"] == exp | {"ok": True} and res["step0b"]["ok"] and res["step0b"]["bounds_compared"] == 2 * res["step0b"]["tests"] > 0
    assert (res["b"], res["chunk"], res["divisor"], res["level_pct"], res["tail_draws"]) == (6000, 2000, 234, 1.25 / 234, 6000 * 1.25 / 234 / 100)
    assert res["nulls"]["computed"] == res["nulls"]["checks"] == 2 * res["numbers"]["competitors"] + len(ref["chords"]) and res["nulls"]["kept"] == 0
    assert res["stored"] == {"resamples": 20_000} | exp and res["label"] == I.LABEL
    flat = text(res)
    assert not any(k in flat for k in ("lo95", "hi95", "w_ci", "first_half", "first_million")) # three chunks have no halves


def test_the_halves_are_the_first_and_the_last_half_of_the_resamples(base, no_nulls, tmp_path):
    D, exp = base
    res = C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 1, tmp_path)
    first = I.read_cf(D, EMPTY, I.Var(bonf=234, b=4000), allow_missing=True)
    whole = I.read_cf(D, EMPTY, I.Var(bonf=234, b=8000), allow_missing=True)
    assert list(res["tests"]) == list(whole["decision"]["reads"])
    states = C.stream_states(40, 2000, 4, I.SEED6)
    seen = 0
    for name, t in res["tests"].items():
        assert list(t) == ["pt", "lo", "hi", "se", "draws_le_0", "draws_lt_5", "lo_first_half", "lo_second_half", "hi_first_half", "hi_second_half", "null_ok", "read"]
        if name.startswith("competitor "):
            a = name.removeprefix("competitor ")
            e = first["readings"][a]["E"]
            assert (t["lo_first_half"], t["hi_first_half"]) == (e["lo"], e["hi"])
            last = np.concatenate([I.moe(I.learner_d(D, a, "ttc_net"), C.BootAt(40, 2000, I.SEED6, states[k]))[1] for k in (2, 3)])
            assert (t["lo_second_half"], t["hi_second_half"]) == tuple(np.percentile(last, C.PCT))
            seen += 1
    assert seen >= 4
    low = res["beside"]["smallest_lower_bound_test"]
    assert low["lo"] == res["numbers"]["smallest_lower_bound"] == min(t["lo"] for t in res["tests"].values()) and "lo_second_half" in low
    assert res["beside"]["smallest_upper_bound_test"]["hi"] == res["numbers"]["smallest_upper_bound"] and res["beside"]["tests"] == [len(res["tests"]), exp["tests"]]
    assert res["beside"]["smallest_lower_bound"] == [res["numbers"]["smallest_lower_bound"], exp["smallest_lower_bound"]]


def test_a_stopped_run_continues_and_two_workers_give_the_same_bytes(base, no_nulls, tmp_path):
    D, exp = base
    whole = text(C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 1, tmp_path / "a"))
    assert C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 1, tmp_path / "b", stop_after=1) is None
    assert (tmp_path / "b" / f"reading_b8000_c2000_t{TAIL}.pkl").exists() and not list((tmp_path / "b").glob("*.tmp"))
    assert C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 1, tmp_path / "b", stop_after=4) is None # pass 1 ends, pass 2 is under way
    assert text(C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 1, tmp_path / "b")) == whole
    assert text(C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 1, tmp_path / "b")) == whole # a finished state gives the result again
    assert text(C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 2, tmp_path / "c")) == whole
    assert text(C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 4, tmp_path / "e")) == whole
    assert C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 2, tmp_path / "d", stop_after=3) is None
    assert text(C.reading(D, EMPTY, exp, 8000, 2000, TAIL, 2, tmp_path / "d")) == whole
    log = (tmp_path / "b" / f"reading_b8000_c2000_t{TAIL}.log").read_text()
    assert log.count("pass 1 chunk") == 4 and log.count("pass 2 chunk") == 4 and log.count("step 0 reproduced") == 1 and "stopped after 1 chunks" in log
    with pytest.raises(SystemExit, match="other inputs"):
        C.reading(arms(seed=1), EMPTY, exp, 8000, 2000, TAIL, 1, tmp_path / "a")


def test_a_run_stopped_among_the_nulls_computes_only_the_rest(base, tmp_path, monkeypatch):
    D, exp = base
    monkeypatch.setattr(I, "null_check_cf", passing)
    whole = C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path / "a")
    ran = []

    def stops(a):
        if len(ran) == 3:
            raise RuntimeError("stopped")
        ran.append(a[0])
        return passing(a)
    monkeypatch.setattr(I, "null_check_cf", stops)
    with pytest.raises(RuntimeError, match="stopped"):
        C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path / "b")
    st = C.load(tmp_path / "b" / f"reading_b4000_c2000_t{TAIL}.pkl")
    first = list(ran)
    assert (st["p1"], st["p2"]) == (2, 2) and sorted(st["nulls"]) == sorted(first) and len(first) == 3 < whole["nulls"]["computed"]
    ran.clear()
    monkeypatch.setattr(I, "null_check_cf", lambda a: ran.append(a[0]) or passing(a))
    assert text(C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path / "b")) == text(whole)
    assert not set(ran) & set(first) and len(ran) + 3 == whole["nulls"]["computed"] and sorted(ran + first) == sorted(whole["nulls"]["computed_seeds"])
    log = (tmp_path / "b" / f"reading_b4000_c2000_t{TAIL}.log").read_text()
    assert log.count("pass 2 chunk") == 2 and log.count("continuing") == 1


def test_a_tail_too_small_for_b_is_refused_before_step_0(base, tmp_path, monkeypatch):
    D, exp = base
    monkeypatch.setattr(I, "read_cf", lambda *a, **k: pytest.fail("step 0 ran"))
    with pytest.raises(SystemExit, match="--tail 2 keeps too few draws"):
        C.reading(D, EMPTY, exp, 60_000, 20_000, 2, 1, tmp_path / "a") # position 3.2 of 60,000 draws
    with pytest.raises(SystemExit, match="--tail 107 keeps too few draws"):
        C.reading(D, EMPTY, exp, 2_000_000, 20_000, 107, 1, tmp_path / "a") # position 106.8
    assert not (tmp_path / "a").exists()
    assert all(C.in_tails(b, 4096, C.PCT) for b in (2_000_000, 1_000_000, 20_000)) and C.in_tails(2_000_000, 108, C.PCT) and not C.in_tails(2_000_000, 107, C.PCT)
    assert C.in_tails(128, 64, (50.0,)) and not C.in_tails(129, 64, (50.0,)) and C.in_tails(1000, 64, (6.3, 93.7)) and not C.in_tails(1000, 64, (6.31,))


def test_the_stored_p0_and_drain_flags_decide(base, no_nulls, tmp_path):
    """read_cf computes P0 from the arms; the chunked reading takes the stored flag, and the stored drain flag."""
    D, exp = base
    fail, void = EMPTY | {"p0": {"pass": False}}, EMPTY | {"drain": {"v3w": {"fail": True}}}
    C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path / "a")
    st = C.load(tmp_path / "a" / f"reading_b4000_c2000_t{TAIL}.pkl")
    outcome = lambda stored: C.build(D, stored, st["S1"], st["S2"], 4000, True)["decision"]["outcome"]
    assert I.read_cf(D, fail, I.Var(bonf=234, b=4000), allow_missing=True)["p0_pass"] is True # the arms pass P0
    assert outcome(fail) == "P0 FAILS" and outcome(void) == "VOID" and outcome(EMPTY) not in ("P0 FAILS", "VOID")
    res = C.reading(D, void, step0(D, void), 4000, 2000, TAIL, 1, tmp_path / "b")
    assert res["verdict"]["outcome"] == "at the corrected level, post hoc: VOID" and res["reading"] == {"reading": "Differs", "outcome": res["verdict"]["outcome"]}
    assert res["numbers"]["tests"] == 0 and res["tests"] and all(t["read"] is None for t in res["tests"].values())
    D0 = D | {"nc": D["nc"] | {"all_delay": D["nc"]["all_delay"] - 300.0}} # no rule beats no control by 10 % here
    assert I.read_cf(D0, EMPTY, I.Var(bonf=234, b=4000), allow_missing=True)["verdict"]["outcome"] == "P0 FAILS"
    res = C.reading(D0, fail, step0(D0, fail), 4000, 2000, TAIL, 1, tmp_path / "c")
    assert res["verdict"]["outcome"] == "at the corrected level, post hoc: P0 FAILS" and res["reading"]["reading"] == "Differs"
    st = C.load(tmp_path / "c" / f"reading_b4000_c2000_t{TAIL}.pkl")
    assert C.build(D0, EMPTY, st["S1"], st["S2"], 4000, True)["decision"]["outcome"] != "P0 FAILS" # the stored flag passes: it is the one read


def test_a_chord_that_ends_at_a_trade_point_is_listed_and_is_no_test(no_nulls, tmp_path):
    D = arms(seed=0, extra={"q": (80, 100, 30.0, 150.0), "r": (30, 90, 30.0, 5.0)}) # q slow and noisy, r slower and outside the competitors
    ref = I.read_cf(D, EMPTY, I.Var(bonf=234, b=6000), allow_missing=True)
    ends = [f"chord {c['q']}~{c['r']}" for c in ref["chords"] if c.get("trade_end")]
    assert ends == ["chord q~r"] and "r" not in ref["competitors"] and sum("end" in c for c in ref["chords"]) > 1
    res = C.reading(D, EMPTY, step0(D), 6000, 2000, TAIL, 1, tmp_path)
    assert res["chords_at_a_trade_end"] == ends and not set(ends) & set(res["tests"])
    assert list(res["tests"]) == list(ref["decision"]["reads"]) and {k: t["read"] for k, t in res["tests"].items()} == ref["decision"]["reads"]
    assert res["numbers"]["chords"] == ref["numbers"]["chords"] == len(ref["chords"]) - 1
    assert res["nulls"]["checks"] == 2 * len(ref["competitors"]) + len(ref["chords"]) and "chord q~r" in res["nulls"]["computed_seeds"] # its null is still run
    assert {k: [t["lo"], t["hi"]] for k, t in res["tests"].items()} == C.reference(ref)["bounds"]


def test_step_0_and_step_0b_stop_the_run(base, no_nulls, tmp_path, monkeypatch):
    D, exp = base
    with pytest.raises(SystemExit, match="step 0: not reproduced"):
        C.reading(D, EMPTY, exp | {"smallest_upper_bound": exp["smallest_upper_bound"] + 1e-9}, 4000, 2000, TAIL, 1, tmp_path / "a")
    with pytest.raises(SystemExit, match="step 0: not reproduced"):
        C.reading(D, EMPTY, exp | {"tests": exp["tests"] + 1}, 4000, 2000, TAIL, 1, tmp_path / "a")
    assert not list((tmp_path / "a").glob("*.pkl"))
    real = C.chord_draws_cf
    monkeypatch.setattr(C, "chord_draws_cf", lambda *a: (lambda x: (x[0], x[1] + 1e-9, *x[2:]))(real(*a)))
    with pytest.raises(SystemExit, match="step 0b: chunk 0 does not give step 0's reading"):
        C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path / "b")
    monkeypatch.setattr(C, "chord_draws_cf", real)
    with pytest.raises(SystemExit, match="multiple"):
        C.reading(D, EMPTY, exp, 5000, 2000, TAIL, 1, tmp_path / "c")


def test_step_0b_names_what_differs():
    t = {"lo": 1.0, "hi": 9.0}
    x = {"competitors": ["a"], "pairs": [("a", "b")], "decision": {"reads": {"competitor a": "BEATEN", "chord a~b": "BEATEN"}}, "tests": {"competitor a": t, "chord a~b": dict(t)},
         "chords": [{"q": "a", "r": "b"}]}
    ref = {"competitors": ["a"], "pairs": [("a", "b")], "names": ["competitor a", "chord a~b"], "bounds": {"competitor a": [1.0, 9.0], "chord a~b": [1.0, 9.0]},
           "numbers": {"tests": 2, "smallest_lower_bound": 1.0, "smallest_upper_bound": 9.0}}
    assert C.step0b(x, ref) == []
    assert C.step0b(x, ref | {"bounds": ref["bounds"] | {"chord a~b": [1.0, np.nextafter(9.0, 10.0)]}}) == ["chord a~b"]
    assert C.step0b(x, ref | {"pairs": [("b", "a")], "names": ["competitor a", "chord b~a"]}) == ["pairs", "names"]
    assert C.step0b(x, ref | {"numbers": ref["numbers"] | {"smallest_lower_bound": 0.5}}) == ["numbers"]


def test_a_matched_arm_reads_kill_and_a_lower_bound_at_or_below_0_reads_unresolved(no_nulls, tmp_path):
    D = arms(seed=2, extra={"m": (0, -38)}, sd=3.0) # close-following within 5 % of the learners', at their delay
    res = C.reading(D, EMPTY, step0(D), 4000, 2000, TAIL, 1, tmp_path / "kill")
    r = res["reading"]
    assert res["verdict"]["outcome"] == "at the corrected level, post hoc: KILL" == r["outcome"] and r["reading"] == "Differs"
    assert "competitor m" in r["matched"] and res["numbers"]["matched"] == list(r["matched"]) and res["tests"]["competitor m"]["read"] == "MATCHED"
    m = r["matched"]["competitor m"]
    assert m["hi"] < 5.0 and m["draws_lt_5"] == 4000 and set(m) == {"lo", "hi", "draws_lt_5"} and res["numbers"]["tests_with_upper_bound_under_5"] >= 1
    D = arms(seed=2, extra={"u": (0, -30, 150.0)}) # a wide interval around a small edge
    res = C.reading(D, EMPTY, step0(D), 4000, 2000, TAIL, 1, tmp_path / "open")
    t = res["tests"]["competitor u"]
    assert t["lo"] <= 0 and t["hi"] >= 5 and t["read"] == "UNRESOLVED" and 0 < t["draws_le_0"] < 4000
    assert res["verdict"]["outcome"] == "at the corrected level, post hoc: UNRESOLVED" and res["reading"]["reading"] == "Differs"
    assert res["reading"]["not_beaten"]["competitor u"] == "UNRESOLVED" and res["lower_bounds_at_or_below_0"]["competitor u"] == t["lo"]
    assert res["registered"] == "The registered outcome at 97.5 % stays PASS. No new verdict."


def test_the_sentences_of_the_corrected_reading(base, no_nulls, tmp_path):
    D, exp = base
    res = C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path)
    n = res["numbers"]["tests"]
    assert res["sentences"] == [f"Divisor 234 on {n} tests: union bound {n}/234 x 1.25 %.",
                                "The corrected level is required only for KILL's upper bounds; a lower bound at or below 0 at this level is printed as such and is not a reading of PASS.",
                                "More resamples reduce Monte Carlo error only."]
    assert res["union_bound_pct"] == n / 234 * 1.25 and res["verdict"]["outcome"].startswith("at the corrected level, post hoc: ")
    assert res["said_before"] == "Said before the numbers: this reading cannot give KILL from a registered test; it adds the size of the two smallest bounds, with their half-run values."
    assert res["verdict"]["braking_shown_stored"] is False and isinstance(res["verdict"]["braking_shown"], bool)
    holds = res["reading"]["reading"] == "The stored reading holds"
    assert holds == (res["verdict"]["outcome"].endswith(": PASS") and all(t["lo"] > 0 and t["null_ok"] for t in res["tests"].values()))


def test_braking_is_printed_and_is_not_part_of_the_reading(tmp_path, monkeypatch):
    """A failed braking null turns braking_shown off and leaves the outcome and the reading as they are."""
    D = arms(seed=5, sd=3.0)
    for a in ("p333", "a", "b", "c", "nc"):
        D[a]["b45_step"] = D[a]["b45_step"] + 30.0 # the learners brake less than every rule
    exp = step0(D)
    monkeypatch.setattr(I, "null_check_cf", passing)
    ok = C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path / "a")
    monkeypatch.setattr(I, "null_check_cf", lambda a: passing(a) | {"ok": not a[0].startswith("brake ")})
    bad = C.reading(D, EMPTY, exp, 4000, 2000, TAIL, 1, tmp_path / "b")
    assert ok["verdict"]["braking_shown"] is True and bad["verdict"]["braking_shown"] is False
    assert ok["reading"] == bad["reading"] and ok["verdict"]["outcome"] == bad["verdict"]["outcome"] and ok["tests"] == bad["tests"]
    assert bad["nulls"]["failed"] == sorted(f"brake {a}" for a in ("p333", "a", "b", "c")) and ok["nulls"]["failed"] == []


def test_added_dropped_and_reversed_tests():
    ref = ["competitor a", "competitor b", "chord a~b", "chord c~d", "chord e~f"]
    now = ["competitor a", "competitor g", "chord b~a", "chord c~d", "chord e~h"]
    assert C.changes(now, ref) == {"tests_added": ["chord e~h", "competitor g"], "tests_dropped": ["chord e~f", "competitor b"], "tests_reversed": ["chord b~a"]}
    assert C.changes(ref, ref) == {"tests_added": [], "tests_dropped": [], "tests_reversed": []}


def test_nulls_keep_a_stored_result_and_compute_the_rest(base, tmp_path, monkeypatch):
    D, _ = base
    first = I.read_cf(D, EMPTY, I.Var(bonf=234), allow_missing=True)
    comp, chords = first["competitors"], [(c["q"], c["r"]) for c in first["chords"]]
    assert len(chords) >= 3
    stored = EMPTY | {"nulls": {f"{t} {a}": {"ok": True, "rate": 0.0} for a in comp for t in ("E", "brake")} | {"E zz": {"ok": False, "rate": 0.5}},
                      "chords": [{"q": q, "r": r, "null": {"ok": True}} for q, r in chords[:1]] + [{"q": "zz", "r": "yy", "null": {"ok": False}}]}
    exp = step0(D, stored)
    seeds = {f"chord {q}~{r}": 20261200 + 2 * i for i, (q, r) in enumerate(chords) if i > 0}
    seen = []
    monkeypatch.setattr(I, "null_check_cf", lambda a: seen.append(a) or passing(a) | {"rate": 0.01 + 0.001 * len(a[0])})
    en = {"computed_seeds": seeds, "computed_max_rate": max(0.01 + 0.001 * len(k) for k in seeds), "tests": 0, "computed": len(seeds)}
    res = C.reading(D, stored, exp, 20_000, 20_000, TAIL, 1, tmp_path / "a", expect_nulls=en) # one chunk: the list is step 0's
    assert all(a[3] is False and a[4] == 1000 == I.NULL_B and a[2] == seeds[a[0]] and len(a[1]) == 5 for a in seen) # registered: per learner, 1,000 resamples
    assert sorted(a[0] for a in seen) == sorted(seeds) and res["nulls"] == {"checks": 2 * len(comp) + len(chords), "kept": 2 * len(comp) + 1, "computed": len(chords) - 1,
                                                              "largest_computed_rate": en["computed_max_rate"], "computed_seeds": seeds, "failed": []}
    assert res["stored"]["nulls"] == {"computed_max_rate": en["computed_max_rate"], "tests": 0, "computed": len(seeds)}
    assert res["tests_added"] == res["tests_dropped"] == res["tests_reversed"] == [] and "first_half" not in text(res)
    for wrong in (en | {"computed_max_rate": 0.5}, en | {"computed_seeds": {k: v + 2 for k, v in seeds.items()}}):
        with pytest.raises(SystemExit, match="computed nulls are not the stored variant's"):
            C.reading(D, stored, exp, 20_000, 20_000, TAIL, 1, tmp_path / "a", expect_nulls=wrong)
    name = sorted(seeds)[0]
    monkeypatch.setattr(I, "null_check_cf", lambda a: passing(a) | {"ok": a[0] != name})
    res = C.reading(D, stored, exp, 20_000, 20_000, TAIL, 1, tmp_path / "b")
    assert res["nulls"]["failed"] == [name] and res["tests"][name]["null_ok"] is False and res["tests"][name]["read"] == "UNRESOLVED"
    assert res["verdict"]["outcome"].endswith(": UNRESOLVED") and res["reading"]["reading"] == "Differs" and name in res["reading"]["not_beaten"]


# b2: the nulls of the checks left at 1,000 resamples

def few_swaps(monkeypatch, n: int = 30) -> None:
    """The registered null with n swaps for 2,000 and 2n for the re-estimate's 20,000."""
    real = I.null_rate_cf
    monkeypatch.setattr(I, "null_rate_cf", lambda Dl, seed, per_seed, swaps=I.NULL_SWAPS, nb=I.NULL_B, pct=I.L975: real(Dl, seed, per_seed, n if swaps == I.NULL_SWAPS else 2 * n, nb, pct))


@pytest.fixture(scope="module")
def screen():
    """Constructed arms with a stored screen that names every registered test, as read_cf needs."""
    D = arms(seed=7)
    ref = I.read_cf(D, EMPTY, nulls={}, keep_d=True, allow_missing=True)
    stored = EMPTY | {"nulls": {f"{t} {a}": {"ok": True, "rate": 0.0} for a in ref["competitors"] for t in ("E", "brake")},
                      "chords": [{"q": c["q"], "r": c["r"], "null": {"ok": True}} for c in ref["chords"]]}
    assert len(ref["chords"]) >= 3
    return D, stored, ref


def stored_cf(D: dict, ref: dict, keep: int = 1) -> dict:
    """The two blocks of infer_cf.json that b2 reads: the 1,000-resample rates of every check, and the checks already at 20,000."""
    jobs = {ps: I.cf_null_jobs(D, ref, ps) for ps in (False, True)}
    rates = {a[0]: [I.null_check_cf(a)["rate"], I.null_check_cf(b)["rate"]] for a, b in zip(jobs[False], jobs[True])}
    done = [k for k in rates if not k.startswith("chord ")] + [k for k in rates if k.startswith("chord ")][:keep]
    return {"C1_null": {"rates": rates}, "C5_null_resamples_20000": {"rates": {k: {} for k in done}, "max_per_learner_20000": 0.5, "max_per_seed_20000": 0.0, "failed": ["E zz per seed"]}}


def test_nulls201_jobs_seeds_and_the_1000_resample_rates(screen, tmp_path, monkeypatch):
    D, stored, ref = screen
    few_swaps(monkeypatch)
    monkeypatch.setattr(I, "BAR975", 1.0)
    cf = stored_cf(D, ref)
    chords = [f"chord {c['q']}~{c['r']}" for c in ref["chords"]]
    res = C.nulls201(D, stored, cf, 150, 1, tmp_path / "a", checks=len(chords) - 1)
    assert res["checks"] == len(chords) - 1 == len(res["rates"]) and list(res["rates"]) == sorted(chords[1:]) and res["reproduced_at_1000"] == 2 * res["checks"]
    lines = [json.loads(x) for x in job_file(tmp_path / "a").read_text().splitlines()]
    assert len(lines) == 4 * res["checks"] and {(x["nb"], x["per_seed"]) for x in lines} == {(1000, False), (1000, True), (150, False), (150, True)}
    assert all(x["seed"] == 20261200 + 2 * chords.index(x["name"]) and x["swaps"] == 2000 for x in lines)
    dl = {f"chord {c['q']}~{c['r']}": c["_D"] for c in ref["chords"]}
    for x in lines[::3]:
        assert x == I.null_check_cf((x["name"], dl[x["name"]], x["seed"], x["per_seed"], x["nb"]))
    for k, r in res["rates"].items():
        got = {(x["per_seed"], x["nb"]): x["rate"] for x in lines if x["name"] == k}
        assert r == {"per_learner_1000": cf["C1_null"]["rates"][k][0], "per_seed_1000": cf["C1_null"]["rates"][k][1], "per_learner_150": got[(False, 150)],
                     "per_seed_150": got[(True, 150)], "ok_per_learner_150": True, "ok_per_seed_150": True}
        assert got[(False, 1000)] == r["per_learner_1000"] and got[(True, 1000)] == r["per_seed_1000"]
    assert res["max_per_seed_150"] == max(r["per_seed_150"] for r in res["rates"].values()) and res["max_per_learner_150"] == max(r["per_learner_150"] for r in res["rates"].values())
    assert res["mean_shift_per_seed"] == pytest.approx(np.mean([r["per_seed_150"] - r["per_seed_1000"] for r in res["rates"].values()]))
    assert res["mean_shift_per_learner"] == pytest.approx(np.mean([r["per_learner_150"] - r["per_learner_1000"] for r in res["rates"].values()]))
    assert res["mean_shift_per_learner"] != res["mean_shift_per_seed"]
    assert res["said_before"] == ("Said before the numbers: the reading is expected to hold (a failure needs a rise of at least 0.003 where the stored 47 rose by at "
                                  "most 0.0013); it adds the largest null rate and the mean shift.")
    assert res["reading"] == {"reading": "The stored reading holds"} and res["failed"] == [] and "all_" not in text(res) and res["label"] == I.LABEL
    assert text(C.nulls201(D, stored, cf, 150, 2, tmp_path / "b", checks=len(chords) - 1)) == text(res)
    moved = {k: list(v) for k, v in cf["C1_null"]["rates"].items()}
    moved[chords[1]][1] += 0.00025
    with pytest.raises(SystemExit, match="no number"):
        C.nulls201(D, stored, cf | {"C1_null": {"rates": moved}}, 150, 1, tmp_path / "c", checks=len(chords) - 1)
    f = job_file(tmp_path / "b")
    kept = f.read_text().splitlines()
    i = next(i for i, x in enumerate(kept) if json.loads(x)["nb"] == 1000)
    f.write_text("\n".join([*kept[:i], json.dumps(json.loads(kept[i]) | {"rate": json.loads(kept[i])["rate"] + 0.00025}), *kept[i + 1:]]) + "\n")
    with pytest.raises(SystemExit, match="no number"): # a line read back is checked like a fresh one
        C.nulls201(D, stored, cf, 150, 1, tmp_path / "b", checks=len(chords) - 1)
    order = dict(reversed(list(cf["C1_null"]["rates"].items())))
    with pytest.raises(SystemExit, match="registered order"):
        C.nulls201(D, stored, cf | {"C1_null": {"rates": order}}, 150, 1, tmp_path / "d", checks=len(chords) - 1)
    with pytest.raises(SystemExit, match="expected 201"):
        C.nulls201(D, stored, cf, 150, 1, tmp_path / "d")
    with pytest.raises(SystemExit, match="all of them chords"):
        C.nulls201(D, stored, stored_cf(D, ref) | {"C5_null_resamples_20000": {"rates": {}}}, 150, 1, tmp_path / "d", checks=len(cf["C1_null"]["rates"]))


def test_nulls201_does_not_continue_a_file_of_other_inputs(screen, tmp_path, monkeypatch):
    """The job file is named by what changes a result: other arms, counts, bar or stored rates start a new file and run every job."""
    D, stored, ref = screen
    few_swaps(monkeypatch)
    monkeypatch.setattr(I, "BAR975", 1.0)
    cf = stored_cf(D, ref)
    n = len(ref["chords"]) - 1
    real, ran = I.null_check_cf, []
    monkeypatch.setattr(I, "null_check_cf", lambda a: ran.append((a[0], a[3], a[4])) or real(a))
    C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)
    first = job_file(tmp_path)
    assert len(ran) == 4 * n
    other = D | {"p333": D["p333"] | {"events_ge45": D["p333"]["events_ge45"] + 1.0}} # a value no null reads: the stored rates still hold
    ran.clear()
    C.nulls201(other, stored, cf, 150, 1, tmp_path, checks=n)
    files = sorted(tmp_path.glob("nulls201_nb150_*.jsonl"))
    assert len(ran) == 4 * n and len(files) == 2 and first in files and len(sorted(tmp_path.glob("nulls201_nb150_*.log"))) == 2
    ran.clear()
    monkeypatch.setattr(I, "BAR975", 0.9)
    C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)
    assert len(ran) == 4 * n and len(sorted(tmp_path.glob("nulls201_nb150_*.jsonl"))) == 3
    ran.clear()
    C.nulls201(D, stored, cf, 151, 1, tmp_path, checks=n)
    assert len(ran) == 4 * n and len(sorted(tmp_path.glob("nulls201_nb151_*.jsonl"))) == 1
    monkeypatch.setattr(I, "BAR975", 1.0)
    ran.clear()
    C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)
    assert ran == [] # the first file is its own again
    lines = first.read_text().splitlines()
    first.write_text("\n".join([json.dumps(json.loads(lines[0]) | {"swaps": 500}), *lines[1:]]) + "\n")
    with pytest.raises(SystemExit, match="500 swaps in the job file, 2000 registered"):
        C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)
    first.write_text("\n".join([json.dumps(json.loads(lines[0]) | {"name": "chord zz~yy"}), *lines[1:]]) + "\n")
    with pytest.raises(SystemExit, match="not a job of this run"):
        C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)


def test_nulls201_continues_from_its_job_file(screen, tmp_path, monkeypatch):
    D, stored, ref = screen
    few_swaps(monkeypatch)
    monkeypatch.setattr(I, "BAR975", 1.0)
    cf = stored_cf(D, ref)
    n = len(ref["chords"]) - 1
    whole = text(C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n))
    f = job_file(tmp_path)
    lines = f.read_text().splitlines()
    real, ran = I.null_check_cf, []
    monkeypatch.setattr(I, "null_check_cf", lambda a: ran.append((a[0], a[3], a[4])) or real(a))
    f.write_text("\n".join(lines[:len(lines) // 2]) + "\n" + lines[len(lines) // 2][:25])
    assert text(C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)) == whole
    assert len(ran) == len(lines) - len(lines) // 2 and len(set(ran)) == len(ran) and sorted(f.read_text().splitlines()) == sorted(lines)
    ran.clear()
    assert text(C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)) == whole and ran == []
    f.write_text("\n".join(lines[:-1]) + "\n" + lines[-1]) # the last line is whole and lacks only its line end
    assert text(C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)) == whole and ran == [] and f.read_text().endswith("\n")
    f.write_text("\n".join([lines[0], lines[1][:25], *lines[2:]]) + "\n")
    with pytest.raises(SystemExit, match="line 2 does not parse and is not the last"):
        C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)
    bad = json.loads(lines[0]) | {"seed": 1}
    f.write_text(json.dumps(bad) + "\n")
    with pytest.raises(SystemExit, match="by the registered rule"):
        C.nulls201(D, stored, cf, 150, 1, tmp_path, checks=n)


def test_nulls201_names_a_failed_check_and_reads_all_checks_at_20000(screen, tmp_path, monkeypatch):
    D, stored, ref = screen
    few_swaps(monkeypatch, 12)
    monkeypatch.setattr(I, "BAR975", 1.0)
    cf = stored_cf(D, ref, keep=len(ref["chords"]) - 1)
    name = f"chord {ref['chords'][-1]['q']}~{ref['chords'][-1]['r']}"
    res = C.nulls201(D, stored, cf, 20_000, 1, tmp_path / "a", checks=1)
    assert list(res["rates"]) == [name] and set(res["rates"][name]) == {"per_learner_1000", "per_seed_1000", "per_learner_20000", "per_seed_20000", "ok_per_learner_20000", "ok_per_seed_20000"}
    assert res["reading"] == {"reading": "The stored reading holds"}
    assert res[f"all_{len(cf['C1_null']['rates'])}"] == {"max_per_learner_20000": 0.5, "max_per_seed_20000": res["max_per_seed_20000"], "failed": ["E zz per seed"]}
    monkeypatch.setattr(I, "BAR975", -1.0)
    res = C.nulls201(D, stored, cf, 20_000, 1, tmp_path / "b", checks=1)
    r = res["rates"][name]
    assert res["failed"] == [f"{name} per learner", f"{name} per seed"] and not r["ok_per_learner_20000"] and not r["ok_per_seed_20000"]
    assert {"re_rate_per_learner_20000", "re_rate_per_seed_20000"} <= set(r)
    assert res["reading"] == {"reading": "Differs", "failed": {name: {k: v for k, v in r.items() if k.endswith("_20000")}},
                              "consequence": "Under that null its test reads UNRESOLVED and CF's outcome under that variant reads UNRESOLVED. The registered outcome stays PASS."}
    assert res[f"all_{len(cf['C1_null']['rates'])}"]["failed"] == sorted(["E zz per seed", *res["failed"]])


# the stored results and rows

def test_the_step_0_numbers_and_the_201_checks_are_the_stored_ones():
    cf = json.loads((RESULTS / "infer_cf.json").read_text())
    assert C.STEP0 == {k: cf["sensitivity"]["variants"][C.VARIANT]["numbers"][k] for k in C.STEP0}
    rates, big = cf["C1_null"]["rates"], cf["C5_null_resamples_20000"]
    left = [k for k in rates if k not in big["rates"]]
    assert (len(rates), len(big["rates"]), len(left)) == (248, 47, 201) and all(k.startswith("chord ") for k in left) and big["not_recomputed"] == 201
    en = json.loads((RESULTS / "infer_cf_nulls.json").read_text())["variants"][C.VARIANT]
    assert (en["tests"], en["computed"], len(en["computed_seeds"]), en["computed_max_rate"]) == (275, 42, 42, 0.01525)


@need(I.CF_DIR / "cf_screen" / "s6_rows.jsonl")
def test_chunk_0_gives_read_cf_bounds_on_the_stored_rows():
    """Chunk 0 of the stream is the registered 20,000 resamples: the competitors' bounds and three chords equal read_cf's own pieces
    at the corrected level bit for bit, and the copied chord body gives chord_cf's summary."""
    D = I.load_cf()
    n = len(D["_seeds"])
    bt, reg = C.BootAt(n, I.B6, I.SEED6, C.stream_states(n, I.B6, 1, I.SEED6)[0]), I.boot(n, I.B6, I.SEED6)
    S1 = {}
    for a in sorted(k for k in D if k not in I.V3W and k != "_seeds"):
        for name, key in C.SERIES:
            pt, dr = I.moe(I.learner_d(D, a, key), bt)
            S1[(a, name)] = {"pt": pt, "t": C.Tails(4096, 2)}
            S1[(a, name)]["t"].add(dr, 0)
    R = C.readings(S1, I.B6, False)
    comp, pairs = C.select(R)
    cf = json.loads((RESULTS / "infer_cf.json").read_text())["sensitivity"]["variants"][C.VARIANT]["numbers"]
    assert len(R) == 26 and len(comp) == cf["competitors"] == 14 and len(pairs) >= cf["chords"] == 247
    for a in comp:
        e = I.reading_c(D, a, "ttc_net", reg, I.REG, C.PCT)
        assert (R[a]["E"]["pt"], R[a]["E"]["lo"], R[a]["E"]["hi"]) == (e["pt"], e["lo"], e["hi"]) and R[a]["E"]["se"] == pytest.approx(e["se"], rel=1e-9)
    for q, r in (pairs[0], pairs[len(pairs) // 2], pairs[-1]):
        pt, b, wb, w0, Dl = C.chord_draws_cf(D, q, r, bt)
        ref = I.chord_cf(D, q, r, reg, I.REG, C.PCT)
        assert I.summary_c(pt, b, C.PCT) | {"q": q, "r": r, "w": w0, "w_ci": I.ci(wb, C.PCT)} == {k: x for k, x in ref.items() if k != "_D"}
        assert all(np.array_equal(x, y) for x, y in zip(Dl, ref["_D"]))
        t = C.Tails(4096, 2)
        t.add(b, 0)
        assert C.tail_percentile(t, I.B6, C.PCT) == (ref["lo"], ref["hi"])
