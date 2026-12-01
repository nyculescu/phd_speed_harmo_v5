"""Closed studies: each reader, run again on its stored rows, gives the stored verdict and deciding numbers.

Read again by default: confirmatory 3 and 3b, rounds 1 and 2 with their report tables, the Plan B S2 gates, the S6 cell outcome, and
the short stages of C1, its confirmation (CF), merge V&V and the V505 M2 check.
With V5B2_STORED_FULL=1 also: the whole S6 reading, C1's label null and the C1, CF and merge V&V screens. In a screen the stored swap
nulls stand in, because estimating all of them again takes hours; one null per screen is estimated again, and every reading that
feeds the nulls is compared. The S6 jam metrics need 2.9 GB of side files and are not read again.

decide3's adaptation share changed on purpose after the audit of 2026-11-26 (report-only): its stored and new values are both asserted."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
sys.path[:0] = [str(ROOT / "analysis/round2"), str(ROOT / "analysis/round1"), str(ROOT / "analysis/conf3"), str(ROOT)]
for _p in ("planb", "c1", "vv", "v505"):
    sys.path.insert(0, str(ROOT / "analysis" / _p))


FULL = pytest.mark.skipif(os.environ.get("V5B2_STORED_FULL") != "1",
                          reason="set V5B2_STORED_FULL=1: the full S6 reading and the C1, CF and merge V&V screens take over an hour on four processes")


def need(*paths) -> None:
    for p in paths:
        if not Path(p).exists():
            pytest.skip(f"stored data not on this machine: {p}")


def plain(x):
    """A result as its JSON file holds it."""
    return json.loads(json.dumps(x, default=str))


def differences(a, b, path: str = "", skip=lambda path, key: False) -> list:
    """Paths where two readings differ. Floats compare by repr, so NaN equals NaN and 0.0 differs from -0.0."""
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if skip(path, k):
                continue
            if k not in a or k not in b:
                out.append(f"{path}.{k}: only in the {'first' if k in a else 'second'}")
            else:
                out += differences(a[k], b[k], f"{path}.{k}", skip)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += differences(x, y, f"{path}[{i}]", skip)
    elif type(a) is not type(b) or (repr(a) != repr(b) if isinstance(a, float) else a != b):
        out.append(f"{path}: {str(a)[:80]} | {str(b)[:80]}")
    return out


def same(new, old) -> bool:
    d = differences(new, old)
    assert not d, d[:20]
    return True


def lines_of(log: Path, *starts) -> list:
    return [ln.rstrip("\n") for ln in open(log, errors="replace") if ln.startswith(starts)]


# confirmatory 3

C3 = RUNS / "conf3"
SHARE_X1 = -1.61 # 31.9 / -19.8: the counting rule has more close-following than the single rule, and the interval excludes 0


def test_conf3_reading_and_tables(tmp_path):
    need(C3 / "eval_primary.jsonl", C3 / "eval_map_x.jsonl", C3 / "eval_map.jsonl", C3 / "opponents.json", C3 / "chain.log", C3 / "decide3_table.csv")
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"} | {"OMP_NUM_THREADS": "1"}
    run = subprocess.run([sys.executable, str(ROOT / "analysis/conf3/decide3.py"), str(C3), str(tmp_path / "table.csv"), str(tmp_path / "map.csv")],
                         capture_output=True, text=True, env=env, cwd=str(tmp_path))
    assert run.returncode == 0, run.stderr[-2000:]
    starts = ("arms over the 5 % limit", '{"cell": ', "harm cells:")
    new, old = [ln for ln in run.stdout.splitlines() if ln.startswith(starts)], lines_of(C3 / "chain.log", *starts)
    assert len(new) == len(old) == 4 and new[0] == old[0] and new[3] == old[3] == "harm cells: []"
    for a, b in zip(new[1:3], old[1:3]):
        a, b = json.loads(a), json.loads(b)
        share = (a["adaptation"].pop("share_closed"), b["adaptation"].pop("share_closed"))
        assert same(a, b)
        assert a["copy_counts"] is False and "copy" not in a["counts"], "the copy rule failed the evaluation delay filter in both cells"
        assert share == ((SHARE_X1, None) if a["cell"] == "X1" else (None, None)), "report-only: reported when the interval excludes 0 on either side"
    assert (json.loads(old[1])["tuned_won"], json.loads(old[2])["tuned_won"]) == (False, True)
    assert (tmp_path / "table.csv").read_bytes() == (C3 / "decide3_table.csv").read_bytes()
    assert (tmp_path / "map.csv").read_bytes() == (C3 / "decide3_map.csv").read_bytes()


def test_conf3b_replication():
    f = RUNS / "conf3b/eval_x2.jsonl"
    need(f, RUNS / "conf3b/log.txt", C3 / "eval_primary.jsonl", C3 / "opponents.json")
    import common as cm
    import decide3 as d3
    o = json.load(open(C3 / "opponents.json"))
    T = cm.load(f)
    cm.check_rows(T, 20)
    res = d3.read_cell(T, "X2", o)
    old = lines_of(RUNS / "conf3b/log.txt", '{"cell": ', "DOES NOT REPLICATE", "REPLICATES", "pooled 40 seeds")
    assert same(plain(res), json.loads(old[0])) and res["adaptation"]["share_closed"] == 2.94
    assert old[1] == ("REPLICATES" if res["tuned_won"] else "DOES NOT REPLICATE") + f" {res['tuned']} of 5" == "DOES NOT REPLICATE 1 of 5"
    arms = {"nc", "p333", *[f"d{i}" for i in range(5)], o["single_rule"], *o["ctrl"]}
    P = {k: v for k, v in cm.load(f, C3 / "eval_primary.jsonl").items() if k[0].startswith("X2|") and k[0].split("|")[1] in arms}
    cm.check_rows(P, 40)
    p = d3.read_cell(P, "X2", o)
    assert old[2] == f"pooled 40 seeds, report-only, not the test: {p['tuned']} of 5; counts {p['counts']}"


def test_conf3_rerun_analysis(tmp_path):
    """The report-only analysis of the X2 replays prints its stored text."""
    rr = RUNS / "phase3/scratch/rerun"
    need(rr / "base.jsonl", rr / "long.jsonl")
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"} | {"OMP_NUM_THREADS": "1"}
    run = subprocess.run([sys.executable, str(ROOT / "analysis/conf3/rerun/analyze.py"), str(rr / "base.jsonl"), str(rr / "long.jsonl")],
                         capture_output=True, text=True, env=env, cwd=str(tmp_path))
    assert run.returncode == 0, run.stderr[-2000:]
    assert run.stdout == (ROOT / "analysis/conf3/rerun/analysis.txt").read_text()


# rounds 1 and 2

R1 = RUNS / "round1_remote/out"
R2 = RUNS / "round2"


def test_round1_validation_and_test():
    need(R1 / "val/validation.jsonl", R1 / "val/validation.json", R1 / "test/test.jsonl", R1 / "test/band.jsonl", R1 / "test/test_result.json", R1 / "trained.json")
    import common1 as c1
    import test1
    import validate1
    trained = json.load(open(R1 / "trained.json"))
    T = c1.load(R1 / "val/validation.jsonl")
    c1.check_rows(T, len(c1.SEEDS_VAL))
    v = json.load(open(R1 / "val/validation.json"))
    assert same(plain(validate1.read(T, trained)), v) and v["finalists"] == ["v3w"]
    T, TB = c1.load(R1 / "test/test.jsonl"), c1.load(R1 / "test/band.jsonl")
    c1.check_rows(T, len(c1.SEEDS_TEST))
    c1.check_rows(TB, len(c1.SEEDS_BAND))
    old = json.load(open(R1 / "test/test_result.json"))
    assert same(plain(test1.read(T, v, trained, TB)), old)
    assert {c: (x["T1"]["better"], x["T2"]["won"], x["T2"]["tuned"]) for c, x in old["finalists"]["v3w"].items()} == {"X1": (True, True, 5), "X2": (True, True, 5)}


@pytest.fixture(scope="module")
def round2():
    need(R2 / "val/validation.json", R2 / "val/importance.json", R2 / "test_result.json", R2 / "thesis_v459.json", R2 / "cma3e_x1/final.json", R2 / "cma3e_x2/final.json")
    import common2e as c2
    import test2
    import validate2
    if c2.OUT != R2:
        pytest.skip("round 2's output folder is not the stored one")
    v = json.load(open(R2 / "val/validation.json"))
    g, gb = test2.arms(v)
    TV = validate2.table(R2 / "val")
    T = c2.load_union(sorted((R2 / "test").glob("rows_*.jsonl")), len(c2.SEEDS_TEST), {k for a in g.values() for k in a})
    TB = c2.load_union(sorted((R2 / "band").glob("rows_*.jsonl")), len(c2.SEEDS_BAND), {k for a in gb.values() for k in a})
    return {"v": v, "TV": TV, "T": T, "TB": TB}


def test_round2_validation(round2):
    import common2e as c2
    import decide2 as dc
    import validate2
    T, old = round2["TV"], round2["v"]
    ch = validate2.chosen_all(T)
    imp = json.load(open(R2 / "val/importance.json"))
    o2 = c2.opponents2()
    w = {int(i): c for i, c in ch["v3w"].items()}
    res = {k: dc.advance(T, k, None if k == "tail" else {int(i): x for i, x in ch[k].items()}, w, o2, killed=(k == "ahead" and imp["killed"])) for k in c2.ORDER}
    v = {"chosen": ch, "importance": imp, "results": res, "finalists": dc.finalists(res), "e3_status": {c: dc.e3_status(T, c) for c in c2.PRIMARY},
         "v3w_round1_checkpoints_95": {c: dc.d1.tuned(T, c, o2, ["w0u250", "w1u250", "w2u500", "w3u500", "w4u500"], dc.P95) for c in c2.PRIMARY}}
    assert same(plain(v), old) and old["finalists"] == ["tail", "sw"]


def test_round2_test_and_thesis_reading(round2):
    import decide2 as dc
    import test2
    import thesis2
    v, T = round2["v"], round2["T"]
    old = json.load(open(R2 / "test_result.json"))
    assert same(plain(test2.read(T, round2["TB"], v, round2["TV"])), old)
    assert {k: {c: (y["won"], y["tuned"]) for c, y in x["T2"].items()} for k, x in old["arms"].items()} == {
        "tail": {"X1": (True, 5), "X2": (False, 3)}, "sw": {"X1": (True, 5), "X2": (False, 0)}, "v3w": {"X1": (True, 5), "X2": (False, 2)}}
    assert old["follows"] == {"incumbent": "v3w", "qualified": []} and {c: x["closes"] for c, x in old["closing"].items()} == {"X1": False, "X2": True}
    tested, inc = test2.plan(v)
    groups = {k: dc.names(k, ch) for k, ch in [*tested, inc]}
    learners = {n for nm in groups.values() for n in nm}
    rules = sorted({k[0].split("|")[1] for k in T} - learners - {"nc"})
    r = thesis2.reading(T, groups, rules, dc.bonferroni((len(v["finalists"]) + 1) * 2))
    assert same(plain(r), json.load(open(R2 / "thesis_v459.json")))


def test_round1_and_round2_report_tables(tmp_path):
    """The report scripts, report-only: their tables come out byte for byte."""
    rep1, rep2 = ROOT / "analysis/round1/report", ROOT / "docs/local/research/round2/report"
    need(R1 / "test/test.jsonl", R2 / "test_result.json", rep1 / "test_table.csv", rep2 / "where_gain.json")
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"} | {"OMP_NUM_THREADS": "1"}
    for script, src, rep, files in (("analysis/round1/report1.py", R1, rep1, ("test_table.csv", "band_table.csv")),
                                    ("analysis/round2/report2.py", R2, rep2, ("test_table.csv", "band_table.csv", "where_gain.json", "report_extra.json"))):
        out = tmp_path / Path(script).stem
        path = os.pathsep.join([str(ROOT), str(ROOT / Path(script).parent), str(ROOT / "analysis/round1")])
        run = subprocess.run([sys.executable, str(ROOT / script), str(src), str(out)], capture_output=True, text=True, env=env | {"PYTHONPATH": path}, cwd=str(tmp_path))
        assert run.returncode == 0, run.stderr[-2000:]
        for f in files:
            assert (out / f).read_bytes() == (rep / f).read_bytes(), f"{script}: {f}"
    assert (tmp_path / "report1" / "test_table.csv").stat().st_size > 0


# Plan B: the S2 gates and the S6 reading

S2 = RUNS / "planb_remote/s2"
S6 = RUNS / "planb_s56_remote/s6/s6_rows.jsonl"


def test_planb_s2_gates():
    need(S2 / "s2_runs.jsonl", S2 / "s2_trace.json", S2 / "s2.json", S2 / "s2_v486.json")
    import gates2
    rows = gates2.pb.cma2.load(S2 / "s2_runs.jsonl") + gates2.pb.cma2.load(S2 / "fallback" / "s2_fallback_runs.jsonl")
    T = {}
    for r in sorted(rows, key=lambda r: r["seed"]):
        T.setdefault(r["name"], []).append(r)
    assert set(T) == set(gates2.jobs(["SURGE", "TRUCK"], "")) and all([r["seed"] for r in v] == gates2.SEEDS for v in T.values())
    new = json.loads(json.dumps(gates2.read(T, ["SURGE", "TRUCK"], json.loads((S2 / "s2_trace.json").read_text())["pass"]), default=lambda x: x.item()))
    v486, reg = json.loads((S2 / "s2_v486.json").read_text()), json.loads((S2 / "s2.json").read_text())
    assert same(new, {k: v486[k] for k in new}) and set(v486) - set(new) == {"code", "read_code"}, "the reading after the drain test replaced G4(ii)(a,b)"
    assert new["kill"] is False and {c: x["status"] for c, x in new["cells"].items()} == {"SURGE": "drops", "TRUCK": "passes"}
    for c, old in reg["cells"].items(): # the registered reading, written by the rows' own code
        x = new["cells"][c]
        assert x["passes_registered"] == old["passes"] is False
        for k in ("G1", "G1_pass", "G2", "G2_fallback", "G2_pass", "G2_loss", "location", "drain_cap"):
            assert x[k] == old[k], (c, k)
        for a in ("nc", "p333"):
            assert {k: x["G4"][a][k] for k in old["G4"][a]} == old["G4"][a], (c, a)
        assert x["G4"]["collisions_pass"] == old["G4"]["collisions_pass"] and x["G4"]["pr24_pass"] == old["G4"]["pr24_pass"]
    assert reg["kill"] is True and reg["placebo"] == new["placebo"] and reg["null_broken"] is new["null_broken"] is False


def s6_inputs() -> tuple:
    """read6's configuration as its main builds it for a full reading (picks and forms, no side files), the seeds and the drops."""
    import hashlib
    import read6
    cfg_f, forms_f, picks_f = RUNS / "planb_s56_remote/jobs/read6_config.json", RUNS / "planb_s34_remote/s3a/repick.json", ROOT / "analysis/planb/s6_picks.json"
    need(S6, cfg_f, forms_f, S6_V1, S6_V23, S6.parent / "drops.json")
    cfg = json.loads(cfg_f.read_text())
    cfg |= {"picks": json.loads(picks_f.read_bytes()), "picks_sha256": hashlib.sha256(picks_f.read_bytes()).hexdigest()}
    assert cfg["picks"]["run_commit"] == cfg["run_commit"]
    rep = json.loads(forms_f.read_bytes())
    cfg |= {"forms": read6.check_forms(rep, cfg["picks"], cfg["cells"]), "forms_sha256": hashlib.sha256(forms_f.read_bytes()).hexdigest(),
            "mechanism_G": {c: rep.get("mechanism_G", {}).get(c) for c in cfg["cells"]}}
    return cfg, list(range(cfg["seed_range"][0], cfg["seed_range"][1] + 1)), json.loads((S6.parent / "drops.json").read_text())


