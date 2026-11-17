"""T1107: after the six trainings are fetched, check each final policy against its training machine's SHA256SUMS and write
policies.sha256, which every machine checks before its policy slice (S4 of the build review). Reads files only.
usage: policy_manifest.py ROOT     ROOT holds train_M*/C*_final.pt and M*/SHA256SUMS as fetched"""
import hashlib
import sys
from pathlib import Path

from study import LEARNERS, TRAININGS


def manifest(root: Path) -> list:
    lines, bad = [], []
    for m in TRAININGS:
        sums = root / m / "SHA256SUMS"
        listed = dict(reversed(x.split(None, 1)) for x in sums.read_text().splitlines()) if sums.exists() else {}
        for i in range(LEARNERS):
            rel = f"train_{m}/C{i}_final.pt"
            f = root / rel
            got = hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None
            if got is None or listed.get(rel) != got:
                bad.append(f"{rel}: here {got}, on {m} {listed.get(rel)}")
            lines.append(f"{got}  {rel}")
    if bad:
        raise SystemExit("policies differ from their machines' manifests:\n" + "\n".join(bad))
    (root / "policies.sha256").write_text("".join(x + "\n" for x in lines))
    return lines


if __name__ == "__main__":
    print(f"wrote {len(manifest(Path(sys.argv[1])))} policies to policies.sha256", flush=True)
