"""The project runs only on the pinned toolchain (CLAUDE.md, Toolchain): a version drift changes simulation results.
Every pin of toolchain/requirements_lock.txt is checked against the running environment, the installed files against the record made on the
laptop (toolchain/remote/installed.py), the hashed lock that a deploy installs against the lock, and the copy of the Python version against its file."""
import hashlib
import importlib.metadata as md
import importlib.util
import platform
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LOCK = ROOT / "toolchain/requirements_lock.txt"
HASHED = ROOT / "toolchain/requirements_hashed.txt"
REMOTE = ROOT / "toolchain/remote"
UNPINNED = {"pip"} # the installer itself; it takes no part in a run


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(text: str) -> dict:
    """name -> version; a line that is not an exact pin, or a name given twice, is an error."""
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9.+!_-]+)", line)
        if m is None:
            raise ValueError(f"not an exact pin: {line!r}")
        if norm(m[1]) in {norm(k) for k in out}:
            raise ValueError(f"pinned twice: {m[1]}")
        out[m[1]] = m[2]
    return out


PINS = pins(LOCK.read_text())
PYTHON = (REMOTE / "python_version.txt").read_text().strip()


def test_package_imports():
    import v5b2
    assert v5b2.__version__


def test_lock_names_the_numeric_core():
    assert len(PINS) >= 46
    assert {"torch", "numpy", "libsumo", "eclipse-sumo", "scipy"} <= set(PINS)


@pytest.mark.parametrize("line", ["numpy>=2.5.3", "numpy", "numpy==2.5.3 ", " numpy==2.5.3", "numpy==2.5.*", "numpy==2.5.3 # note", "-r other.txt", ""])
def test_a_loose_line_in_a_lock_is_an_error(line):
    with pytest.raises(ValueError, match="not an exact pin"):
        pins(f"torch==2.11.0+cpu\n{line}\n")


def test_a_name_pinned_twice_is_an_error():
    with pytest.raises(ValueError, match="pinned twice"):
        pins("sb3_contrib==2.8.0\nsb3-contrib==2.8.1\n")


@pytest.mark.parametrize("dist,version", sorted(PINS.items()))
def test_pinned_version(dist, version):
    assert md.version(dist) == version


def test_nothing_is_installed_outside_the_lock():
    extra = sorted(f"{d.metadata['Name']}=={d.version}" for d in md.distributions()
                   if norm(d.metadata["Name"]) not in {norm(k) for k in PINS} | UNPINNED)
    assert not extra, f"installed but not pinned: {extra}"


def test_python_is_the_pinned_patch_version():
    assert re.fullmatch(r"3\.14\.\d+", PYTHON)
    assert platform.python_version() == PYTHON


def test_imported_numeric_libraries_are_the_pinned_builds():
    import numpy
    import torch
    assert (torch.__version__, numpy.__version__) == (PINS["torch"], PINS["numpy"])


def hashed_faults(hashed: str, lock: str) -> list:
    """What keeps the hashed lock from being the lock with hashes: a line that is neither a comment, an exact pin nor a SHA-256 of the pin
    above it; a pin without a hash; a name or a version that differs from the lock's."""
    got, cur, faults = {}, None, []
    for line in hashed.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if m := re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9.+!_-]+) \\", line):
            cur = norm(m[1])
            if cur in got:
                faults.append(f"pinned twice: {m[1]}")
            got[cur] = (m[2], [])
        elif (m := re.fullmatch(r"    --hash=sha256:([0-9a-f]{64})(?: \\)?", line)) and cur:
            got[cur][1].append(m[1])
        else:
            faults.append(f"neither a pin nor a hash: {line!r}")
    want = {norm(k): v for k, v in pins(lock).items()}
    faults += [f"{n}: no hash" for n, (_, hs) in got.items() if not hs]
    faults += [f"{n}: not in the lock" for n in got if n not in want] + [f"{n}: not in the hashed lock" for n in want if n not in got]
    faults += [f"{n}: {got[n][0]} in the hashed lock, {v} in the lock" for n, v in want.items() if n in got and got[n][0] != v]
    return faults