S6_V1, S6_V23 = RUNS / "planb_s6_read/read6.json", RUNS / "planb_s6_read_v23/read6_v23.json"


def test_planb_s6_cell_outcome():
    """The deciding reading: the cell's outcome with every comparison, gate, harm and learner count behind it."""
    import read6
    cfg, seeds, drops = s6_inputs()
    T = read6.load_rows(S6, cfg, seeds, None)
    use = read6.complete(T, cfg, seeds, drops)
    v1, v23 = json.loads(S6_V1.read_text()), json.loads(S6_V23.read_text())
    assert cfg["cells"] == ["TRUCK"] and v1["study"] == v23["study"] == "NULL"
    for cell in cfg["cells"]:
        new = json.loads(json.dumps(read6.cell_outcome(T, cfg, cell, use[cell], read6.Stat(len(use[cell]))), default=float))
        assert new["outcome"] == "T" and len(new["comparisons"]) == 23 and len(use[cell]) == 240
        assert same(new, {k: v23["cells"][cell][k] for k in new})
        old = v1["cells"][cell] # the reader that gave the verdict wrote fewer fields
        assert same({k: new[k] for k in new if k in old}, {k: old[k] for k in new if k in old}) and "comparisons" in old and "outcome" in old


@FULL
def test_planb_s6_full_reading(monkeypatch):
    """Every field but the jam metrics (2.9 GB of side files, report-only). The swap nulls of the two resilience blocks, 2,000 swaps
    per opponent, are the stored ones in the order asked; the first is estimated again."""
    import read6
    import read6_regress
    cfg, seeds, drops = s6_inputs()
    v23 = json.loads(S6_V23.read_text())
    rates = {read6.RNG + off: iter([v23["cells"][c][k]["per_opponent"][o]["null_false_better"] for c in cfg["cells"] for o in cfg["opponents"][c]])
             for off, k in ((11, "resilience"), (13, "cf_resilience"))}
    real, asked = read6.swap_null, []

    def stored_null(d, pct_lo, swaps, rng_seed, b=read6.B):
        asked.append((d, pct_lo, swaps, rng_seed))
        return np.float64(next(rates[rng_seed])) # swap_null returns a numpy float; read6.main writes the bool made from it as 1.0
    monkeypatch.setattr(read6, "swap_null", stored_null)
    res = read6.read(read6.load_rows(S6, cfg, seeds, None), cfg, drops, seeds)
    new = json.loads(json.dumps(res | {"smoke": False}, default=float))
    assert new["study"] == "NULL" and {c: (r["outcome"], r["n_seeds"]) for c, r in new["cells"].items()} == {"TRUCK": ("T", 240)}
    assert read6_regress.diff(json.loads(S6_V1.read_text()), new) == [], "the deciding reading's fields"
    d = differences(v23, new, skip=no_side_files)
    assert not d, d[:20]
    first = cfg["opponents"][cfg["cells"][0]][0]
    assert asked[0][3] == read6.RNG + 11 and real(*asked[0]) == v23["cells"][cfg["cells"][0]]["resilience"]["per_opponent"][first]["null_false_better"]


