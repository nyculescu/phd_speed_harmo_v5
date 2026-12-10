"""One pilot and one PPO update in baseline-v3's mode on fixed seeds (round 1's identity run), then a SHA-256 of the weights, scale and pilot statistics.
Equal fingerprints on two machines mean this run gives identical numbers on both, bit for bit.
--envs N sets the run. 1 (default) is the recorded run: 1,860 samples, under one minibatch, so its update takes no gradient step and the fingerprint covers
rollouts, input statistics and the critic scale. Any other N is refused when its update takes no gradient step, by the trainer's own count
(TensorBoard ppo/minibatches). The acceptance passes --envs 3.
The reference belongs to one version of v5b2/, one run and one set of numeric libraries, and names the machine that wrote it.
--check fails when the reference is missing, unreadable, or for other code, another run or other libraries: an unchecked training never passes.
usage: fingerprint.py OUT_DIR [--envs N] [--write REF_FILE | --check REF_FILE]
exit status: 0 equal, written or printed; 1 another fingerprint than the reference's; 2 not checked"""
import hashlib
import importlib.metadata as md
import json
import os
import platform
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis/round1")]
RECORDED_ENVS = 1 # the run recorded in V437, and the only run of this script up to 07cb891
SAME_RUN = ("envs", "python", "torch", "numpy", "libsumo") # a reference decides only for the run and the libraries it names
REMAKE = "remake it as toolchain/remote/README.md says (The training reference)"


class NotChecked(Exception):
    """The check could not be made. Never a pass."""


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


def machine() -> dict:
    """What a fingerprint can depend on besides the code and the run."""
    try:
        with open("/proc/cpuinfo") as f:
            cpu = next((line.split(":", 1)[1].strip() for line in f if line.startswith("model name")), "")
    except OSError:
        cpu = ""
    return {"cpu": cpu or platform.processor() or "unknown", "python": platform.python_version(), "torch": torch.__version__,
            "numpy": md.version("numpy"), "libsumo": md.version("libsumo")}


def train_cmd(d: Path, envs: int) -> list:
    # Imported here: round 1's settings load the stored baseline files, which only a real run needs.
    from checks1 import ENV_V3, GAMMA, LAM, NET_SEED, PY, Q, SHORT
    cmd = [PY, "-m", "v5b2.freeway.train_per_cav", "train", "--out", str(d), "--learner", "0", "--updates", "1", "--n-envs", str(envs),
           "--env", json.dumps({**ENV_V3, **SHORT}), "--levels", json.dumps([Q]), "--gamma", str(GAMMA), "--lam", str(LAM),
           "--net-seed", str(NET_SEED)]
    # The recorded run is under one minibatch, which the trainer refuses unless told.
    if envs == RECORDED_ENVS:
        cmd.append("--allow-small-batch")
    return cmd


def update_size(d: Path) -> tuple:
    """(samples, gradient steps) of the update, from the run's TensorBoard log: the trainer's ppo/n and ppo/minibatches."""
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
    acc = EventAccumulator(str(d / "tb" / "C0"), size_guidance={"scalars": 0})
    acc.Reload()
    if "ppo/minibatches" not in acc.Tags()["scalars"]:
        raise NotChecked(f"the run's log has no ppo/minibatches, which this tree's trainer always writes: {d}")
    return int(acc.Scalars("ppo/n")[0].value), int(acc.Scalars("ppo/minibatches")[0].value)