def test_the_hashed_lock_is_the_lock_with_hashes():
    """V725, V746: a deploy installs from the hashed lock; the lock stays the readable list. Same names, same versions, every pin hashed."""
    assert hashed_faults(HASHED.read_text(), LOCK.read_text()) == []
    assert len(re.findall(r"^\S+==", HASHED.read_text(), re.M)) == len(PINS)
    assert "/home/" not in HASHED.read_text() # the header names the command by paths inside the repository


def test_the_readme_gives_the_command_that_made_the_hashed_lock():
    """uv writes its command into the file's header, without the index option. Before wave 5 the README said the hashed lock was not done."""
    readme = (REMOTE / "README.md").read_text()
    made = re.search(r"^#    (uv pip compile .+)$", HASHED.read_text(), re.M)[1]
    given = re.search(r"^(uv pip compile .+)$", readme, re.M)[1]
    assert given.replace(" --extra-index-url https://download.pytorch.org/whl/cpu", "") == made and given != made
    assert "is not done" not in readme and "pip install --require-hashes -r requirements_hashed.txt" in readme


def test_the_readme_states_the_hash_counts_of_the_hashed_lock():
    """The README once said the file held the hash of every file of both indexes. It holds what uv took from one index per pin."""
    readme = (REMOTE / "README.md").read_text()
    per_pin, cur = {}, None
    for line in HASHED.read_text().splitlines():
        if m := re.match(r"(\S+)==", line):
            cur = m[1]
        if cur:
            per_pin[cur] = per_pin.get(cur, 0) + line.count("--hash=sha256:")
    n = sorted(per_pin.values())
    assert f"({sum(n)} hashes, {n[0]} to {n[-1]} per pin)" in readme and "every file the two indexes hold for each" not in readme
    single = [k for k, v in per_pin.items() if v == 1]
    note = next(l for l in readme.splitlines() if "one accepted file each" in l)
    assert single and all(f"`{k}`" in note for k in single) and note.count("` (") == len(single)


HASHED_PAIR = ("alpha==1.0 \\\n    --hash=sha256:" + "a" * 64 + " \\\n    --hash=sha256:" + "b" * 64 + "\n    # via -r lock.txt\nbeta-two==2.0+cpu \\\n    --hash=sha256:" + "c" * 64 + "\n",
               "alpha==1.0\nbeta_two==2.0+cpu\n")
DRIFT = {"alpha==1.0 \\": ("alpha==1.1 \\", ["alpha: 1.1 in the hashed lock, 1.0 in the lock"]),
         "beta-two==2.0+cpu \\\n    --hash=sha256:" + "c" * 64 + "\n": ("", ["beta-two: not in the hashed lock"]),
         "    --hash=sha256:" + "c" * 64 + "\n": ("", ["beta-two: no hash"]),
         "beta-two==2.0+cpu \\": ("gamma==3.0 \\", ["gamma: not in the lock", "beta-two: not in the hashed lock"]),
         "    # via -r lock.txt\n": ("--extra-index-url https://example.org/simple\n", ["neither a pin nor a hash: '--extra-index-url https://example.org/simple'"]),
         "sha256:" + "b" * 64: ("sha256:" + "b" * 63, ["neither a pin nor a hash: '    --hash=sha256:" + "b" * 63 + "'"]),
         "sha256:" + "a" * 64: ("md5:" + "a" * 32, ["neither a pin nor a hash: '    --hash=md5:" + "a" * 32 + " \\\\'"])}


def test_a_hashed_lock_in_step_with_its_lock_has_no_fault():
    assert hashed_faults(*HASHED_PAIR) == []


@pytest.mark.parametrize("old", DRIFT)
def test_a_hashed_lock_that_drifted_from_the_lock_is_found(old):
    hashed, lock = HASHED_PAIR
    assert old in hashed
    assert hashed_faults(hashed.replace(old, DRIFT[old][0]), lock) == DRIFT[old][1]


def test_a_pin_added_to_the_lock_alone_is_found():
    hashed, lock = HASHED_PAIR
    assert hashed_faults(hashed, lock + "gamma==3.0\n") == ["gamma: not in the hashed lock"]


