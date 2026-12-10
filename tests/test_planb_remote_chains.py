"""The remote chains of the studies that reuse Plan B's runner (C1, CF, merge V&V, V505 parts 1 and 2) check their code against the
snapshot's MANIFEST before anything runs (wave 1, hand-off 62). Each chain's own lines up to that check are run on a throw-away
snapshot built as toolchain/remote/remote.sh ships one; nothing after the check is run, so no stage and no simulation can start."""
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CHAINS = ("analysis/c1/remote_c1.sh", "analysis/c1/remote_cf.sh", "analysis/vv/remote_vv.sh", "analysis/v505/remote_part1.sh",
    "analysis/v505/remote_part2.sh")
CHECK = 'm=$($PY toolchain/remote/manifest.py .) || { say "STOPPED: $m"; exit 1; }'
PY = Path("/home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/venv/bin/python") # the chains name it; it runs manifest.py
RUNS = re.compile(r"^(must|stage|step|ev_run|cost_ok|fits|sha256sum|\$PY) ") # a top-level line that runs a stage or a check


def lines(chain: str) -> list:
    return (ROOT / chain).read_text().splitlines()


@pytest.mark.parametrize("chain", CHAINS)
def test_the_manifest_check_comes_before_anything_runs(chain):
    L = lines(chain)
    assert L.count(CHECK) == 1, f"{chain} does not check its MANIFEST"
    i = L.index(CHECK)
    assert L[i + 1] == 'say "$m"' and "code $(cat COMMIT)" in L[i + 2]
    assert not [x for x in L[:i] if RUNS.match(x)], f"{chain} runs something before the MANIFEST check"


def snapshot(where: Path) -> Path:
    """A shipped copy: files, then MANIFEST by remote.sh's pipeline (before COMMIT exists), then COMMIT."""
    c = where / "code"
    (c / "toolchain/remote").mkdir(parents=True)
    shutil.copy(ROOT / "toolchain/remote/manifest.py", c / "toolchain/remote/manifest.py")
    (c / "analysis").mkdir()
    (c / "analysis/x.py").write_text("X = 1\n")
    files = sorted(p for p in c.rglob("*") if p.is_file())
    (c / "MANIFEST").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  ./{p.relative_to(c)}\n" for p in files))
    (c / "COMMIT").write_text("abc123\n")
    return c


def start(chain: str, code: Path, run: Path) -> tuple:
    """The chain's lines up to and including the check, run in the snapshot with RUN as its 4th argument; returns (exit, status)."""
    L = lines(chain)
    head = code.parent / "head.sh"
    head.write_text("\n".join(L[: L.index(CHECK) + 2]) + "\n")
    run.mkdir(exist_ok=True)
    (run / "cost_per_run").write_text("0.001\n") # part 2 stops earlier without part 1's measured rate
    p = subprocess.run(["bash", str(head), "1", "0.1", "1", str(run)], cwd=code, capture_output=True, text=True, timeout=60)
    return p.returncode, (run / "status.txt").read_text() if (run / "status.txt").exists() else ""


@pytest.mark.skipif(not PY.is_file(), reason="the toolchain venv the chains name is not on this machine")
@pytest.mark.parametrize("chain", CHAINS)
def test_a_chain_starts_only_from_an_unchanged_snapshot(chain, tmp_path):
    code = snapshot(tmp_path / "ok")
    rc, status = start(chain, code, tmp_path / "ok/run")
    assert rc == 0 and "MANIFEST PASS: commit abc123" in status and "STOPPED" not in status
    code = snapshot(tmp_path / "edited")
    (code / "analysis/x.py").write_text("X = 2\n")
    rc, status = start(chain, code, tmp_path / "edited/run")
    assert rc == 1 and "STOPPED: MANIFEST FAIL: commit abc123, 1 faults: changed ./analysis/x.py" in status
    code = snapshot(tmp_path / "added")
    (code / "analysis/shadow.py").write_text("")
    rc, status = start(chain, code, tmp_path / "added/run")
    assert rc == 1 and "added ./analysis/shadow.py" in status
    code = snapshot(tmp_path / "lost")
    (code / "MANIFEST").unlink()
    rc, status = start(chain, code, tmp_path / "lost/run")
    assert rc == 1 and "STOPPED: MANIFEST NOT CHECKED" in status
