"""Plan B's deciding reader, restored. analysis/planb/read6_v1.py is the read6.py of commit b0c9360, which read the S6 rows once
(V495, V496): TRUCK = T, study NULL. analysis/planb/read6.py is the later v2 line, whose additions are report-only.
Where the stored S6 rows are on the machine, the restored file is run on them and compared with the stored reading,
/home/catalin/work/phd/v5b1_runs/planb_s6_read/read6.json."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
V1 = ROOT / "analysis/planb/read6_v1.py"
SHA = "d8bce610cd8ec57ac23e6463ef84298d0444752c874118806f527691d2247ea6"
COMMIT, PATH_THEN = "b0c9360", "docs/research/planb/read6.py"
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
ROWS, CONFIG, DROPS = RUNS / "planb_s56_remote/s6/s6_rows.jsonl", RUNS / "planb_s56_remote/jobs/read6_config.json", RUNS / "planb_s56_remote/s6/drops.json"
STORED = RUNS / "planb_s6_read" # the reading of V495: read6.json, read6.log, inputs.sha256, commit.txt


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_the_file_is_the_reader_that_gave_the_verdict():
    assert sha(V1) == SHA
    assert sha(ROOT / "analysis/planb/read6.py") != SHA # the file under the old name is the v2 line


def test_the_file_equals_the_commit_that_read_s6():
    p = subprocess.run(["git", "-C", str(ROOT), "show", f"{COMMIT}:{PATH_THEN}"], capture_output=True)
    if p.returncode != 0:
        pytest.skip(f"commit {COMMIT} is not in this repository")
    assert p.stdout == V1.read_bytes()


@pytest.mark.skipif(not (STORED / "inputs.sha256").exists(), reason="the stored S6 reading is not on this machine")
def test_the_stored_reading_names_this_file_and_its_commit():
    """What V495 recorded beside its output: the reader's hash, its commit and the verdict line."""
    listed = dict(line.split(None, 1)[::-1] for line in (STORED / "inputs.sha256").read_text().splitlines())
    assert {Path(k).name: v for k, v in listed.items()}["read6.py"] == SHA
    assert (STORED / "commit.txt").read_text().strip().startswith(COMMIT)
    assert (STORED / "read6.log").read_text().splitlines()[0] == "study NULL {'TRUCK': ('T', 240, [])}"
    for f in (ROWS, CONFIG, DROPS):
        if f.exists():
            assert listed[str(f)] == sha(f), f


@pytest.mark.skipif(not (ROWS.exists() and CONFIG.exists() and DROPS.exists() and (STORED / "read6.json").exists()), reason="the stored S6 rows are not on this machine")
def test_it_reproduces_the_stored_verdict_on_the_stored_rows(tmp_path):
    """About a minute: 13,920 rows, read by the restored file in its own process, as V495 ran it."""
    out = tmp_path / "read6.json"
    p = subprocess.run([sys.executable, str(V1), str(ROWS), str(CONFIG), str(out), "--drops", str(DROPS)], capture_output=True, text=True,
                       env={"OMP_NUM_THREADS": "1", "PATH": "/usr/bin:/bin"})
    assert p.returncode == 0, p.stderr[-500:]
    assert p.stdout.strip() == "study NULL {'TRUCK': ('T', 240, [])}"
    new, old = json.loads(out.read_text()), json.loads((STORED / "read6.json").read_text())
    assert new["study"] == old["study"] == "NULL" and new["cells"]["TRUCK"]["outcome"] == old["cells"]["TRUCK"]["outcome"] == "T"
    assert new["cells"]["TRUCK"]["n_seeds"] == 240 and new["cells"]["TRUCK"]["dropped_seeds"] == []
    assert out.read_bytes() == (STORED / "read6.json").read_bytes() # every number of the reading, not the verdict alone