def test_onstart_installs_no_python_package():
    """onstart.sh is pasted into the rental template, out of reach of any check, and a hashed copy of the pins is 73 kB. So it carries no pin
    and makes no venv: every package of a deployed venv comes from bootstrap.sh's hash-checked install."""
    text = (REMOTE / "onstart.sh").read_text()
    code = [x for x in text.splitlines() if not x.lstrip().startswith("#")]
    assert not [x for x in code if re.search(r"\bpip\b|venv|==|requirements|lock\.txt", x)]
    assert f"uv python install {PYTHON} && touch $T/ready" in code[code.index("build() {"):code.index("}")][-1]


def apt_packages(script: str) -> list:
    m = re.search(r"apt-get install -y -qq --no-install-recommends ([^>\n]+)", (REMOTE / script).read_text())
    return m[1].split()


def test_onstart_and_bootstrap_prepare_the_same_machine():
    onstart, bootstrap = (REMOTE / "onstart.sh").read_text(), (REMOTE / "bootstrap.sh").read_text()
    assert set(re.findall(r"uv python (?:install|find) ([^\s)]+)", onstart)) == {PYTHON}
    assert set(re.findall(r"uv python (?:install|find) ([^\s)]+)", bootstrap)) == {'"$PYV"'}
    assert 'PYV=$(cat "$C/toolchain/remote/python_version.txt")' in bootstrap
    assert apt_packages("onstart.sh") == apt_packages("bootstrap.sh")


def test_the_only_install_of_the_kit_is_hash_checked():
    """Before wave 5 of the audit bootstrap.sh and onstart.sh ran 'pip install -r' on the plain lock, so no file was checked before it was
    installed. Now one command installs, from the shipped hashed lock, and only into a venv that carries the seal or was made in that run
    (tests/test_remote_scripts.py runs that part of the script)."""
    kit = {p.name: p.read_text() for p in REMOTE.glob("*.sh")}
    installs = [(name, x.strip()) for name, text in kit.items() for x in text.splitlines() if re.search(r"\bpip\b.*\binstall\b", x) and not x.lstrip().startswith("#")]
    assert installs == [("bootstrap.sh", 'if ! $T/venv/bin/python -m pip install -q --require-hashes -r "$H" --extra-index-url https://download.pytorch.org/whl/cpu; then')]
    assert "H=$C/toolchain/requirements_hashed.txt" in kit["bootstrap.sh"].splitlines()
    assert not [name for name, text in kit.items() if "requirements_lock.txt" in text]
    assert "tests/test_toolchain.py" in kit["accept.sh"]


def seal_fault(prefix: Path, hashed: Path) -> str | None:
    """bootstrap.sh writes the seal (the SHA-256 of the hashed lock) into a venv it made, after its hash-checked install."""
    seal = prefix / "hashed_lock.sha256"
    if not seal.is_file():
        return f"{prefix} was not built by bootstrap.sh from a hashed lock"
    if seal.read_text().split() != [hashlib.sha256(hashed.read_bytes()).hexdigest()]:
        return f"{prefix} was built from another hashed lock than {hashed.name}"
    return None


def test_a_deployed_venv_carries_the_seal_of_the_shipped_hashed_lock():
    """A shipped snapshot (it has COMMIT) runs only on a venv with the seal. The laptop's venv was installed before the hashed lock
    existed, so a git checkout is not asked."""
    if not (ROOT / "COMMIT").is_file():
        pytest.skip("not a shipped snapshot: the laptop's venv was installed without hashes")
    assert seal_fault(Path(sys.prefix), HASHED) is None


def test_a_venv_without_the_seal_or_with_another_one_is_named(tmp_path):
    (tmp_path / "hashed.txt").write_text("alpha==1.0 \\\n    --hash=sha256:" + "a" * 64 + "\n")
    assert "was not built by bootstrap.sh from a hashed lock" in seal_fault(tmp_path, tmp_path / "hashed.txt")
    (tmp_path / "hashed_lock.sha256").write_text("4" * 64 + "\n")
    assert "was built from another hashed lock than hashed.txt" in seal_fault(tmp_path, tmp_path / "hashed.txt")
    (tmp_path / "hashed_lock.sha256").write_text(hashlib.sha256((tmp_path / "hashed.txt").read_bytes()).hexdigest() + "\n") # as 'echo "$HS" >' writes it
    assert seal_fault(tmp_path, tmp_path / "hashed.txt") is None


