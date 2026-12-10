"""analysis/data: the tracked byte copies of the files the code loads. The copies equal their manifest and, when the sources are on this
machine, the sources; the code reads the copies and not git-ignored docs/local; the confirmatory training settings are stated once
and every place that repeats them agrees."""
import ast
import hashlib
import inspect
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "analysis/data"
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
SOURCES = {"research": ROOT / "docs/local/research", "runs": RUNS} # commits/<sha>/<path> is `git show <sha>:<path>`
LIMIT = 5_000_000
# Files whose code may name docs/local, each with the reason. None loads an input of a run from there.
NAMES_DOCS_LOCAL = {
    "analysis/provenance/record.py": "the record of the untracked protocols and decision log: docs/local is its subject, not an input of a run",
    "tests/test_provenance.py": "tests of that record",
    "tests/test_readers_stored_outputs.py": "compares the readers with round 2's stored report where that folder is present; not an input of a run",
    "analysis/t1107/make_data.py": "made the tracked copies in analysis/t1107/data from docs/local once; runs read the copies",
}

sys.path[:0] = [str(ROOT / "analysis/round1"), str(ROOT / "analysis/conf3")]
import common1 as c1 # noqa: E402


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def manifest(data: Path = DATA) -> dict:
    out = {}
    for line in (data / "SHA256SUMS").read_text().splitlines():
        h, name = line.split(None, 1)
        assert name.startswith("./") and name not in out, name
        out[name[2:]] = h
    return out


def files(data: Path = DATA) -> list:
    return sorted(p.relative_to(data).as_posix() for p in data.rglob("*") if p.is_file() and p != data / "SHA256SUMS")


def holds(data: Path = DATA) -> None:
    m = manifest(data)
    assert sorted(m) == files(data)
    assert {f: sha(data / f) for f in m} == m
    assert max((data / f).stat().st_size for f in m) < LIMIT


def test_manifest_lists_every_file_and_every_hash_holds():
    holds()


DROPPED = "research/phase3/shot_policies/" + "C1_final.pt" # V742: read by no code and no test; the original stays in docs/local/research


def test_the_policy_no_code_reads_is_not_tracked():
    assert DROPPED not in files() and DROPPED not in manifest()
    assert "research/phase3/shot_policies/C0_final.pt" in manifest() # its neighbour is read by analysis/conf3/prerun_all.sh
    name = DROPPED.removeprefix("research/")
    text = [p for d in ("analysis", "v5b2", "tests", "toolchain") for p in (ROOT / d).rglob("*") if p.suffix in (".py", ".sh", ".md") and p.is_file()]
    assert len(text) > 200 and not [p.relative_to(ROOT).as_posix() for p in text if name in p.read_text(errors="replace")]


def test_the_manifest_check_fails_when_a_file_returns_unlisted(tmp_path):
    """V742: a file put back without a manifest line is seen, and so is a line without its file."""
    kept = "research/phase3/shot_policies/C0_final.pt"
    for f in (kept, DROPPED):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes((DATA / kept).read_bytes())
    (tmp_path / "SHA256SUMS").write_text(f"{manifest()[kept]}  ./{kept}\n")
    with pytest.raises(AssertionError):
        holds(tmp_path)
    (tmp_path / DROPPED).unlink()
    holds(tmp_path)
    (tmp_path / "SHA256SUMS").write_text(f"{manifest()[kept]}  ./{kept}\n{manifest()[kept]}  ./{DROPPED}\n")
    with pytest.raises(AssertionError):
        holds(tmp_path)


def test_a_changed_copy_is_seen(tmp_path):
    """The check can fail: one flipped byte changes the hash the manifest holds."""
    f = "research/baseline_v3/opponents.json"
    b = bytearray((DATA / f).read_bytes())
    b[0] ^= 1
    (tmp_path / "x").write_bytes(bytes(b))
    assert sha(tmp_path / "x") != manifest()[f]


def from_commit(rest: str):
    """The bytes of commits/<sha>/<path> as git holds them, or None where the commit is not in this repository."""
    import subprocess
    commit, _, path = rest.partition("/")
    try:
        p = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"], capture_output=True)
    except OSError:
        return None
    return p.stdout if p.returncode == 0 else None


