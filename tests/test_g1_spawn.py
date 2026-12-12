"""G1's entry scripts import in a spawned worker: the worker inherits the parent's sys.path and runs the main module again, so
`study` must still be T1116's whatever order the path arrives in. No simulation."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ("pt.py", "pr.py", "g1.py", "inputs_smoke.py", "calib_g1.py", "read_g1.py")
CHILD = """
import json, runpy, sys
script, front = sys.argv[1], json.loads(sys.argv[2])
sys.path.insert(0, script.rsplit("/", 1)[0])
runpy.run_path(script, run_name="__parent__")
path = front + sys.path
code = "import json, runpy, sys; sys.path[:] = json.loads(sys.argv[2]); m = runpy.run_path(sys.argv[1], run_name='__mp_main__'); " \\
       "s = sys.modules.get('study'); assert s is None or hasattr(s, 's8'), 'study is not T1116s'"
import subprocess
sys.exit(subprocess.run([sys.executable, "-c", code, script, json.dumps(path)]).returncode)
"""


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("front", ([], ["analysis/t1107"]), ids=("inherited", "t1107 first"))
def test_entry_script_imports_in_a_spawned_worker(script, front):
    r = subprocess.run([sys.executable, "-c", CHILD, str(ROOT / "analysis" / "g1" / script), json.dumps([str(ROOT / f) for f in front])],
                       capture_output=True, text=True, cwd=ROOT, env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin"})
    assert r.returncode == 0, r.stderr[-800:]