def load_installed():
    spec = importlib.util.spec_from_file_location("installed", REMOTE / "installed.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


inst = load_installed()


def test_installed_files_equal_the_record():
    """The laptop's venv was installed without hashes; this is what shows that an environment holds the files recorded there, byte for byte."""
    assert inst.faults(inst.RECORD.read_text(), LOCK.read_text()) == []


def test_a_copy_of_a_real_distribution_gives_the_recorded_digest_until_one_byte_changes(tmp_path):
    """The digest does not depend on where the files are installed, and one changed byte in a library file is found."""
    pin = next(x for x in LOCK.read_text().split() if x.startswith("six=="))
    d = md.distribution("six")
    for row in (d.read_text("RECORD") or "").splitlines():
        f = row.split(",")[0]
        if not f.startswith("..") and d.locate_file(f).is_file():
            (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(d.locate_file(f), tmp_path / f)
    line = next(x for x in inst.RECORD.read_text().splitlines() if x.endswith(" " + pin)) + "\n"
    assert inst.write(pin, [str(tmp_path)]) == line and inst.faults(line, pin, [str(tmp_path)]) == []
    code = (tmp_path / "six.py").read_bytes()
    (tmp_path / "six.py").write_bytes(code[:100] + bytes([code[100] ^ 1]) + code[101:])
    assert inst.faults(line, pin, [str(tmp_path)]) == [f"{pin}: other files than the record"]


def site(tmp_path: Path, version: str = "1.0") -> list:
    """A stand-in site-packages with two installed distributions, as pip leaves them."""
    def install(name: str, ver: str, files: dict) -> None:
        info = f"{name}-{ver}.dist-info"
        files = {**files, f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {ver}\n", f"{info}/WHEEL": "Tag: py3-none-any\n",
                 f"{info}/INSTALLER": "pip\n", f"{info}/licenses/LICENSE": "free\n"}
        for f, text in files.items():
            (tmp_path / "site" / f).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / "site" / f).write_text(text)
        rows = [f"{f},," for f in files] + [f"{info}/RECORD,,", f"{name}/__pycache__/core.cpython-314.pyc,,", f"../../bin/{name},sha256=x,1"]
        (tmp_path / "site" / info / "RECORD").write_text("\n".join(rows) + "\n")
    install("alpha", version, {"alpha/__init__.py": "", "alpha/core.py": "x = 1\n", "alpha/lib/core.so": "\x7fELF"})
    install("beta_two", "2.0+cpu", {"beta_two/__init__.py": "y = 2\n", "beta_two-2.0+cpu.dist-info/entry_points.txt": "[console_scripts]\nb = beta_two:main\n"})
    return [str(tmp_path / "site")]


SITE_LOCK = "alpha==1.0\nbeta-two==2.0+cpu\n"


def test_installed_record_is_one_digest_per_pin_and_repeats(tmp_path):
    path = site(tmp_path)
    record = inst.write(SITE_LOCK, path)
    assert [line.split()[1] for line in record.splitlines()] == ["alpha==1.0", "beta-two==2.0+cpu"]
    assert all(re.fullmatch(r"[0-9a-f]{64}", line.split()[0]) for line in record.splitlines())
    assert inst.write(SITE_LOCK, path) == record and inst.faults(record, SITE_LOCK, path) == []


CHANGED = {"alpha/core.py": "x = 2\n", "alpha/lib/core.so": "\x7fELG", "alpha-1.0.dist-info/METADATA": "Metadata-Version: 2.1\nName: alpha\nVersion: 1.0\nRequires-Dist: x\n",
           "alpha-1.0.dist-info/licenses/LICENSE": "paid\n"}


@pytest.mark.parametrize("f", CHANGED)
def test_a_changed_library_file_is_found(tmp_path, f):
    """A wheel of the same version with other bytes passes every version check; only the bytes show it."""
    path = site(tmp_path)
    record = inst.write(SITE_LOCK, path)
    (tmp_path / "site" / f).write_text(CHANGED[f])
    assert inst.faults(record, SITE_LOCK, path) == ["alpha==1.0: other files than the record"]


def test_a_changed_entry_point_or_a_missing_file_is_found(tmp_path):
    path = site(tmp_path)
    record = inst.write(SITE_LOCK, path)
    (tmp_path / "site/beta_two-2.0+cpu.dist-info/entry_points.txt").write_text("[console_scripts]\nb = other:main\n")
    (tmp_path / "site/alpha/core.py").unlink()
    assert inst.faults(record, SITE_LOCK, path) == ["alpha==1.0: cannot read alpha/core.py (No such file or directory)", "beta-two==2.0+cpu: other files than the record"]


def test_what_the_installer_writes_is_not_compared(tmp_path):
    """Byte-code caches, launchers outside site-packages and the installer's notes differ between two installs of one wheel."""
    path = site(tmp_path)
    record = inst.write(SITE_LOCK, path)
    info = tmp_path / "site/alpha-1.0.dist-info"
    (info / "INSTALLER").write_text("uv\n")
    (info / "REQUESTED").write_text("")
    (info / "RECORD").write_text((info / "RECORD").read_text() + "alpha-1.0.dist-info/REQUESTED,,\nalpha-1.0.dist-info/direct_url.json,,\n")
    (tmp_path / "site/alpha/__pycache__").mkdir()
    (tmp_path / "site/alpha/__pycache__/core.cpython-314.pyc").write_bytes(b"\0")
    assert inst.faults(record, SITE_LOCK, path) == []


def test_another_version_or_a_missing_distribution_is_named(tmp_path):
    record = inst.write(SITE_LOCK, site(tmp_path / "a"))
    assert inst.faults(record, SITE_LOCK, site(tmp_path / "b", version="1.1")) == ["alpha==1.0: installed at 1.1"]
    shutil.rmtree(tmp_path / "a/site/beta_two-2.0+cpu.dist-info")
    assert inst.faults(record, SITE_LOCK, [str(tmp_path / "a/site")]) == ["beta-two==2.0+cpu: not installed"]
    with pytest.raises(inst.NotChecked, match="does not hold the lock"):
        inst.write(SITE_LOCK, [str(tmp_path / "a/site")])


def test_a_distribution_that_lists_no_file_is_not_a_match(tmp_path):
    path = site(tmp_path)
    record = inst.write(SITE_LOCK, path)
    (tmp_path / "site/alpha-1.0.dist-info/RECORD").unlink()
    assert inst.faults(record, SITE_LOCK, path) == ["alpha==1.0: lists no file"]


@pytest.mark.parametrize("change", [lambda r: r + "0" * 64 + " gamma==3.0\n", lambda r: r.splitlines(True)[0], lambda r: r + "garbage\n", lambda r: r + r, lambda r: ""])
def test_a_record_for_another_lock_is_not_a_check(tmp_path, change):
    path = site(tmp_path)
    with pytest.raises(inst.NotChecked):
        inst.faults(change(inst.write(SITE_LOCK, path)), SITE_LOCK, path)


def test_installed_script_exit_status(tmp_path, monkeypatch, capsys):
    path = site(tmp_path)
    (tmp_path / "lock.txt").write_text(SITE_LOCK)
    monkeypatch.setattr(inst, "LOCK", tmp_path / "lock.txt")
    monkeypatch.setattr(inst, "RECORD", tmp_path / "record.txt")
    monkeypatch.setattr(inst, "digests", lambda lock, _=None, real=inst.digests: real(lock, path)) # main reads the running environment
    assert inst.main([]) == 2 and "INSTALLED NOT CHECKED: no record" in capsys.readouterr().out
    assert inst.main(["--chek"]) == 2 and inst.main(["--write", "x"]) == 2
    assert inst.main(["--write"]) == 0 and len((tmp_path / "record.txt").read_text().splitlines()) == 2
    capsys.readouterr()
    assert inst.main([]) == 0 and capsys.readouterr().out == "INSTALLED PASS: the files of 2 pins equal the record\n"
    (tmp_path / "site/alpha/core.py").write_text("x = 3\n")
    assert inst.main([]) == 1 and "INSTALLED FAIL: 1 of 2 pins: alpha==1.0: other files than the record" in capsys.readouterr().out
    (tmp_path / "lock.txt").write_text(SITE_LOCK + "gamma==3.0\n")
    assert inst.main([]) == 2 and "another lock" in capsys.readouterr().out
    assert inst.main(["--write"]) == 2 and "does not hold the lock" in capsys.readouterr().out


def test_the_record_is_for_the_lock():
    assert [line.split()[1] for line in inst.RECORD.read_text().splitlines()] == LOCK.read_text().split()