JAM = {"jam_share", "congested_share", "jams", "congested_km_mean", "congested_km_max", "osc_kmh"}


def no_side_files(path: str, key) -> bool:
    """Fields that need the space-time side files: the jam metrics, the files' record, and a status that says they were not read."""
    return str(key).removesuffix("_nc") in JAM or key in ("space_time", "st_dir")


# C1, its confirmation (CF), the V505 M2 check and merge V&V

C1, CF, VV, M2 = RUNS / "c1_remote", RUNS / "cf_remote", RUNS / "vv_remote", RUNS / "v505_remote"


def stored(f) -> dict:
    return json.loads(Path(f).read_text())


def as_c1(res) -> dict:
    """A result as read_c1.main and read_m2 write it."""
    return json.loads(json.dumps(res, default=lambda o: sorted(o) if isinstance(o, set) else str(o)))


def stage_seeds(d: Path) -> list:
    lo, hi = stored(d / "jobs.json")["seed_range"]
    return list(range(lo, hi + 1))


def s6_rows(names) -> dict:
    """The stored S6 rows of the named arms by (name, seed); the rows of other arms are not parsed."""
    out = {}
    for line in open(S6):
        if line.startswith('{"name": "') and line[10:line.index('"', 10)] not in names:
            continue
        r = json.loads(line)
        if r["name"] in names:
            out[(r["name"], r["seed"])] = r
    return out


