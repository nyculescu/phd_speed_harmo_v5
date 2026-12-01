"""T1116 replay of stored benchmark rows with the measurement pack and the step trace on (pre-run note B1_benchmark_pack.md): the
pick of N scenarios, the allowed additions, pack and trace presence, the first look and its rate. No simulation runs."""
import copy
import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import test_brake_classes as fx
from test_brake_classes import LIMIT, MEASURE, mods, stored # noqa: F401

BASE = fx.BASE
OLD_KEYS = {"picked", "cpu", "fresh", "missing", "exact", "differing", "no_health", "fatal", "codes", "sumo_errors", "stuck_max", "time_to_teleport", "identity_not_zero", "ok"}
SEEDS = range(7_526_000, 7_526_020)
BOTH = {"measure": MEASURE, "trace_over": True}


@pytest.fixture
def rh(mods):
    return mods.rh


def pack(out: Path, first_look: bool = False) -> dict:
    return BOTH | {"st": out / "st", "first_look": first_look}


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    """The 20 lowest seeds under all 15 arms, as a run with both instruments on leaves them."""
    with fx.imported() as m:
        return fx.folder(m, tmp_path_factory.mktemp("small"), SEEDS)


# the pick and the job

def test_the_pick_takes_the_n_lowest_seeds_and_20_by_default(rh):
    rows = [{"name": f"nominal|{s}|{a}", "seed": s, "cfg": {}} for s in reversed(range(7_526_000, 7_526_023)) for a in reversed(rh.bench_arms())]
    assert [r["name"] for r in rh.pick(rows, 23)] == [f"nominal|{s}|{a}" for s in range(7_526_000, 7_526_023) for a in rh.bench_arms()]
    assert rh.pick(rows) == rh.pick(rows, 20) == rh.pick(rows, 23)[:300] and len(rh.pick(rows, 1)) == 15
    with pytest.raises(ValueError, match="23 seeds with a nominal row, 24 needed"):
        rh.pick(rows, 24)
    every = [{"name": f"nominal|{s}|{a}", "seed": s, "cfg": {}} for a in rh.bench_arms() for s in range(7_526_000, 7_526_500)]
    P = rh.pick(every + [{"name": "rain|7526000|nc", "seed": 7_526_000, "cfg": {}}], 500)
    assert len(P) == 7500 and [r["name"] for r in P] == [f"nominal|{s}|{a}" for s in range(7_526_000, 7_526_500) for a in rh.bench_arms()] and P[:300] == rh.pick(every)
    with pytest.raises(ValueError, match="19 seeds with a nominal row, 20 needed"):
        rh.pick([r for r in rows if r["seed"] < 7_526_019])


