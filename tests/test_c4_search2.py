"""Plant c4, stage 2's search (v5b5_s2.md §6, B3 and B7) on planted rows: seeds and cells, the loss, lost runs, resume, checks,
the pick and the convergence label. A fake runner stands in for SUMO."""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
C4 = ROOT / "analysis" / "c4"
SHARED = ("study", "evaluate_slice", "checks", "s01", "checks01", "s2", "search2", "cma2")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, C4 / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def S():
    keep = list(sys.path)
    for m in SHARED:
        sys.modules.pop(m, None)
    _load("s01")
    _load("s2")
    yield _load("search2")
    for m in SHARED:
        sys.modules.pop(m, None)
    sys.path[:] = keep


def fake_row(j: tuple, fail: dict, fatal: set) -> dict:
    """Metrics from the configuration and the seed: a lower level (longer gap) in more zones lowers close-following and braking
    and raises delay, with seed noise."""
    name, c, q, seed, _ = j
    if fail.get(name, 0) > 0:
        fail[name] -= 1
        raise RuntimeError("planted failure")
    z = c["ctrl"].get("zone_own_state", {}).get("zones")
    lv = np.mean([v["level"] for v in z]) if z else 3.0
    th = np.mean([v["th"] for v in z]) if z else 0.0
    rng = np.random.default_rng([seed, 7])
    n = rng.normal(size=3)
    return {"name": name, "seed": seed, "q": q, "all_delay": 100.0 + 3.0 * (3 - lv) + 0.05 * th + 2.0 * n[0], "ttc3": max(0.0, 60.0 + 8.0 * lv - 0.3 * th + 5.0 * n[1]),
            "b451": max(0.0, 40.0 + 4.0 * lv + 3.0 * n[2]), "fatal": ["H-X"] if name in fatal else [],
            "cfg_sha": hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()}


@pytest.fixture
def fake(S, monkeypatch):
    """Inline runner: evaluate_slice.run as the search calls it, without processes."""
    import evaluate_slice
    ctl = {"fail": {}, "fatal": set(), "n": 0}

    def run(todo, f, w, fn):
        failed = []
        with f.open("a") as out:
            for j in todo:
                try:
                    r = fake_row(j, ctl["fail"], ctl["fatal"])
                except RuntimeError:
                    failed.append(j)
                    continue
                ctl["n"] += 1
                out.write(json.dumps(r) + "\n")
        return failed

    monkeypatch.setattr(evaluate_slice, "run", run)
    monkeypatch.setattr(S, "GENS", 4)
    monkeypatch.setattr(S, "CHECK_AT", (2, 4))
    return ctl


def test_windows_and_cells(S):
    """20 windows of 32 cover the pool once; four scenarios per cell in a window, five per cell in K, twenty in K2; a seed's cell
    is the same in every window that holds it."""
    w = [S.window(g) for g in range(40)]
    assert len({s for x in w[:20] for s in x}) == 640 and w[20] == w[0]
    for x in w[:20]:
        cnt = {}
        for s in x:
            cnt[S.cell_of(s, S.s2.SEEDS_S)["id"]] = cnt.get(S.cell_of(s, S.s2.SEEDS_S)["id"], 0) + 1
        assert sorted(cnt.values()) == [4] * 8
    for block, n in ((S.s2.SEEDS_K, 5), (S.s2.SEEDS_K2, 20)):
        cnt = {}
        for s in block:
            cnt[S.cell_of(s, block)["id"]] = cnt.get(S.cell_of(s, block)["id"], 0) + 1
        assert sorted(cnt.values()) == [n] * 8


def test_start_and_family(S):
    assert S.cma2.decode(S.cma2.encode(S.P333_ZONES)) == S.P333_ZONES
    x = S.s2.s01.scenario(S.s2.SEEDS_S[0])
    for m in S.FAMILY:
        assert S.zone_cfg(S.zones_of(m), S.s2.TUNE[0], x) == S.s2.cfg(m, S.s2.TUNE[0], x)