def fingerprint(out: Path, envs: int = RECORDED_ENVS) -> tuple:
    """(fingerprint, samples in the update, gradient steps the trainer took in it)."""
    d = out / "fingerprint"
    shutil.rmtree(d, ignore_errors=True)
    r = subprocess.run(train_cmd(d, envs), cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"},
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode:
        raise NotChecked(f"the training run failed (exit {r.returncode}):\n{r.stderr[-3000:]}")
    n, k = update_size(d)
    if not k and envs != RECORDED_ENVS:
        raise NotChecked(f"the update took no gradient step (ppo/minibatches 0, {n} samples on {envs} envs); use more envs")
    ck = torch.load(d / "C0_final.pt", map_location="cpu")
    h = hashlib.sha256()
    feed(h, ck["net"])
    feed(h, ck["scale"])
    feed(h, json.loads((d / "C0_pilot.json").read_text()))
    return h.hexdigest(), n, k


def read_ref(ref: Path) -> tuple:
    """(fingerprint, code hash, what the reference names: its run, its libraries and its machine)."""
    if not ref.is_file():
        raise NotChecked(f"no reference at {ref}; {REMAKE}")
    try:
        lines = ref.read_text().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        raise NotChecked(f"{ref} cannot be read ({e}); {REMAKE}") from e
    head = lines[0].split() if lines else []
    hexa = set("0123456789abcdef")
    if len(head) != 2 or len(head[0]) != 64 or len(head[1]) != 16 or not set(head[0] + head[1]) <= hexa:
        raise NotChecked(f"{ref} does not start with a fingerprint and a code hash; {REMAKE}")
    made = {}
    for line in lines[1:]:
        kv = line.split(None, 1)
        if len(kv) != 2 or kv[0] in made:
            raise NotChecked(f"{ref} has a line without a value or a name given twice: {line!r}; {REMAKE}")
        made[kv[0]] = kv[1]
    return head[0], head[1], made


def decides(ref: Path, code: str, here: dict) -> tuple:
    """(fingerprint, what the reference names) when the reference is for this code, this run and these libraries. Needs no run."""
    rfp, rcode, made = read_ref(ref)
    if rcode != code:
        raise NotChecked(f"the reference is for other code ({rcode}; this tree is {code}); {REMAKE}")
    missing = [k for k in SAME_RUN if k not in made]
    if missing:
        raise NotChecked(f"the reference does not name its {', '.join(missing)}, so it cannot be known to be of this run; {REMAKE}")
    other = [f"{k} {made[k]} (here {here[k]})" for k in SAME_RUN if made[k] != here[k]]
    if other:
        raise NotChecked(f"the reference was made with {', '.join(other)}; {REMAKE}")
    return rfp, made


def parse(argv: list):
    """(out, envs, mode, reference), or None for a call that does not fit the usage."""
    a, envs = list(argv), RECORDED_ENVS
    if "--envs" in a:
        i = a.index("--envs")
        if not a[i + 1:] or not a[i + 1].isdecimal() or int(a[i + 1]) < 1:
            return None
        envs = int(a[i + 1])
        del a[i:i + 2]
    if len(a) not in (1, 3) or a[0].startswith("-") or (len(a) == 3 and a[1] not in ("--write", "--check")):
        return None
    return Path(a[0]), envs, *(a[1:] + [None, None])[:2]


def run(out: Path, envs: int, mode, ref) -> int:
    code, here = code_hash(), {"envs": str(envs), **machine()}
    if mode == "--check": # before the run, so a reference that cannot decide costs no training
        rfp, made = decides(Path(ref), code, here)
    fp, n, steps = fingerprint(out, envs)
    here |= {"samples": str(n), "minibatches": str(steps)}
    print(f"fingerprint {fp} code {code} envs {envs} samples {n} minibatches {steps}")
    if not steps:
        print(f"note: the update took no gradient step (ppo/minibatches 0, {n} samples); this fingerprint does not cover training")
    what = "training fingerprint" if steps else "fingerprint without a gradient step"
    if mode == "--write":
        Path(ref).write_text(f"{fp} {code}\n" + "".join(f"{k} {v}\n" for k, v in here.items()))
    elif mode == "--check":
        if rfp != fp:
            print(f"FAIL {what} differs from the reference's")
            print("  reference: " + ", ".join(f"{k} {v}" for k, v in made.items()))
            print("  here: " + ", ".join(f"{k} {v}" for k, v in here.items()))
            return 1
        print(f"PASS {what} equals the reference's")
    return 0


def main(argv: list) -> int:
    call = parse(argv)
    if call is None:
        print(__doc__)
        return 2
    try:
        return run(*call)
    except NotChecked as e:
        print(f"NOT CHECKED {e}")
    except Exception: # an error is not a verdict: status 1 is kept for another fingerprint
        traceback.print_exc()
        print("NOT CHECKED the check ended in the error above")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