def test_pick_names_the_shipped_file_by_its_rows(rh, small, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(rh, "models_bad", lambda files: [])
    assert rh.main(["pick", str(tmp_path), "--stored", str(small.src)]) == 0
    assert "stored on: 7526000 b2, " in capsys.readouterr().out and [f.name for f in tmp_path.iterdir()] == ["stored_300.jsonl"]
    assert rh.main(["pick", str(tmp_path), "--stored", str(small.src), "--scenarios", "7"]) == 0
    assert [json.loads(x)["name"] for x in (tmp_path / "stored_105.jsonl").read_text().splitlines()] == [f"nominal|{s}|{a}" for s in range(7_526_000, 7_526_007) for a in rh.bench_arms()]
    assert rh.main(["pick", str(tmp_path / "all"), "--stored", str(small.src), "--scenarios", "20"]) == 0
    assert (tmp_path / "all" / "stored_300.jsonl").read_bytes() == (tmp_path / "stored_300.jsonl").read_bytes() == small.src.read_bytes()
    capsys.readouterr()
    more = tmp_path / "more.jsonl" # 23 scenarios: the seeds' machines are counted, not listed
    fx.write(more, [*small.stored.values(), *({**r, "name": f"nominal|{s}|{r['name'].split('|')[2]}", "seed": s} for s in (7_526_020, 7_526_021, 7_526_022) for r in small.stored.values() if r["seed"] == 7_526_000)])
    assert rh.main(["pick", str(tmp_path / "more"), "--stored", str(more), "--scenarios", "23"]) == 0 and (tmp_path / "more" / "stored_345.jsonl").exists()
    text = capsys.readouterr().out
    assert "345 stored rows: seeds 7526000-7526022" in text and "stored on, scenarios per machine: {'b0': 3, 'b1': 4, 'b2': 4, 'b3': 4, 'b4': 5, 'b5': 2, 'laptop': 1}" in text and "stored on: " not in text


def test_a_job_with_the_pack_carries_both_switches_and_leaves_the_stored_row(rh, small):
    r = small.stored["nominal|7526004|V0c1"]
    before = copy.deepcopy(r)
    name, c, q, seed, rd = rh.job(r, "/out/rd", {"measure": "/out/st", "trace_over": True})
    assert c == r["cfg"] | {"measure": "/out/st", "trace_over": True} and (name, q, seed, rd) == (r["name"], r["q"], r["seed"], "/out/rd")
    c["ctrl"]["env"]["perturb"]["kind"] = "none"
    assert r == before and rh.job(r, "/out/rd") == (r["name"], r["cfg"], r["q"], r["seed"], "/out/rd") # without the pack: the stored job, as before
    for k in ("measure", "trace_over"):
        with pytest.raises(ValueError, match="the stored cfg already holds measure or trace_over"):
            rh.job(r | {"cfg": r["cfg"] | {k: True}}, "/out/rd", BOTH)


# the identity comparison

def test_the_pack_s_additions_pass_only_with_the_pack(rh, small):
    name = "nominal|7526000|V0c0"
    old, new = small.stored[name], small.fresh[name]
    added = [k for k in new if k not in old and k != "health"]
    assert {k for k in added if not k.startswith("m_")} == {"over_trace"} and len(added) > 20 and new["cfg"]["measure"] == MEASURE and new["cfg"]["trace_over"] is True
    assert rh.differences(new, old, BOTH) == []
    assert rh.differences(dict(reversed(list(new.items()))), old, BOTH) == [] and rh.differences(new | {"over_trace": []}, old, BOTH) == []
    d = rh.differences(new, old) # without --pack every addition is a difference, as before
    assert [x[0] for x in d] == ["cfg.measure", *added] and d[0] == ("cfg.measure", "<absent>", MEASURE) and all(x[1] == "<absent>" for x in d)
    plain = copy.deepcopy(old) | {"health": new["health"]}
    assert rh.differences(plain, old) == [] and [x[0] for x in rh.differences(plain, old, BOTH)] == ["cfg.measure", "cfg.trace_over"] # a row made without the pack is not this run's


@pytest.mark.parametrize("change, want", [
    (lambda r: r.update(passed=r["passed"] + 1), "passed"),
    (lambda r: r.update(b451=r["b451"] + 1.0), "b451"),
    (lambda r: r.update(alks_b451_step=r["alks_b451_step"] + 1e-12), "alks_b451_step"),
    (lambda r: r.pop("delay_p95"), "delay_p95"),
    (lambda r: r["cfg"].update(measure="/elsewhere/st"), "cfg.measure"),
    (lambda r: r["cfg"].update(measure=None), "cfg.measure"),
    (lambda r: r["cfg"].pop("measure"), "cfg.measure"),
    (lambda r: r["cfg"].update(trace_over=1), "cfg.trace_over"),
    (lambda r: r["cfg"].update(trace_over=False), "cfg.trace_over"),
    (lambda r: r["cfg"].pop("trace_over"), "cfg.trace_over"),
    (lambda r: r["cfg"].update(split=True), "cfg.split"),
    (lambda r: r["cfg"]["ctrl"].update(st=True), "cfg.ctrl.st"),
    (lambda r: r.update(stuck=3), "stuck"),
    (lambda r: r.update(coll_trace=[]), "coll_trace"),
    (lambda r: r.update(M_x=1), "M_x"),
    (lambda r: r.update(mx_events=1), "mx_events"),
    (lambda r: r.update(m=1), "m"),
    (lambda r: r.update(measure="/machine/out/st"), "measure"),
    (lambda r: r.update(over_trace={"rows": []}), "over_trace"),
    (lambda r: r["over_trace"].append([1.0, "main.1", -4.6]), "over_trace"),
    (lambda r: r["over_trace"].__setitem__(0, r["over_trace"][0] + [0]), "over_trace")])
def test_any_other_change_is_a_difference_and_is_named(rh, small, change, want):
    name = "nominal|7526000|V0c0"
    new = copy.deepcopy(small.fresh[name])
    change(new)
    d = rh.differences(new, small.stored[name], BOTH)
    assert [x[0] for x in d] == [want]
    if want == "cfg.measure":
        assert d[0][1] == f'<the tool set "{MEASURE}">' and d[0][2] == new["cfg"].get("measure", "<absent>")


def test_the_trace_is_present_when_it_is_there_and_not_empty_with_steps_over_the_limit(rh):
    assert rh.trace_absent({"alks_b451_step": 2.0}) == "no over_trace"
    assert rh.trace_absent({"alks_b451_step": 0.1, "over_trace": []}) == "over_trace is empty, alks_b451_step is 0.1"
    assert rh.trace_absent({"alks_b451_step": 0.0, "over_trace": []}) is None and rh.trace_absent({"over_trace": []}) is None
    assert rh.trace_absent({"alks_b451_step": 0.1, "over_trace": [[0]]}) is None


def test_a_replay_with_both_instruments_that_repeats_every_row_passes(mods, small, capsys):
    rh = mods.rh
    P = rh.pick(list(small.stored.values()))
    res = rh.compare(P, small.fresh, "some CPU", pack(small.out))
    text = capsys.readouterr().out
    assert res["ok"] and (res["picked"], res["fresh"], res["exact"], res["side_files"]) == (300, 300, 300, 300) and res["left_out"] == {} == res["no_pack"] == res["no_trace"]
    assert set(res) == OLD_KEYS | {"pack", "pack_rows", "side_files", "no_pack", "no_trace", "left_out"} and res["pack_rows"] == 300 and res["pack"] == BOTH and json.loads(json.dumps(res)) == res
    assert "no key added but health, m_* and cfg.measure, over_trace and cfg.trace_over): 300 of 300" in text
    assert f"pack: 300 of 300 fresh rows name a side file; 300 side files load from {small.out / 'st'}\ntrace: 300 of 300 fresh rows carry it\n" in text
    assert "scenarios left out of the readings (a row differs, is missing, or lacks its pack or trace): 0 []" in text
    assert "pack and trace changed no stored value in these runs on this CPU model (300 runs; some CPU)" in text
    assert text.rstrip().splitlines()[-1] == "ALL PASS: the identity verdict only (stored values, health, pack and trace present); it judges no reading"
    assert rh.compare(P, mods.bc.Fresh(small.out / "fresh.jsonl"), "some CPU", pack(small.out)) == res # rows read from the file one at a time
    capsys.readouterr()


def test_a_row_without_its_pack_or_trace_fails_and_its_scenario_is_left_out(rh, small, tmp_path, capsys):
    out = tmp_path / "out"
    shutil.copytree(small.out, out)
    P = rh.pick(list(small.stored.values()))
    F = copy.deepcopy(small.fresh)
    names = [f"nominal|{s}|nc" for s in (7_526_001, 7_526_002, 7_526_003, 7_526_005, 7_526_006, 7_526_007, 7_526_008)]
    del F[names[0]]["m_st_file"]
    (out / "st" / F[names[1]]["m_st_file"]).unlink()
    (out / "st" / F[names[2]]["m_st_file"]).write_bytes((out / "st" / F[names[2]]["m_st_file"]).read_bytes()[:80])
    del F[names[3]]["over_trace"]
    F[names[4]]["over_trace"] = []
    F[names[5]]["ttc_net"] += 1.0
    del F[names[6]]
    F["nominal|7526001|3ex1"]["b449"] += 1.0
    res = rh.compare(P, F, "some CPU", pack(out))
    text = capsys.readouterr().out
    assert not res["ok"] and (res["fresh"], res["exact"], res["pack_rows"], res["side_files"]) == (299, 297, 298, 296) and res["missing"] == [names[6]]
    assert list(res["no_pack"]) == names[:3] and "no m_st_file in the row" in res["no_pack"][names[0]] and "FileNotFoundError" in res["no_pack"][names[1]] and "BadZipFile" in res["no_pack"][names[2]]
    assert res["no_trace"] == {names[3]: "no over_trace", names[4]: f"over_trace is empty, alks_b451_step is {F[names[4]]['alks_b451_step']}"}
    assert list(res["differing"]) == ["nominal|7526001|3ex1", names[5]] and res["differing"][names[5]][0][0] == "ttc_net"
    assert res["left_out"] == {"7526001": ["nominal|7526001|3ex1", names[0]]} | {str(s): [n] for s, n in zip((7_526_002, 7_526_003, 7_526_005, 7_526_006, 7_526_007, 7_526_008), names[1:])}
    assert f"NO PACK {names[1]}: FileNotFoundError" in text and f"NO TRACE {names[3]}: no over_trace" in text and "pack: 298 of 299 fresh rows name a side file; 296 side files load from" in text and "trace: 297 of 299 fresh rows carry it" in text
    assert "left out of the readings (a row differs, is missing, or lacks its pack or trace): 7 ['7526001', '7526002'," in text and "changed no stored value" not in text
    assert text.rstrip().splitlines()[-1].startswith("FAILED: the identity verdict only")
    only = rh.compare(P, small.fresh, "some CPU", pack(out)) # every row repeats; one side file is gone and one is cut
    assert not only["ok"] and only["exact"] == 300 and list(only["left_out"]) == ["7526002", "7526003"] and "changed no stored value in these runs" in capsys.readouterr().out


# the first look

def good(m, tmp_path, seed: int = 7_526_000, arm: str = "V0c0") -> tuple:
    ev = [(0, -3.2, 5, 400.0, 1.0, "1"), (0, LIMIT, 2, 500.0, 1.0, "2"), (1, -4.6, 13, 600.3, 1.0, "3"), (2, -4.2, 3, 700.0, 1.0, "1"), (1, LIMIT, 4, 520.0, 1.0, "3")]
    row = fx.fresh_row(m.bc, fx.stored_row(m.bc, seed, arm, np.random.default_rng(0), ev), ev, tmp_path)
    return row, m.bc.side(tmp_path, row)


def test_a_run_that_fits_passes_every_first_look_check(mods, tmp_path):
    row, arrays = good(mods, tmp_path)
    assert len(row["over_trace"]) == 17 and row["alks_b451"] == 2.0 and row["alks_b451_step"] == fx.added(17) and mods.bc.first_look(row, arrays) == {}
    assert set(mods.rh.LOOK) == {"side file", "brk", "bind", "event seconds", "trace", "binding", "whole seconds"}


@pytest.mark.parametrize("check, spoil", [
    ("side file", lambda row, arrays: (row, None)),
    ("brk", lambda row, arrays: (row, {k: v for k, v in arrays.items() if k not in ("brk", "brk_road")})),
    ("bind", lambda row, arrays: (row | {"m_events_car": row["m_events_car"] + 1}, arrays)),
    ("bind", lambda row, arrays: (row | {"m_peak_alks": [0, 0, 0, 3, 0, 0, 0, 0, 0]}, arrays)),
    ("bind", lambda row, arrays: (row, arrays | {"brk": arrays["brk"] + np.array([0, 0, 0.1, 0, 0], np.float32)})),
    ("bind", lambda row, arrays: (row, arrays | {"brk": arrays["brk"][:-1], "brk_road": arrays["brk_road"][:-1]})),
    ("event seconds", lambda row, arrays: (row | {"b3_step": row["b3_step"] + 2e-6}, arrays)),
    ("event seconds", lambda row, arrays: (row | {"alks_b3_step": row["alks_b3_step"] - 0.1}, arrays)),
    ("trace", lambda row, arrays: ({k: v for k, v in row.items() if k != "over_trace"}, arrays)),
    ("binding", lambda row, arrays: (row | {"alks_b451_step": row["alks_b451_step"] + 0.1}, arrays)),
    ("binding", lambda row, arrays: (row | {"alks_b451_step": row["alks_b451_step"] + 2e-6}, arrays)),
    ("whole seconds", lambda row, arrays: (row | {"alks_b451": row["alks_b451"] + 1.0}, arrays)),
    ("trace", lambda row, arrays: (row | {"over_trace": [row["over_trace"][0][:5], *row["over_trace"][1:]]}, arrays)),
    ("trace", lambda row, arrays: (row | {"over_trace": [[*r[:2], None, *r[3:]] for r in row["over_trace"]]}, arrays)),
    ("trace", lambda row, arrays: (row | {"over_trace": [[str(r[0]), *r[1:]] for r in row["over_trace"]]}, arrays)),
    ("whole seconds", lambda row, arrays: ({k: v for k, v in row.items() if k != "alks_b451"}, arrays)),
    ("bind", lambda row, arrays: ({k: v for k, v in row.items() if k != "m_peak_truck"}, arrays)),
    ("bind", lambda row, arrays: (row, arrays | {"brk_road": arrays["brk_road"][:-1]})),
    ("whole seconds", lambda row, arrays: (row | {"over_trace": [[r[0] + 0.05, *r[1:]] for r in row["over_trace"]]}, arrays))])
def test_each_first_look_check_fails_alone_on_a_spoiled_run(mods, tmp_path, check, spoil):
    row, arrays = spoil(*good(mods, tmp_path))
    bad = mods.bc.first_look(row, arrays)
    assert list(bad) == [check] and bad[check]


def test_a_dropped_trace_record_fails_the_binding(mods, tmp_path):
    row, arrays = good(mods, tmp_path)
    assert row["over_trace"][0][0] == 600.3 and row["over_trace"][7][0] == 601.0
    assert list(mods.bc.first_look(row | {"over_trace": row["over_trace"][1:]}, arrays)) == ["binding"]
    assert list(mods.bc.first_look(row | {"over_trace": row["over_trace"][:7] + row["over_trace"][8:]}, arrays)) == ["binding", "whole seconds"] # the record at 601.0 s


def test_the_first_look_passes_and_prints_the_rate_and_the_cost(rh, small, tmp_path, capsys):
    out = tmp_path / "out"
    shutil.copytree(small.out, out)
    big = tmp_path / "stored_big.jsonl" # 23 scenarios stored, 20 run: 45 further runs
    fx.write(big, [*small.stored.values(), *({**r, "name": f"nominal|{s}|{r['name'].split('|')[2]}", "seed": s} for s in (7_526_020, 7_526_021, 7_526_022) for r in small.stored.values() if r["seed"] == 7_526_000)])
    (out / "wall.jsonl").write_text(json.dumps({"runs": 300, "seconds": 540.0, "workers": 29}) + "\n")
    args = ["compare", str(out), "--stored", str(big), "--pack", "--first-look"]
    assert rh.main([*args, "--price", "0.336"]) == 0
    text = capsys.readouterr().out
    assert "first look over the 300 fresh rows of 300 picked:" in text and all(f"  {what}: 0 rows fail" in text for what in rh.LOOK.values())
    assert "a step at -4.51 in the slowdown's taper or hold, under at least one arm: 17 of 17 scenarios with a slowdown; without one []; runs without one (not part of the verdict): 0" in text
    assert ("rate with both instruments on: 2000 runs per hour (300 runs in 540 s, as run recorded); 45 further runs of the 345 stored: 0.02 h; at 0.336 USD per hour: 0.01 USD "
            "(run time only: deploy, fetch and idle time are not in it)") in text
    lines = text.rstrip().splitlines()
    assert lines[-1] == "FIRST LOOK PASS" and sum(x.startswith("ALL PASS: the identity verdict only") for x in lines) == 1
    res = json.loads((out / "replay_health.json").read_text())
    look = res["first_look"]
    assert look["ok"] and look["failed"] == {} and (look["rows"], look["slowdown_scenarios"]) == (300, 17) and look["scenarios_without_limit_step"] == [] == look["runs_without_limit_step"]
    assert look["rate"] == {"runs": 300, "seconds": 540.0, "runs_per_hour": pytest.approx(2000.0), "further_runs": 45, "hours": pytest.approx(0.0225), "usd_per_hour": 0.336, "usd": pytest.approx(0.00756)}
    assert len(res["fresh_sha256"]) == 64 and res["left_out"] == {}
    saved = json.loads((out / "first_look.json").read_text()) # the first look's own record
    assert saved == {k: res[k] for k in ("picked", "cpu", "fresh", "exact", "ok", "pack", "left_out", "fresh_sha256", "first_look")} and saved["first_look"]["rate"]["further_runs"] == 45
    kept = (out / "first_look.json").read_bytes()
    assert rh.main(["compare", str(out), "--stored", str(big), "--pack"]) == 0 # a later compare rewrites replay_health.json, not the first look's record
    assert "first_look" not in json.loads((out / "replay_health.json").read_text()) and (out / "first_look.json").read_bytes() == kept
    capsys.readouterr()
    with (out / "wall.jsonl").open("a") as h: # the rate is over every recorded call: 400 runs in 960 s
        h.write(json.dumps({"runs": 100, "seconds": 420.0, "workers": 29}) + "\n")
    assert rh.main(args) == 0
    text = capsys.readouterr().out
    assert "rate with both instruments on: 1500 runs per hour (400 runs in 960 s, as run recorded); 45 further runs of the 345 stored: 0.03 h; no --price given, so no cost" in text
    (out / "wall.jsonl").unlink()
    assert rh.main(args) == 0 and f"rate: no run time is recorded in {out / 'wall.jsonl'}; further runs 45" in capsys.readouterr().out
    for bad, why in ((["compare", str(out), "--first-look"], "--first-look needs run or compare with --pack"), (["pick", str(out), "--pack", "--first-look"], "--first-look needs run or compare with --pack"),
                     (["compare", str(out), "--pack", "--price", "1"], "--price needs --first-look")):
        with pytest.raises(SystemExit, match=why):
            rh.main(bad)


def test_the_first_look_fails_on_one_failing_run_and_names_it(rh, small, tmp_path, capsys):
    out = tmp_path / "out"
    shutil.copytree(small.out, out)
    F = copy.deepcopy(small.fresh)
    a, b, c, d = "nominal|7526002|3ex1", "nominal|7526009|M5c4", "nominal|7526011|nc", "nominal|7526013|V0c3"
    F[d]["over_trace"][0][2] = None
    F[a]["m_events_alks"] += 1
    F[b]["over_trace"] = F[b]["over_trace"][:-1]
    np.savez_compressed(out / "st" / F[c]["m_st_file"], v=np.zeros((3, 4), np.float32), n=np.ones((3, 4), np.float32))
    fx.write(out / "fresh.jsonl", F.values())
    assert rh.main(["compare", str(out), "--stored", str(small.src), "--pack"]) == 0 # the identity verdict alone passes
    assert rh.main(["compare", str(out), "--stored", str(small.src), "--pack", "--first-look"]) == 1
    text = capsys.readouterr().out
    look = json.loads((out / "replay_health.json").read_text())["first_look"]
    assert list(look["failed"]["trace"]) == [d] and look["failed"]["trace"][d].startswith(f"{d}: bad trace, record 0 is [") and "every record is a trace record: 1 rows fail" in text
    assert not look["ok"] and set(look["failed"]) >= {"bind", "binding", "brk"} and list(look["failed"]["bind"]) == [a] and list(look["failed"]["binding"]) == [b] and list(look["failed"]["brk"]) == [c]
    assert "the side file binds to its row (the audit's rule): 1 rows fail" in text and f"    {a}: alks: " in text and "the side file holds brk: 1 rows fail" in text
    assert text.rstrip().splitlines()[-1] == "FIRST LOOK FAILED" and "ALL PASS: the identity verdict only" in text


def test_a_slowdown_scenario_without_a_limit_step_under_any_arm_fails_the_first_look(mods, tmp_path, capsys):
    rh, bc = mods.rh, mods.bc
    none, one = 7_526_001, 7_526_002 # no arm of the first has the step; one arm of the second lacks it
    assert bc.slowdown(none) and bc.slowdown(one) and bc.slowdown(7_526_004) is None

    def limit(seed, arm):
        return seed != none and (seed, arm) != (one, "3ex1")
    w = fx.folder(mods, tmp_path, [7_526_000, none, one, 7_526_004], limit)
    for n, r in w.fresh.items(): # the random events hold limit steps too: move those of the two cases out of the slowdown's periods
        if not limit(*rh.parts(n)[1:]):
            r["over_trace"] = [x[:-1] + ["rest"] for x in r["over_trace"]]
    P = list(w.stored.values())
    res = rh.compare(P, w.fresh, "some CPU", pack(w.out, True))
    look = res["first_look"]
    assert res["ok"] and not look["ok"] and look["failed"] == {} and look["slowdown_scenarios"] == 3 and look["scenarios_without_limit_step"] == [str(none)]
    assert look["runs_without_limit_step"] == sorted([f"nominal|{none}|{a}" for a in rh.bench_arms()] + [f"nominal|{one}|3ex1"])
    r = next(r for n, r in w.fresh.items() if f"|{none}|" in n and any(x[bc.A] == -4.51 for x in r["over_trace"]))
    next(x for x in r["over_trace"] if x[bc.A] == -4.51)[bc.PERIOD] = "taper"
    look = rh.compare(P, w.fresh, "some CPU", pack(w.out, True))["first_look"]
    assert look["ok"] and look["scenarios_without_limit_step"] == [] and len(look["runs_without_limit_step"]) == 15 # one arm's step is enough for its scenario
    capsys.readouterr()


def test_the_first_look_fails_when_the_identity_verdict_fails(rh, small, tmp_path, capsys):
    """One stored value changed, every per-run check fitting."""
    out = tmp_path / "out"
    shutil.copytree(small.out, out)
    name = "nominal|7526004|3ex2"
    F = copy.deepcopy(small.fresh)
    F[name]["ttc_net"] += 1.0
    fx.write(out / "fresh.jsonl", F.values())
    args = ["compare", str(out), "--stored", str(small.src), "--pack"]
    assert rh.main([*args, "--first-look"]) == 1
    text = capsys.readouterr().out
    saved = json.loads((out / "first_look.json").read_text())
    look = saved["first_look"]
    assert look["failed"] == {} and look["scenarios_without_limit_step"] == [] and look["ok"] is False and saved["ok"] is False and saved["exact"] == 299 and saved["left_out"] == {"7526004": [name]}
    assert all(f"  {what}: 0 rows fail" in text for what in rh.LOOK.values()) and "FAILED: the identity verdict only" in text and text.rstrip().splitlines()[-1] == "FIRST LOOK FAILED"
    F = copy.deepcopy(small.fresh) # a row without its trace, the pack intact: the identity verdict fails
    del F[name]["over_trace"]
    fx.write(out / "fresh.jsonl", F.values())
    assert rh.main(args) == 1
    res = json.loads((out / "replay_health.json").read_text())
    assert res["no_trace"] == {name: "no over_trace"} and res["no_pack"] == {} and (res["exact"], res["side_files"], res["ok"]) == (300, 300, False) and res["left_out"] == {"7526004": [name]}
    assert f"NO TRACE {name}: no over_trace" in capsys.readouterr().out


def test_the_limit_step_is_a_record_at_exactly_minus_4_51(mods, small, capsys):
    rh, bc = mods.rh, mods.bc
    seed = 7_526_003
    F = copy.deepcopy(small.fresh)
    moved = 0
    for n, r in F.items():
        if f"|{seed}|" in n:
            for x in r["over_trace"]:
                if x[bc.A] == -4.51 and x[bc.PERIOD] in ("taper", "hold"):
                    x[bc.A], moved = -4.512, moved + 1
    res = rh.compare(rh.pick(list(small.stored.values())), F, "some CPU", pack(small.out, True))
    look = res["first_look"]
    assert moved >= 45 and res["ok"] and look["failed"] == {} and look["ok"] is False and look["slowdown_scenarios"] == 17
    assert look["scenarios_without_limit_step"] == [str(seed)] and look["runs_without_limit_step"] == sorted(f"nominal|{seed}|{a}" for a in rh.bench_arms())
    capsys.readouterr()


def test_a_cut_last_line_is_a_missing_row_and_is_named(rh, small, tmp_path, capsys):
    out = tmp_path / "out"
    shutil.copytree(small.out, out)
    lines = (out / "fresh.jsonl").read_text().splitlines()
    last = json.loads(lines[-1])["name"]
    args = ["compare", str(out), "--stored", str(small.src), "--pack"]
    (out / "fresh.jsonl").write_text("\n".join(lines[:-1]) + "\n" + lines[-1][:300])
    assert rh.main(args) == 1
    res = json.loads((out / "replay_health.json").read_text())
    assert res["missing"] == [last] and res["cut_last_line"] == last and res["fresh"] == 299 == res["exact"] and res["left_out"] == {"7526019": [last]}
    assert f"the last line of fresh.jsonl does not parse and is no row: {last}" in capsys.readouterr().out
    (out / "fresh.jsonl").write_text("\n".join(lines) + "\n" + lines[-1][:300]) # cut after a complete line of the name: that line holds
    assert rh.main(args) == 0
    res = json.loads((out / "replay_health.json").read_text())
    assert res["cut_last_line"] == last and res["fresh"] == 300 == res["exact"] and res["missing"] == [] and res["ok"]
    (out / "fresh.jsonl").write_text("\n".join(lines) + "\n")
    assert rh.main(args) == 0 and "cut_last_line" not in json.loads((out / "replay_health.json").read_text())
    capsys.readouterr()


# run, resume, and the folder after the fetch

def test_a_resume_runs_again_a_row_whose_side_file_is_gone(mods, small, tmp_path, monkeypatch, capsys):
    rh, bc = mods.rh, mods.bc
    out = tmp_path / "replay_t1116_pack"
    calls = []

    def run(todo, f, w): # stands in for the simulations
        calls.append(sorted(j[0] for j in todo))
        with f.open("a") as h:
            for name, c, q, seed, rd in todo:
                h.write(json.dumps(fx.fresh_row(bc, small.stored[name], small.events[name], Path(c["measure"]), c["measure"])) + "\n")
        return []

    def done_names(f):
        return {json.loads(x)["name"] for x in f.read_text().splitlines()} if f.exists() else set()
    monkeypatch.setitem(sys.modules, "evaluate_slice", SimpleNamespace(run=run, done_names=done_names))
    monkeypatch.setattr(rh, "models_bad", lambda files: [])
    monkeypatch.setattr(rh, "this_cpu", lambda: "AMD EPYC test")
    args = ["run", str(out), "--stored", str(small.src), "--pack", "--scenarios", "2", "--workers", "2"]
    assert rh.main(args) == 0 and len(calls[0]) == 30 and "run again" not in capsys.readouterr().out
    a, b, c = "nominal|7526000|3ex1", "nominal|7526001|M5c0", "nominal|7526001|nc"
    rows = [json.loads(x) for x in (out / "fresh.jsonl").read_text().splitlines()]
    for r in rows:
        if r["name"] in (a, b):
            (out / "st" / r["m_st_file"]).unlink()
        if r["name"] == a:
            r["ttc_net"] += 1.0 # the old line now differs from the stored row: it must not be the one compared
        if r["name"] == c:
            del r["m_st_file"] # a row that names no side file runs again too
    fx.write(out / "fresh.jsonl", rows)
    assert rh.main(args) == 0
    text = capsys.readouterr().out
    assert calls[-1] == [a, b, c] and f"3 rows of fresh.jsonl have no side file in {out / 'st'} and run again: ['{a}', '{b}', '{c}']" in text and "30 picked, 3 runs to do" in text
    names = [json.loads(x)["name"] for x in (out / "fresh.jsonl").read_text().splitlines()]
    assert len(names) == 33 and names.count(a) == names.count(b) == names.count(c) == 2 and names[-3:] == [a, c, b] # the old lines stay; the last line of a name holds
    res = json.loads((out / "replay_health.json").read_text())
    assert res["ok"] and (res["fresh"], res["exact"], res["pack_rows"], res["side_files"]) == (30, 30, 30, 30) and res["left_out"] == {}
    assert bc.Fresh(out / "fresh.jsonl")[a]["ttc_net"] == small.stored[a]["ttc_net"]
    assert rh.main(args) == 0 and calls[-1] == [] and "run again" not in capsys.readouterr().out
    assert [x["runs"] for x in map(json.loads, (out / "wall.jsonl").read_text().splitlines())] == [30, 3]



def test_run_with_the_pack_sets_both_switches_records_them_and_resumes(mods, small, tmp_path, monkeypatch, capsys):
    rh, bc = mods.rh, mods.bc
    out = tmp_path / "replay_t1116_pack"
    st = os.path.abspath(out / "st")
    calls, raising = [], {"nominal|7526002|nc"}

    def run(todo, f, w):
        calls.append((len(todo), w))
        with f.open("a") as h:
            for name, c, q, seed, rd in todo:
                old = small.stored[name]
                assert c == old["cfg"] | {"measure": st, "trace_over": True} and (q, seed, rd) == (old["q"], old["seed"], str(out / "rd"))
                if name not in raising:
                    h.write(json.dumps(fx.fresh_row(bc, old, small.events[name], Path(c["measure"]), c["measure"])) + "\n")
        return [j for j in todo if j[0] in raising]

    def done_names(f):
        return {json.loads(x)["name"] for x in f.read_text().splitlines()} if f.exists() else set()
    monkeypatch.setitem(sys.modules, "evaluate_slice", SimpleNamespace(run=run, done_names=done_names))
    monkeypatch.setattr(rh, "models_bad", lambda files: [])
    monkeypatch.setattr(rh, "this_cpu", lambda: "AMD EPYC test")
    args = ["run", str(out), "--stored", str(small.src), "--pack", "--workers"]
    assert rh.main([*args, "7", "--scenarios", "2", "--first-look", "--price", "0.5"]) == 0 # the first look, on the two lowest seeds here
    text = capsys.readouterr().out
    assert calls == [(30, 7)] and json.loads((out / "pack.json").read_text()) == {"measure": st, "trace_over": True} and "270 further runs of the 300 stored" in text and text.rstrip().endswith("FIRST LOOK PASS")
    assert rh.main([*args, "7"]) == 1 # the full run: one run raised
    text = capsys.readouterr().out
    assert calls[-1] == (270, 7) and "runs that raised: 1 ['nominal|7526002|nc']" in text and text.rstrip().splitlines()[-1].startswith("FAILED: the identity verdict only")
    wall = [json.loads(x) for x in (out / "wall.jsonl").read_text().splitlines()]
    assert [x["runs"] for x in wall] == [30, 269] and all(x["seconds"] >= 0 and x["workers"] == 7 and set(x) == {"runs", "seconds", "workers"} for x in wall)
    raising.clear()
    assert rh.main([*args, "3", "--first-look"]) == 0 # a later call runs only what is missing
    text = capsys.readouterr().out
    assert calls[-1] == (1, 3) and text.rstrip().endswith("FIRST LOOK PASS") and "0 further runs of the 300 stored" in text and len(list((out / "st").glob("*.npz"))) == 300
    assert rh.main([*args, "3"]) == 0 and calls[-1] == (0, 3) and len((out / "wall.jsonl").read_text().splitlines()) == 3 # nothing ran: nothing recorded
    res = json.loads((out / "replay_health.json").read_text())
    assert res["ok"] and res["side_files"] == 300 and "first_look" not in res and res["cpu"] == "AMD EPYC test"
    with pytest.raises(SystemExit, match="this folder's runs were started with --pack"):
        rh.main(["run", str(out), "--stored", str(small.src), "--workers", "3"])
    # after the fetch the folder has another name: cfg.measure is the recorded string, the side files load from the new place
    moved = tmp_path / "replay_t1116_pack_remote"
    out.rename(moved)
    assert rh.main(["compare", str(moved), "--stored", str(small.src), "--pack", "--first-look"]) == 0
    assert f"pack: 300 of 300 fresh rows name a side file; 300 side files load from {moved / 'st'}" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="records other instruments or another side-file folder than"):
        rh.main(["run", str(moved), "--stored", str(small.src), "--pack", "--workers", "3"])
    (moved / "pack.json").write_text(json.dumps({"measure": "/elsewhere/st", "trace_over": True}))
    assert rh.main(["compare", str(moved), "--stored", str(small.src), "--pack"]) == 1 # every row's cfg.measure is not the recorded one
    assert json.loads((moved / "replay_health.json").read_text())["differing"]["nominal|7526000|nc"] == [["cfg.measure", '<the tool set "/elsewhere/st">', st]]
    (moved / "pack.json").unlink()
    with pytest.raises(SystemExit, match="this folder was not made by run --pack"):
        rh.main(["compare", str(moved), "--stored", str(small.src), "--pack"])
    capsys.readouterr()