def by_arm(rows: dict) -> dict:
    out = {}
    for (n, s), r in rows.items():
        out.setdefault(tuple(n.split("|", 1)), {})[s] = r
    return out


def test_c1_ident_gate_and_pilot():
    need(S6, C1 / "c1_ident/ident.json", C1 / "c1_gate/gate.json", C1 / "c1_pilot/pilot.json", C1 / "c1_pilot/st", C1 / "cpu")
    import read_c1 as rc
    rows = [json.loads(x) for x in open(C1 / "c1_ident/s6_rows.jsonl")]
    old = stored(C1 / "c1_ident/ident.json")
    assert same(as_c1(rc.ident(rows, s6_rows({r["name"] for r in rows}), (C1 / "cpu").read_text().strip())), old) and old["action"] == "go"
    old = stored(C1 / "c1_gate/gate.json")
    assert same(as_c1(rc.gate(rc.load([C1 / "c1_gate/s6_rows.jsonl"]), stage_seeds(C1 / "c1_gate"), "E30") | {"dropped": []}), old) and old["outcome"] == "PASS"
    old = stored(C1 / "c1_pilot/pilot.json")
    T = rc.load([C1 / "c1_pilot/s6_rows.jsonl"], [C1 / "c1_pilot/st"])
    assert same(as_c1(rc.pilot(T, stage_seeds(C1 / "c1_pilot"), "E30") | {"dropped": []}), old) and old["n"] == 960


