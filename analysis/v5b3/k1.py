"""v5b3 K1 (protocol docs/local/research/protocols/v5b3_k1.md): can paired runs estimate an ARS gradient on close-following?
usage: k1.py pinned | calib OUT | check OUT W | run OUT W | read OUT"""
import copy
import hashlib
import json
import multiprocessing as mp
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "analysis" / "t1107", ROOT / "analysis" / "t1116", ROOT):     # t1116 ahead of t1107, so `study` is T1116's
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import study as s16     # noqa: E402

BASE_ARM = "V0c0"
BASE = s16.s8.policy_path("V0", 0)
BASE_SHA = s16.PINNED["train_V0/C0_final.pt"]
STORED = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6/eval_all")
SEED_CAL = 7_526_000     # a used benchmark seed: calibration and checks only
SEEDS_K1 = range(7_527_000, 7_527_020)
DIR_SEED, FLIP_SEED = 20261205, 20261206
N_DIR = 8
LAYER = ("actor.4.weight", "actor.4.bias")
N_PAR = 4 * 64 + 4
SIGMAS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0)
TARGET_FLIP = 0.05
B = 200_000
ALPHA = 0.05
MAX_DROPS = 4
MEASURES = {"close-following": "ttc_net", "delay": "all_delay"}
TRAFFIC = ("all_delay", "ttc_net", "passed")


def sha(f: Path) -> str:
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()


def directions() -> np.ndarray:
    return np.random.default_rng(np.random.SeedSequence(DIR_SEED)).standard_normal((N_DIR, N_PAR))


def load(path: Path = BASE) -> dict:
    import torch
    return torch.load(path, map_location="cpu")


def perturbed(ck: dict, delta: np.ndarray, sigma: float) -> dict:
    """The checkpoint with sigma * delta added to the actor's last layer (weight row-major, then bias); nothing else changes."""
    import torch
    out = copy.deepcopy(ck)
    w, b = (out["net"][k] for k in LAYER)
    step = sigma * np.asarray(delta, dtype=np.float64)
    out["net"][LAYER[0]] = w + torch.from_numpy(step[: w.numel()].reshape(w.shape)).to(w.dtype)
    out["net"][LAYER[1]] = b + torch.from_numpy(step[w.numel():]).to(b.dtype)
    return out


def tags() -> list:
    return ["base"] + [f"k{k}{s}" for k in range(1, N_DIR + 1) for s in "pm"]


def write_policies(out: Path, sigma: float) -> dict:
    """θ0 re-saved (δ = 0) and the 16 candidates; a manifest with each file's SHA-256."""
    import torch
    ck, d = load(), directions()
    pol = out / "policies"
    pol.mkdir(parents=True, exist_ok=True)
    files = {}
    for t in tags():
        c = ck if t == "base" else perturbed(ck, d[int(t[1:-1]) - 1] * (1 if t[-1] == "p" else -1), sigma)
        torch.save(c, pol / f"{t}.pt")
        files[t] = str(pol / f"{t}.pt")
    (out / "policies.json").write_text(json.dumps({"sigma": sigma, "files": files, "sha256": {t: sha(f) for t, f in files.items()}}, indent=1))
    return files


def policies(out: Path) -> dict:
    """The written candidates, each checked against its manifest."""
    m = json.loads((out / "policies.json").read_text())
    bad = [t for t, f in m["files"].items() if sha(f) != m["sha256"][t]]
    if bad or set(m["files"]) != set(tags()):
        raise SystemExit(f"policy files differ from their manifest: {bad}")
    return m


def last_hidden(net, lo: np.ndarray):
    """The actor's input to its last layer, as Net.logits computes it."""
    import torch
    with torch.no_grad():
        return net.actor[:4](net._scaled(torch.from_numpy(lo), net.lo_mean, net.lo_var)).double().numpy()


def flip_fraction(ck: dict, h: np.ndarray, sigma: float, d: np.ndarray) -> float:
    """Share of decisions whose greedy level changes, averaged over the 2 * N_DIR candidates."""
    w, b = (ck["net"][k].double().numpy() for k in LAYER)
    a0 = (h @ w.T + b).argmax(1)
    fr = []
    for delta in d:
        for sign in (1.0, -1.0):
            step = sign * sigma * delta
            fr.append(float(np.mean((h @ (w + step[: w.size].reshape(w.shape)).T + b + step[w.size:]).argmax(1) != a0)))
    return float(np.mean(fr))


def choose_sigma(ck: dict, h: np.ndarray, d: np.ndarray) -> tuple:
    table = {s: flip_fraction(ck, h, s, d) for s in SIGMAS}
    return min(SIGMAS, key=lambda s: (abs(table[s] - TARGET_FLIP), s)), table


