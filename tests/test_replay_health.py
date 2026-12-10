"""T1116 replay of stored benchmark rows with the health field (decision V723): the pick and the comparison. No simulation runs."""
import copy
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATH = [str(p) for p in (ROOT, ROOT / "analysis" / "t1116", ROOT / "analysis" / "t1108", ROOT / "analysis" / "t1107")]
BASE = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6")
stored = pytest.mark.skipif(not (BASE / "eval_all" / "b_0.jsonl").exists(), reason="the read-only copy of the benchmark is not on this machine")
V0 = "/home/catalin/work/phd/v5b1_runs/t1108/train_V0/C0_final.pt"


@pytest.fixture
def rh():
    """The script as the job imports it; other studies' tests leave their own `study` in sys.modules."""
    for m in ("study", "replay_health", "evaluate_slice"):
        sys.modules.pop(m, None)
    sys.path[:0] = PATH
    try:
        yield __import__("replay_health")
    finally:
        del sys.path[:len(PATH)]
        for m in ("study", "replay_health", "evaluate_slice"):
            sys.modules.pop(m, None)


def health(fatal=()) -> dict:
    return {"status": "FAIL" if fatal else "WARN", "codes": {"H-E1": ["WARN", 1]} | {c: ["FAIL", 1] for c in fatal}, "fatal": list(fatal),
            "first_fail": [["FAIL", c, 600.0, "why"] for c in fatal], "identities_end": {"I1": 0, "I2_plain": 0, "I2_minus_teleporting": 0, "teleporting": 0},
            "sumo_errors": 0, "sumo_stats": {"teleports": 0}, "teleports_step": 0, "time_to_teleport": "-1", "stuck_max": 2, "stuck_end": 0}


def row(seed: int, arm: str, cond: str = "nominal") -> dict:
    ctrl = {"env": {"perturb": {"kind": "random"}}}
    if arm == "V0c0":
        ctrl["pt"] = V0
    if arm == "MPC-F2":
        ctrl["mpcf"] = {"actions": [{"cav_rule": [3, 3, 3]}], "model": "/m/model.pt", "model_sha256": "ab" * 32}
    return {"name": f"{cond}|{seed}|{arm}", "cfg": {"geom": "r2m3", "ctrl": ctrl, "share": 0.3, "ramp": [4600.0 + seed % 7, 5000.0]}, "q": 4600.0 + seed % 7, "seed": seed,
            "passed": 2000, "all_delay": 118000.5, "teleports": 0.0, "delay": None, "dem_per_min": [70, 81, 77], "pert_log": [["drawn", 700.5, 90.0]]}


def table(rh, seeds=range(7_526_000, 7_526_023)) -> list:
    return [row(s, a) for s in reversed(seeds) for a in reversed(rh.bench_arms())] + [row(7_526_000, "nc", "bursts"), row(7_526_001, "nc", "rain")]


def test_the_pick_is_the_twenty_lowest_seeds_under_every_arm(rh):
    rows = table(rh)
    P = rh.pick(rows)
    arms = rh.bench_arms()
    assert len(P) == 300 == len({r["name"] for r in P}) and len(arms) == 15
    assert [r["name"] for r in P] == [f"nominal|{s}|{a}" for s in range(7_526_000, 7_526_020) for a in arms]
    assert all(r is next(x for x in rows if x["name"] == r["name"]) for r in P) # the stored rows themselves
    assert rh.pick(P) == P # the shipped subset picks itself


def test_the_pick_refuses_an_incomplete_or_doubled_table(rh):
    rows = table(rh)
    with pytest.raises(ValueError, match=r"rows missing: \['nominal\|7526003\|3ex1'\]"):
        rh.pick([r for r in rows if r["name"] != "nominal|7526003|3ex1"])
    with pytest.raises(ValueError, match="19 seeds with a nominal row, 20 needed"):
        rh.pick(table(rh, range(7_526_000, 7_526_019)))
    with pytest.raises(ValueError, match="two stored rows named nominal.7526003.nc"):
        rh.pick(rows + [row(7_526_003, "nc")])
    with pytest.raises(ValueError, match="seed or cfg does not fit"):
        rh.pick([dict(r, seed=1) if r["name"] == "nominal|7526003|nc" else r for r in rows])


