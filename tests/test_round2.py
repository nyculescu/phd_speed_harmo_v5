"""Round 2 (round_2.md): unit tests of the new classes, cma2's round-2 options and decide2's rules, on planted rows."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "analysis/round2"), str(ROOT / "analysis/round1"), str(ROOT)]

import cma2  # noqa: E402
import decide2 as dc  # noqa: E402
from v5b2.freeway import environments as be, train_per_cav as ct  # noqa: E402

E3 = ROOT / "analysis/round2/3e"
FINAL_RUNS = Path("/home/catalin/work/phd/v5b1_runs/round2_remote/cma3e/final_runs.jsonl")


class FakeNet:
    def __init__(self, logits):
        self.l = torch.tensor(logits, dtype=torch.float32)

    def logits(self, x):
        return self.l.repeat(len(x), 1)


class FakeMember:
    def __init__(self, logits):
        self.net = FakeNet(logits)


def obs(xs, due=None):
    lo = np.zeros((len(xs), 16), np.float32)
    lo[:, 0] = np.array(xs) / 1000.0
    return ([f"v{i}" for i in range(len(xs))], lo, None, np.ones(len(xs), bool) if due is None else np.array(due))


def test_tailmean_mean_of_probabilities():
    t = ct.TailMean.__new__(ct.TailMean)
    # member 1 prefers level 0 strongly; member 2 prefers level 1 mildly: the mean probability picks level 0
    t.members = [FakeMember([4.0, 0.0, 0.0, 0.0]), FakeMember([0.0, 0.5, 0.0, 0.0])]
    assert set(t(obs([0, 1])).values()) == {0}
    t.members = [FakeMember([0.0, 2.0, 0.0, 0.0]), FakeMember([0.0, 2.0, 0.0, 0.0])]
    assert set(t(obs([0])).values()) == {1}
    assert t(obs([0], due=[False])) == {}


def test_zoneswitch_sides():
    rule = lambda o: {v: 7 for v in o[0]}
    pol = lambda o: {v: 9 for v, d in zip(o[0], o[3]) if d}
    sw = ct.ZoneSwitch(rule, pol, 594.72)
    out = sw(obs([100.0, 594.71, 594.72, 1500.0], due=[True, False, True, False]))
    assert out == {"v0": 7, "v1": 7, "v2": 9}     # upstream: the rule for every vehicle; downstream: the policy for due vehicles only
    assert ct.ZoneSwitch(rule, pol, -1e9)(obs([100.0, 2000.0])) == {"v0": 9, "v1": 9}
    assert ct.ZoneSwitch(rule, pol, 1e9)(obs([100.0, 2000.0])) == {"v0": 7, "v1": 7}


def test_zone_own_state_matches_old_code():
    zones = json.load(open(E3 / "final.json"))["pick"]["params"]
    r = be.ZoneOwnState(zones)
    rng = np.random.default_rng(1)
    lo = rng.random((500, 16)).astype(np.float32)
    lo[:, 0] = rng.uniform(-0.5, 3.0, 500)
    lo[:, 2] = rng.random(500) > 0.8
    out = r(([f"v{i}" for i in range(500)], lo))
    z = be.zone_of_3e(lo[:, 0] * 1000.0, lo[:, 2])
    hit = (lo[:, 4] * (100.0 / 3.6) < r.th[z]) & (lo[:, 15] * 40.0 >= r.crowd[z])
    assert list(out.values()) == np.where(hit, r.level[z], r.free[z]).tolist()


def test_cma2_defaults_reproduce_3e_objective():
    """With the defaults, the objective on 3E's stored final rows reproduces final.json."""
    if not FINAL_RUNS.exists():
        pytest.skip("3E's final rows not on this machine")
    rows = [json.loads(x) for x in open(FINAL_RUNS)]
    fin = json.load(open(E3 / "final.json"))
    ref = [r for r in rows if r["name"] == "ref"]
    for c in fin["candidates"]:
        o = cma2.objective([r for r in rows if r["name"] == c["name"]], ref)
        assert o["loss"] == pytest.approx(c["loss"], abs=1e-9)


