"""The deploy kit under toolchain/remote: acceptance, MANIFEST and rental logic, with no network, no rental and no simulation.
ssh, tmux and the vastai CLI are stand-ins written here; a stand-in refuses any path outside its sandbox.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
REMOTE = ROOT / "toolchain/remote"
LAPTOP = "/home/catalin/work/phd"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, REMOTE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def script(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


@pytest.mark.parametrize("name", sorted(p.name for p in REMOTE.glob("*.sh")))
def test_shell_script_parses(name):
    assert subprocess.run(["bash", "-n", str(REMOTE / name)], capture_output=True, text=True).stderr == ""


def test_bootstrap_ends_in_the_acceptance_checks():
    """Nothing may follow the checks: their exit status is the deploy's."""
    lines = [x for x in (REMOTE / "bootstrap.sh").read_text().splitlines() if x.strip() and not x.startswith("#")]
    assert lines[0] == "set -euo pipefail"
    assert lines[-1] == 'exec bash "$C/toolchain/remote/accept.sh" "$C"'
    assert "ACCEPT PASS" not in (REMOTE / "bootstrap.sh").read_text()


# The venv part of bootstrap.sh, run as it is written, with stand-ins for apt-get, uv, curl and the interpreters.
PIN = (REMOTE / "python_version.txt").read_text().strip()
SEAL = "5" * 64 # stands for the SHA-256 of the snapshot's hashed lock
FAKE_PYTHON = """#!/bin/bash
# An interpreter of version {v}: answers the version question, makes a venv that holds a copy of itself, and records a pip call.
case "$1" in
  -c) echo {v} ;;
  -m) if [ "$2" = pip ]; then echo "pip ${{*:3}}" >> "$LOG"; touch "$(dirname "$0")/installed"; exit ${{PIP_RC:-0}}; fi
      mkdir -p "$3/bin" && cp "$0" "$3/bin/python" && echo "venv from $(basename "$0")" >> "$LOG" ;;
esac
"""
FAKE_APT = '#!/bin/bash\necho "apt-get $*" >> "$LOG"\n[ -z "$APT_GIVES" ] || cp "$APT_GIVES" "$SYS"\nexit ${APT_RC:-0}\n'
FAKE_UV = '#!/bin/bash\necho "uv $*" >> "$LOG"\n[ "$1 $2" != "python find" ] || echo "$UV_PYTHON"\n'
FAKE_CURL = '#!/bin/bash\necho "curl $*" >> "$LOG"\necho "cp \\"$UV_SRC\\" \\"$BIN/uv\\""\n'


def select_python(tmp_path: Path, venv: str | None = None, distro: str | None = None, apt_rc: int = 0, uv: bool = True, seal: str | None = SEAL,
                  install: bool = False, pip_rc: int = 0) -> tuple:
    """Runs the selection with a venv of that version already there (or none), carrying that seal (or none), and a distribution Python of
    that version (or none). install: go on through the hash-checked install and the seal."""
    text = (REMOTE / "bootstrap.sh").read_text()
    block = text[text.index("pyv() {"):text.index("cat > $T/env.sh" if install else "# pip refuses any file")]
    assert block.count("/usr/bin/python3.14") == 2 and "uv python install" in block and ("pip install" in block) == install
    bin_, tools, toolchain, log = tmp_path / "bin", tmp_path / "tools", tmp_path / "toolchain", tmp_path / "log"
    for name, body in (("apt-get", FAKE_APT), ("curl", FAKE_CURL), ("uv" if uv else "uv.src", FAKE_UV)):
        script(bin_ / name, body)
    for name in ("mkdir", "cp", "sh", "basename", "cat", "mv", "date", "touch", "dirname"): # nothing else of the machine is on the PATH, so no real apt-get, curl, uv or pip can run
        tools.mkdir(exist_ok=True)
        if not (tools / name).exists(): # a second run in one folder
            (tools / name).symlink_to(shutil.which(name))
    script(tmp_path / "py/python-distro", FAKE_PYTHON.format(v=distro or "0"))
    script(tmp_path / "py/python-uv", FAKE_PYTHON.format(v=PIN))
    if venv:
        script(toolchain / "venv/bin/python", FAKE_PYTHON.format(v=venv))
        if seal is not None:
            (toolchain / "venv/hashed_lock.sha256").write_text(seal + "\n")
    log.write_text("")
    env = {"PATH": f"{bin_}:{tools}", "T": str(toolchain), "PYV": PIN, "SUDO": "", "SYS": str(tmp_path / "usr-bin-python3.14"), "LOG": str(log),
           "HS": SEAL, "H": "/code/toolchain/requirements_hashed.txt", "PIP_RC": str(pip_rc),
           "APT_GIVES": str(tmp_path / "py/python-distro") if distro else "", "APT_RC": str(apt_rc), "UV_PYTHON": str(tmp_path / "py/python-uv"),
           "UV_SRC": str(bin_ / "uv.src"), "BIN": str(bin_)}
    r = subprocess.run(["/bin/bash", "-c", "set -euo pipefail\n" + block.replace("/usr/bin/python3.14", "$SYS")], capture_output=True, text=True, env=env)
    made = toolchain / "venv/bin/python"
    version = subprocess.run([str(made), "-c", ""], capture_output=True, text=True, env=env).stdout.strip() if made.exists() else None
    return r, log.read_text().splitlines(), version


APT = "apt-get install -y -qq python3.14 python3.14-venv"
UV = [f"uv python install {PIN}", f"uv python find {PIN}", "venv from python-uv"]