def test_loss_by_hand(S):
    """Two cells, two seeds each: C and Bk pool sums of medians; H is the mean over cells of max(0, D_c - 1)."""
    R = {("a", 1): {"ttc3": 10, "b451": 4, "all_delay": 100}, ("a", 2): {"ttc3": 20, "b451": 6, "all_delay": 100},
         ("b", 3): {"ttc3": 30, "b451": 2, "all_delay": 50}, ("b", 4): {"ttc3": 50, "b451": 2, "all_delay": 50}}
    A = {("a", 1): {"ttc3": 8, "b451": 4, "all_delay": 104}, ("a", 2): {"ttc3": 16, "b451": 7, "all_delay": 102},
         ("b", 3): {"ttc3": 30, "b451": 1, "all_delay": 50}, ("b", 4): {"ttc3": 46, "b451": 3, "all_delay": 50}}
    p = S.loss(A, R, {"a": [1, 2], "b": [3, 4]})
    C = 100.0 * ((-3.0) + (-2.0)) / (15.0 + 40.0)
    Bk = 100.0 * (0.5 + 0.0) / (5.0 + 2.0)
    H = (max(0.0, 3.0 - 1.0) + 0.0) / 2
    assert p["C"] == pytest.approx(C) and p["Bk"] == pytest.approx(Bk) and p["H"] == pytest.approx(H)
    assert p["loss"] == pytest.approx(C + 0.5 * Bk + 10.0 * H) and p["D"] == pytest.approx(1.5)


def test_lost_reference_and_candidate(S):
    s = S.window(0)
    rows = {}
    for x in s:
        ce = S.cell_of(x, S.s2.SEEDS_S)["id"]
        for m in ("ref", "a", "b"):
            rows[f"{ce}|{x}|{m}"] = {"ttc3": 10.0 + (m == "a"), "b451": 5.0, "all_delay": 100.0}
    ce0 = S.cell_of(s[0], S.s2.SEEDS_S)["id"]
    lost = {f"{ce0}|{s[0]}|ref", f"{S.cell_of(s[1], S.s2.SEEDS_S)['id']}|{s[1]}|b"}
    parts = S.score(["a", "b"], s, S.s2.SEEDS_S, rows, lost)
    assert parts["b"] is None and parts["a"]["C"] == pytest.approx(10.0)
    pen = S.penalise(parts)
    assert pen["b"]["loss"] == pytest.approx(parts["a"]["loss"] + 100.0) and pen["b"]["penalised"]


def test_search_resume_and_pick(S, fake, tmp_path):
    """A short search (4 generations, checks at 2 and 4) replays exactly after a kill, also with a lost run; a fatal code stops it."""
    out = tmp_path / "s"
    fake["fail"] = {f"{S.cell_of(S.window(1)[3], S.s2.SEEDS_S)['id']}|{S.window(1)[3]}|g001i05": 2}
    r = S.search(out, 1, strict=False)
    ev = (out / "evals.jsonl").read_text().splitlines()
    assert len(ev) == 4 * S.POP and json.loads(ev[16 + 5])["penalised"]
    assert [c["gen"] for c in r["checks"]] == [2, 4] and all(len(c["candidates"]) == 6 for c in r["checks"])
    n0 = fake["n"]
    (out / "evals.jsonl").write_text("\n".join(ev[:20]) + "\n")
    (out / "checks.jsonl").write_text("")
    S.search(out, 1, strict=False)
    assert (out / "evals.jsonl").read_text().splitlines() == ev and fake["n"] == n0
    assert [json.loads(x) for x in (out / "checks.jsonl").read_text().splitlines()] == json.loads(json.dumps(r["checks"]))
    names = S.k2_candidates(r["es"], r["checks"])
    assert len(names) <= 12 and set(S.FAMILY) <= set(names) | {"inc0", "inc1"}
    meta = json.loads((out / "meta.json").read_text())
    meta["w_bk"] = 1.0
    (out / "meta.json").write_text(json.dumps(meta))
    with pytest.raises(SystemExit):
        S.search(out, 1, strict=False)


def test_fatal_code_stops(S, fake, tmp_path):
    fake["fatal"] = {f"{S.cell_of(S.window(0)[0], S.s2.SEEDS_S)['id']}|{S.window(0)[0]}|g000i00"}
    with pytest.raises(SystemExit, match="fatal"):
        S.search(tmp_path / "f", 1, strict=False)