def test_cma2_seed_block_and_start():
    with pytest.raises(SystemExit):
        cma2.check_seeds([7_440_740])
    cma2.check_seeds([7_440_740, 7_440_779], cma2.block_of("7440740-7440779"))
    with pytest.raises(SystemExit):
        cma2.check_seeds([7_440_739], cma2.block_of("7440740-7440779"))
    x = cma2.decode(cma2.start("os0_10_10"))
    assert x[1]["level"] == 0 and x[1]["th"] == 10.0 and x[1]["crowd"] == 10 and x[0]["th"] == 1.0


def test_cma2_shortlist_norm_and_convergence():
    recs = [{"gen": g, "idx": i, "loss": base + i, "params": [{"g": g, "i": i}]} for g, base in ((0, 0.0), (1, -30.0)) for i in range(3)]
    raw = cma2.shortlist(recs, 2, "raw")
    norm = cma2.shortlist(recs, 2, "norm")
    assert [(r["gen"], r["idx"]) for r in raw] == [(1, 0), (1, 1)]
    assert {(r["gen"], r["idx"]) for r in norm} == {(0, 0), (1, 0)}     # each generation's best ranks first once the window median is removed
    c = cma2.convergence([{"gen": g, "loss": -g} for g in range(20)])
    assert c["still_falling"] and c["generations"] == 20