def test_a_job_is_the_stored_row_s_own_configuration_level_and_seed(rh):
    r = row(7_526_004, "MPC-F2")
    name, c, q, seed, rd = rh.job(r, "/out/rd")
    assert (name, q, seed, rd) == ("nominal|7526004|MPC-F2", r["q"], 7_526_004, "/out/rd") and c == r["cfg"]
    c["ctrl"]["mpcf"]["model"] = "/other"
    assert r["cfg"]["ctrl"]["mpcf"]["model"] == "/m/model.pt" # the stored row is not the job's object


def test_equal_rows_in_another_key_order_do_not_differ(rh):
    old = row(7_526_000, "nc")
    new = dict(reversed(list(copy.deepcopy(old).items())))
    new["cfg"] = dict(reversed(list(new["cfg"].items())))
    assert list(new) != list(old) and rh.differences(new, old) == []
    assert rh.differences(new | {"health": health()}, old) == [] # a fresh row may add its health
    assert rh.differences(new | {"b445": 3.0, "alks_b455_step": 0.5}, old) == [] # and the wide braking counters
    assert rh.differences(new | {"b446": 3.0}, old) != [] # but no other key
    assert rh.differences(dict(new, ramp=(1.0, 2.0)), dict(old, ramp=[1.0, 2.0])) == [] # a fresh row is read after its JSON round trip


@pytest.mark.parametrize("change, want", [
    (lambda r: r.update(passed=r["passed"] + 1), ("passed", 2000, 2001)),
    (lambda r: r.update(all_delay=r["all_delay"] + 1e-9), ("all_delay", 118000.5, 118000.5 + 1e-9)),
    (lambda r: r.update(teleports=0), ("teleports", 0.0, 0)),
    (lambda r: r.update(delay=0.0), ("delay", None, 0.0)),
    (lambda r: r["dem_per_min"].__setitem__(1, 80), ("dem_per_min[1]", 81, 80)),
    (lambda r: r["dem_per_min"].append(1), ("dem_per_min.len", 3, 4)),
    (lambda r: r["pert_log"][0].__setitem__(1, 700.25), ("pert_log[0][1]", 700.5, 700.25)),
    (lambda r: r["cfg"]["ctrl"]["env"]["perturb"].update(kind="none"), ("cfg.ctrl.env.perturb.kind", "random", "none")),
    (lambda r: r["cfg"].update(extra=1), ("cfg.extra", "<absent>", 1)),
    (lambda r: r.pop("delay"), ("delay", None, "<absent>")),
    (lambda r: r.update(stuck=3), ("stuck", "<absent>", 3))])
def test_a_changed_missing_or_added_value_is_a_difference(rh, change, want):
    old = row(7_526_000, "nc")
    new = copy.deepcopy(old) | {"health": health()}
    change(new)
    assert rh.differences(new, old) == [want]


def test_a_health_field_in_both_rows_is_compared(rh):
    old = row(7_526_000, "nc") | {"health": health()}
    assert rh.differences(copy.deepcopy(old), old) == []
    assert rh.differences(dict(old, health=health(["H-R1"])), old)[0][0].startswith("health.")


def fresh_of(P: list, **special) -> dict:
    return {r["name"]: copy.deepcopy(r) | {"health": health()} | special.get(r["name"], {}) for r in P}