def c1_checks(flips: int) -> tuple:
    import read_c1 as rc
    T = rc.load([C1 / "c1_checks/s6_rows.jsonl"], [C1 / "c1_checks/st"])
    sd = stage_seeds(C1 / "c1_checks")
    return as_c1({"a": rc.check_a(T, sd, flips), "b": rc.check_b(T, sd), "dropped": []}), stored(C1 / "c1_checks/checks.json")


def test_c1_checks_apart_from_the_label_null():
    need(C1 / "c1_checks/s6_rows.jsonl", C1 / "c1_checks/checks.json", C1 / "c1_checks/st")
    new, old = c1_checks(1)
    assert new["a"].pop("label_null_rate") in (0.0, 1.0) and 0.0 <= old["a"].pop("label_null_rate") <= 1.0
    assert same(new, old) and (old["a"]["label"], old["b"]["amend"], old["b"]["void"]) == ("SENSITIVE", True, False)
    assert {k: old["b"][k]["stuck_or_teleport_runs"] for k in ("SH30", "SH70")} == {"SH30": 0, "SH70": 0}


@FULL
def test_c1_checks_with_the_label_null():
    need(C1 / "c1_checks/s6_rows.jsonl", C1 / "c1_checks/checks.json", C1 / "c1_checks/st")
    assert same(*c1_checks(2000))


