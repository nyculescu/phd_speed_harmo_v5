"""Plan B's per-cell searches (planb.md §3.3) on a fake plant: checks, incumbent, admission, plateau label, replay, ceiling."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "analysis/planb"))
import cmab  # noqa: E402
import cma2  # noqa: E402

CALLS = []


def fake(jobs, workers):
    """Loss falls with the zones' levels and thresholds; p333 (cav_rule) is the reference. Seed noise is small and fixed."""
    for name, cfg, q, seed, rd in jobs:
        CALLS.append(name)
        ctrl = cfg["ctrl"]
        if "cav_rule" in ctrl:
            lv, th = 3 * 5, 0.0
        else:
            z = ctrl["zone_own_state"]["zones"]
            lv, th = sum(x["level"] for x in z), sum(x["th"] for x in z)
        e = (seed % 7) * 0.1
        yield (name, q, seed), {"q": q, "seed": seed, "ttc_net": 1000.0 - 5.0 * (15 - lv) + e, "all_delay": 200000.0 + 300.0 * (15 - lv) - 10.0 * th + e,
                                "collisions": 0.0, "passed": 3000.0, "teleports": 0.0, "alks_b45_step": 0.0, "alks_full_events": 0.0,
                                "finished_pct": 99.0, "alks_full_moving": 1.0}


def args(tmp, objective="ttc", start="p333"):
    return SimpleNamespace(out=str(tmp), cell="SURGE", objective=objective, start=start, workers=1)


def test_search_checks_incumbent_label_and_replay(tmp_path):
    CALLS.clear()
    cmab.search(args(tmp_path), runner=fake)
    checks = cma2.load(tmp_path / "checks.jsonl")
    assert [c["gen"] for c in checks] == list(range(20, 101, 10))
    assert all(len(c["candidates"]) <= cmab.K_CHECK + 1 for c in checks)
    losses = [c["incumbent"]["check_loss"] for c in checks if c["incumbent"]]
    assert losses == sorted(losses, reverse=True)     # the incumbent only improves
    pick = json.loads((tmp_path / "pick.json").read_text())
    assert pick["label"] in (cmab.LABEL_OK, cmab.LABEL_NOT) and pick["generations"] == 100
    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["cma_seed"] == 20261108 and meta["pop"] == 24 and meta["seeds_per_gen"] == 16
    runs = cma2.load(tmp_path / "runs.jsonl")
    assert {r["seed"] for r in runs} == set(cmab.POOL)
    assert {r["seed"] for r in cma2.load(tmp_path / "check_runs.jsonl")} == set(cmab.CHECK)
    n = len(CALLS)
    assert n == len(runs) + len(cma2.load(tmp_path / "check_runs.jsonl"))
    before = {f: (tmp_path / f).read_bytes() for f in ("evals.jsonl", "checks.jsonl", "pick.json")}
    CALLS.clear()
    cmab.search(args(tmp_path), runner=fake)     # a restart replays everything and runs nothing
    assert CALLS == []
    assert {f: (tmp_path / f).read_bytes() for f in before} == before


def test_ceiling_stops_at_the_next_check(tmp_path):
    (tmp_path / "STOP_CEILING").write_text("")
    cmab.search(args(tmp_path, "delay"), runner=fake)
    pick = json.loads((tmp_path / "pick.json").read_text())
    assert pick["label"] == cmab.LABEL_CEIL and pick["generations"] == 20
    assert json.loads((tmp_path / "meta.json").read_text())["cma_seed"] == 20261118


def test_changed_settings_refuse_to_resume(tmp_path):
    (tmp_path / "STOP_CEILING").write_text("")
    cmab.search(args(tmp_path), runner=fake)
    with pytest.raises(SystemExit):
        cmab.search(args(tmp_path, start={"level": 1, "th": 15, "crowd": 10}), runner=fake)


def row(seed, d, ttc=100.0, coll=0.0, full=0.0):
    return {"q": 5300.0, "seed": seed, "all_delay": d, "ttc_net": ttc, "collisions": coll, "alks_full_moving": full}


