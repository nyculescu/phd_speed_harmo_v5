"""One pilot and one PPO update in baseline-v3's mode on fixed seeds (as in checks1.py identity), then a SHA-256 of the weights, scale and pilot statistics.
Equal fingerprints on two machines mean training gives identical numbers on both. The reference holds the fingerprint and the code it was
made with. --check requires the reference's fingerprint whatever the code: new code must keep baseline-v3's training path (T1107 §3.6,
review S5); with other code it also writes REF_FILE.new for that code, to be committed.
usage: fingerprint.py OUT_DIR [--write REF_FILE | --check REF_FILE]"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[2]
ENV_V3 = json.loads((ROOT / "analysis/t1107/data/env_v3.json").read_text())     # baseline-v3's env.json, tracked
GAMMA, LAM, NET_SEED, Q, PY = 0.933, 0.967, 20261205, 5300.0, sys.executable
SHORT = {"episode": 150.0, "warm": 120.0, "seeds": [7_419_899]}     # round 1's checks1.SHORT, the seeds the reference was made on


def feed(h, x) -> None:
    if isinstance(x, torch.Tensor):
        h.update(str(x.dtype).encode() + str(tuple(x.shape)).encode())
        h.update(x.detach().reshape(-1).contiguous().view(torch.uint8).numpy().tobytes())
    elif isinstance(x, dict):
        for k in sorted(x, key=str):
            h.update(str(k).encode())
            feed(h, x[k])
    elif isinstance(x, (list, tuple)):
        for v in x:
            feed(h, v)
    else:
        h.update(repr(x).encode())


def code_hash() -> str:
    h = hashlib.sha256()
    for f in sorted((ROOT / "v5b2").rglob("*.py")):
        h.update(str(f.relative_to(ROOT)).encode() + f.read_bytes())
    return h.hexdigest()[:16]


def fingerprint(out: Path) -> str:
    d = out / "fingerprint"
    shutil.rmtree(d, ignore_errors=True)
    cmd = [PY, "-m", "v5b2.freeway.train_per_cav", "train", "--out", str(d), "--learner", "0", "--updates", "1", "--n-envs", "1",
           "--env", json.dumps({**ENV_V3, **SHORT}), "--levels", json.dumps([Q]), "--gamma", str(GAMMA), "--lam", str(LAM),
           "--net-seed", str(NET_SEED)]
    subprocess.run(cmd, cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ck = torch.load(d / "C0_final.pt", map_location="cpu")
    h = hashlib.sha256()
    feed(h, ck["net"])
    feed(h, ck["scale"])
    feed(h, json.loads((d / "C0_pilot.json").read_text()))
    return h.hexdigest()


if __name__ == "__main__":
    out, mode, ref = Path(sys.argv[1]), *(sys.argv[2:4] + [None, None])[:2]
    fp, code = fingerprint(out), code_hash()
    print(f"fingerprint {fp} code {code}")
    if mode == "--write":
        Path(ref).write_text(f"{fp} {code}\n")
    elif mode == "--check":
        if not Path(ref).exists():
            print("FAIL no reference: training is not checked")
            sys.exit(1)
        rfp, rcode = Path(ref).read_text().split()
        if rfp != fp:
            print(f"FAIL training gives other weights than the reference (made with code {rcode})")
            sys.exit(1)
        print(f"PASS training fingerprint equals the reference{'' if rcode == code else f' made with code {rcode}; REF.new written for code {code}'}")
        if rcode != code:
            Path(ref + ".new").write_text(f"{fp} {code}\n")
