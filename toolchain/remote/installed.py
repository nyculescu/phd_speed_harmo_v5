"""Compares the library files of the running environment with the record made on the laptop (installed_files.txt), byte for byte.
A deploy installs the pins with hash checks (toolchain/requirements_hashed.txt), but the laptop's venv was installed without them and a hash
check at install says nothing about a later change, so the installed files are compared too.
Per pin, one SHA-256 over the path and bytes of the files its RECORD lists inside site-packages. Left out: byte-code caches, launchers
written outside site-packages, and the installer's own notes (of the files directly in *.dist-info only METADATA, WHEEL and entry_points.txt count).
The digest is the wheel's: an install of the same wheel file gives the same value.
usage: installed.py [--write]
exit status: 0 equal or written; 1 other files than the record's; 2 not checked (no record, or a record for another lock)"""
import csv
import hashlib
import importlib.metadata as md
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "toolchain/requirements_lock.txt"
RECORD = Path(__file__).with_name("installed_files.txt")
FROM_WHEEL = {"METADATA", "WHEEL", "entry_points.txt"}


class NotChecked(Exception):
    """The comparison could not be made. Never a pass."""


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def payload(dist) -> str:
    """SHA-256 over the distribution's files inside site-packages; ValueError when it lists none or one cannot be read."""
    h, n = hashlib.sha256(), 0
    # RECORD is read here because dist.files leaves out a listed file that is gone.
    for f in sorted(row[0] for row in csv.reader((dist.read_text("RECORD") or "").splitlines()) if row):
        parts = f.split("/")
        if parts[0] == ".." or "__pycache__" in parts or (len(parts) == 2 and parts[0].endswith(".dist-info") and parts[1] not in FROM_WHEEL):
            continue
        try:
            with open(dist.locate_file(f), "rb") as fh:
                h.update(f.encode() + b"\0" + hashlib.file_digest(fh, "sha256").digest())
        except OSError as e:
            raise ValueError(f"cannot read {f} ({e.strerror})") from e
        n += 1
    if not n:
        raise ValueError("lists no file")
    return h.hexdigest()


def digests(lock: str, path: list | None = None) -> tuple:
    """(pin -> digest of its installed files, pin -> why it has none)."""
    dists = {}
    for d in md.distributions(path=path) if path else md.distributions():
        dists.setdefault(norm(d.metadata["Name"]), d) # the first on the path is the one imported
    got, why = {}, {}
    for pin in lock.split():
        name, _, version = pin.partition("==")
        d = dists.get(norm(name))
        if d is None or d.version != version:
            why[pin] = "not installed" if d is None else f"installed at {d.version}"
            continue
        try:
            got[pin] = payload(d)
        except ValueError as e:
            why[pin] = str(e)
    return got, why


def faults(record: str, lock: str, path: list | None = None) -> list:
    """Pins whose installed files differ from the record's; empty when the environment holds the recorded files."""
    want = {}
    for line in record.splitlines():
        parts = line.split()
        if len(parts) != 2 or len(parts[0]) != 64 or parts[1] in want:
            raise NotChecked(f"the record has a line that is not '<sha256> <pin>', or a pin twice: {line!r}")
        want[parts[1]] = parts[0]
    if sorted(want) != sorted(lock.split()):
        raise NotChecked(f"the record is for another lock (differing pins: {sorted(set(want) ^ set(lock.split()))}); remake it with installed.py --write")
    got, why = digests(lock, path)
    return [f"{pin}: {why.get(pin, 'other files than the record')}" for pin in want if got.get(pin) != want[pin]]


def write(lock: str, path: list | None = None) -> str:
    got, why = digests(lock, path)
    if why:
        raise NotChecked(f"this environment does not hold the lock, so it cannot be the record: {why}")
    return "".join(f"{v} {pin}\n" for pin, v in got.items())


def main(argv: list) -> int:
    if argv not in ([], ["--write"]):
        print(__doc__)
        return 2
    try:
        if argv:
            RECORD.write_text(write(LOCK.read_text()))
            print(f"wrote {RECORD} from {sys.prefix}")
            return 0
        if not RECORD.is_file():
            raise NotChecked(f"no record at {RECORD}; make it on the laptop with installed.py --write")
        bad = faults(RECORD.read_text(), LOCK.read_text())
    except NotChecked as e:
        print(f"INSTALLED NOT CHECKED: {e}")
        return 2
    if bad:
        print(f"INSTALLED FAIL: {len(bad)} of {len(LOCK.read_text().split())} pins: {'; '.join(bad)}")
        return 1
    print(f"INSTALLED PASS: the files of {len(LOCK.read_text().split())} pins equal the record")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