def test_copies_equal_their_sources_where_present():
    seen = {k: 0 for k in (*SOURCES, "commits")}
    for f in manifest():
        top, _, rest = f.partition("/")
        src = from_commit(rest) if top == "commits" else (SOURCES[top] / rest).read_bytes() if top in SOURCES and (SOURCES[top] / rest).is_file() else None
        if src is not None:
            assert src == (DATA / f).read_bytes(), f
            seen[top] += 1
    if not any(seen.values()):
        pytest.skip("no source of the copies is on this machine")
    for top in SOURCES: # a machine that holds a source folder holds all of its files
        if seen[top]:
            assert seen[top] == sum(f.startswith(top + "/") for f in manifest()), seen


def test_baseline_v4_copies_match_every_recorded_hash():
    """The tracked policies against baseline-v4's own SHA256SUMS and against the hashes the c1 and v505 runs pinned."""
    m = manifest()
    store = {f.rsplit("/", 1)[1]: h for f, h in m.items() if f.startswith("runs/baseline_v4/policies/")}
    sums = dict(line.split()[::-1] for line in (DATA / "research/baseline_v4/SHA256SUMS").read_text().splitlines() if line.strip())
    assert store == sums and len(store) == 45
    for pinned in ("analysis/c1/data.sha256", "analysis/v505/data.sha256"):
        pol = {Path(p).name: h for h, p in (line.split(None, 1) for line in (ROOT / pinned).read_text().splitlines()) if "/baseline_v4/policies/" in p}
        assert len(pol) == 35 and all(store[n] == h for n, h in pol.items()), pinned


def test_baseline_v3_copies_are_the_checkpoints_the_comparisons_name():
    m = manifest()
    store = {f.rsplit("/", 1)[1]: h for f, h in m.items() if f.startswith("runs/baseline_v3/conf3/train/")}
    want = {c1.incumbent(i, ck).name for i in range(c1.LEARNERS) for ck in ("final", *(f"u{u}" for u in c1.CHECKPOINTS))}
    assert set(store) == want and len(want) == 55
    assert c1.INCUMBENT == RUNS / "baseline_v3/conf3/train" # the path the copies mirror
    sums = RUNS / "baseline_v3/SHA256SUMS"
    if sums.exists():
        rec = dict(line.split(None, 1)[::-1] for line in sums.read_text().splitlines())
        assert all(rec[f"./conf3/train/{n}"] == h for n, h in store.items())


def test_the_mpcf_model_travels_in_the_picks_file():
    import base64
    p = json.loads((ROOT / "analysis/planb/s6_picks.json").read_text())["mpcf"]
    raw = base64.b64decode(p["model_b64"])
    assert hashlib.sha256(raw).hexdigest() == p["model_sha256"] and len(raw) < LIMIT


def test_code_loads_the_tracked_copies():
    sys.path[:0] = [str(ROOT / "analysis/planb"), str(ROOT / "analysis/round2")]
    import common2e
    import run6
    for p in (c1.BASE / "opponents.json", c1.BASE / "env.json", c1.BASE / "rows/conf3_eval_primary.jsonl.gz", run6.SUMS, common2e.R1_SUMS):
        assert p.is_file() and DATA in p.parents and p.relative_to(DATA).as_posix() in manifest(), p
    assert c1.OPPONENTS == json.loads((DATA / "research/baseline_v3/opponents.json").read_text())
    assert c1.ENV_V3 == json.loads((DATA / "research/baseline_v3/env.json").read_text())


def test_shell_scripts_name_tracked_files_that_exist():
    """The paths the conf3 pre-run script passes on are files of this tree, listed in the manifest."""
    named = re.findall(r'"\$C/(analysis/data/[^"]+)"', (ROOT / "analysis/conf3/prerun_all.sh").read_text())
    assert len(named) == 2 and all((ROOT / p).is_file() and p.removeprefix("analysis/data/") in manifest() for p in named), named


def docs_local_reads(root: Path) -> list:
    """Files under analysis/, v5b2/, toolchain/ and tests/ whose code names docs/local: a Python string that is not a docstring, or a
    shell line that is not a comment."""
    out = []
    for top in ("analysis", "v5b2", "toolchain", "tests"):
        for f in sorted((root / top).rglob("*")):
            rel = f.relative_to(root).as_posix()
            if not f.is_file() or rel.startswith(("analysis/data/", "toolchain/sumo-src/")) or f.resolve() == Path(__file__).resolve():
                continue
            if f.suffix == ".py":
                tree = ast.parse(f.read_text())
                doc = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
                       and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
                if any(isinstance(n, ast.Constant) and isinstance(n.value, str) and "docs/local" in n.value and id(n) not in doc for n in ast.walk(tree)):
                    out.append(rel)
            elif f.suffix == ".sh":
                if any("docs/local" in line.split("#", 1)[0] for line in f.read_text().splitlines() if not line.lstrip().startswith("#")):
                    out.append(rel)
    return out