def test_a_replay_that_repeats_every_row_passes(rh, capsys):
    P = rh.pick(table(rh))
    res = rh.compare(P, fresh_of(P), "some CPU")
    out = capsys.readouterr().out
    assert res["ok"] and (res["picked"], res["fresh"], res["exact"]) == (300, 300, 300) and not res["differing"] and not res["fatal"]
    assert res["codes"] == {"H-E1": 300} and res["time_to_teleport"] == {"-1": 300} and res["stuck_max"] == 2
    assert "rows that repeat exactly (every stored key, type and value; no key added but health): 300 of 300" in out
    assert "300 of 300 fresh rows carry it; rows with a fatal code: 0" in out and out.rstrip().endswith("ALL PASS")
    assert json.loads(json.dumps(res)) == res # written as replay_health.json


def test_one_changed_value_fails_the_replay_and_is_printed(rh, capsys):
    P = rh.pick(table(rh))
    F = fresh_of(P)
    F["nominal|7526005|V0c0"]["all_delay"] += 0.5
    F["nominal|7526005|V0c0"]["dem_per_min"][2] = 78
    res = rh.compare(P, F, "some CPU")
    out = capsys.readouterr().out
    assert not res["ok"] and res["exact"] == 299 and list(res["differing"]) == ["nominal|7526005|V0c0"]
    assert res["differing"]["nominal|7526005|V0c0"] == [["all_delay", 118000.5, 118001.0], ["dem_per_min[2]", 77, 78]]
    assert "DIFFERS nominal|7526005|V0c0 (policy; stored on b1, AMD EPYC 7B13 64-Core Processor): 2 keys" in out
    assert "  all_delay: stored 118000.5, fresh 118001.0" in out and "  dem_per_min[2]: stored 77, fresh 78" in out
    assert "repeat exactly" in out and "299 of 300" in out and out.rstrip().endswith("FAILED")


def test_a_fatal_code_a_missing_row_or_a_row_without_health_fails_the_replay(rh, capsys):
    P = rh.pick(table(rh))
    res = rh.compare(P, fresh_of(P, **{"nominal|7526000|nc": {"health": health(["H-R1"]) | {"log": "/rd/r_1_7526000.sumo.log"}}}))
    out = capsys.readouterr().out
    assert not res["ok"] and res["exact"] == 300 and res["fatal"] == {"nominal|7526000|nc": {"codes": ["H-R1"], "first_fail": [["FAIL", "H-R1", 600.0, "why"]], "log": "/rd/r_1_7526000.sumo.log"}}
    assert "rows with a fatal code: 1" in out and "FATAL nominal|7526000|nc: ['H-R1']" in out and res["codes"]["H-R1"] == 1
    F = fresh_of(P)
    del F["nominal|7526019|M5c4"]
    res = rh.compare(P, F)
    assert not res["ok"] and res["missing"] == ["nominal|7526019|M5c4"] and (res["fresh"], res["exact"]) == (299, 299)
    F = fresh_of(P)
    del F["nominal|7526001|3ex2"]["health"]
    res = rh.compare(P, F)
    assert not res["ok"] and res["no_health"] == ["nominal|7526001|3ex2"] and res["exact"] == 300
    bad = health()
    bad["identities_end"]["I1"] = 2
    res = rh.compare(P, fresh_of(P, **{"nominal|7526000|nc": {"health": bad}}))
    assert res["identity_not_zero"] == ["nominal|7526000|nc"]
    capsys.readouterr()


def test_model_files_are_the_paths_in_the_stored_configurations(rh, tmp_path, capsys):
    P = [row(7_526_000, a) for a in ("nc", "3ex1", "V0c0", "MPC-F2")]
    files = rh.model_files(P)
    assert files == {V0: rh.PINNED["train_V0/C0_final.pt"], "/m/model.pt": "ab" * 32}
    other = row(7_526_000, "V0c0")
    other["cfg"]["ctrl"]["pt"] = str(rh.s8.RUNS / "train_V0" / "C9_final.pt")
    with pytest.raises(ValueError, match="is not a pinned policy"):
        rh.model_files([other])
    f = tmp_path / "m.pt"
    f.write_bytes(b"weights")
    import hashlib
    sha = hashlib.sha256(b"weights").hexdigest()
    assert rh.models_bad({str(f): sha}) == [] and rh.models_bad({str(f): "0" * 64, str(tmp_path / "none.pt"): sha}) == [str(f), str(tmp_path / "none.pt")]
    assert "2 FAILED" in capsys.readouterr().out


