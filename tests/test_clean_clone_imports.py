"""A clean clone must import: every module under analysis/ and v5b2/ loads from a tree built from git's file list (tracked files plus
untracked files that are not ignored), with no docs/ folder, and without reading the run folder or this checkout. Run as a script, it
checks the tree given: test_clean_clone_imports.py TREE; FORBID (folders joined by ':') lists the folders it may not read, apart from
the tree itself."""
import importlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
# Kept out of every clean tree, wherever the tree lies: the run folder, this checkout and the repository folder.
KEPT_OUT = [str(RUNS), str(ROOT), "/srv/shared/Workspace/phd"]
PACKAGES = ("v5b2", "analysis")
# Files and folders that are not loaded, with the reason: each needs run data or its command line at import.
NOT_LOADED = {
    "analysis/data": "stored data, not code; research/phase3/runs.py is a record that a test reads as text",
    "analysis/round1/report/verify": "one-off verification scripts: each runs its whole check at import, on rows in the run folder",
    "analysis/conf3/rerun/check.py": "no main guard: reads v5b1_runs/conf3/eval_primary.jsonl and its first argument at import",
    "analysis/conf3/trainlog_independent.py": "no main guard: reads a training folder and trainlog.json named on its command line at import",
    "analysis/t1116/results": "records of runs: scripts kept beside their outputs, run with the study folders on the path",
}
# Study folders a chain puts on the path after the file's own (analysis/t1107/remote_machine.sh, analysis/t1108/remote_pre.sh).
CHAIN_PATH = {"analysis/t1108": ("analysis/t1107",), "analysis/t1116": ("analysis/t1108", "analysis/t1107")}


def file_list(root: Path) -> list:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True, check=True).stdout
    return [f for f in out.decode().split("\0") if f and not f.startswith("docs/")]


def build(root: Path, clean: Path) -> int:
    n = 0
    for f in file_list(root):
        src = root / f
        if src.is_file(): # a tracked file deleted in the working tree is absent from a clone of it too
            (clean / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, clean / f)
            n += 1
    return n


def modules(tree: Path) -> list:
    out = []
    for pkg in PACKAGES:
        for f in sorted((tree / pkg).rglob("*.py")):
            rel = f.relative_to(tree).as_posix()
            if not any(rel == d or rel.startswith(d + "/") for d in NOT_LOADED):
                out.append(rel)
    return out