def test_bootstrap_keeps_a_venv_on_the_pinned_python(tmp_path):
    r, log, version = select_python(tmp_path, venv=PIN)
    assert (r.returncode, log, version) == (0, [], PIN)


def test_bootstrap_stops_on_a_venv_of_another_patch_version(tmp_path):
    """At HEAD 07cb891 any existing venv was reused, whatever its Python."""
    r, log, version = select_python(tmp_path, venv="3.14.3")
    assert r.returncode == 1 and log == [] and version == "3.14.3" # nothing deleted, nothing installed
    assert f"runs Python 3.14.3, the pin is {PIN}: remove the venv and re-run" in r.stderr


def test_bootstrap_takes_the_distribution_python_only_at_the_pin(tmp_path):
    r, log, version = select_python(tmp_path / "at_pin", distro=PIN)
    assert (r.returncode, log, version) == (0, [APT, "venv from usr-bin-python3.14"], PIN), r.stderr
    r, log, version = select_python(tmp_path / "other_patch", distro="3.14.3")
    assert (r.returncode, log, version) == (0, [APT, *UV], PIN), r.stderr


def test_bootstrap_fetches_the_exact_pin_when_the_distribution_has_no_python(tmp_path):
    """At HEAD 07cb891 the fallback was 'uv python install 3.14', which takes the newest patch version."""
    r, log, version = select_python(tmp_path / "with_uv", apt_rc=100)
    assert (r.returncode, log, version) == (0, [APT, *UV], PIN), r.stderr
    r, log, version = select_python(tmp_path / "without_uv", apt_rc=100, uv=False)
    assert (r.returncode, log, version) == (0, [APT, "curl -LsSf https://astral.sh/uv/install.sh", *UV], PIN), r.stderr


PIP = "pip install -q --require-hashes -r /code/toolchain/requirements_hashed.txt --extra-index-url https://download.pytorch.org/whl/cpu"


def venv_state(tmp_path: Path) -> tuple:
    """(what the toolchain folder holds, the seal of its venv, whether a pip call reached that venv)."""
    venv = tmp_path / "toolchain/venv"
    seal = (venv / "hashed_lock.sha256").read_text() if (venv / "hashed_lock.sha256").is_file() else None
    return sorted(p.name.split(".failed.")[0] + (".failed" if ".failed." in p.name else "") for p in (tmp_path / "toolchain").iterdir()), seal, (venv / "bin/installed").exists()


def test_bootstrap_builds_the_venv_from_the_hashed_lock_and_seals_it(tmp_path):
    """Before wave 5 of the audit the install was 'pip install -r requirements_lock.txt': no file was checked against a hash."""
    r, log, version = select_python(tmp_path, apt_rc=100, install=True)
    assert (r.returncode, log, version) == (0, [APT, *UV, PIP], PIN), r.stderr
    assert venv_state(tmp_path) == (["venv"], SEAL + "\n", True)


def test_bootstrap_keeps_a_venv_that_carries_the_seal_of_this_hashed_lock(tmp_path):
    """A re-run: nothing is rebuilt, and the hash-checked install is applied again, which installs whatever a pin lacks."""
    r, log, version = select_python(tmp_path, venv=PIN, install=True)
    assert (r.returncode, log, version) == (0, [PIP], PIN), r.stderr
    assert venv_state(tmp_path) == (["venv"], SEAL + "\n", True)


@pytest.mark.parametrize("seal", [None, "4" * 64, ""])
def test_bootstrap_stops_on_a_venv_it_did_not_build_from_this_hashed_lock(tmp_path, seal):
    """An on-start build or another kit's venv holds the pins already, so a hash-checked install over it would check no file
    (seen with pip 26.2.1: exit 0 with a changed wheel on offer). It is neither used nor touched."""
    r, log, version = select_python(tmp_path, venv=PIN, seal=seal, install=True)
    assert r.returncode == 1 and log == [] and version == PIN
    assert "was not built from this snapshot's hashed lock: move it away when no job runs from it" in r.stderr
    assert venv_state(tmp_path) == (["venv"], None if seal is None else seal + "\n", False)


def test_bootstrap_stops_on_a_folder_that_is_not_a_whole_venv(tmp_path):
    """A venv folder without an interpreter (a build that stopped) is not filled in: what it holds was not checked."""
    (tmp_path / "toolchain/venv/lib").mkdir(parents=True)
    r, log, version = select_python(tmp_path, install=True)
    assert r.returncode == 1 and log == [] and version is None and "was not built from this snapshot's hashed lock" in r.stderr


def test_a_failed_install_leaves_no_venv_under_the_name_the_runs_use(tmp_path):
    """The partial venv is moved, not deleted, and carries no seal; the next deploy builds again from nothing."""
    r, log, version = select_python(tmp_path, apt_rc=100, install=True, pip_rc=1)
    assert r.returncode == 1 and log == [APT, *UV, PIP] and version is None
    assert "the hash-checked install failed" in r.stderr and "the partial venv was moved to" in r.stderr
    assert venv_state(tmp_path) == (["venv.failed"], None, False)
    assert not list((tmp_path / "toolchain").glob("venv.failed.*/hashed_lock.sha256"))
    r, log, version = select_python(tmp_path, apt_rc=100, install=True)
    assert (r.returncode, version) == (0, PIN) and venv_state(tmp_path) == (["venv", "venv.failed"], SEAL + "\n", True)


def test_a_failed_install_into_a_sealed_venv_leaves_it_in_place(tmp_path):
    r, log, version = select_python(tmp_path, venv=PIN, install=True, pip_rc=1)
    assert r.returncode == 1 and log == [PIP] and version == PIN
    assert "the hash-checked install failed" in r.stderr and "moved" not in r.stderr
    assert venv_state(tmp_path) == (["venv"], SEAL + "\n", True)


