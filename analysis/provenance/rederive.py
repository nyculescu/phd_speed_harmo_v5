"""Re-derive stored tables from the stored rows and compare them byte for byte (no simulation).

Usage: python analysis/provenance/rederive.py [OUT.txt]

Round 1: `report1.py` on `round1_remote/out`, against `analysis/round1/report/`. It computes the printed output and
the two tables; `test_result.json` and `validation.json` it copies from the run folder, so those two are copy checks.
Confirmatory 3: `decide3.py` on `conf3`, against the run folder's tables and the blobs at tag `baseline-v3`."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
REPORT1 = REPO / "analysis/round1/report"
V3 = "baseline-v3:docs/research/baseline_v3"
COPIED = " (copied by report1.py, not recomputed)"


def run(script, *args):
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"}
    env |= {"OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, str(REPO / script), *map(str, args)], env=env, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{script} exited {r.returncode}: {r.stderr[-400:]}")
    return r.stdout


def blob(spec):
    return subprocess.run(["git", "-C", str(REPO), "show", spec], capture_output=True).stdout


def rederive():
    """(label, equal) per compared file; a tagged blob that git cannot show is left out."""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        text = run("analysis/round1/report1.py", RUNS / "round1_remote/out", tmp / "r1")
        out.append(("round 1 report1.py output against report1_output.txt", text == (REPORT1 / "report1_output.txt").read_text()))
        for f, how in (("test_table.csv", ""), ("band_table.csv", ""), ("test_result.json", COPIED), ("validation.json", COPIED)):
            out.append((f"round 1 {f}{how} against analysis/round1/report", (tmp / "r1" / f).read_bytes() == (REPORT1 / f).read_bytes()))
        run("analysis/conf3/decide3.py", RUNS / "conf3", tmp / "decide3_table.csv", tmp / "decide3_map.csv")
        for f in ("decide3_table.csv", "decide3_map.csv"):
            new = (tmp / f).read_bytes()
            out.append((f"confirmatory 3 {f} against the run folder", new == (RUNS / "conf3" / f).read_bytes()))
            tagged = blob(f"{V3}/{f}")
            if tagged:
                out.append((f"confirmatory 3 {f} against {V3}/{f}", new == tagged))
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    res = rederive()
    lines = [f"{'EQUAL  ' if ok else 'DIFFERS'}  {label}" for label, ok in res]
    lines.append(f"{len(res)} files compared, {sum(not ok for _, ok in res)} differ")
    print("\n".join(lines))
    if argv:
        Path(argv[0]).write_text("\n".join(lines) + "\n")
    return 0 if all(ok for _, ok in res) else 1


if __name__ == "__main__":
    sys.exit(main())