def load_all(tree: Path) -> dict:
    """Load every module of the tree in this process; returns {file: error}. An analysis file is loaded as its chain runs it: its own
    folder first on the path, then the tree. Its siblings are dropped between files, so each file resolves them by its own path."""
    base = [p for p in sys.path if p and Path(p).resolve() != Path(__file__).resolve().parent]
    failed = {}
    for i, rel in enumerate(modules(tree)):
        f = tree / rel
        try:
            if rel.startswith("v5b2/"):
                sys.path[:] = [str(tree), *base]
                mod = importlib.import_module(rel[:-3].removesuffix("/__init__").replace("/", "."))
            else:
                for k in [k for k, m in sys.modules.items() if str(tree / "analysis") in str(getattr(m, "__file__", None) or "")]:
                    del sys.modules[k]
                extra = next((p for d, p in CHAIN_PATH.items() if rel.startswith(d + "/")), ())
                sys.path[:] = [str(f.parent), *(str(tree / x) for x in extra), str(tree), *base]
                spec = importlib.util.spec_from_file_location(f"_clean_{i}", f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            if not str(Path(mod.__file__).resolve()).startswith(str(tree.resolve())):
                failed[rel] = f"loaded from outside the tree: {mod.__file__}"
        except BaseException as x: # SystemExit included: a module that exits at import does not load
            failed[rel] = f"{type(x).__name__}: {str(x)[:300]}"
    return failed


def forbid(folders: list, tree: str) -> None:
    """From now on, opening or listing anything under these folders, or starting a process that names one, fails as it would on a
    machine without them. Only the tree itself is exempt, so a tree built inside a kept-out folder (pytest's temporary folder under the
    run folder, say) still keeps the rest of that folder out. A file's existence is not hidden: Python raises no audit event for stat."""
    folders = [os.path.abspath(x) for x in folders]
    tree = os.path.abspath(tree)
    inside = lambda x, d: x == d or x.startswith(d + os.sep)

    def under(x) -> bool:
        if not isinstance(x, (str, bytes, os.PathLike)):
            return False
        x = os.path.abspath(os.fsdecode(x))
        return any(inside(x, d) for d in folders) and not inside(x, tree)

    def names(x) -> bool:
        s = re.sub(re.escape(tree) + r"(?![^/\s'\"])", "", os.fsdecode(x)) # a mention of the tree is not a mention of a folder around it
        return any(d in s for d in folders)

    def hook(event, args):
        if event in ("open", "os.listdir", "os.scandir") and args and under(args[0]):
            raise FileNotFoundError(2, "outside the clean tree", os.fsdecode(args[0]))
        if event == "subprocess.Popen":
            cmd = args[1] if isinstance(args[1], (list, tuple)) else [args[1]]
            if under(args[2]) or any(names(x) for x in cmd if isinstance(x, (str, bytes, os.PathLike))):
                raise FileNotFoundError(2, "outside the clean tree", str(args[1]))
    sys.addaudithook(hook)


def check_tree(tree: Path, folders=None) -> dict:
    """Load the tree's modules in a fresh interpreter that sees only the tree and may not read the folders given (KEPT_OUT by default)."""
    script = tree / "tests" / Path(__file__).name
    if not script.exists():
        script = Path(__file__).resolve()
    env = {k: v for k, v in os.environ.items() if k not in ("SUMO_HOME", "PYTHONPATH")} | {"OMP_NUM_THREADS": "1", "PYTHONPATH": str(tree), "PYTHONDONTWRITEBYTECODE": "1",
                                                                                         "FORBID": ":".join(KEPT_OUT if folders is None else folders)}
    p = subprocess.run([sys.executable, str(script), str(tree)], cwd=str(tree), env=env, capture_output=True, text=True)
    lines = [x for x in p.stdout.splitlines() if x.startswith("RESULT ")]
    if not lines:
        raise RuntimeError(f"the loader did not finish (rc {p.returncode}): {p.stderr[-800:]}")
    return json.loads(lines[-1][7:])


def is_git(root: Path) -> bool:
    try:
        return subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True).stdout.strip() == "true"
    except OSError:
        return False


def test_every_module_imports_from_a_clean_tree(tmp_path):
    if is_git(ROOT):
        clean = tmp_path / "clean"
        assert build(ROOT, clean) > 100
    elif not (ROOT / "docs").exists(): # a deployed copy (git archive) is already the clean tree
        clean = ROOT
    else:
        pytest.skip("neither a git checkout nor a deployed copy")
    assert not (clean / "docs").exists()
    res = check_tree(clean)
    assert res["forbidden"] == KEPT_OUT, res["forbidden"]
    assert res["loaded"] >= 100, res
    assert res["failed"] == {}, "\n".join(f"{k}: {v}" for k, v in res["failed"].items())