def test_the_seal_is_the_sha256_of_the_shipped_hashed_lock(tmp_path):
    """The two lines of bootstrap.sh that name the hashed lock and hash it, run as written; a snapshot without the file stops there."""
    text = (REMOTE / "bootstrap.sh").read_text()
    lines = [x for x in text.splitlines() if x.startswith(("H=", "HS="))]
    assert lines[0] == "H=$C/toolchain/requirements_hashed.txt" and len(lines) == 2
    assert text.index(lines[1]) < text.index("apt-get update") # before anything is installed
    (tmp_path / "toolchain").mkdir()
    cmd = "set -euo pipefail\n" + "\n".join(lines) + '\necho "$HS"'
    r = subprocess.run(["/bin/bash", "-c", cmd], capture_output=True, text=True, env={**os.environ, "C": str(tmp_path)})
    assert r.returncode != 0 and r.stdout == "" and "requirements_hashed.txt" in r.stderr
    (tmp_path / "toolchain/requirements_hashed.txt").write_bytes((ROOT / "toolchain/requirements_hashed.txt").read_bytes())
    r = subprocess.run(["/bin/bash", "-c", cmd], capture_output=True, text=True, env={**os.environ, "C": str(tmp_path)})
    assert r.returncode == 0 and r.stdout.strip() == hashlib.sha256((ROOT / "toolchain/requirements_hashed.txt").read_bytes()).hexdigest()


# The end of bootstrap.sh, after the install, run as written with a stand-in venv and a stand-in accept.sh.
TRAINER_TESTS = ["tests/test_train_per_cav.py", "tests/test_train_merge_coordinator.py", "tests/test_input_norm.py"]
CALLER = """#!/bin/bash
# Records the call, its folder and the settings a run needs; a call that names $FAIL exits 3.
echo "$(basename "$0") $* | $PWD | ${SUMO_HOME-unset} ${OMP_NUM_THREADS-unset} ${PYTHONDONTWRITEBYTECODE-unset}" >> "$CALLS"
case "$*" in *"${FAIL:-no such call}"*) exit 3 ;; esac
"""


def bootstrap_end(tmp_path: Path, fail: str = "") -> tuple:
    text = (REMOTE / "bootstrap.sh").read_text()
    block = text[text.index("cat > $T/env.sh"):]
    toolchain, code, calls = tmp_path / "toolchain", tmp_path / "code", tmp_path / "calls"
    script(toolchain / "venv/bin/python", CALLER)
    script(code / "toolchain/remote/accept.sh", CALLER + 'echo "ACCEPT PASS"\n')
    calls.write_text("")
    env = {k: v for k, v in os.environ.items() if k not in ("OMP_NUM_THREADS", "PYTHONDONTWRITEBYTECODE")}
    env |= {"T": str(toolchain), "C": str(code), "CALLS": str(calls), "FAIL": fail, "SUMO_HOME": "/opt/sumo"}
    r = subprocess.run(["/bin/bash", "-c", "set -euo pipefail\n" + block], capture_output=True, text=True, env=env, cwd=tmp_path)
    return r, calls.read_text().splitlines(), code