class StoredNulls:
    """Stands in for read_c1.screen's worker pool: each null it is asked for returns its stored result, in the order asked."""

    def __init__(self, results: list):
        self.results = iter(results)

    def __call__(self, *a, **k):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *a):
        r = next(self.results)

        class Done:
            result = staticmethod(lambda: r)
        return Done


@FULL
def test_c1_screen(monkeypatch):
    """Every reading again, the jam counts included. The reader's pool of six processes is replaced by the stored null results, and
    then each of the six swap nulls is estimated again, one after the other."""
    need(C1 / "c1_screen/s6_rows.jsonl", C1 / "c1_screen/screen.json", C1 / "c1_screen/st", C1 / "c1_pilot/st")
    import read_c1 as rc
    old = stored(C1 / "c1_screen/screen.json")
    paths = [C1 / "c1_pilot/s6_rows.jsonl", C1 / "c1_screen/s6_rows.jsonl"]
    T = rc.load(paths, [C1 / "c1_pilot/st", C1 / "c1_screen/st"])
    cpus = [stored(p.parent / "meta.json")["inputs"].get("cpu") for p in paths]
    seeds = list(range(7_490_000, 7_490_000 + old["n"]))
    monkeypatch.setattr(rc, "ProcessPoolExecutor", StoredNulls([old["nulls"][k] for k in rc.MEASURES]))
    new = as_c1(rc.screen(T, seeds, "E30", [], stored(C1 / "c1_pilot/pilot.json"), cpus=cpus))
    assert same(new, old) and old["decision"]["outcome"] == "NOT RESOLVABLE (delay)" and old["n"] == 960
    nidx = np.random.default_rng(rc.read6.RNG + 1).integers(0, len(seeds), (rc.NULL_B, len(seeds)))
    for k, (opp, key) in rc.MEASURES.items():
        assert as_c1(rc.swap_rates(rc.learner_diffs(T, "E30", opp, key, seeds), nidx)) == old["nulls"][k], k