def test_the_loader_reports_a_module_that_cannot_load(tmp_path):
    """The check can fail: a module that reads a file outside the tree at import is reported, and so is one that exits."""
    tree = tmp_path / "tree"
    (tree / "v5b2").mkdir(parents=True)
    (tree / "analysis/x").mkdir(parents=True)
    (tree / "analysis/data").mkdir(parents=True)
    (tree / "v5b2/__init__.py").write_text("")
    (tree / "analysis/x/good.py").write_text("import helper\nX = helper.Y\n")
    (tree / "analysis/x/helper.py").write_text("Y = 1\n")
    (tree / "analysis/x/reads.py").write_text("from pathlib import Path\nT = (Path(__file__).resolve().parent.parent.parent / 'absent/x.json').read_text()\n")
    (tree / "analysis/x/exits.py").write_text("import sys\nsys.exit(3)\n")
    (tree / "analysis/data/not_code.py").write_text("raise RuntimeError('data is never loaded')\n")
    runs = tmp_path / "runs"
    (runs / "baseline").mkdir(parents=True)
    (runs / "baseline/x.json").write_text("{}")
    (tree / "analysis/x/runs.py").write_text(f"import json\nX = json.load(open({str(runs / 'baseline/x.json')!r}))\n")
    (tree / "analysis/x/git.py").write_text(f"import subprocess\nsubprocess.run(['git', '-C', {str(runs)!r}, 'status'], capture_output=True)\n")
    (tree / "analysis/x/checks.py").write_text(f"from pathlib import Path\nX = Path({str(runs / 'baseline/x.json')!r}).exists()\n")
    res = check_tree(tree, [str(runs)])
    assert res["loaded"] == 8 and sorted(res["failed"]) == ["analysis/x/exits.py", "analysis/x/git.py", "analysis/x/reads.py", "analysis/x/runs.py"], res
    assert res["failed"]["analysis/x/reads.py"].startswith("FileNotFoundError") and res["failed"]["analysis/x/exits.py"].startswith("SystemExit")
    assert all("outside the clean tree" in res["failed"][f"analysis/x/{m}.py"] for m in ("runs", "git")) # the file exists: only the rule stops it
    assert sorted(check_tree(tree, [])["failed"]) == ["analysis/x/exits.py", "analysis/x/reads.py"]


def test_the_folders_kept_out_are_the_run_folder_and_the_checkout():
    """The list does not depend on where the tree lies, so a --basetemp or TMPDIR under the run folder keeps the run folder out."""
    assert KEPT_OUT == [str(RUNS), str(ROOT), "/srv/shared/Workspace/phd"]


def test_a_tree_inside_a_kept_out_folder_is_exempt_but_the_folder_is_not(tmp_path):
    """A tree built inside a kept-out folder reads and names its own files, while a read of that folder's other files, or a process
    that names the folder, still fails."""
    keep = tmp_path / "runs"
    tree = keep / "scratch/tmp/clean"
    (tree / "v5b2").mkdir(parents=True)
    (tree / "analysis/x").mkdir(parents=True)
    (tree / "v5b2/__init__.py").write_text("")
    (tree / "analysis/x/own.json").write_text("{}")
    (tree / "analysis/x/own.py").write_text("import json, subprocess\nfrom pathlib import Path\nH = Path(__file__).resolve().parent\n"
                                            "X = json.load(open(H / 'own.json'))\nsubprocess.run(['ls', str(H)], capture_output=True, check=True)\n")
    (keep / "stored.json").write_text("{}")
    (tree / "analysis/x/runs.py").write_text(f"import json\nX = json.load(open({str(keep / 'stored.json')!r}))\n")
    (tree / "analysis/x/near.py").write_text(f"import json\nX = json.load(open({str(tree) + 'x/own.json'!r}))\n")
    (tree.parent / "cleanx/own.json").parent.mkdir()
    (tree.parent / "cleanx/own.json").write_text("{}")
    (tree / "analysis/x/git.py").write_text(f"import subprocess\nsubprocess.run(['git', '-C', {str(keep)!r}, 'status'], capture_output=True)\n")
    res = check_tree(tree, [str(keep)])
    assert res["forbidden"] == [str(keep)] and res["loaded"] == 5, res
    assert sorted(res["failed"]) == ["analysis/x/git.py", "analysis/x/near.py", "analysis/x/runs.py"], res
    assert all("outside the clean tree" in v for v in res["failed"].values()), res


if __name__ == "__main__":
    tree = Path(sys.argv[1]).resolve()
    kept = [x for x in os.environ.get("FORBID", "").split(":") if x]
    forbid(kept, str(tree))
    names = modules(tree)
    print("RESULT " + json.dumps({"loaded": len(names), "failed": load_all(tree), "forbidden": kept}), flush=True)
