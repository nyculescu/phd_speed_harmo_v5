"""T1107 §5 training checks, read from the TensorBoard event files (V394), as round 1's with the share added: every update once, every tag
present and finite, seeds, levels and shares as expected per slot, constant critic scale, settings as pinned, and the collapse rule.
usage: tbcheck.py TRAIN_DIR M REFS_JSON. Exit 0: checked; failing learners stay in, labelled (T-D5). Exit 2: a log or settings fault, or
any error: the machine stops for the author."""
import json
import sys
from pathlib import Path

import numpy as np

from study import ENVS, FIRST_WORKER, GAMMA, LAM, LEARNERS, LEVELS, NET_SEED, PER_WORKER, SEED0, SHARE, SHARE_RANGE, UPDATES, env_for
from v5b2.freeway import environments as be, train_per_cav as ct

BASE_TAGS = ("ppo/reward_per_decision", "ppo/entropy", "ppo/value_loss", "ppo/kl", "ppo/clipfrac", "ppo/ev", "ppo/n", "ppo/scale", "ppo/wall_s")


def read(d: Path) -> dict:
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
    acc = EventAccumulator(str(d), size_guidance={"scalars": 0})
    acc.Reload()
    return {t: [(e.step, e.value) for e in acc.Scalars(t)] for t in acc.Tags()["scalars"]}


def expected_seed(learner: int, env: int, u: int) -> int:
    """Env i of a learner runs its pilot as episode i, so update u is its episode i + 1 + u."""
    return SEED0 + (FIRST_WORKER + learner * ENVS + env) * PER_WORKER + env + 1 + u


def expected_level(env: int, u: int) -> float:
    return float(LEVELS[(env + 1 + u) % len(LEVELS)])


def expected_share(m: str, seed: int) -> float:
    if m in SHARE:
        return SHARE[m]
    return float(np.random.default_rng([seed, be.SHARE_SALT]).uniform(*SHARE_RANGE[m]))


def log_faults(S: dict, m: str, learner: int, updates: int = UPDATES) -> list:
    out = []
    need = list(BASE_TAGS) + [f"ep/e{e}/{k}" for e in range(ENVS) for k in (*ct.EP_KEYS, "delay_s", "q", "share")]
    out += [f"missing tag {t}" for t in need if t not in S]
    for t, xs in S.items():
        if [s for s, _ in xs] != list(range(updates)):
            out.append(f"{t}: updates are not 0-{updates - 1} once each")
        if not all(np.isfinite(v) for _, v in xs):
            out.append(f"{t}: non-finite value")
    for e in range(ENVS):
        seeds = [expected_seed(learner, e, u) for u in range(updates)]
        for tag, want in (("seed", seeds), ("q", [expected_level(e, u) for u in range(updates)]), ("share", [expected_share(m, s) for s in seeds])):
            got = [v for _, v in S.get(f"ep/e{e}/{tag}", [])]
            tol = 1e-6 if tag == "share" else 0.0     # float32 in the event file
            if len(got) != len(want) or any(abs(a - np.float32(b)) > tol for a, b in zip(got, want)):
                bad = next((u for u, (a, b) in enumerate(zip(got, want)) if abs(a - np.float32(b)) > tol), len(got))
                out.append(f"env {e}: {tag} differs from update {bad}")
    if "ppo/scale" in S and len({v for _, v in S["ppo/scale"]}) != 1:
        out.append("ppo/scale is not constant")
    return out


def collapse(r: np.ndarray, period: int = len(LEVELS)) -> tuple:
    """Round 1's rule (round_1.md, Training): phase means over updates 101-500 taken out; pass a <= 0.4 sigma and b >= 0."""
    r = np.asarray(r, dtype=np.float64).copy()
    ph = np.arange(len(r)) % period
    late = np.arange(len(r)) >= 100
    off = [r[(ph == k) & late].mean() - r[late].mean() for k in range(period)]
    r -= np.array(off)[ph]
    a = abs(r[400:500].mean() - r[300:400].mean())
    b = r[400:500].mean() - r[:50].mean()
    s = r[100:500].std()
    return a, b, s, a <= 0.4 * s and b >= 0.0


def settings_differ(cfg: dict, i: int, m: str, refs: dict) -> list:
    want = {"learner": i, "updates": UPDATES, "n_envs": ENVS, "gamma": GAMMA, "lam": LAM, "levels": list(LEVELS), "seed": NET_SEED + i,
            "workers": [FIRST_WORKER + i * ENVS + k for k in range(ENVS)], "env": json.loads(json.dumps({**ct.ENV, **env_for(m, refs)})),
            "inputs": ct.INPUT_NORM, "log": "tensorboard", "lagr": None}
    return [k for k, v in want.items() if cfg.get(k) != v]


def main() -> int:
    d, m = Path(sys.argv[1]), sys.argv[2]
    refs = json.loads(Path(sys.argv[3]).read_text())["refs"]
    failed, wrong, total_n = [], [], 0.0
    for i in range(LEARNERS):
        S = read(d / "tb" / f"C{i}")
        faults = log_faults(S, m, i)
        bad = settings_differ(json.loads((d / f"C{i}_config.json").read_text()), i, m, refs)
        a, b, s, ok = collapse(np.array([v for _, v in S["ppo/reward_per_decision"]], dtype=np.float64))
        n = sum(v for _, v in S.get("ppo/n", []))
        total_n += n
        print(f"{m} C{i}: logs {'ok' if not faults else faults[:5]}; collapse a {a:.4f} b {b:+.4f} sigma {s:.4f} {'ok' if ok else 'FAILS (stays in, labelled)'}; "
              f"settings {'as pinned' if not bad else bad}; decisions {n:.0f}", flush=True)
        failed += [] if ok else [i]
        wrong += [i] if bad or faults else []
    (d / "checks.json").write_text(json.dumps({"collapsed": failed, "faults": wrong, "decisions": total_n}))
    print(f"{m}: {'FAULT, STOP FOR THE AUTHOR' if wrong else 'CHECKED'}; collapsed {failed} (T-D5), faults {wrong}, decisions over 5 learners {total_n:.0f}", flush=True)
    return 2 if wrong else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as x:
        print("tbcheck error:", repr(x), flush=True)
        sys.exit(2)
