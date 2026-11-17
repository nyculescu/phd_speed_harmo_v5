"""T1107: after the six trainings are fetched, check each final policy against the manifest (SHA256SUMS) of the machine that trained it,
and write policies.sha256, which every machine checks before a policy slice (S4 of the build review). Reads files only.
usage: policy_manifest.py ROOT SUMS...     ROOT holds train_M*/C*_final.pt as fetched; each SUMS is one machine's machine/SHA256SUMS"""
import hashlib
import os
import sys
from pathlib import Path

from study import LEARNERS, TRAININGS


def manifest(root: Path, sums: list) -> list:
    listed = {}
    for s in sums:
        for x in Path(s).read_text().splitlines():
            h, rel = x.split(None, 1)
            listed.setdefault(rel, set()).add(h)
    lines, bad = [], []
    only = os.environ.get("ONLY_TRAININGS", "").split()     # a partial manifest while one training is still running
    for m in [m for m in TRAININGS if not only or m in only]:
        for i in range(LEARNERS):
            rel = f"train_{m}/C{i}_final.pt"
            f = root / rel
            got = hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None
            if got is None or listed.get(rel) != {got}:
                bad.append(f"{rel}: here {got}, in the manifests {sorted(listed.get(rel, []))}")
            lines.append(f"{got}  {rel}")
    if bad:
        raise SystemExit("policies differ from their machines' manifests:\n" + "\n".join(bad))
    (root / "policies.sha256").write_text("".join(x + "\n" for x in lines))
    return lines


if __name__ == "__main__":
    print(f"wrote {len(manifest(Path(sys.argv[1]), sys.argv[2:]))} policies to policies.sha256", flush=True)
