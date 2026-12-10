"""SHA-256 manifest of a folder: write one, or verify one against its folder.

Usage:
  python analysis/provenance/manifest.py write FOLDER MANIFEST [--date YYYY-MM-DD] [--files REL ...]
  python analysis/provenance/manifest.py verify MANIFEST [--folder FOLDER]

A manifest is a `sha256sum -c` file with `#` header lines. A relative FOLDER is
read from the repository root. With --files the manifest covers only the listed
files, and verify does not report other files in the folder."""
import argparse
import datetime
import hashlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NOTE = "state on {date}, not proof of the state at fetch time"
LINE = re.compile(r"^([0-9a-f]{64})  (.+)$")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def resolve(folder):
    p = Path(folder)
    return p if p.is_absolute() else REPO / p


def listing(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def digest(root, rels):
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(lambda r: sha256_file(root / r), rels))


def write(folder, manifest, date, files=None):
    root = resolve(folder)
    if not root.is_dir():
        raise FileNotFoundError(f"folder not found: {root}")
    rels = sorted(files) if files else listing(root)
    for r in rels:
        if "\n" in r or r.startswith("\\"):
            raise ValueError(f"file name not supported by sha256sum -c: {r!r}")
    size = sum((root / r).stat().st_size for r in rels)
    head = [f"# folder: {folder}", "# " + NOTE.format(date=date),
            f"# scope: {'listed files only' if files else 'every file'}",
            f"# files: {len(rels)}", f"# bytes: {size}"]
    body = [f"{h}  {r}" for h, r in zip(digest(root, rels), rels)]
    Path(manifest).write_text("\n".join(head + body) + "\n")
    return len(rels), size


def parse(manifest):
    """Header fields and {relative path: sha256}; raises ValueError on a malformed manifest."""
    meta, entries = {}, {}
    for n, line in enumerate(Path(manifest).read_text().splitlines(), 1):
        if line.startswith("# "):
            m = re.match(r"# (folder|scope|files|bytes): (.*)$", line)
            if m:
                meta[m.group(1)] = m.group(2)
            m = re.match(r"# state on (\d{4}-\d{2}-\d{2}), not proof of the state at fetch time$", line)
            if m:
                meta["date"] = m.group(1)
            continue
        m = LINE.match(line)
        if not m:
            raise ValueError(f"{manifest}:{n}: not a sha256sum line")
        rel = m.group(2)
        if rel.startswith("/") or ".." in Path(rel).parts:
            raise ValueError(f"{manifest}:{n}: path is not relative to the folder: {rel}")
        if rel in entries:
            raise ValueError(f"{manifest}:{n}: path listed twice: {rel}")
        entries[rel] = m.group(1)
    for key in ("folder", "date", "scope", "files", "bytes"):
        if key not in meta:
            raise ValueError(f"{manifest}: header line missing: {key}")
    if int(meta["files"]) != len(entries):
        raise ValueError(f"{manifest}: header says {meta['files']} files, {len(entries)} listed")
    if list(entries) != sorted(entries):
        raise ValueError(f"{manifest}: paths are not sorted")
    return meta, entries


def verify(manifest, folder=None):
    """Lists of missing, changed and extra files; all empty when the folder matches."""
    meta, entries = parse(manifest)
    root = resolve(folder or meta["folder"])
    if not root.is_dir():
        raise FileNotFoundError(f"folder not found: {root}")
    present = [r for r in entries if (root / r).is_file()]
    missing = sorted(set(entries) - set(present))
    changed = [r for r, h in zip(present, digest(root, present)) if h != entries[r]]
    extra = [] if meta["scope"] == "listed files only" else sorted(set(listing(root)) - set(entries))
    return {"missing": missing, "changed": changed, "extra": extra}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("folder")
    w.add_argument("manifest")
    w.add_argument("--date", default=datetime.date.today().isoformat())
    w.add_argument("--files", nargs="+")
    v = sub.add_parser("verify")
    v.add_argument("manifest")
    v.add_argument("--folder")
    a = ap.parse_args(argv)
    if a.cmd == "write":
        n, size = write(a.folder, a.manifest, a.date, a.files)
        print(f"{a.manifest}: {n} files, {size} bytes")
        return 0
    res = verify(a.manifest, a.folder)
    bad = sum(len(v) for v in res.values())
    for kind, rels in res.items():
        for r in rels:
            print(f"{kind.upper()}  {r}")
    print(f"{a.manifest}: {'OK' if not bad else 'FAILED'}, "
          f"{len(res['missing'])} missing, {len(res['changed'])} changed, {len(res['extra'])} extra")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
