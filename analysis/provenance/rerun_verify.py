"""Re-run the round-1 report checks on the stored rows (no simulation).

Usage: python analysis/provenance/rerun_verify.py [--date YYYY-MM-DD] [--only NAME ...]

A script with a stored `<name>_out.txt` is re-run and compared with it; nothing is written.
A script without one has its output stored beside it as `<name>_out_DATE.txt`.
The index `rerun_DATE.md` in the same folder lists every script with its command and result."""
import argparse
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VERIFY = REPO / "analysis/round1/report/verify"
OUT = "/home/catalin/work/phd/v5b1_runs/round1_remote/out"
# These scripts read their input path from the command line; the original arguments were not stored.
ARGS = {"verify_claims_F10__agg.py": [OUT + "/test/test.jsonl"],
        "verify_claims_F10__eff.py": [OUT + "/test/test.jsonl"],
        "verify_claims_F8__keys.py": [OUT + "/test/test.jsonl"],
        "verify_numbers_F2__per_learner.py": [OUT + "/test/test.jsonl"],
        "verify_numbers_F5__f5.py": [OUT]}
LIBRARY = "numbers__lib.py"
# Module names the scripts import, from before the files were flattened into one folder.
SHIM = {"lib.py": LIBRARY, "check.py": "verify_numbers_minor__check.py"}
SHIM_NOTE = "run with copies of numbers__lib.py as `lib` and verify_numbers_minor__check.py as `check` on the path"


def uses_shim(name):
    return name.startswith("numbers__") or name == "verify_numbers_minor__check2.py"


def run(script, shim):
    env = {k: v for k, v in os.environ.items() if k != "SUMO_HOME"}
    env |= {"OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    if uses_shim(script.name):
        env["PYTHONPATH"] = shim
    r = subprocess.run([sys.executable, str(script), *ARGS.get(script.name, [])], cwd=shim, env=env,
                       capture_output=True, text=True, timeout=1800)
    return r.returncode, r.stdout, r.stderr


def command(script):
    return " ".join(["python", script.relative_to(REPO).as_posix(), *ARGS.get(script.name, [])])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--only", nargs="+")
    a = ap.parse_args(argv)
    scripts = [p for p in sorted(VERIFY.glob("*.py")) if p.name != LIBRARY and (not a.only or p.name in a.only)]
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    with tempfile.TemporaryDirectory() as shim:
        for module, source in SHIM.items():
            shutil.copy(VERIFY / source, Path(shim) / module)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda s: run(s, shim), scripts))
    lines, bad = [], 0
    for script, (rc, out, err) in zip(scripts, results):
        stored = script.with_name(script.stem + "_out.txt")
        note = "arguments chosen at the re-run" if script.name in ARGS else ""
        if uses_shim(script.name):
            note = SHIM_NOTE
        if script.name == "verify_numbers_minor__check2.py":
            # Importing `check` runs that script, so its stored output comes first.
            first = (VERIFY / "verify_numbers_minor__check_out.txt").read_text()
            if out.startswith(first):
                out = out[len(first):]
                note += "; the imported script's own output, equal to its stored output, is left out"
        if stored.is_file():
            same = rc == 0 and out == stored.read_text()
            result = "equal to the stored output" if same else f"DIFFERS from the stored output (exit {rc})"
            bad += not same
            differs = script.with_name(f"{script.stem}_out_{a.date}_differs.txt")
            differs.unlink(missing_ok=True)
            if not same:
                differs.write_text(out + err)
        else:
            new = script.with_name(f"{script.stem}_out_{a.date}.txt")
            text = [f"# re-run on {a.date} for audit finding D6; not the output of the 2026-11-07 verification",
                    f"# command: {command(script)}" + (f" ({note})" if note else ""),
                    f"# rows: analysis/provenance/round1_remote.sha256; code: working tree on HEAD {head}",
                    f"# exit code: {rc}"]
            new.write_text("\n".join(text) + "\n" + out + (("# stderr:\n" + err) if rc else ""))
            result = f"stored as `{new.name}`" + ("" if rc == 0 else f", FAILED (exit {rc})")
            bad += rc != 0
        lines.append(f"| `{script.name}` | `{command(script)}` | {rc} | {result} | {note or '-'} |")
        print(script.name, "->", result)
    if not a.only:
        index = [f"# Round-1 report checks re-run on {a.date}", "",
                 f"Made by `analysis/provenance/rerun_verify.py`. Rows: `{OUT}`, pinned by "
                 "`analysis/provenance/round1_remote.sha256`. "
                 f"Code: the working tree on HEAD `{head}`. `{LIBRARY}` is a library and has no output.", "",
                 f"{len(scripts)} scripts, {bad} failed or differing.", "",
                 "| Script | Command | Exit | Result | Note |", "|---|---|---|---|---|", *lines]
        (VERIFY / f"rerun_{a.date}.md").write_text("\n".join(index) + "\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