def job(tag: str, path: str, seed: int, rd: str, prefix: str = "") -> tuple:
    x = s16.bench_scenario(seed)
    c = s16.bench_cfg(BASE_ARM, x)
    c["ctrl"]["pt"] = path
    return (f"{prefix}{x['id']}|{tag}", c, x["start"], x["seed"], rd)


def k1_jobs(files: dict, rd: str) -> list:
    return [job(t, files[t], s, rd) for s in SEEDS_K1 for t in tags()]


def stored_row(name: str) -> dict:
    key = f'"name": "{name}"'
    for f in sorted(STORED.glob("b_*.jsonl")):
        with f.open() as fh:
            for line in fh:
                if key in line:
                    return json.loads(line)
    raise SystemExit(f"no stored row {name}")


def identity(new: dict, old: dict) -> tuple:
    """(passes, differing keys, keys only the new row has): equal on every stored key but name and cfg; lv_sum_* alone may
    differ (policy diagnostic, V785). Keys added by later code are listed, not compared."""
    new = json.loads(json.dumps(new))
    diff = sorted(k for k in old if k not in ("name", "cfg") and new.get(k) != old[k])
    return all(k.startswith("lv_sum_") for k in diff), diff, sorted(set(new) - set(old))


def _recorded(j: tuple, obs: str) -> dict:
    """One run with a read-only copy of each decision's inputs; Greedy's own call is unchanged."""
    from v5b2.freeway import evaluate as ps
    from v5b2.freeway import train_per_cav as tp
    store, orig = [], tp.Greedy.__call__

    def call(self, o):
        _, lo, _, due = o
        if due.any():
            store.append(np.array(lo[due], copy=True))
        return orig(self, o)

    tp.Greedy.__call__ = call
    row = ps.run_one(j)
    np.save(obs, np.concatenate(store) if store else np.zeros((0, 16)))
    return row


def calib(out: Path) -> int:
    """C0: θ0 re-saved, on the calibration scenario with the hook; identity against the stored row; σ from its inputs."""
    import torch
    out.mkdir(parents=True, exist_ok=True)
    if sha(BASE) != BASE_SHA:
        print(f"FAIL base policy {BASE}: SHA-256 {sha(BASE)}", flush=True)
        return 1
    pol = out / "policies"
    pol.mkdir(exist_ok=True)
    torch.save(load(), pol / "base.pt")
    j = job("V0c0", str(pol / "base.pt"), SEED_CAL, str(out / "rd"), "C0|")
    with ProcessPoolExecutor(1, mp_context=mp.get_context("spawn")) as ex:
        row = ex.submit(_recorded, j, str(out / "c0_obs.npy")).result()
    (out / "c0.json").write_text(json.dumps(row))
    ok, diff, added = identity(row, stored_row(f"nominal|{SEED_CAL}|{BASE_ARM}"))
    print(f"{'PASS' if ok else 'FAIL'} C0 repeats the stored row nominal|{SEED_CAL}|{BASE_ARM}: differing keys {diff}; "
          f"{len(added)} keys only in the new row", flush=True)
    obs = np.load(out / "c0_obs.npy")
    from v5b2.freeway.train_per_cav import Greedy
    h = last_hidden(Greedy(str(pol / "base.pt")).net, obs)
    sigma, table = choose_sigma(load(), h, directions())
    (out / "sigma.json").write_text(json.dumps({"sigma": sigma, "decisions": len(obs), "flip_fraction": {str(k): v for k, v in table.items()}}, indent=1))
    print(f"decisions {len(obs)}; flip fraction by sigma {table}; sigma {sigma}", flush=True)
    write_policies(out, sigma)
    return 0 if ok else 1


def check(out: Path, w: int) -> int:
    """C1: θ_1+ on the calibration scenario must change a traffic value of the stored row."""
    from evaluate_slice import run
    m = policies(out)
    f = out / "c1.jsonl"
    f.unlink(missing_ok=True)
    run([job("k1p", m["files"]["k1p"], SEED_CAL, str(out / "rd"), "C1|")], f, w)
    lines = f.read_text().splitlines() if f.exists() else []
    if not lines:
        print("FAIL C1 produced no row", flush=True)
        return 1
    row = json.loads(lines[0])
    old = stored_row(f"nominal|{SEED_CAL}|{BASE_ARM}")
    moved = [k for k in TRAFFIC if row[k] != old[k]]
    print(f"{'PASS' if moved else 'FAIL'} the perturbation reaches the plant: changed {[(k, old[k], row[k]) for k in moved]}", flush=True)
    return 0 if moved else 1


