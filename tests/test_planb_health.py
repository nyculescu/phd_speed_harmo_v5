"""The fields rows gained in the audit (`health`, evaluate.WIDE_BRAKE, the pack's new counts) in Plan B and in the studies that
reuse its code: wave 1's hand-offs 40-42.
- A comparison counts each such field only when both rows carry it, so a fresh row still compares with a row stored before it.
- A run_one caller outside evaluate.matrix refuses a row with a fatal health code.
No simulation: run_one is replaced by fakes, in this process or in a fake code tree."""
import json
import sys
from pathlib import Path

import pytest

from v5b2.freeway import measures
from v5b2.freeway.evaluate import WIDE_BRAKE

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "analysis/planb", ROOT / "analysis/v505"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import pr24 # noqa: E402
import read_m2 # noqa: E402
import run_rows # noqa: E402
import s1 # noqa: E402
import v5 # noqa: E402

HEALTH = {"status": "PASS", "codes": {}, "fatal": [], "first_fail": [], "stuck_max": 0}
SICK = {"status": "FAIL", "codes": {"H-R1": ["FAIL", 1]}, "fatal": ["H-R1"], "first_fail": [["H-R1", 600.0, "vehicles lost"]], "stuck_max": 0}


def stored(**kw) -> dict:
    """A row as Plan B stored it, before rows carried health."""
    return {"name": "S|p333", "q": 5300.0, "seed": 7_480_000, "all_delay": 2.0e5, "ttc_net": 900.0, "cfg": {"ctrl": {}}, "m_st_file": "a.npz"} | kw


def fresh(**kw) -> dict:
    """The same run as today's run_one writes it: the WIDE_BRAKE counts and evaluate.with_health's `health` added."""
    return stored(m_st_file="b.npz", health=dict(HEALTH)) | dict.fromkeys(WIDE_BRAKE, 0.0) | kw


# A few pack fields of a stored S6 row, and the fields the pack gained in the audit (measures.cap_keys and Measure.finish).
PACK_OLD = {f"m_events_{c}": 3 for c in measures.CLASSES}
PACK_NEW = dict.fromkeys([*measures.cap_keys(), *(f"m_{k}_{c}" for c in measures.CLASSES for k in ("split1", "jerk", "jerk_n"))], 0)


COMPARE = {"s1.diff": s1.diff, "pr24.row_differs": pr24.row_differs, "v5.same_row": lambda a, b: v5.same_row(a, b)}


@pytest.mark.parametrize("name", COMPARE)
def test_a_fresh_row_compares_with_a_row_stored_before_the_field(name):
    """Hand-offs 40 (s1 C1b) and 41 (pr24, v5): the new fields alone do not make two rows differ."""
    f = COMPARE[name]
    assert f(stored(), fresh()) == [] and f(fresh(), stored()) == []
    assert f(stored(**PACK_OLD), fresh(**PACK_OLD, **PACK_NEW)) == [] # pack on
    assert f(stored(), fresh(all_delay=2.5e5)) == ["all_delay"] # a traffic difference is still found


@pytest.mark.parametrize("name", COMPARE)
def test_health_still_counts_when_both_rows_carry_it(name):
    """Twin and replay rows of one code keep comparing it (control: passes on the code before this change too)."""
    f = COMPARE[name]
    assert f(fresh(), fresh()) == []
    assert f(fresh(), fresh(health=dict(HEALTH, stuck_max=3))) == ["health"]


@pytest.mark.parametrize("name", COMPARE)
def test_the_rule_is_per_field(name):
    """Repair 2: a new field still counts between rows that both carry it, and any other key one row lacks still counts (control)."""
    f = COMPARE[name]
    assert f(fresh(), fresh(b445=3.0)) == ["b445"]
    assert f(fresh(**PACK_NEW), fresh(**PACK_NEW | {"m_jerk_car": 1.0})) == ["m_jerk_car"]
    assert f(fresh(), {k: v for k, v in fresh().items() if k != "ttc_net"}) == ["ttc_net"]


def test_the_three_comparisons_agree_on_the_field():
    pairs = [
        (stored(), fresh()),
        (fresh(), fresh(health=dict(HEALTH, stuck_max=1))),
        (stored(), stored(ttc_net=1.0)),
        (fresh(), fresh()),
        (stored(**PACK_OLD), fresh(**PACK_OLD, **PACK_NEW)),
        (fresh(), fresh(b455_step=2.0)),
        (stored(), fresh(b445=1.0)),
    ]
    for a, b in pairs:
        assert len({tuple(f(a, b)) for f in COMPARE.values()}) == 1, (a, b)