def rows(vals: dict, key="all_delay", n=40, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    base = rng.uniform(900, 1100, n)
    return {s: {"seed": s, key: float(base[s] * vals) + rng.normal(0, noise), "ttc_net": float(base[s] * vals)} for s in range(n)}


def table(spec: dict) -> dict:
    """spec: (cell, name) -> (delay factor, ttc factor), paired over 40 seeds with a shared base."""
    rng = np.random.default_rng(3)
    base_d, base_t = rng.uniform(900, 1100, 40), rng.uniform(900, 1100, 40)
    T = {}
    for (c, n), (fd, ft) in spec.items():
        T[(f"{c}|{n}", 5300.0)] = {s: {"seed": s, "all_delay": float(base_d[s] * fd), "ttc_net": float(base_t[s] * ft), "passed": 2000.0,
                                       "b3_step": 100.0, "collisions": 0.0, "alks_full_moving": 0.0} for s in range(40)}
    return T


def test_paths_and_harm():
    T = table({("X1", "k"): (0.97, 1.05), ("X1", "w"): (1.0, 1.0), ("X1", "b"): (1.015, 0.85), ("X1", "h"): (1.03, 0.9), ("X1", "t"): (1.0, 1.15)})
    A = lambda n: T[(f"X1|{n}", 5300.0)]
    a = dc.paths(A("k"), A("w"), dc.P95)
    assert a["a"] and not a["b"] and not a["harm"]
    b = dc.paths(A("b"), A("w"), dc.P95)
    assert b["b"] and not b["a"] and not b["harm"]     # 15 % less TTC at 1.5 % more delay: path (b), within the 2 % harm margin
    h = dc.paths(A("h"), A("w"), dc.P95)
    assert h["harm"] and not h["b"]                      # 3 % more delay, CI clear: harm
    t = dc.paths(A("t"), A("w"), dc.P95)
    assert t["harm"] and not t["better"]                 # 15 % more TTC: harm
    assert b["score"] == pytest.approx(max(b["delay"][0] / 2, b["ttc"][0] / 10))


def test_levels_and_ranking():
    assert dc.bonferroni(4) == pytest.approx((0.625, 99.375))
    assert dc.bonferroni(6)[1] == pytest.approx(100 - 2.5 / 6)
    res = {"2b": {"advances": True, "count": 10, "score": 1.0}, "1b": {"advances": True, "count": 10, "score": 2.0},
           "1d": {"advances": True, "count": 9, "score": 9.0}, "rep": {"advances": False, "count": 10, "score": 9.0}}
    assert dc.finalists(res) == ["1b", "2b"]
    res["2b"]["score"] = 2.0
    assert dc.finalists(res) == ["2b", "1b"]     # full tie: the Arms table's order


def test_follows():
    mk = lambda better, harm, cells, learners, score: {"T1": {"X1": {"t1_better": better, "harm": harm}, "X2": {"t1_better": False, "harm": False}},
                                                      "t2_cells": cells, "t2_learners": learners, "score": score}
    assert dc.follows({"2b": mk(True, False, 1, 5, 1.0)}, 2)["incumbent"] == "v3w"
    assert dc.follows({"2b": mk(True, False, 2, 9, 1.0), "1b": mk(True, False, 2, 10, 0.5)}, 2)["incumbent"] == "1b"
    assert dc.follows({"2b": mk(True, True, 2, 10, 1.0)}, 0)["incumbent"] == "v3w"


def test_share_ci():
    s = dc.share_ci(np.array([1.0] * 11 + [0.0] * 9))
    assert s[0] == pytest.approx(0.55) and s[1] < 0.55 < s[2]


def test_checkpoint_rule():
    # u250 within 2 % of os1_15_10 in both cells, u500 in one: u250; equal counts: fewer TTC seconds; full tie: u500
    T = table({("X1", "os1_15_10"): (1.0, 1.0), ("X2", "os1_15_10"): (1.0, 1.0),
               ("X1", "w0u250"): (1.01, 0.8), ("X2", "w0u250"): (1.01, 0.8), ("X1", "w0u500"): (1.01, 0.7), ("X2", "w0u500"): (1.05, 0.7),
               ("X1", "w1u250"): (1.0, 0.8), ("X2", "w1u250"): (1.0, 0.8), ("X1", "w1u500"): (1.0, 0.7), ("X2", "w1u500"): (1.0, 0.7),
               ("X1", "w2u250"): (1.0, 0.7), ("X2", "w2u250"): (1.0, 0.7), ("X1", "w2u500"): (1.0, 0.7), ("X2", "w2u500"): (1.0, 0.7)})
    assert [dc.d1.choose(T, "w", i) for i in range(3)] == [250, 500, 500]


def test_floor_kill_on_u500_and_e3_counting(monkeypatch):
    spec = {}
    for c in ("X1", "X2"):
        spec |= {(c, "p333"): (1.0, 1.0), (c, "nc"): (1.3, 0.6), (c, "os1_15_10"): (1.02, 0.8), (c, "3e"): (1.03, 0.7)}
        for i in range(5):
            spec |= {(c, f"w{i}u250"): (1.0, 0.6), (c, f"w{i}u500"): (1.0, 0.6), (c, f"b{i}u250"): (0.97, 0.6), (c, f"b{i}u500"): (0.97, 0.95)}
    T = table(spec)
    for k in list(T):
        for s in T[k]:
            T[k][s].update({"sev3": 1.0, "alks_full_moving": 0.0})
    monkeypatch.setattr(dc, "e3_rules", lambda cell: {"3e": []})
    st = dc.e3_status(T, "X1")
    assert not st["3e"]["counts"]     # 3 % more delay than p333: outside the 2 % filter
    o2 = {"cells": {c: {"forms": {"uniform": "p333", "own": "os1_15_10", "3e": "3e"}} for c in ("X1", "X2")}, "ctrl": {}}
    r = dc.advance(T, "2b", {i: 250 for i in range(5)}, {i: 250 for i in range(5)}, o2)
    assert r["better"] == ["X1", "X2"] and r["floor_kill"] == ["X1", "X2"] and not r["advances"]     # u500: only 5 % fewer TTC than p333


def test_cma2_admit_pick(tmp_path):
    rows = lambda name, d, c: [{"name": name, "q": 5300.0, "seed": s, "all_delay": 100.0 * d, "ttc_net": 100.0, "collisions": c if s == 0 else 0.0,
                                "passed": 1.0, "teleports": 0.0, "alks_b45_step": 0.0, "alks_full_events": 0.0, "finished_pct": 100.0} for s in range(3)]
    ref = rows("ref", 1.0, 0.0)
    a = cma2.objective(rows("a", 1.03, 0.0), ref, cap=1.0)
    b = cma2.objective(rows("b", 1.015, 0.0), ref, cap=1.0)
    assert a["per_level"]["5300.0"]["delay_pct"] == pytest.approx(3.0) and b["per_level"]["5300.0"]["delay_pct"] == pytest.approx(1.5)
    assert a["delay_over"] == pytest.approx(2.0) and b["delay_over"] == pytest.approx(0.5)     # the +1 % hinge


def test_thesis_reading_v459():
    import thesis2
    spec = {}
    for c in ("X1", "X2"):
        spec |= {(c, "nc"): (1.0, 1.0), (c, "p333"): (0.95, 1.0), (c, "a0"): (0.85, 1.05), (c, "a1"): (0.85, 1.12), (c, "a2"): (0.8, 1.2)}
    T = table(spec)
    r = thesis2.reading(T, {"arm": ["a0", "a1", "a2"]}, ["p333"], dc.bonferroni(4))
    x, p = r["cells"]["X1"]["arm"], r["cells"]["X1"]["p333"]
    assert x["delay_ok"] and x["ttc_harmed"] and not x["met"]      # arm mean: 16.7 % less delay but 12.3 % more TTC, CI clear: harmed
    assert x["policies_met"] == 1                                   # a0 meets; a1 (12 % more TTC) and a2 (20 %) are harmed
    assert not p["delay_ok"] and not p["met"]                       # 5 % less delay is below the 10 % bar
    assert r["label"] == thesis2.LABEL


def test_run_snippet_names_modules_that_exist():
    """The snapshot runner is held in a string, so no import check sees it: what it imports and calls must exist in this tree."""
    import ast
    import importlib
    import inspect
    import common2e
    tree = ast.parse(common2e.RUN_SNIPPET)
    names = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            names |= {a.asname or a.name: importlib.import_module(a.name) for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            mod = importlib.import_module(n.module)
            names |= {a.asname or a.name: getattr(mod, a.name) if hasattr(mod, a.name) else importlib.import_module(f"{n.module}.{a.name}") for a in n.names}
    assert names["ps"].__file__ == str(ROOT / common2e.RUN_MODULE)
    used = {(n.value.id, n.attr) for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in names}
    assert ("ps", "matrix") in used and all(hasattr(names[m], a) for m, a in used), used
    inspect.signature(names["ps"].matrix).bind({}, (5300.0,), [1], Path("rows.jsonl"), 1, "rd") # the call the snippet makes


def snapshot(d: Path, module: str) -> Path:
    """A stand-in for a frozen commit: its runner module records the call instead of simulating."""
    f = d / module
    f.parent.mkdir(parents=True)
    for p in f.relative_to(d).parents:
        if str(p) != ".":
            (d / p / "__init__.py").write_text("")
    f.write_text("import json\ndef matrix(arms, levels, seeds, out, workers, rd):\n"
                 "    out.write_text(json.dumps({'arms': arms, 'levels': list(levels), 'seeds': seeds, 'workers': workers, 'rd': rd}) + '\\n')\n")
    (d / "COMMIT").write_text("abc1234" + "0" * 33 + "\n")
    return d


def test_run_arms_runs_the_snippet_in_a_snapshot(tmp_path, monkeypatch):
    import common2e
    code = snapshot(tmp_path / "code_abc1234", common2e.RUN_MODULE)
    monkeypatch.setattr(common2e, "has_run_module", lambda commit: True)
    monkeypatch.setattr(common2e, "freeze", lambda commit, run_commit: code)
    monkeypatch.setattr(common2e, "PY", sys.executable)
    out = tmp_path / "out"
    files = common2e.run_arms({"eval": {"X1|nc": {"geom": "r2m3"}}, "5f9f5d3": {}}, (5300.0,), range(3), out, 2, "abc1234", log=lambda s: None)
    assert files == [out / "rows_abc1234.jsonl"]
    assert json.loads(files[0].read_text()) == {"arms": {"X1|nc": {"geom": "r2m3"}}, "levels": [5300.0], "seeds": [0, 1, 2], "workers": 2, "rd": str(out / "rd")}


def test_run_arms_refuses_a_snapshot_of_the_old_layout_before_any_run(tmp_path, monkeypatch):
    """The trained candidates' branches hold v5b/fleet/plant_sweep.py: the stop names the commit whose runner can run them, and comes
    before any snapshot is frozen under the run folder or anything is written."""
    import common2e
    frozen = []
    monkeypatch.setattr(common2e, "has_run_module", lambda commit: commit == "abc1234")
    monkeypatch.setattr(common2e, "freeze", lambda commit, run_commit: frozen.append(commit))
    monkeypatch.setattr(common2e, "PY", sys.executable)
    with pytest.raises(SystemExit) as e:
        common2e.run_arms({"eval": {"X1|nc": {}}, "5f9f5d3": {"X1|b0u500": {}}}, (5300.0,), [1], tmp_path / "out", 1, "abc1234", log=lambda s: None)
    assert str(e.value).startswith("5f9f5d3: ") and "6c49e7e" in str(e.value) and "abc1234" not in str(e.value)
    assert frozen == [] and not (tmp_path / "out").exists()


def test_run_arms_layout_check_reads_the_repository():
    import subprocess
    import common2e
    if subprocess.run(["git", "-C", common2e.GIT, "rev-parse", "--git-dir"], capture_output=True).returncode != 0:
        pytest.skip("the repository that holds the candidates' branches is not on this machine")
    assert common2e.has_run_module("07cb891") and not common2e.has_run_module("5f9f5d3") and not common2e.has_run_module("0" * 40)


E3_OWN = ROOT / "analysis/data/commits/d2d0d04/docs/research/round2/cma2.py"


def test_3e_class_is_unchanged_against_the_tracked_copy_of_its_own_code():
    """check2's identity no longer needs commit d2d0d04, which is not an ancestor of this branch."""
    import inspect
    import check2
    assert check2.E3_OLD == E3_OWN and check2.e3_class_unchanged()
    src = inspect.getsource(check2.identity)
    assert "d2d0d04" not in src and '"git"' not in src


def test_3e_class_check_sees_a_changed_method(monkeypatch):
    import check2

    class Changed(be.ZoneOwnState):
        def __init__(self, zones: list):
            self.th = None

        def __call__(self, o: tuple) -> dict:
            return {}

    monkeypatch.setattr(be, "ZoneOwnState", Changed)
    assert not check2.e3_class_unchanged()


def test_3e_meta_records_the_tracked_copy_of_its_own_cma2(tmp_path):
    """3E's stored meta.json and final.json carry no commit; their hash is that of cma2.py at d2d0d04, kept as a tracked copy."""
    import hashlib
    from types import SimpleNamespace
    own = hashlib.sha256(E3_OWN.read_bytes()).hexdigest()
    meta, fin = json.loads((E3 / "meta.json").read_text()), json.loads((E3 / "final.json").read_text())
    assert meta["cma2_sha256"] == fin["code"]["cma2_sha256"] == own and meta["commit"] is None
    assert cma2.code_id()["cma2_sha256"] != own # so this cma2.py must refuse to continue 3E's search, and say which file can
    (tmp_path / "meta.json").write_text(json.dumps(meta))
    with pytest.raises(SystemExit) as e:
        cma2.final(SimpleNamespace(out=str(tmp_path), final=5, workers=1))
    assert "cma2_sha256" in str(e.value) and own in str(e.value)


def test_cma2_final_picks_on_the_tuning_seeds(tmp_path):
    """E2: --final re-scores on the pool the search drew its windows from, not on separate validation seeds, and the text says so."""
    from types import SimpleNamespace
    seen = []

    def fake(jobs, workers):
        for name, cfg, q, seed, rd in jobs:
            seen.append(seed)
            lv = 15 if "zone_own_state" not in cfg["ctrl"] else sum(z["level"] for z in cfg["ctrl"]["zone_own_state"]["zones"])
            yield (name, q, seed), {"q": q, "seed": seed, "ttc_net": 1000.0 - 5.0 * (15 - lv) + (seed % 7) * 0.1, "all_delay": 2.0e5, "collisions": 0.0, "passed": 3000.0,
                                    "teleports": 0.0, "alks_b45_step": 0.0, "alks_full_events": 0.0, "finished_pct": 99.0}

    a = SimpleNamespace(out=str(tmp_path), seeds="7440700-7440707", seeds_per_gen=4, levels="5300", cond="T", pop=4, gens=2, sigma=0.25, cma_seed=1, cap=2.0,
                        w_delay=5.0, w_coll=5.0, ref=cma2.RULE, start=cma2.RULE, seed_block="7440700-7440739", shortlist="raw", admit_cap=None, workers=1)
    cma2.search(a, jobs_runner=fake)
    searched = set(seen)
    seen.clear()
    cma2.final(SimpleNamespace(out=str(tmp_path), final=2, workers=1), jobs_runner=fake)
    assert set(seen) == set(cma2.ints(a.seeds)) and searched <= set(seen)
    fin = json.loads((tmp_path / "final.json").read_text())
    assert fin["seeds"] == a.seeds and fin["n_seeds"] == 8
    text = (ROOT / "analysis/round2/cma2.py").read_text()
    assert "the pick is made on validation seeds" not in text and "not made on separate\nvalidation seeds" in text


# Modules that a shell one-liner imports and this tree lacks, with the reason.
SHELL_MISSING = {("analysis/round2/chain2r.sh", "common2"): "common2.py exists only on the trained candidates' branches (5f9f5d3, 5c10e6f, e8107fc, 66fa146, 08786f1)"}


SHELL_PY = (r"\$V?PY", "python3?", r'"\$1"') # the ways the scripts name the interpreter before -c


def shell_python(text: str) -> list:
    """The Python code of every python -c string of a shell script, as (line, code). Bash's escapes inside double quotes are undone,
    and every shell expansion ($X, ${X}, $(...)) becomes [0], which is valid wherever the scripts place one."""
    import re
    out = []
    for m in re.finditer(rf"(?:{'|'.join(SHELL_PY)}) -c ([\"'])", text):
        i, code = m.end(), []
        if m.group(1) == "'":
            code.append(text[i:text.index("'", i)])
        while m.group(1) == '"':
            c = text[i]
            if c == '"':
                break
            if c == "\\" and text[i + 1] in '$`"\\\n':
                code.append("" if text[i + 1] == "\n" else text[i + 1])
                i += 2
            elif c == "$" and text[i + 1] in "({":
                j, depth = i + 1, 0
                while True:
                    depth += {text[i + 1]: 1, ")" if text[i + 1] == "(" else "}": -1}.get(text[j], 0)
                    j += 1
                    if depth == 0:
                        break
                code.append("[0]")
                i = j
            elif x := re.match(r"\$(\w+|[#?@*$!])", text[i:]):
                code.append("[0]")
                i += len(x.group(0))
            else:
                code.append(c)
                i += 1
        out.append((text[:m.start()].count("\n") + 1, "".join(code)))
    return out


def top_names(f: Path) -> set:
    """Names a Python file binds at module level, read from its source without importing it."""
    import ast
    names, todo = set(), list(ast.parse(f.read_text()).body)
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            names |= {a.asname or a.name.split(".")[0] for a in n.names}
        elif isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                names |= {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
        elif isinstance(n, (ast.If, ast.Try, ast.With, ast.For)):
            todo += [*n.body, *getattr(n, "orelse", []), *getattr(n, "finalbody", []), *(y for h in getattr(n, "handlers", []) for y in h.body)]
    return names


def shell_faults(rel: str, text: str) -> list:
    """What a script's python -c strings get wrong: a syntax error, a module that is neither installed nor a file of this tree, or a
    name that a tree module does not define."""
    import ast
    import importlib.util
    sh = ROOT / rel
    dirs = (sh.parent, ROOT / "analysis/round1", ROOT / "analysis/round2", ROOT / "analysis/conf3", ROOT)
    faults = []
    for line, code in shell_python(text):
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            faults.append((rel, line, f"syntax: {e.msg}"))
            continue
        mods = {}
        for n in ast.walk(tree):
            pairs = [(a.name, a.asname or a.name, None) for a in n.names] if isinstance(n, ast.Import) else \
                [(n.module, None, a.name) for a in n.names] if isinstance(n, ast.ImportFrom) else []
            for mod, bound, name in pairs:
                if (rel, mod) in SHELL_MISSING:
                    continue
                path = mod.replace(".", "/")
                f = next((d / p for d in dirs for p in (f"{path}.py", f"{path}/__init__.py") if (d / p).is_file()), None)
                if f is None:
                    if importlib.util.find_spec(mod) is None:
                        faults.append((rel, line, f"no module {mod}"))
                    continue
                if name is not None and name not in top_names(f) and not (f.parent / path.split("/")[-1] / f"{name}.py").is_file():
                    faults.append((rel, line, f"{mod} has no {name}"))
                if bound is not None and "." not in mod:
                    mods[bound] = f
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in mods and n.attr not in top_names(mods[n.value.id]):
                faults.append((rel, line, f"{n.value.id} has no {n.attr}"))
    return faults


def test_shell_one_liners_parse_and_name_what_exists():
    """Code held in the strings of the shell scripts: each python -c string parses, imports modules that exist, and uses only names its
    modules of this tree define."""
    seen, faults = 0, []
    for sh in sorted((ROOT / "analysis").rglob("*.sh")) + sorted((ROOT / "toolchain").rglob("*.sh")):
        text = sh.read_text()
        seen += len(shell_python(text))
        faults += shell_faults(sh.relative_to(ROOT).as_posix(), text)
    assert seen > 40 and faults == []
    planted = ('A=$($PY -c "import json, common1; print(json.dumps(common1.NO_SUCH_LEVELS))")\n'
               'B=$($VPY -c "import nosuchmodule")\nC=$(python3 -c "from common2e import nothing_here")\n'
               '$PY -c "import math; print(math.ceil($2/$W) + \\"x\\")"\n$PY -c "print((1)"\n"$1" -c \'import platform\'\n')
    assert shell_faults("analysis/round1/chain1.sh", planted) == [("analysis/round1/chain1.sh", 1, "common1 has no NO_SUCH_LEVELS"),
                                                                   ("analysis/round1/chain1.sh", 2, "no module nosuchmodule"),
                                                                   ("analysis/round1/chain1.sh", 3, "common2e has no nothing_here"),
                                                                   ("analysis/round1/chain1.sh", 5, "syntax: '(' was never closed")]
    assert [c for _, c in shell_python(planted)][3:] == ['import math; print(math.ceil([0]/[0]) + "x")', "print((1)", "import platform"]


def test_round_2_chain_stops_first_for_candidates_of_the_old_layout(monkeypatch):
    """Round 2 evaluated each trained candidate from its own branch's snapshot. Those branches hold the layout before v5b2, so this
    chain stops before its first step or write and names the commit that can repeat the evaluation."""
    import subprocess
    import common2e
    lines = [x for x in (ROOT / "analysis/round2/chain2.sh").read_text().splitlines() if not x.lstrip().startswith("#")]
    guard = [i for i, x in enumerate(lines) if "old_layout_candidates()" in x or (x.startswith('[ -z "$OLD" ]') and "6c49e7e" in x and "exit 6" in x)]
    first = min(i for i, x in enumerate(lines) if x.startswith(("say ", "step ", "watchdog &", "search ")))
    assert len(guard) == 2 and max(guard) < first
    if subprocess.run(["git", "-C", common2e.GIT, "rev-parse", "--git-dir"], capture_output=True).returncode != 0:
        pytest.skip("the repository that holds the candidates' branches is not on this machine")
    assert common2e.old_layout_candidates() == sorted(common2e.TRAINED) # all five: 1b, 1d, 2b, ahead, rep
    monkeypatch.setattr(common2e, "TRAINED", {"new": ("n", "07cb891", None), "old": ("o", "5f9f5d3", None), "gone": ("g", "0" * 40, None)})
    assert common2e.old_layout_candidates() == ["gone", "old"]


def run_row(fatal=None, **k):
    """A row as run_one returns it; fatal adds the runner's health field with those FAIL codes."""
    r = {"name": "X2|p333", "q": 5300.0, "seed": 7_440_200, "all_delay": 1e5, "ttc_net": 1500.0, "collisions": 0.0, "passed": 7000.0,
         "teleports": 0.0, "alks_b45_step": 3.2, "alks_full_events": 1.0, "finished_pct": 98.0, **k}
    return r | ({"health": {"status": "FAIL" if fatal else "OK", "fatal": list(fatal), "first_fail": [[c, 600.0, "planted"] for c in fatal]}}
                if fatal is not None else {})


def test_cma2_slim_reads_by_the_shared_rule():
    """F6: slim read an absent or None value as 0.0. A first-hit counter that never fired is absent and reads 0; a None, or any other
    absent key, stops the search. On a complete row the values are those of the old reading."""
    r = run_row()
    assert cma2.slim(r) == {"q": r["q"], "seed": r["seed"], **{k: float(r.get(k) or 0.0) for k in cma2.KEYS}}
    assert cma2.slim({k: v for k, v in r.items() if k not in ("alks_b45_step", "alks_full_events")})["alks_full_events"] == 0.0
    with pytest.raises(ValueError, match="all_delay is None"):
        cma2.slim(r | {"all_delay": None})
    with pytest.raises(ValueError, match="ttc_net is absent"):
        cma2.slim({k: v for k, v in r.items() if k != "ttc_net"})


def test_cma2_runs_stop_on_a_fatal_health_code(monkeypatch):
    """F2: run_one records the runner's health in the row, and only matrix stopped on a fatal code. A search run stops too."""
    from v5b2.freeway import evaluate as ps
    a = ("X2|p333", {}, 5300.0, 7_440_200, "rd")
    for fatal in (None, []):
        monkeypatch.setattr(ps, "run_one", lambda a, f=fatal: run_row(f))
        assert cma2.run_cfg(a)["all_delay"] == 1e5
    monkeypatch.setattr(ps, "run_one", lambda a: run_row(["H-R1"]))
    with pytest.raises(RuntimeError, match=r"HEALTH FAIL .*\['H-R1'\]"):
        cma2.run_cfg(a)


def test_round_2_check_and_measurement_runs_stop_on_a_fatal_health_code(monkeypatch):
    import check2
    import measure2
    from v5b2.freeway import evaluate as ps
    monkeypatch.setattr(be, "OwnState", be.OwnState) # run_swap replaces the class; this puts it back after the test
    a = ("X2|p333", {}, 5300.0, 7_440_200, "rd")
    for f in (check2.run1, check2.run_swap, measure2._run):
        monkeypatch.setattr(ps, "run_one", lambda a: run_row([]))
        assert f(a)["health"]["fatal"] == []
        monkeypatch.setattr(ps, "run_one", lambda a: run_row(["H-E4"]))
        with pytest.raises(RuntimeError, match="HEALTH FAIL .*H-E4"):
            f(a)


def test_snapshot_runs_stop_on_a_fatal_health_code_and_pass_rows_without_the_field(monkeypatch):
    """importance2 and smoke2 run inside frozen snapshots, whose evaluate may predate the health field and health_fatal."""
    import importance2
    import smoke2
    from v5b2.freeway import evaluate as ps
    monkeypatch.setattr(ct, "Greedy", ct.Greedy) # traced() replaces the class; this puts it back after the test
    monkeypatch.setattr(torch, "set_num_threads", lambda n: None)
    a = ("X2|p333", {}, 5300.0, 7_440_200, "rd")
    runs = (lambda: importance2.traced(a), lambda: smoke2.run(("3e", False, *a, {})))
    for go in runs:
        monkeypatch.setattr(ps, "run_one", lambda a: run_row(["H-R1"]))
        with pytest.raises(RuntimeError, match="HEALTH FAIL .*H-R1"):
            go()
        monkeypatch.setattr(ps, "run_one", lambda a: run_row([]))
        assert go()[0]["health"]["fatal"] == []
    monkeypatch.delattr(ps, "health_fatal")
    monkeypatch.setattr(ps, "run_one", lambda a: run_row())
    assert all("health" not in go()[0] for go in runs)


def test_measure2_same_does_not_report_the_fields_rows_gained_after_the_stored_rows():
    """The pack's smoke compares fresh rows with stored rows, which were made before rows carried the runner's health and the wide
    braking fields."""
    import measure2
    wide = ("b445", "b455", "alks_b445", "alks_b455", "b445_step", "b455_step", "alks_b445_step", "alks_b455_step")
    stored = {"name": "X1|nc", "cfg": {"a": 1}, "passed": 7000.0}
    new = stored | {"cfg": {"a": 1, "measure": "st"}, "m_n_car": 3, "health": {"fatal": []}, **dict.fromkeys(wide, 0.0)}
    assert measure2.same(stored, new) == []
    assert measure2.same(stored, new | {"other": 1, "passed": 6999.0}) == ["passed", "+other"]