def test_every_slice_has_one_machine(rh):
    assert sorted(rh.MADE_ON) == list(range(28)) and sum(len(ks) for _, ks in rh.MACHINES.values()) == 28
    assert {rh.MADE_ON[(s - rh.SEED0) % rh.SLICES][0] for s in range(7_526_000, 7_526_020)} == set(rh.MACHINES) # the pick reads rows of all seven


def test_run_sends_the_stored_jobs_through_the_benchmark_s_run_function_and_compares(rh, tmp_path, monkeypatch, capsys):
    rows = table(rh)
    src = tmp_path / "rows.jsonl"
    src.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "out"
    monkeypatch.setattr(rh, "models_bad", lambda files: [])
    assert rh.main(["pick", str(out), "--stored", str(src)]) == 0
    shipped = out / "stored_300.jsonl"
    assert [json.loads(x)["name"] for x in shipped.read_text().splitlines()] == [r["name"] for r in rh.pick(rows)]
    calls, raising = [], {"nominal|7526002|nc"}

    def run(todo, f, w):
        calls.append((len(todo), w))
        with f.open("a") as h:
            for name, c, q, seed, rd in todo:
                old = next(r for r in rows if r["name"] == name)
                assert (c, q, seed, rd) == (old["cfg"], old["q"], old["seed"], str(out / "rd"))
                if name not in raising:
                    h.write(json.dumps(copy.deepcopy(old) | {"health": health()}) + "\n")
        return [j for j in todo if j[0] in raising]

    def done_names(f):
        return {json.loads(x)["name"] for x in f.read_text().splitlines()} if f.exists() else set()
    monkeypatch.setitem(sys.modules, "evaluate_slice", SimpleNamespace(run=run, done_names=done_names))
    monkeypatch.setattr(rh, "this_cpu", lambda: "AMD EPYC test")
    with pytest.raises(SystemExit, match="run needs --workers"):
        rh.main(["run", str(out), "--stored", str(shipped)])
    assert rh.main(["run", str(out), "--workers", "7", "--stored", str(shipped)]) == 1
    text = capsys.readouterr().out
    assert calls == [(300, 7)] and "runs that raised: 1 ['nominal|7526002|nc']" in text and "replay on AMD EPYC test: 299 fresh rows of 300 picked" in text
    res = json.loads((out / "replay_health.json").read_text())
    assert not res["ok"] and res["missing"] == ["nominal|7526002|nc"] and res["exact"] == 299
    raising.clear()
    assert rh.main(["run", str(out), "--workers", "3", "--stored", str(shipped)]) == 0 # a second call runs only what is missing
    assert calls[-1] == (1, 3) and json.loads((out / "replay_health.json").read_text())["exact"] == 300
    monkeypatch.setattr(rh, "this_cpu", lambda: "the laptop")
    assert rh.main(["compare", str(out), "--stored", str(src)]) == 0
    assert "replay on AMD EPYC test:" in capsys.readouterr().out # the machine that ran, not the one that compares


# on the stored benchmark rows

@pytest.fixture(scope="module")
def stored_nominal():
    for m in ("study", "replay_health"):
        sys.modules.pop(m, None)
    sys.path[:0] = PATH
    try:
        return __import__("replay_health").load(BASE / "eval_all")
    finally:
        del sys.path[:len(PATH)]
        for m in ("study", "replay_health"):
            sys.modules.pop(m, None)