def test_cf_ident():
    need(S6, CF / "cf_ident/s6_rows.jsonl", CF / "cf_ident/ident.json", CF / "cpu")
    import read_cf as rf
    rows = [json.loads(x) for x in open(CF / "cf_ident/s6_rows.jsonl")]
    old = stored(CF / "cf_ident/ident.json")
    assert same(plain(rf.ident(rows, s6_rows({r["name"] for r in rows}), (CF / "cpu").read_text().strip())), old) and old["action"] == "go"


@FULL
def test_cf_screen(monkeypatch):
    """Every reading and chord again; the swap nulls are the stored ones by their seed, and the first competitor's is estimated again."""
    need(CF / "cf_screen/s6_rows.jsonl", CF / "cf_screen/screen.json")
    import read_c1 as rc
    import read_cf as rf
    old = stored(CF / "cf_screen/screen.json")
    T = rc.load([CF / "cf_screen/s6_rows.jsonl"])
    nulls = {20261200 + 2 * i: c["null"] for i, c in enumerate(old["chords"])}
    nulls |= {20261100 + 2 * i: v for i, v in enumerate(old["nulls"].values())}
    real = rf.null_check
    monkeypatch.setattr(rf, "null_check", lambda D, seed: nulls[seed])
    cpus = [stored(CF / "cf_screen/meta.json")["inputs"].get("cpu")]
    new = plain(rf.screen(T, stage_seeds(CF / "cf_screen"), [], cpus, rf.MAIN, 4))
    assert same(new, old) and old["decision"]["outcome"] == "PASS" and old["n"] == 480
    a = old["competitors"][0]
    assert list(old["nulls"])[0] == f"E {a}" and json.loads(json.dumps(real(rf.learner_d(a, "ttc_net"), 20261100))) == old["nulls"][f"E {a}"]


def test_vv_ident_and_counter_trace():
    need(VV / "vv_replay/s6_rows.jsonl", VV / "vv_replay/ident.json", VV / "vv_trace/s6_rows.jsonl", VV / "vv_trace/v1.json", VV / "cpu")
    import read_vv as rv
    import vv
    rows = [json.loads(x) for x in open(VV / "vv_replay/s6_rows.jsonl")]
    old = stored(VV / "vv_replay/ident.json")
    assert same(as_c1(vv.ident(rows, (VV / "cpu").read_text().strip())), old) and old["action"] == "go" and not old["tracer_bug"]
    rows = [json.loads(x) for p in (VV / "vv_trace/s6_rows.jsonl", VV / "vv_replay/s6_rows.jsonl") for x in open(p)]
    old = stored(VV / "vv_trace/v1.json")
    assert same(json.loads(json.dumps(rv.v1(rows, [VV / "vv_trace/vv", VV / "vv_replay/vv"]), default=float)), old) and old["outcome"] == "CHECKS PASS; visual check pending"