def test_delay_objective_and_admission():
    ref = [row(s, 1000.0, coll=1.0, full=10.0) for s in range(5)]
    runs = [row(s, 980.0, coll=1.0 + (s == 0) + (s == 1), full=10.0) for s in range(5)]     # 2 % less delay, 2 extra collisions
    o = cmab.delay_objective(runs, ref, 5.0)
    assert o["delay_pct"] == pytest.approx(-2.0) and o["coll_extra"] == 2 and o["loss"] == pytest.approx(-2.0 + 10.0)
    assert not cmab.admissible("delay", o, runs, ref)     # collisions above p333's + 1
    runs[1]["collisions"] = 1.0
    assert cmab.admissible("delay", o, runs, ref)
    runs[0]["alks_full_moving"] = 10.0 + 6.0     # 56 against 50: above + max(2.5, 5)
    assert not cmab.admissible("delay", o, runs, ref)
    assert cmab.admissible("ttc", {"delay_pct": 2.0}, ref, ref) and not cmab.admissible("ttc", {"delay_pct": 2.01}, ref, ref)


def test_label_rule():
    c = lambda g, loss: {"gen": g, "objective": "ttc", "incumbent": {"check_loss": loss} if loss is not None else None}
    assert cmab.label([c(60, -10.0), c(100, -10.9)]) == cmab.LABEL_OK
    assert cmab.label([c(60, -10.0), c(100, -11.0)]) == cmab.LABEL_NOT     # exactly 1.0 is not below 1.0
    assert cmab.label([c(60, None), c(100, -11.0)]) == cmab.LABEL_NOT
    d = [{"gen": 60, "objective": "delay", "incumbent": {"check_loss": -3.0}}, {"gen": 100, "objective": "delay", "incumbent": {"check_loss": -3.4}}]
    assert cmab.label(d) == cmab.LABEL_OK


def test_start_vectors():
    assert cma2.decode(cmab.start_vector("p333")) == cmab.P333_ZONES
    z = cma2.decode(cmab.start_vector({"level": 1, "th": 15, "crowd": 10}))
    on = {"th": 15.0, "crowd": 10, "level": 1, "free": 3}
    assert z == [{**on, "th": 1.0}] + [on] * 4     # the upstream zone off, as round 2's start (review F10)
    with pytest.raises(SystemExit):
        cmab.start_vector({"pattern": [1, 3, 3]})


def test_start_equals_round_2_encoding():
    r = cmab.OPPONENTS["ctrl"]["os1_15_10"]["own_state"]
    assert np.allclose(cmab.start_vector(dict(r)), cma2.start("os1_15_10"))


def test_start_comes_from_the_repick_record():
    rp = {"own_state_repick": {"SURGE": {"level": 1, "th": 10, "crowd": 0}}}
    assert cmab.start_from(rp, "SURGE", "delay") == "p333"
    assert cmab.start_from(rp, "SURGE", "ttc") == {"level": 1, "th": 10, "crowd": 0}
    with pytest.raises(SystemExit):
        cmab.start_from(rp, "TRUCK", "ttc")     # neither the re-pick nor its fallback
    rp["own_state_fallback"] = {"TRUCK": {"level": 0, "th": 15, "crowd": 10}}
    assert cmab.start_from(rp, "TRUCK", "ttc") == {"level": 0, "th": 15, "crowd": 10}     # V482


def body(fn, src: str | None = None) -> str:
    """A function's statements as an AST dump, without its docstring and its own name."""
    import ast
    import inspect
    import textwrap
    f = ast.parse(textwrap.dedent(src if src is not None else inspect.getsource(fn))).body[0]
    stmts = f.body[1:] if isinstance(f.body[0], ast.Expr) and isinstance(f.body[0].value, ast.Constant) and isinstance(f.body[0].value.value, str) else f.body
    return ast.dump(ast.Module(body=stmts, type_ignores=[])) + ast.dump(f.args)


def test_the_three_copies_of_the_batch_runner_are_identical():
    """F7: run_jobs and run_cfg exist once per closed study (round 2, Plan B's searches, Plan B's batches). The copies stay, so this
    holds them equal: the same statements and arguments, each bound to its own file's slim and run_cfg."""
    import inspect
    import pb
    mods = (cma2, cmab, pb)
    assert len({body(m.run_jobs) for m in mods}) == 1 and len({body(m.run_cfg) for m in mods}) == 1
    for m in mods:
        assert m.run_jobs.__module__ == m.run_cfg.__module__ == m.slim.__module__ == m.__name__ # no copy calls another file's
        assert m.run_jobs.__globals__["run_cfg"] is m.run_cfg and m.run_cfg.__globals__["slim"] is m.slim
    drifted = inspect.getsource(pb.run_jobs).replace("failed.append(j[0])", "failed.append(j)")
    assert drifted != inspect.getsource(pb.run_jobs) and body(None, drifted) != body(cma2.run_jobs) # a one-token change is seen
    assert body(None, inspect.getsource(pb.run_jobs).replace("def run_jobs", "def other")) == body(cma2.run_jobs)