def test_bootstrap_runs_the_trainer_tests_before_the_acceptance(tmp_path):
    """Before wave 2 of the audit the deploy ran no trainer test: the acceptance runs tests/test_toolchain.py and tests/test_round1.py only."""
    assert all((ROOT / t).is_file() for t in TRAINER_TESTS)
    r, calls, code = bootstrap_end(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    # From the snapshot, with the run settings, and without pytest's cache or byte-code, so the snapshot is unchanged at its MANIFEST check.
    assert calls[0] == f"python -m pytest -q -p no:cacheprovider {' '.join(TRAINER_TESTS)} | {code} | unset 1 1"
    assert [c.split(" | ")[0] for c in calls[1:]] == [f"accept.sh {code}"]
    assert r.stdout.splitlines()[-1] == "ACCEPT PASS" and (tmp_path / "toolchain/env.sh").is_file()


def test_bootstrap_stops_before_the_acceptance_when_a_trainer_test_fails(tmp_path):
    r, calls, _ = bootstrap_end(tmp_path, fail=TRAINER_TESTS[-1])
    assert r.returncode == 1 and r.stdout.splitlines()[-1] == "ACCEPT FAIL: trainer tests (exit 3)"
    assert len(calls) == 1 and "ACCEPT PASS" not in r.stdout


# Acceptance: a stand-in interpreter records each call and fails the ones named in FAIL.
STUB = """#!/bin/bash
echo "$(basename "$0") $*" >> "$CALLS"
for f in $FAIL; do case "$*" in *"$f"*) exit ${FAIL_CODE:-1} ;; esac; done
[ "$(basename "$0")" != netconvert ] || printf 'Eclipse SUMO netconvert 1.27.1\\nBuild features\\n'
exit 0
"""


SHIPPED = ("COMMIT", "MANIFEST")


def accept(tmp_path: Path, fail: str = "", code: str = "1", has: tuple = SHIPPED) -> tuple:
    """accept.sh on a copy that holds the files named in has, each with one line."""
    bin_, copy = tmp_path / "bin", tmp_path / "abc1234"
    for name in ("python", "netconvert"):
        script(bin_ / name, STUB)
    copy.mkdir(exist_ok=True)
    for name in has:
        (copy / name).write_text("x\n")
    calls = tmp_path / "calls"
    calls.unlink(missing_ok=True)
    r = subprocess.run(["bash", str(REMOTE / "accept.sh"), str(copy), str(tmp_path / "out")], capture_output=True, text=True,
                       env={**os.environ, "PY": str(bin_ / "python"), "CALLS": str(calls), "FAIL": fail, "FAIL_CODE": code})
    return r, calls.read_text().splitlines()


def test_acceptance_runs_every_check_in_order(tmp_path):
    r, calls = accept(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    out = str(tmp_path / "out")
    assert [c.split(" -c ")[0] for c in calls] == [
        "python toolchain/remote/manifest.py .",
        "python",
        "netconvert --version",
        "python -m pytest -q tests/test_toolchain.py tests/test_round1.py",
        f"python analysis/round1/checks1.py rows {out}",
        f"python analysis/t1107/checks.py t3 {out}",
        f"python toolchain/remote/fingerprint.py {out} --envs 3 --check toolchain/remote/fingerprint.ref"]
    assert r.stdout.splitlines()[0] == "Eclipse SUMO netconvert 1.27.1"
    assert r.stdout.splitlines()[-1].startswith("ACCEPT PASS: ") and r.stdout.splitlines()[-1].endswith("code abc1234")


@pytest.mark.parametrize("files, shown", [
    ({"cpu.max": "6144000 100000\n"}, "61.4 CPUs allocated"),
    ({"cpu.max": "max 100000\n"}, "all CPUs allocated"),
    ({"cpu/cpu.cfs_quota_us": "6143999\n", "cpu/cpu.cfs_period_us": "100000\n"}, "61.4 CPUs allocated"),
    ({"cpu/cpu.cfs_quota_us": "-1\n", "cpu/cpu.cfs_period_us": "100000\n"}, "all CPUs allocated"),
    ({}, "all CPUs allocated")])
def test_acceptance_reports_the_quota_on_both_cgroup_layouts(tmp_path, monkeypatch, files, shown):
    """At 6b56d87 only cgroup v2 was read, so a v1 host with a quota of 61.4 CPUs was reported as "all CPUs allocated"."""
    cg = tmp_path / "cgroup"
    for name, text in files.items():
        (cg / name).parent.mkdir(parents=True, exist_ok=True)
        (cg / name).write_text(text)
    cg.mkdir(exist_ok=True)
    monkeypatch.setenv("CGROUP_ROOT", str(cg))
    r, _ = accept(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.splitlines()[-1].startswith(f"ACCEPT PASS: {shown} of ")


def test_acceptance_of_a_git_checkout_skips_the_manifest(tmp_path):
    r, calls = accept(tmp_path, has=(".git",))
    assert r.returncode == 0 and not any("manifest.py" in c for c in calls)


@pytest.mark.parametrize("has", [(), ("COMMIT",), ("MANIFEST",), SHIPPED, (".git", "COMMIT"), (".git", "MANIFEST")])
def test_acceptance_asks_for_the_manifest_of_every_copy_but_a_git_checkout(tmp_path, has):
    """Before the repair the check was skipped whenever MANIFEST was absent, so a snapshot that had lost it was accepted."""
    _, calls = accept(tmp_path, has=has)
    assert calls[0] == "python toolchain/remote/manifest.py ."


@pytest.mark.parametrize("gone", ["MANIFEST", "COMMIT", "both"])
def test_acceptance_fails_on_a_snapshot_that_lost_its_manifest_or_commit(tmp_path, gone):
    """The real manifest.py under the real accept.sh: a half-shipped copy is not checked, which counts as failed."""
    copy = tmp_path / "abc1234"
    (copy / "toolchain/remote").mkdir(parents=True)
    shutil.copy(REMOTE / "manifest.py", copy / "toolchain/remote/manifest.py")
    snapshot(copy)
    bin_ = tmp_path / "bin"
    script(bin_ / "netconvert", STUB)
    script(bin_ / "python", f'#!/bin/bash\ncase "$*" in *manifest.py*) exec {sys.executable} "$@" ;; esac\nexit 0\n')
    env = {**os.environ, "PY": str(bin_ / "python"), "CALLS": str(tmp_path / "calls"), "FAIL": ""}
    whole = subprocess.run(["bash", str(REMOTE / "accept.sh"), str(copy), str(tmp_path / "out")], capture_output=True, text=True, env=env)
    assert whole.returncode == 0 and whole.stdout.splitlines()[0].startswith("MANIFEST PASS") and "ACCEPT PASS" in whole.stdout
    for name in SHIPPED if gone == "both" else (gone,):
        (copy / name).unlink()
    r = subprocess.run(["bash", str(REMOTE / "accept.sh"), str(copy), str(tmp_path / "out")], capture_output=True, text=True, env=env)
    assert r.returncode == 1 and "ACCEPT PASS" not in r.stdout
    assert "MANIFEST NOT CHECKED" in r.stdout
    assert r.stdout.splitlines()[-1] == "ACCEPT FAIL: shipped files equal MANIFEST (exit 2)"


@pytest.mark.parametrize("fail,name", [("manifest.py", "shipped files equal MANIFEST"), ("libsumo", "imports"), ("--version", "netconvert"),
                                       ("test_toolchain.py", "pinned toolchain and round 1 tests"), ("checks1.py", "stored rows reproduce"),
                                       ("fingerprint.py", "training fingerprint")])
def test_acceptance_fails_when_any_check_fails(tmp_path, fail, name):
    r, calls = accept(tmp_path, fail)
    assert r.returncode == 1
    assert "ACCEPT PASS" not in r.stdout
    assert r.stdout.splitlines()[-1] == f"ACCEPT FAIL: {name} (exit 1)"
    assert fail in calls[-1] # nothing runs after the failed check


def test_acceptance_fails_on_a_training_check_that_was_not_made(tmp_path):
    """Status 2 is fingerprint.py's "not checked": at HEAD 07cb891 that case exited 0 and ACCEPT PASS followed."""
    r, _ = accept(tmp_path, "fingerprint.py", code="2")
    assert r.returncode == 1 and "ACCEPT PASS" not in r.stdout
    assert r.stdout.splitlines()[-1] == "ACCEPT FAIL: training fingerprint (exit 2)"


# The code hash of the stand-in tree below, as fingerprint.py computes it.
STAND_IN_CODE = hashlib.sha256(b"v5b2/x.py" + b"x = 1\n").hexdigest()[:16]


@pytest.mark.parametrize("reference", [None, "f" * 64 + " " + "0" * 16 + "\n", "f" * 64 + " " + STAND_IN_CODE + "\n",
                                       "f" * 64 + " " + STAND_IN_CODE + "\nenvs 1\npython 0\ntorch 0\nnumpy 0\nlibsumo 0\n"])
def test_acceptance_with_the_real_fingerprint_script_and_no_usable_reference(tmp_path, reference):
    """The real fingerprint.py on a stand-in tree: a reference that is missing, stale, without its run and libraries, or of the recorded run
    fails the acceptance before any training run."""
    copy = tmp_path / "abc1234"
    (copy / "toolchain/remote").mkdir(parents=True)
    (copy / "v5b2").mkdir()
    (copy / "v5b2/x.py").write_text("x = 1\n")
    shutil.copy(REMOTE / "fingerprint.py", copy / "toolchain/remote/fingerprint.py")
    if reference:
        (copy / "toolchain/remote/fingerprint.ref").write_text(reference)
    bin_ = tmp_path / "bin"
    script(bin_ / "netconvert", STUB)
    script(bin_ / "python", f'#!/bin/bash\ncase "$*" in *fingerprint.py*) exec {sys.executable} "$@" ;; esac\nexit 0\n')
    r = subprocess.run(["bash", str(REMOTE / "accept.sh"), str(copy), str(tmp_path / "out")], capture_output=True, text=True,
                       env={**os.environ, "PY": str(bin_ / "python"), "CALLS": str(tmp_path / "calls"), "FAIL": ""})
    assert r.returncode == 1 and "ACCEPT PASS" not in r.stdout
    assert "NOT CHECKED" in r.stdout
    assert r.stdout.splitlines()[-1] == "ACCEPT FAIL: training fingerprint (exit 2)"
    assert not (tmp_path / "out").exists()


# MANIFEST: a snapshot as remote.sh ships it, checked by manifest.py.
mf = load("manifest")
SHIP_MANIFEST = "find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum"


def snapshot(d: Path) -> Path:
    files = {"v5b2/a.py": "a = 1\n", "analysis/b.py": "b = 2\n", "toolchain/x.txt": "pin\n", "name with space.md": "t\n"}
    for f, text in files.items():
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        (d / f).write_text(text)
    manifest = subprocess.run(["bash", "-c", SHIP_MANIFEST], cwd=d, capture_output=True, text=True, check=True).stdout
    (d / "MANIFEST").write_text(manifest)
    (d / "COMMIT").write_text("c" * 40 + "\n")
    return d


def planb_state(d: Path) -> tuple:
    """Plan B's own verdict on the same copy (pb.code_state decided its stages): the two rules must agree."""
    sys.path.insert(0, str(ROOT / "analysis/planb"))
    import pb
    cs = pb.code_state(d)
    return cs["commit"], cs["clean"]


def test_manifest_pipeline_here_is_the_one_remote_sh_ships():
    assert f"(cd \"$tmp\" && {SHIP_MANIFEST})" in (REMOTE / "remote.sh").read_text()


def test_manifest_passes_on_an_untouched_snapshot(tmp_path, capsys):
    d = snapshot(tmp_path)
    (d / "v5b2/__pycache__").mkdir()
    (d / "v5b2/__pycache__/a.cpython-314.pyc").write_bytes(b"\0")
    (d / "v5b2/__pycache__/stray.py").write_text("")
    (d / ".pytest_cache").mkdir()
    (d / ".pytest_cache/README.md").write_text("")
    assert mf.faults(d) == []
    assert mf.main([str(d)]) == 0
    assert capsys.readouterr().out == f"MANIFEST PASS: commit {'c' * 40}, 4 files\n"
    assert planb_state(d) == ("c" * 40, True)


CHANGES = {"changed ./v5b2/a.py": lambda d: (d / "v5b2/a.py").write_text("a = 2\n"),
           "changed ./toolchain/x.txt": lambda d: (d / "toolchain/x.txt").write_text("pin \n"),
           "missing ./analysis/b.py": lambda d: (d / "analysis/b.py").unlink(),
           "missing ./name with space.md": lambda d: (d / "name with space.md").unlink(),
           "added ./analysis/json.py": lambda d: (d / "analysis/json.py").write_text(""),
           "MANIFEST lists no file": lambda d: (d / "MANIFEST").write_text(""),
           "unreadable line 'garbage'": lambda d: (d / "MANIFEST").write_text((d / "MANIFEST").read_text() + "garbage\n")}


@pytest.mark.parametrize("fault", CHANGES)
def test_manifest_fails_on_a_changed_snapshot(tmp_path, capsys, fault):
    d = snapshot(tmp_path)
    CHANGES[fault](d)
    assert fault in mf.faults(d)
    assert mf.main([str(d)]) == 1
    assert "MANIFEST FAIL" in capsys.readouterr().out
    if "unreadable" not in fault: # Plan B's reader stops on such a line instead of giving a verdict
        assert planb_state(d) == ("c" * 40, False)


@pytest.mark.parametrize("gone", ["COMMIT", "MANIFEST"])
def test_manifest_refuses_a_copy_that_was_not_shipped(tmp_path, capsys, gone):
    d = snapshot(tmp_path)
    (d / gone).unlink()
    assert mf.main([str(d)]) == 2
    assert "NOT CHECKED" in capsys.readouterr().out


# remote.sh end to end: ship a commit of a throw-away repository and start jobs, with ssh and tmux run here inside a sandbox.
FAKE_SSH = """#!/bin/bash
# The last argument is the remote command; the laptop's root is moved into the sandbox, and anything outside it is refused.
cmd="${@: -1}"
cmd="${cmd//\\/home\\/catalin\\/work\\/phd/$SANDBOX}"
case "$cmd" in *"$SANDBOX"*) ;; *) echo "refused: $cmd" >&2; exit 97 ;; esac
case "${cmd//$SANDBOX/}" in *"/home/"*) echo "refused: $cmd" >&2; exit 97 ;; esac
case "$cmd" in
  # A job script: its first two lines name the snapshot and the environment file.
  "cat > "*"/jobs/"*) sed "1,2s#/home/catalin/work/phd#$SANDBOX#" | bash -c "$cmd" ;;
  *) bash -c "$cmd" ;;
esac
"""
FAKE_TMUX = '#!/bin/bash\n# tmux new -d -s NAME CMD: run CMD now, in the foreground\nbash -c "${@: -1}"\nexit 0\n'


class Rig:
    def __init__(self, tmp_path: Path, with_manifest_py: bool = True):
        self.repo, self.box, self.bin = tmp_path / "repo", tmp_path / "box", tmp_path / "bin"
        files = {"toolchain/remote/remote.sh": (REMOTE / "remote.sh").read_text(), "pkg/a.py": "a = 1\n", "data/x.txt": "x\n"}
        if with_manifest_py:
            files["toolchain/remote/manifest.py"] = (REMOTE / "manifest.py").read_text()
        for f, text in files.items():
            (self.repo / f).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / f).write_text(text)
        script(self.bin / "ssh", FAKE_SSH)
        script(self.bin / "tmux", FAKE_TMUX)
        (self.box / "v5b1_runs/jobs").mkdir(parents=True)
        (self.box / "phd_speed_harmo_v5b1_toolchain").mkdir()
        (self.box / "phd_speed_harmo_v5b1_toolchain/env.sh").write_text(f"export PATH={Path(sys.executable).parent}:$PATH\n")
        (tmp_path / "tmp").mkdir()
        # Git settings of the machine (signing, hooks, identity) must not reach the throw-away repository.
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "SANDBOX": str(self.box), "TMPDIR": str(tmp_path / "tmp"),
                    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        for k in ("REF", "CODE", "RUSER", "DATA_EXTRA", "GIT_DIR", "GIT_WORK_TREE"):
            self.env.pop(k, None)
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "snapshot"]):
            subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True)
        self.full = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def remote(self, *args, **env) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(self.repo / "toolchain/remote/remote.sh"), *args], capture_output=True, text=True,
                              env={**self.env, **env}, cwd=self.repo)

    def ship(self) -> Path:
        r = self.remote("code", "host", "22", "HEAD")
        assert r.returncode == 0, r.stderr
        return self.box / "code" / r.stdout.strip().splitlines()[-1]

    def job(self, name: str, code: Path) -> tuple:
        mark = self.box / f"{name}.started"
        r = self.remote("run", "host", "22", name, f"touch {mark}", CODE=code.name)
        assert r.returncode == 0, r.stderr
        return mark.exists(), (self.box / f"v5b1_runs/jobs/{name}.log").read_text()