def test_no_code_reads_docs_local():
    left = [f for f in docs_local_reads(ROOT) if not any(f == k or f.startswith(k + "/") for k in NAMES_DOCS_LOCAL)]
    assert left == []


def test_the_scan_sees_a_read(tmp_path):
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis/a.py").write_text('"""Protocol: docs/local/research/protocols/x.md."""\nX = 1\n')
    (tmp_path / "analysis/b.py").write_text('from pathlib import Path\nB = Path("docs/local/research/b.json")\n')
    (tmp_path / "analysis/c.sh").write_text('# reads docs/local/x\nrun "$C/docs/local/research/c.gz"\n')
    (tmp_path / "analysis/d.sh").write_text('# reads docs/local/x\nrun "$C/analysis/data/c.gz"\n')
    assert docs_local_reads(tmp_path) == ["analysis/b.py", "analysis/c.sh"]


SET = json.loads((DATA / "confirmatory_settings.json").read_text())
CHAINS = ("analysis/conf3/chain.sh", "analysis/round1/chain1.sh", "analysis/round1/chain1r.sh", "analysis/round2/chain2r.sh")
FLAGS = {"updates": ("--updates", int), "n_envs": ("--n-envs", int), "gamma": ("--gamma", float), "lam": ("--lam", float), "net_seed": ("--net-seed", int)}


def train_flags(text: str) -> list:
    """The settings on each training command of a chain script."""
    cmds = [c for c in text.replace("\\\n", " ").splitlines() if "train_per_cav train" in c and not c.lstrip().startswith("#")]
    return [{k: cast(re.search(rf"{re.escape(flag)} (\S+)", c).group(1)) for k, (flag, cast) in FLAGS.items()} for c in cmds]


@pytest.mark.parametrize("chain", CHAINS)
def test_chain_scripts_train_with_the_confirmatory_settings(chain):
    got = train_flags((ROOT / chain).read_text())
    assert got and all(g == SET["training"] for g in got), (chain, got)


def test_a_chain_with_another_setting_is_seen():
    text = (ROOT / "analysis/conf3/chain.sh").read_text()
    assert "--gamma 0.933" in text
    assert train_flags(text.replace("--gamma 0.933", "--gamma 0.8"))[0] != SET["training"]


def test_python_copies_of_the_confirmatory_settings_agree():
    import collapse
    import common as cm
    import make_env
    t, e = SET["training"], SET["env"]
    assert (c1.UPDATES, c1.ENVS, c1.GAMMA, c1.LAM, c1.NET_SEED) == (t["updates"], t["n_envs"], t["gamma"], t["lam"], t["net_seed"])
    assert (cm.UPDATES, cm.ENVS, cm.NET_SEED, cm.H10) == (t["updates"], t["n_envs"], t["net_seed"], {"hold": e["hold"]})
    assert {k: c1.ENV_V3[k] for k in e} == e
    T = {("S|nc", q): {s: {"brake3": 1.0, "E30": 1.0, "N": 1.0, "steps": 1500} for s in range(20)} for q in cm.LEVELS}
    env = make_env.make(T)
    assert {k: env[k] for k in e} == e
    cfg = {"learner": 0, "updates": t["updates"], "n_envs": t["n_envs"], "gamma": t["gamma"], "lam": t["lam"], "levels": list(cm.LEVELS), "seed": t["net_seed"],
           "workers": [cm.FIRST_WORKER + k for k in range(cm.ENVS)], "env": {**collapse.ct.ENV, **env}, "inputs": collapse.ct.INPUT_NORM}
    assert collapse.settings_differ(cfg, 0, env) == []
    assert collapse.settings_differ({**cfg, "gamma": SET["code_defaults"]["gamma"], "lam": SET["code_defaults"]["lam"]}, 0, env) == ["gamma", "lam"]
    src = (ROOT / "analysis/conf3/smoke_norm.py").read_text()
    assert f"{t['gamma']}, {t['lam']}, (4090.0, 4600.0, 5300.0), {t['net_seed']})" in src


def test_stored_training_configs_ran_with_the_confirmatory_settings():
    """What the learners saved: baseline-v4's configs are tracked; baseline-v3's are read where the run folder is present."""
    t, e = SET["training"], SET["env"]
    dirs = [DATA / "runs/baseline_v4/policies"] + ([c1.INCUMBENT] if (c1.INCUMBENT / "C0_config.json").exists() else [])
    for d in dirs:
        for i in range(c1.LEARNERS):
            c = json.loads((d / f"C{i}_config.json").read_text())
            assert {k: c[k] for k in ("updates", "n_envs", "gamma", "lam")} == {k: t[k] for k in ("updates", "n_envs", "gamma", "lam")}, (d, i)
            assert c["seed"] == t["net_seed"] + i and {k: c["env"][k] for k in e} == e, (d, i)


def test_code_defaults_are_as_recorded_and_differ():
    from v5b2.freeway import environments as be, train_per_cav as ct
    d = SET["code_defaults"]
    updates = int(re.search(r'add_argument\("--updates", type=int, default=(\d+)\)', inspect.getsource(ct)).group(1))
    hold = inspect.signature(be.CavEnv.__init__).parameters["hold"].default
    assert {"updates": updates, "gamma": ct.GAMMA, "lam": ct.LAM, "hold": hold, "w_safety": be.W_CAV_TTC} == d
    run = {**SET["training"], **SET["env"]}
    assert all(run[k] != v for k, v in d.items()) # so a training command that omits a flag runs another experiment


def part2(tmp_path, good: bool) -> tuple:
    """Run v505's part 2 where no part-1 result exists, so it can only check its inputs and skip both stages."""
    import subprocess
    work, run = tmp_path / "work", tmp_path / "run"
    (work / "analysis/v505").mkdir(parents=True)
    run.mkdir()
    (work / "COMMIT").write_text("abc\n")
    # A shipped snapshot: the script checks its MANIFEST before its data.
    (work / "toolchain/remote").mkdir(parents=True)
    (work / "toolchain/remote/manifest.py").write_bytes((ROOT / "toolchain/remote/manifest.py").read_bytes())
    (work / "MANIFEST").write_text(f"{sha(work / 'toolchain/remote/manifest.py')}  ./toolchain/remote/manifest.py\n")
    (run / "cost_per_run").write_text("0.001\n")
    data = tmp_path / "policy.pt"
    data.write_bytes(b"policy")
    h = hashlib.sha256(b"policy" if good else b"another policy").hexdigest()
    (work / "analysis/v505/data.sha256").write_text(f"{h}  {data}\n")
    p = subprocess.run(["bash", str(ROOT / "analysis/v505/remote_part2.sh"), "4", "0.1", "1", str(run)], cwd=work, capture_output=True, text=True, timeout=120)
    return p.returncode, (run / "status.txt").read_text()