def one(row: dict, keep: str) -> dict:
    """The fresh row as a run with one instrument on gives it."""
    r = copy.deepcopy(row) if keep == "measure" else {k: v for k, v in copy.deepcopy(row).items() if not k.startswith("m_")}
    if keep == "measure":
        del r["over_trace"]
    del r["cfg"]["trace_over" if keep == "measure" else "measure"]
    return r


def test_a_one_instrument_folder_switches_and_allows_that_instrument_alone(mods, small, tmp_path, monkeypatch, capsys):
    rh, bc = mods.rh, mods.bc
    assert rh.instruments(Path("/x/replay_t1116_pack"), "/x/st") == {"measure": "/x/st", "trace_over": True}
    assert rh.instruments(Path("/x/replay_t1116_pack_only"), "/x/st") == {"measure": "/x/st", "trace_over": False}
    assert rh.instruments(Path("/x/replay_t1116_trace_only"), "/x/st") == {"measure": None, "trace_over": True}
    name = "nominal|7526000|V0c0"
    old, new = small.stored[name], small.fresh[name]
    P, T = {"measure": MEASURE, "trace_over": False}, {"measure": None, "trace_over": True}
    assert rh.job(old, "rd", P)[1] == old["cfg"] | {"measure": MEASURE} and rh.job(old, "rd", T)[1] == old["cfg"] | {"trace_over": True}
    assert rh.differences(one(new, "measure"), old, P) == [] and rh.differences(one(new, "trace_over"), old, T) == []
    assert [x[0] for x in rh.differences(new, old, P)] == ["cfg.trace_over", "over_trace"] # the other instrument's additions are differences
    d = rh.differences(new, old, T)
    assert d[0][0] == "cfg.measure" and {x[0] for x in d[1:]} == {k for k in new if k.startswith("m_")} and len(d) > 20
    assert [x[0] for x in rh.differences(one(new, "trace_over"), old, P)] == ["cfg.measure", "cfg.trace_over", "over_trace"]
    monkeypatch.setattr(rh, "models_bad", lambda files: [])
    monkeypatch.setattr(rh, "this_cpu", lambda: "AMD EPYC test")
    for suffix, keep, what in (("_pack_only", "measure", "pack"), ("_trace_only", "trace_over", "trace")):
        out = tmp_path / f"replay_t1116{suffix}"
        st = os.path.abspath(out / "st")
        on = {"measure": st if keep == "measure" else None, "trace_over": keep == "trace_over"}

        def run(todo, f, w):
            with f.open("a") as h:
                for name, c, q, seed, rd in todo:
                    old = small.stored[name]
                    assert c == old["cfg"] | ({"measure": st} if keep == "measure" else {"trace_over": True})
                    h.write(json.dumps(one(fx.fresh_row(bc, old, small.events[name], out / "st" if keep == "measure" else tmp_path / "unused", st), keep)) + "\n")
            return []
        monkeypatch.setitem(sys.modules, "evaluate_slice", SimpleNamespace(run=run, done_names=lambda f: set()))
        assert rh.main(["run", str(out), "--stored", str(small.src), "--pack", "--workers", "2", "--scenarios", "2"]) == 0
        text = capsys.readouterr().out
        res = json.loads((out / "replay_health.json").read_text())
        assert json.loads((out / "pack.json").read_text()) == on == res["pack"] and res["ok"] and res["exact"] == 30 and res["side_files"] == res["pack_rows"] == (30 if keep == "measure" else 0)
        assert f"{what} changed no stored value in these runs on this CPU model (30 runs; AMD EPYC test)" in text and ("pack: 30 of 30" in text) is (keep == "measure") and ("trace: 30 of 30" in text) is (keep == "trace_over")
        assert text.rstrip().splitlines()[-1] == f"ALL PASS: the identity verdict only (stored values, health, {what} present); it judges no reading"
        assert (out / "st").exists() is (keep == "measure")
        with pytest.raises(SystemExit, match="--first-look needs both instruments; this folder's runs have one"):
            rh.main(["compare", str(out), "--stored", str(small.src), "--pack", "--scenarios", "2", "--first-look"])
        with pytest.raises(SystemExit, match="--first-look needs both instruments; this folder's name switches one on"):
            rh.main(["run", str(out), "--stored", str(small.src), "--pack", "--workers", "2", "--scenarios", "2", "--first-look"])