def test_m2_identity_replays_a_stored_s6_row_with_todays_rows():
    """read_m2.ident replays stored S6 rows (pack on, none of the new fields) with today's code: equal traffic values read as
    identical, for a rule arm and a learner arm."""
    names, seeds = [("S", "p333"), ("S", "w0u250")], [7_480_000]
    T = {n: {7_480_000: fresh(**PACK_OLD, **PACK_NEW, ctrl_sha256="x", files={}, commit="new")} for n in names}
    S6 = {n: {7_480_000: stored(**PACK_OLD, ctrl_sha256="x", files={}, commit="old")} for n in names}
    assert read_m2.ident(T, S6, names, seeds) == {"rule_diff": {}, "learner_diff": {}, "missing": [], "action": "go"}
    T[("S", "w0u250")][7_480_000]["m_events_car"] = 4
    assert read_m2.ident(T, S6, names, seeds)["learner_diff"] == {"S|w0u250 7480000": ["m_events_car"]}
    T[("S", "p333")][7_480_000]["all_delay"] = 1.0
    assert read_m2.ident(T, S6, names, seeds)["rule_diff"] == {"S|p333 7480000": ["all_delay"]}


def test_a_traced_run_with_a_fatal_health_code_stops_the_trace(monkeypatch):
    """Hand-off 42, pr24.traced_one: the worker function, with run_one replaced in this process."""
    from v5b2.freeway import evaluate
    monkeypatch.setattr(pr24, "install", lambda: None)
    monkeypatch.setattr(pr24, "_REC", {"sec": [], "brk": []})
    monkeypatch.setattr(pr24, "recount", lambda rec: {})
    monkeypatch.setattr(pr24, "sample", lambda rec: {})
    a = ("S|p333", {}, 5300.0, 7_480_000, "/rd")
    monkeypatch.setattr(evaluate, "run_one", lambda a: fresh())
    assert pr24.traced_one(a)[0]["health"]["fatal"] == []
    monkeypatch.setattr(evaluate, "run_one", lambda a: fresh(health=SICK))
    with pytest.raises(RuntimeError, match=r"S\|p333 7480000: fatal health codes \['H-R1'\]"):
        pr24.traced_one(a)


FAKE_EVALUATE = '''
def run_one(a):
    name, cfg, q, seed, rd = a
    h = {"status": "FAIL", "fatal": ["H-E4"], "first_fail": []} if seed == 2 else {"status": "PASS", "fatal": [], "first_fail": []}
    return {"name": name, "q": q, "seed": seed, "all_delay": 1.0, "health": h}
'''


def test_run_rows_keeps_a_row_with_a_fatal_health_code_apart_and_exits_non_zero(tmp_path):
    """Hand-off 42, run_rows.py:17: the C1b runner on a fake code tree (one worker process per job, as S1 runs it)."""
    code = tmp_path / "code"
    (code / "v5b2/freeway").mkdir(parents=True)
    (code / "v5b2/__init__.py").write_text("")
    (code / "v5b2/freeway/__init__.py").write_text("")
    (code / "v5b2/freeway/evaluate.py").write_text(FAKE_EVALUATE)
    jobs = tmp_path / "jobs.json"
    jobs.write_text(json.dumps([["S|nc", {}, 5300.0, s] for s in (1, 2, 3)]))
    out = tmp_path / "rows.jsonl"
    with pytest.raises(SystemExit, match=r"1 row\(s\) with a fatal health code, first S\|nc 2 \['H-E4'\]"):
        run_rows.main([str(code), str(jobs), str(out), "1"])
    assert sorted(json.loads(x)["seed"] for x in out.read_text().splitlines()) == [1, 3]
    assert [json.loads(x)["seed"] for x in out.with_name("rows.jsonl.health_fail").read_text().splitlines()] == [2]


def test_run_rows_accepts_rows_of_code_from_before_the_field():
    """The base commit of C1b writes no health; its rows pass as before."""
    assert run_rows.fatal({"name": "S|nc", "seed": 1}) == [] and run_rows.fatal({"health": SICK}) == ["H-R1"]