def test_shipped_snapshot_carries_its_commit_and_a_manifest_of_every_file(tmp_path):
    rig = Rig(tmp_path)
    code = rig.ship()
    assert code.name == rig.full[:len(code.name)] and len(code.name) >= 7
    assert (code / "COMMIT").read_text().strip() == rig.full
    listed = {line.split(None, 1)[1]: line.split()[0] for line in (code / "MANIFEST").read_text().splitlines()}
    assert set(listed) == {"./toolchain/remote/remote.sh", "./toolchain/remote/manifest.py", "./pkg/a.py", "./data/x.txt"}
    assert listed["./pkg/a.py"] == hashlib.sha256(b"a = 1\n").hexdigest()
    assert mf.main([str(code)]) == 0
    assert list((tmp_path / "tmp").iterdir()) == [] # the laptop-side scratch copy is removed


def test_a_job_starts_only_from_an_unchanged_snapshot(tmp_path):
    rig = Rig(tmp_path)
    code = rig.ship()
    started, log = rig.job("clean", code)
    assert started and log.startswith(f"MANIFEST PASS: commit {rig.full}, 4 files")
    (code / "pkg/a.py").write_text("a = 2\n")
    started, log = rig.job("edited", code)
    assert not started and "MANIFEST FAIL" in log and "changed ./pkg/a.py" in log
    (code / "pkg/a.py").write_text("a = 1\n")
    (code / "pkg/json.py").write_text("")
    started, log = rig.job("added", code)
    assert not started and "added ./pkg/json.py" in log
    (code / "pkg/json.py").unlink()
    assert rig.job("restored", code)[0]