def test_the_health_check_against_an_earlier_replay_is_report_only(rh, small, tmp_path, capsys):
    out, first = tmp_path / "out", tmp_path / "first"
    shutil.copytree(small.out, out)
    first.mkdir()
    earlier = {n: copy.deepcopy(r) | {"health": fx.health()} for n, r in small.stored.items() if r["seed"] < 7_526_010}
    earlier["nominal|7526003|3ex2"]["health"]["stuck_max"] = 4
    fx.write(first / "fresh.jsonl", earlier.values())
    assert rh.main(["compare", str(out), "--stored", str(small.src), "--pack", "--first300", str(first)]) == 0 # a differing health fails nothing
    text = capsys.readouterr().out
    assert f"health against the replay in {first} (report-only): equal in 149 of the 150 rows both hold" in text and "  HEALTH DIFFERS nominal|7526003|3ex2 health.stuck_max: there 4, here 0" in text
    res = json.loads((out / "replay_health.json").read_text())
    assert res["ok"] and res["first300"] == {"dir": str(first), "rows": 150, "equal": 149, "differing": {"nominal|7526003|3ex2": ["health.stuck_max", 4, 0]}}


# without the new options

def test_without_the_new_options_the_tool_is_as_before(rh, small, tmp_path, capsys):
    """A row with the pack's keys differs, the reading has its old keys and last line, and no new file is written."""
    P = rh.pick(list(small.stored.values()))
    plain = {n: copy.deepcopy(r) | {"health": fx.health()} for n, r in small.stored.items()}
    res = rh.compare(P, plain, "some CPU")
    text = capsys.readouterr().out
    assert res["ok"] and set(res) == OLD_KEYS and text.rstrip().splitlines()[-1] == "ALL PASS" and len(text.splitlines()) == 5
    assert "rows that repeat exactly (every stored key, type and value; no key added but health): 300 of 300" in text
    res = rh.compare(P, small.fresh, "some CPU") # the pack's rows without --pack: every one differs
    assert not res["ok"] and res["exact"] == 0 and set(res) == OLD_KEYS and capsys.readouterr().out.rstrip().endswith("FAILED")
    assert rh.differences(plain["nominal|7526000|nc"] | {"m_events_car": 1}, small.stored["nominal|7526000|nc"]) == [("m_events_car", "<absent>", 1)]
    out = tmp_path / "out"
    out.mkdir()
    fx.write(out / "fresh.jsonl", plain.values())
    assert rh.main(["compare", str(out), "--stored", str(small.src)]) == 0
    assert sorted(f.name for f in out.iterdir()) == ["fresh.jsonl", "replay_health.json"] and set(json.loads((out / "replay_health.json").read_text())) == OLD_KEYS
    assert capsys.readouterr().out.rstrip().splitlines()[-1] == "ALL PASS"