def test_too_many_lost_runs_stop_for_a_look(S, fake, tmp_path):
    w0 = S.window(0)
    fake["fail"] = {f"{S.cell_of(s, S.s2.SEEDS_S)['id']}|{s}|g000i0{k}": 2 for k, s in enumerate(w0[:6])}
    with pytest.raises(SystemExit, match="stopped for a look"):
        S.search(tmp_path / "l", 1, strict=False)
    (tmp_path / "l" / "CONTINUE_000").write_text("")
    r = S.search(tmp_path / "l", 1, strict=False)
    assert sum(x["penalised"] for x in r["recs"] if x["gen"] == 0) == 6


def test_pick(S):
    parts = {"m": {"loss": -5.0, "D": 1.5}, "a": {"loss": -3.0, "D": 0.5}, "3e": {"loss": -4.0, "D": 0.9}, "x": None}
    assert S.pick(parts) == {"o2": "3e", "outside_delay_bound": False, "stored_member": True}
    assert S.pick({"m": {"loss": -5.0, "D": 1.5}, "a": {"loss": -3.0, "D": 1.2}}) == {"o2": "a", "outside_delay_bound": True, "stored_member": False}


def test_convergence_statistics(S, monkeypatch):
    """(i) from planted generation medians; (ii) is 0 with SE 0 when the two means have the same rows, and the label says converged."""
    monkeypatch.setattr(S, "GENS", 100)
    recs = [{"gen": g, "loss": 50.0 - 0.1 * g + d} for g in range(100) for d in (-1.0, 0.0, 1.0)]
    rows = {}
    rng = np.random.default_rng(1)
    for s in S.s2.SEEDS_K:
        ce = S.cell_of(s, S.s2.SEEDS_K)["id"]
        r = {"ttc3": float(rng.integers(5, 50)), "b451": float(rng.integers(5, 50)), "all_delay": float(rng.normal(100, 5))}
        rows[f"{ce}|{s}|ref"] = r
        rows[f"{ce}|{s}|mean_g100"] = rows[f"{ce}|{s}|mean_g070"] = {**r, "ttc3": r["ttc3"] * 0.9}
    c = S.convergence(recs, rows, set())
    assert c["i"] == pytest.approx(-2.0) and c["i_se"] == pytest.approx(0.0, abs=1e-12)
    assert c["ii"] == 0.0 and c["ii_se"] == 0.0 and c["label"] == "still falling"


def test_final_on_k2(S, fake, tmp_path, monkeypatch):
    """The pick runs every K2 candidate and f08 on the 160 scenarios and writes pick.json with O2's zones."""
    monkeypatch.setattr(S, "convergence", lambda *a: {"label": "planted"})
    out = tmp_path / "k"
    r = S.search(out, 1, strict=False)
    p = S.final(out, 1, r)
    rows = [json.loads(x) for x in (out / "k2_runs.jsonl").read_text().splitlines()]
    named = S.k2_candidates(r["es"], r["checks"])
    assert len(rows) == 160 * (len(named) + 1) and p["o2"] in named and len(p["params"]) == 5
    assert json.loads((out / "pick.json").read_text())["o2"] == p["o2"]


def test_expected_reads_absent_counts_as_zero(S, tmp_path):
    rng = np.random.default_rng(3)
    rows = []
    for c in S.s2.TUNE:
        for s in S.s2.SEEDS_T:
            for m in (*S.FAMILY, "p333"):
                r = {"name": f"{c['id']}|{s}|{m}", "all_delay": 100 + rng.random(), "b451": float(rng.integers(5, 20))}
                if rng.random() > 0.2:
                    r["ttc3"] = float(rng.integers(1, 30))
                rows.append(r)
    sparse, full = tmp_path / "sparse.jsonl", tmp_path / "full.jsonl"
    sparse.write_text("\n".join(map(json.dumps, rows)))
    full.write_text("\n".join(json.dumps({"ttc3": 0.0, **r}) for r in rows))
    assert S.expected(sparse) == S.expected(full)