def test_a_snapshot_shipped_before_manifest_py_is_checked_by_sha256sum(tmp_path):
    rig = Rig(tmp_path, with_manifest_py=False)
    code = rig.ship()
    assert rig.job("clean", code) == (True, "")
    (code / "data/x.txt").write_text("y\n")
    started, log = rig.job("edited", code)
    assert not started and "STOPPED: the code differs from its MANIFEST" in log


def test_a_job_does_not_start_without_its_snapshot(tmp_path):
    rig = Rig(tmp_path)
    rig.ship()
    started, log = rig.job("nowhere", Path("0000000"))
    assert not started


# vast.py: the vastai CLI is a scripted stand-in; nothing here can reach the provider.
vast = load("vast")
OFFERS = [{"id": 1, "dph_total": 0.10, "cpu_cores_effective": 24.0, "cpu_ram": 65536, "cpu_name": "Xeon E5-2690 v4", "cpu_ghz": 2.6},
          {"id": 2, "dph_total": 0.12, "cpu_cores_effective": 32.0, "cpu_ram": 131072, "cpu_name": "AMD EPYC 7551P", "cpu_ghz": 2.0},
          {"id": 3, "dph_total": 0.14, "cpu_cores_effective": 24.0, "cpu_ram": 65536, "cpu_name": " AMD Ryzen 9 5900X ", "cpu_ghz": 5.0,
           "geolocation": "PL", "reliability2": 0.9981},
          {"id": 4, "dph_total": 0.15, "cpu_cores_effective": 64.0, "cpu_ram": 262144, "cpu_name": None},
          {"id": 5, "dph_total": 0.16, "cpu_cores_effective": 48.0, "cpu_ram": 131072, "cpu_name": "AMD EPYC 7B13"},
          {"id": 6, "dph_total": 0.17, "cpu_cores_effective": 64.0, "cpu_ram": 131072, "cpu_name": "Xeon Phi 7250"}]