def run_k1(out: Path, w: int) -> int:
    from evaluate_slice import done_names, run
    m = policies(out)
    f = out / "k1.jsonl"
    todo = [j for j in k1_jobs(m["files"], str(out / "rd")) if j[0] not in done_names(f)]
    print(f"K1: {len(todo)} runs to do", flush=True)
    failed = run(todo, f, w)
    lost = run(failed, f, w) if failed else []
    drops = sorted({j[0].rsplit("|", 1)[0] for j in lost})
    (out / "drops.json").write_text(json.dumps({"failed_once": [j[0] for j in failed], "dropped_scenarios": drops}))
    print(f"K1: failed once {len(failed)}, dropped scenarios {drops}", flush=True)
    return 0


def diffs(rows: dict, key: str, seeds) -> tuple:
    """D (N_DIR x n) and θ0's values over the seeds whose 17 runs are all present."""
    kept = [s for s in seeds if all(f"nominal|{s}|{t}" in rows for t in tags())]
    v = lambda s, t: float(rows[f"nominal|{s}|{t}"][key])
    D = np.array([[v(s, f"k{k}p") - v(s, f"k{k}m") for s in kept] for k in range(1, N_DIR + 1)])
    return D, np.array([v(s, "base") for s in kept]), kept


def tstats(D: np.ndarray) -> np.ndarray:
    n = D.shape[-1]
    sd = D.std(-1, ddof=1)
    return np.where(sd > 0, D.mean(-1) / np.where(sd > 0, sd, 1.0) * np.sqrt(n), 0.0)


def s_stat(D: np.ndarray) -> np.ndarray:
    return (tstats(D) ** 2).sum(-1)


def signflip_p(D: np.ndarray, b: int = B, seed: int = FLIP_SEED, chunk: int = 10_000) -> tuple:
    """S and its p under joint sign flips per seed."""
    rng = np.random.default_rng(np.random.SeedSequence(seed))
    s0, hits, left = float(s_stat(D)), 0, b
    while left:
        m = min(chunk, left)
        eps = rng.choice(np.array([-1.0, 1.0]), size=(m, 1, D.shape[1]))
        hits += int((s_stat(eps * D[None]) >= s0 - 1e-12).sum())
        left -= m
    return s0, (1 + hits) / (b + 1)


def implied_n(D: np.ndarray) -> float:
    var, mean = D.var(1, ddof=1), D.mean(1)
    sig = float(np.mean(mean ** 2) - np.mean(var) / D.shape[1])
    return float(np.mean(var) / sig) if sig > 0 else float("inf")


def reading(rows: dict, seeds=SEEDS_K1) -> dict:
    res = {}
    for name, key in MEASURES.items():
        D, base, kept = diffs(rows, key, seeds)
        s0, p = signflip_p(D)
        moved = [float(rows[f"nominal|{s}|{t}"][key]) - b0 for s, b0 in zip(kept, base) for t in tags()[1:]]
        n_star = implied_n(D)
        res[name] = {"n": len(kept), "t": tstats(D).tolist(), "S": s0, "p": p, "zero_pairs": float(np.mean(D == 0)),
                     "n_star": n_star, "runs_per_iteration": 16 * n_star, "mean_abs_effect_pct": float(np.mean(np.abs(D.mean(1))) / base.mean() * 100.0),
                     "moved_median_pct": float(np.median(moved) / base.mean() * 100.0), "base_mean": float(base.mean())}
    cf = res["close-following"]
    res["decision"] = "PASS" if cf["n"] >= len(seeds) - MAX_DROPS and cf["p"] < ALPHA else ("VOID" if cf["n"] < len(seeds) - MAX_DROPS else "KILL")
    return res


def read(out: Path) -> int:
    rows = {r["name"]: r for r in map(json.loads, (out / "k1.jsonl").read_text().splitlines())}
    res = reading(rows)
    res["sigma"] = policies(out)["sigma"]
    (out / "reading.json").write_text(json.dumps(res, indent=1))
    for name in MEASURES:
        r = res[name]
        print(f"{name}: n {r['n']}, S {r['S']:.2f}, p {r['p']:.4f}, t {[round(t, 2) for t in r['t']]}, zero pairs {r['zero_pairs']:.2f}, "
              f"n* {r['n_star']:.1f} (runs per iteration {r['runs_per_iteration']:.0f}), mean |effect| {r['mean_abs_effect_pct']:.2f} %, "
              f"candidates move {r['moved_median_pct']:+.2f} %, θ0 mean {r['base_mean']:.1f}", flush=True)
    print(f"sigma {res['sigma']}; decision {res['decision']}", flush=True)
    return 0


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "pinned":
        ok = sha(BASE) == BASE_SHA
        print(f"{'PASS' if ok else 'FAIL'} {BASE}", flush=True)
        sys.exit(0 if ok else 1)
    out = Path(sys.argv[2])
    if mode == "calib":
        sys.exit(calib(out))
    if mode == "check":
        sys.exit(check(out, int(sys.argv[3])))
    if mode == "run":
        sys.exit(run_k1(out, int(sys.argv[3])))
    if mode == "read":
        sys.exit(read(out))
    sys.exit(__doc__)