def test_v505_part_2_stops_when_its_pinned_data_changed(tmp_path):
    """D10: part 1 checked data.sha256 before any run and part 2 did not, although it loads the same policies and rows."""
    rc, status = part2(tmp_path, good=False)
    assert rc == 1 and "STOPPED: data missing or changed (data.sha256)" in status and "DONE" not in status and "not run" not in status
    assert "MANIFEST PASS" in status # so the stop is the data check's


def test_v505_part_2_goes_on_when_its_pinned_data_holds(tmp_path):
    rc, status = part2(tmp_path, good=True)
    assert rc == 0 and "STOPPED" not in status and "DONE part 2" in status and "EV part 2 not run" in status and "M2 X1 not run" in status


def test_every_v505_and_c1_remote_script_checks_its_manifest_before_its_first_step():
    for sh in ("analysis/v505/remote_part1.sh", "analysis/v505/remote_part2.sh", "analysis/c1/remote_c1.sh", "analysis/c1/remote_cf.sh", "analysis/vv/remote_vv.sh"):
        lines = [x for x in (ROOT / sh).read_text().splitlines() if not x.lstrip().startswith("#")]
        check = [i for i, x in enumerate(lines) if re.match(r"sha256sum -c --quiet \S*/data\.sha256 ", x) and "exit 1" in x]
        steps = [i for i, x in enumerate(lines) if re.match(r"(must|step|stage|ev_run|x1|m2|\( ev2 \)|\( m2 \)) ", x + " ")]
        assert len(check) == 1 and steps and check[0] < min(steps), (sh, check, steps[:3])