class Cli:
    """Answers the vastai and ssh calls of vast.py from a script and records them."""

    def __init__(self, monkeypatch, module=None, offers=OFFERS, statuses=("loading", "running"), url="ssh://root@ssh5.vast.ai:41234",
                 ssh=(1, 0), fail=None):
        self.calls, self.slept = [], []
        self.offers, self.statuses, self.url, self.ssh, self.fail = offers, list(statuses), url, list(ssh), fail
        fake = SimpleNamespace(run=self.run)
        if module is None: # the script run as __main__ takes the real modules
            monkeypatch.setattr(subprocess, "run", self.run)
            monkeypatch.setattr("time.sleep", self.slept.append)
            monkeypatch.setattr(sys, "executable", "/nonexistent/bin/python")
        else:
            monkeypatch.setattr(module, "subprocess", fake)
            monkeypatch.setattr(module, "time", SimpleNamespace(sleep=self.slept.append))
            monkeypatch.setattr(module, "VAST", "/nonexistent/bin/vastai")

    def run(self, cmd, **kw):
        self.calls.append(list(cmd))
        if cmd[0] == "ssh":
            return SimpleNamespace(returncode=self.ssh.pop(0) if len(self.ssh) > 1 else self.ssh[0])
        assert cmd[0] == "/nonexistent/bin/vastai", cmd
        verb = " ".join(cmd[1:3])
        if self.fail and verb.startswith(self.fail):
            return SimpleNamespace(returncode=1, stdout="", stderr="401: bad api key\n")
        out = {"search offers": lambda: json.dumps(self.offers),
               "create instance": lambda: json.dumps({"new_contract": 777}),
               "show instance": lambda: json.dumps({"actual_status": self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]}),
               "show instances": lambda: json.dumps([{"id": 777, "actual_status": "running", "dph_total": 0.14, "label": "v5b1", "cpu_name": " Ryzen "}]),
               "destroy instance": lambda: "destroying instance 777.",
               }.get(verb, lambda: self.url if cmd[1] == "ssh-url" else None)()
        assert out is not None, cmd
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    def verbs(self) -> list:
        return [" ".join(c[1:3]) if c[0] != "ssh" else "ssh" for c in self.calls]


def typed(monkeypatch, text: str) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))


def test_offers_drop_the_slow_cpu_families_and_keep_the_price_order(monkeypatch):
    cli = Cli(monkeypatch, vast)
    assert [r["id"] for r in vast.offers()] == [3, 4, 5]
    assert cli.calls == [["/nonexistent/bin/vastai", "search", "offers", vast.SPEC, "-o", "dph", "--raw"]]
    for need in ("cpu_arch=amd64", "cpu_cores_effective>=24", "cpu_ram>=32", "disk_space>=40", "reliability>0.99"):
        assert need in vast.SPEC.split()


def test_offer_line_shows_what_is_rented(monkeypatch):
    assert vast.line(OFFERS[2]) == "3  $0.140/h  24 threads  64 GB  AMD Ryzen 9 5900X 5.0 GHz  PL  reliability 0.998"
    assert vast.line(OFFERS[3]).startswith("4  $0.150/h  64 threads  256 GB  ? 0.0 GHz")
    assert vast.line({"id": "999"}) == "999 (picked by the caller)"


@pytest.mark.parametrize("answer", ["no\n", "\n", "y\n", "Yes\n", ""])
def test_nothing_is_rented_without_a_typed_yes(monkeypatch, answer):
    cli = Cli(monkeypatch, vast)
    typed(monkeypatch, answer)
    with pytest.raises(SystemExit, match="stopped"):
        vast.rent(None, False)
    assert cli.verbs() == ["search offers"]