@stored
def test_the_pick_on_the_stored_rows(rh, stored_nominal):
    assert len(stored_nominal) == 7500
    P = rh.pick(stored_nominal)
    assert [r["name"] for r in P] == [f"nominal|{s}|{a}" for s in range(7_526_000, 7_526_020) for a in rh.bench_arms()]
    assert all(r["seed"] == rh.parts(r["name"])[1] and r["q"] == r["cfg"]["ramp"][0] and "health" not in r for r in P)
    files = rh.model_files(P)
    assert len(files) == 11 and sum(f.endswith("_final.pt") for f in files) == 10
    lines = {}
    for k in range(20):
        for x in (BASE / "eval_all" / f"b_{k}.jsonl").read_text().splitlines():
            if '"nominal|' in x:
                lines[json.loads(x)["name"]] = x
    assert all(json.dumps(r) == lines[r["name"]] for r in P) # stored_300.jsonl holds the stored lines as they are


@stored
def test_the_stored_configurations_are_the_benchmark_s_own_jobs(rh, stored_nominal, monkeypatch):
    """A job built from a stored row is the job the benchmark built, after the JSON round trip the row went through."""
    P = rh.pick(stored_nominal)
    study = sys.modules["study"]
    spec = next(r for r in P if r["name"].endswith("|MPC-F2"))["cfg"]["ctrl"]["mpcf"]
    monkeypatch.setattr(study, "mpc_spec", lambda: {"model": spec["model"], "model_sha256": spec["model_sha256"]})
    J = {j[0]: j for j in study.jobs([study.bench_scenario(s) for s in range(7_526_000, 7_526_020)], study.bench_arms(), "rd")}
    assert len(J) == 300
    for r in P:
        name, c, q, seed, rd = rh.job(r, "rd")
        assert (c, q, seed) == (json.loads(json.dumps(J[name][1])), J[name][2], J[name][3]), name


@stored
def test_the_comparison_on_the_stored_rows(rh, stored_nominal, capsys):
    P = rh.pick(stored_nominal)
    F = {r["name"]: copy.deepcopy(r) | {"health": health()} for r in P}
    assert rh.compare(P, F)["ok"]
    F["nominal|7526017|M5c3"]["all_delay"] += 1.0
    F["nominal|7526017|M5c3"]["dem_per_min"][0] += 1
    res = rh.compare(P, F)
    assert not res["ok"] and res["exact"] == 299 and sorted(d[0] for d in res["differing"]["nominal|7526017|M5c3"]) == ["all_delay", "dem_per_min[0]"]
    assert "DIFFERS nominal|7526017|M5c3 (policy; stored on b0, AMD EPYC 7K62 48-Core Processor): 2 keys" in capsys.readouterr().out


@stored
def test_the_machine_table_is_the_baseline_s_record(rh):
    for m, (cpu, ks) in rh.MACHINES.items():
        f = BASE / "laptop" / "status.txt" if m == "laptop" else BASE / "machines" / m / "fetched" / "machine" / "status.txt"
        text = f.read_text()
        assert tuple(sorted(int(k) for k in re.findall(r" ok slice (\d+) rows=", text))) == ks, m
        if m != "laptop":
            assert f"code 946df1477a6ee897550c65b484a8e6ea2f93c4db cpu {cpu} workers" in text, m


@stored
def test_the_laptop_s_cpu_is_the_protocol_s_and_this_machine_s(rh):
    cpu = rh.MACHINES["laptop"][0]
    assert "cpu" not in (BASE / "laptop" / "status.txt").read_text() # the laptop's status file names no CPU
    assert "the laptop (i9-13980HX)" in (BASE / "protocols" / "t1116_bench.md").read_text() and cpu.endswith(" i9-13980HX")
    if "i9-13980HX" not in rh.this_cpu():
        pytest.skip("not on the laptop: its full model string cannot be read here")
    assert cpu == rh.this_cpu()


@stored
def test_the_laptop_holds_the_model_files_the_pick_names(rh, stored_nominal, capsys):
    files = rh.model_files(rh.pick(stored_nominal))
    if not all(os.path.exists(f) for f in files):
        pytest.skip("the model files are not at their stored paths on this machine")
    assert rh.models_bad(files) == []