@FULL
def test_vv_screen(monkeypatch):
    """V2 and V3 again, the jam counts included; the swap nulls are the stored ones by their seed, and the first is estimated again."""
    need(VV / "vv_screen/s6_rows.jsonl", VV / "vv_screen/v3.json", VV / "vv_screen/st")
    import read_c1 as rc
    import read_vv as rv
    old = stored(VV / "vv_screen/v3.json")
    nulls = {}
    for seed0, block in ((20261300, old["v3a"]["replication"]), (20261320, old["v3a"]["main_lane"]), (20261340, old["v3b"]["holds"]), (20261360, old["v3b"]["worse"])):
        nulls |= {seed0 + 2 * i: block[r]["null"] for i, r in enumerate(rv.RULES) if "null" in block[r]}
    real = rv.null
    monkeypatch.setattr(rv, "null", lambda D, seed, worse=False: nulls[seed])
    T = rv.load(VV / "vv_screen/s6_rows.jsonl", VV / "vv_screen/st")
    seeds = stage_seeds(VV / "vv_screen")
    new = json.loads(json.dumps(rv.v3(T, seeds, rc.drops_of(VV / "vv_screen/s6_rows.jsonl"), [stored(VV / "vv_screen/meta.json")["inputs"].get("cpu")]), default=float))
    assert same(new, old) and (old["v2"]["outcome"], old["v3a"]["replication"]["reading"], old["v3b"]["reading"]) == ("MET", "REPLICATED", "WORSE")
    assert 20261300 in nulls and real(rv.Cell(T, "L300", seeds).D(rv.RULES[0], "ttc_net"), 20261300) == nulls[20261300]


def test_m2_readings():
    """The power plan, the trace recount, the identity replays and the pick, where M2 stopped (VOID)."""
    need(S6, M2 / "m2_power.json", M2 / "m2_trace/trace.json", M2 / "m2_ident/ident.json", M2 / "m2_pick/pick.json")
    import read_m2 as rm
    import v5
    arms = lambda stage: [tuple(n.split("|", 1)) for n in v5.plan(stage, M2 / stage)["arms"]]
    lo, hi = v5.STAGES["m2_trace"]
    res = rm.trace(rm.load(M2 / "m2_trace/s6_rows.jsonl"), list(range(lo, lo + v5.TRACE_SEEDS)), [k for k in arms("m2_trace") if not k[1].endswith(rm.TWIN)])
    old = stored(M2 / "m2_trace/trace.json")
    assert same(as_c1(res | {"dropped": []}), old) and old["action"] == "go"
    lo, hi = v5.STAGES["m2_ident"]
    planned = arms("m2_ident")
    res = rm.ident(rm.load(M2 / "m2_ident/s6_rows.jsonl"), by_arm(s6_rows({f"{c}|{a}" for c, a in planned})), planned, list(range(lo, hi + 1)))
    old = stored(M2 / "m2_ident/ident.json")
    assert same(as_c1(res | {"dropped": []}), old) and old["action"] == "fresh_seeds"
    lo, hi = v5.STAGES["m2_pick"]
    res = rm.pick(rm.load(M2 / "m2_pick/s6_rows.jsonl"), list(range(lo, hi + 1)))
    res["brake_null"] = rm.brake_null(by_arm(s6_rows({"S|p333", "S|3E-D_TRUCK", "S|lr1000_16_2", "S|os0_10_10"})))
    old = stored(M2 / "m2_pick/pick.json")
    assert same(as_c1(res | {"dropped": []}), old) and (old["a"], old["kind"]) == (None, "VOID")
    S = by_arm(s6_rows({f"{c}|{n}" for c in ("S", "TRUCK") for n in v5.M2_RULES + v5.pb.V3W}))
    assert same(as_c1(rm.power(S)), stored(M2 / "m2_power.json"))