def test_rent_takes_the_cheapest_fitting_offer_and_ends_with_the_ssh_command(monkeypatch, capsys):
    cli = Cli(monkeypatch, vast)
    monkeypatch.setattr(vast, "TEMPLATE", "")
    typed(monkeypatch, "yes\n")
    vast.rent(None, False)
    assert cli.calls[1] == ["/nonexistent/bin/vastai", "create", "instance", "3", "--image", vast.IMAGE, "--ssh", "--direct", "--disk", "40",
                            "--label", "v5b1", "--raw"]
    assert cli.verbs() == ["search offers", "create instance", "show instance", "show instance", "ssh-url 777", "ssh", "ssh"]
    assert cli.calls[-1][:3] == ["ssh", "-p", "41234"] and cli.calls[-1][-2:] == ["root@ssh5.vast.ai", "true"]
    out, err = capsys.readouterr()
    assert out.splitlines()[-1] == "ssh -p 41234 root@ssh5.vast.ai" # remote.sh launch takes the last line
    assert "Billing runs until destroy" in err and "vast.py destroy 777" in err
    assert cli.slept == [10, 10]


def test_rent_with_yes_does_not_read_the_keyboard(monkeypatch):
    cli = Cli(monkeypatch, vast)
    monkeypatch.setattr(sys, "stdin", None)
    vast.rent("5", True)
    assert cli.calls[1][3] == "5"


def test_rent_of_an_offer_outside_the_search_uses_the_given_id(monkeypatch, capsys):
    cli = Cli(monkeypatch, vast)
    vast.rent("424242", True)
    assert cli.calls[1][3] == "424242"
    assert "424242 (picked by the caller)" in capsys.readouterr().err


def test_rent_stops_when_no_offer_fits(monkeypatch):
    cli = Cli(monkeypatch, vast, offers=OFFERS[:2])
    with pytest.raises(SystemExit, match="no offer fits the spec"):
        vast.rent(None, True)
    assert cli.verbs() == ["search offers"]


def test_rent_from_a_template_passes_its_hash(monkeypatch):
    cli = Cli(monkeypatch, vast)
    monkeypatch.setattr(vast, "TEMPLATE", "abcdef")
    vast.rent(None, True)
    assert cli.calls[1][4:6] == ["--template_hash", "abcdef"] and "--image" not in cli.calls[1]


@pytest.mark.parametrize("kw,message", [({"statuses": ("loading",)}, "instance 777 not running after 15 min and still billing: vast.py destroy 777"),
                                        ({"url": "no address"}, "instance 777 still bills"),
                                        ({"ssh": (255,)}, "Instance 777 still bills")])
def test_a_rental_that_does_not_come_up_names_the_instance_that_bills(monkeypatch, kw, message):
    cli = Cli(monkeypatch, vast, **kw)
    with pytest.raises(SystemExit, match=message):
        vast.rent(None, True)
    assert "destroy instance" not in cli.verbs() # destroying stays the author's step


def test_a_failed_cli_call_stops_with_its_message(monkeypatch):
    Cli(monkeypatch, vast, fail="search offers")
    with pytest.raises(SystemExit, match="vastai search offers .* failed: 401: bad api key"):
        vast.offers()


def main(monkeypatch, *argv) -> None:
    monkeypatch.setattr(sys, "argv", ["vast.py", *argv])
    runpy.run_path(str(REMOTE / "vast.py"), run_name="__main__")


@pytest.mark.parametrize("answer", ["no\n", ""])
def test_destroy_asks_first(monkeypatch, answer):
    cli = Cli(monkeypatch)
    typed(monkeypatch, answer)
    with pytest.raises(SystemExit, match="stopped"):
        main(monkeypatch, "destroy", "777")
    assert cli.calls == []


def test_destroy_after_a_typed_yes(monkeypatch, capsys):
    cli = Cli(monkeypatch)
    typed(monkeypatch, "yes\n")
    main(monkeypatch, "destroy", "777")
    assert cli.calls == [["/nonexistent/bin/vastai", "destroy", "instance", "777", "-y"]]
    assert "unfetched results are lost" in capsys.readouterr().err


def test_rent_from_the_command_line_with_yes(monkeypatch, capsys):
    cli = Cli(monkeypatch)
    monkeypatch.setattr(sys, "stdin", None)
    main(monkeypatch, "rent", "--yes", "5")
    assert cli.calls[1][1:4] == ["create", "instance", "5"]
    assert capsys.readouterr().out.splitlines()[-1] == "ssh -p 41234 root@ssh5.vast.ai"


def test_offers_and_list_spend_nothing(monkeypatch, capsys):
    cli = Cli(monkeypatch)
    main(monkeypatch, "offers", "2")
    main(monkeypatch, "list")
    main(monkeypatch)
    assert cli.verbs() == ["search offers", "show instances", "search offers"]
    out = capsys.readouterr().out.splitlines()
    assert [x.split()[0] for x in out] == ["3", "4", "777", "3", "4", "5"]
    assert out[2] == "777 running $0.140/h v5b1 Ryzen"


def test_an_unknown_command_prints_the_usage(monkeypatch):
    cli = Cli(monkeypatch)
    with pytest.raises(SystemExit, match="usage:"):
        main(monkeypatch, "rentt")
    assert cli.calls == []


def test_launch_takes_the_ssh_command_from_the_last_line_of_rent():
    text = (REMOTE / "remote.sh").read_text()
    assert 'vast.py" rent | tail -n 1)' in text and 'exec "$0" up "$t" "$@"' in text
    assert f"P={LAPTOP}\n" in text
