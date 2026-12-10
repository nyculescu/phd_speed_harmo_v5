"""Checks a shipped snapshot against its MANIFEST, which remote.sh writes at deploy: every listed file has its SHA-256, and no Python file was added.
usage: manifest.py [CODE_DIR]
exit status: 0 equal; 1 files changed, missing or added; 2 not a shipped snapshot (no COMMIT or no MANIFEST)"""
import hashlib
import sys
from pathlib import Path


def faults(root: Path) -> list:
    """What differs from the MANIFEST; empty when the copy is what was shipped."""
    bad, listed = [], set()
    for line in (root / "MANIFEST").read_text().splitlines():
        parts = line.split(None, 1)
        if len(parts) != 2:
            bad.append(f"unreadable line {line!r}")
            continue
        h, f = parts
        listed.add(f)
        q = root / f
        if not q.is_file():
            bad.append(f"missing {f}")
        elif hashlib.sha256(q.read_bytes()).hexdigest() != h:
            bad.append(f"changed {f}")
    if not listed:
        bad.append("MANIFEST lists no file")
    # An added module can shadow a shipped one; byte-code caches and run outputs are not code.
    bad += [f"added ./{f.relative_to(root)}" for f in sorted(root.rglob("*.py"))
            if "__pycache__" not in f.parts and f"./{f.relative_to(root)}" not in listed]
    return bad


def main(argv: list) -> int:
    root = Path(argv[0] if argv else ".").resolve()
    if not (root / "COMMIT").is_file() or not (root / "MANIFEST").is_file():
        print(f"MANIFEST NOT CHECKED: {root} has no COMMIT or no MANIFEST, so it is not a shipped snapshot")
        return 2
    commit, bad = (root / "COMMIT").read_text().strip(), faults(root)
    if bad:
        print(f"MANIFEST FAIL: commit {commit}, {len(bad)} faults: {'; '.join(bad[:20])}")
        return 1
    print(f"MANIFEST PASS: commit {commit}, {len((root / 'MANIFEST').read_text().splitlines())} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