def full_row(**kw) -> dict:
    """A run_one-shaped row with every key the batch and search readers take, and a health field without a fatal code."""
    r = {"name": "S|x", "q": 5300.0, "seed": 7_480_000, "all_delay": 2.0e5, "delay_s": 2.1e5, "ttc_net": 900.0, "collisions": 0, "passed": 3000,
        "teleports": 0.0, "alks_b45_step": 0.4, "alks_full_events": 1.0, "alks_full_moving": 1.0, "finished_pct": 99.0,
        "health": {"status": "PASS", "fatal": [], "first_fail": []}}
    return r | kw


def sick(row: dict) -> dict:
    return row | {"health": {"status": "FAIL", "fatal": ["H-R1"], "first_fail": [["H-R1", 600.0, "vehicles lost"]], "log": "/rd/r_1_7480000.sumo.log"}}


@pytest.mark.parametrize("mod", ["pb", "cmab"])
def test_slim_refuses_a_row_with_a_fatal_health_code(mod):
    """Wave 1, hand-off 42: a batch or search run that bypasses evaluate.matrix must not store an unusable run."""
    import pb
    m = {"pb": pb, "cmab": cmab}[mod]
    m.slim(full_row())
    with pytest.raises(RuntimeError, match=r"HEALTH FAIL S\|x 5300.0 7480000: \['H-R1'\].*r_1_7480000\.sumo\.log"):
        m.slim(sick(full_row()))


@pytest.mark.parametrize("mod", ["pb", "cmab"])
def test_run_cfg_stops_on_a_fatal_health_code(mod, monkeypatch):
    """The worker function itself, with run_one replaced in this process (no simulation)."""
    import pb
    from v5b2.freeway import evaluate
    m = {"pb": pb, "cmab": cmab}[mod]
    monkeypatch.setattr(evaluate, "run_one", lambda a: full_row(name=a[0], seed=a[3]))
    assert m.run_cfg(("S|x", {}, 5300.0, 7_480_001, "/rd"))["seed"] == 7_480_001
    monkeypatch.setattr(evaluate, "run_one", lambda a: sick(full_row(name=a[0], seed=a[3])))
    with pytest.raises(RuntimeError, match="HEALTH FAIL"):
        m.run_cfg(("S|x", {}, 5300.0, 7_480_001, "/rd"))


@pytest.mark.parametrize("mod", ["pb", "cmab"])
def test_slim_reads_by_the_conf3_rule(mod):
    """Wave 1, hand-off 60 (F6): a None or an absent non-counter stops the reading; an absent first-hit counter reads 0; a present
    value reads as the old `float(row.get(k) or 0.0)` did, so every stored configuration gives the same slim row."""
    import pb
    m = {"pb": pb, "cmab": cmab}[mod]
    r = full_row()
    old = {"q": r["q"], "seed": r["seed"], **{k: float(r.get(k) or 0.0) for k in m.KEYS}}
    assert m.slim(r) == old
    with pytest.raises(ValueError, match="all_delay is None"):
        m.slim(r | {"all_delay": None})
    no_delay = {k: v for k, v in r.items() if k != "all_delay"}
    with pytest.raises(ValueError, match="all_delay is absent"):
        m.slim(no_delay)
    no_counter = {k: v for k, v in r.items() if k != "alks_full_moving"}
    assert m.slim(no_counter)["alks_full_moving"] == 0.0
    assert m.slim({k: v for k, v in r.items() if k != "health"}) == old # a row from before rows carried health


def test_the_three_slim_readers_share_one_refusal_and_one_reading_rule():
    """Round 2's searches, Plan B's searches and Plan B's batches refuse an unhealthy row and read its keys by the same two functions."""
    import common1
    import pb
    for m in (cma2, cmab, pb):
        assert m.slim.__globals__["healthy"] is common1.healthy and m.slim.__globals__["val"] is common1.val, m.__name__