# on the stored benchmark rows

@stored
def test_the_pick_of_every_nominal_scenario_on_the_stored_rows(mods):
    rh, bc = mods.rh, mods.bc
    P = rh.pick(rh.load(BASE / "eval_all"), 500)
    arms = rh.bench_arms()
    assert len(P) == 7500 == len({r["name"] for r in P}) and [r["name"] for r in P] == [f"nominal|{s}|{a}" for s in range(7_526_000, 7_526_500) for a in arms]
    assert {a: sum(r["name"].endswith(f"|{a}") for r in P) for a in arms} == dict.fromkeys(arms, 500) and len(arms) == 15
    assert sorted({r["seed"] for r in P}) == list(range(7_526_000, 7_526_500))
    slow = {s for s in range(7_526_000, 7_526_500) if bc.slowdown(s) is not None}
    assert len(slow) == 342 and 500 - len(slow) == 158 and sum(s in slow for s in range(7_526_000, 7_526_020)) == 17
    assert all(bool(r["pert_log"]) is (r["seed"] in slow) for r in P) # every arm's own log agrees
    assert P[:300] == rh.pick(rh.load(BASE / "eval_all")) and len(rh.model_files(P)) == 11
    assert not any(k.startswith("m_") or k in ("over_trace", "health") for r in P for k in r) and not any("measure" in r["cfg"] or "trace_over" in r["cfg"] for r in P)
