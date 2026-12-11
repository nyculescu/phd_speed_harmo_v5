"""Plant c4, v5b5 stage 2 §6 (protocol docs/local/research/protocols/v5b5_s2.md): O2, a CMA-ES search over the per-zone own-state
rule against f08 in the eight rate-0.05 R295 cells, its checks on block K, the pick on block K2 and the convergence label (§6.4).
Run with SUMO_HOME unset and OMP_NUM_THREADS=1, from a clean, detached worktree at the run commit.

usage: search2.py OUT W          the search (resumable), then the pick on K2
       search2.py expected T_ROWS     §6.4's expected sizes from T's rows (B7), before the search
Files in OUT: meta.json, runs.jsonl (slim rows of the generations), runs_state.json (failed once, lost), evals.jsonl, check_runs.jsonl,
checks_state.json, checks.jsonl, k2_runs.jsonl, k2_state.json, pick.json. A file CONTINUE_<gen> lets a search stopped for lost runs
(§6.5) go on past that generation."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (HERE, ROOT / "analysis" / "round2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import s2     # noqa: E402
import cma2     # noqa: E402

POP, SIGMA, GENS, CMA_SEED = 16, 0.25, 100, 20261210
PER_GEN = 32     # four scenarios per cell
CHECK_AT = tuple(range(20, GENS + 1, 10))
K_CHECK = 5
ADMIT, BOUND = 2.0, 1.0     # D on K for admission, D on K2 for the pick, in %
W_BK, W_H, HINGE = 0.5, 10.0, 1.0
LOST_STOP = 0.01
BOOT, BOOT_SEED = 10_000, 20261210
WINDOW_CYCLE = len(s2.SEEDS_S) // PER_GEN
TEMPLATE = "3E-D_TRUCK"     # a stored family member: its configuration with the candidate's zones
FAMILY = ("3e", "3ex1", "3ex2", "3E-C_TRUCK", "3E-D_TRUCK", "3E-L")
P333_ZONES = [{"th": 0.0, "crowd": 0, "level": 0, "free": 3}] * cma2.N_ZONES     # fixed 0.8 s, as plan B's 3E-D start
KEYS = ("all_delay", "ttc3", "b451")
REF = "ref"


def cell_of(seed: int, block) -> dict:
    """A seed's cell is fixed by its place in its block, so it keeps its cell when the search's window wraps."""
    return s2.TUNE[(seed - block[0]) % len(s2.TUNE)]


def window(g: int) -> list:
    return [s2.SEEDS_S[(g % WINDOW_CYCLE) * PER_GEN + i] for i in range(PER_GEN)]


def zones_of(arm: str) -> list:
    return s2.s8.ARMS["rules"][arm]["ctrl"]["zone_own_state"]["zones"]


def zone_cfg(zones: list, ce: dict, x: dict) -> dict:
    c = s2.cfg(TEMPLATE, ce, x)
    c["ctrl"]["zone_own_state"] = {"zones": [dict(z) for z in zones]}
    return c


def jobs_for(named: dict, seeds: list, block, rd: str) -> list:
    """named: candidate name -> zones, or a stored arm's name (its own configuration), or None (the reference, f08)."""
    out = []
    for s in seeds:
        ce, x = cell_of(s, block), s2.s01.scenario(s)
        for n, z in named.items():
            c = s2.cfg("p333" if z is None else z, ce, x) if z is None or isinstance(z, str) else zone_cfg(z, ce, x)
            out.append((f"{ce['id']}|{s}|{n}", c, x["start"], s, rd))
    return out


def slim(row: dict) -> dict:
    """What the search reads of a run. Absent counts read as 0 (READING.md); delay and braking are always written."""
    from v5b2.freeway import evaluate as ps
    return {"name": row["name"], "seed": row["seed"], "q": row["q"], "all_delay": row["all_delay"], "ttc3": row.get("ttc3", 0), "b451": row["b451"],
            "fatal": ps.health_fatal(row), "cfg_sha": hashlib.sha256(json.dumps(row["cfg"], sort_keys=True).encode()).hexdigest()}


def run_slim(j: tuple) -> dict:
    from v5b2.freeway import evaluate as ps
    return slim(ps.run_one(j))


def run_batch(todo: list, f: Path, state: Path, w: int, fn=run_slim) -> dict:
    """§6.5 and §7: a failed run is run once more; what fails twice is lost and not tried again. A fatal health code stops the
    search once the batch is written, before any loss is computed."""
    from evaluate_slice import done_names, run
    st = json.loads(state.read_text()) if state.exists() else {"failed_once": [], "lost": []}
    once, lost = set(st["failed_once"]), set(st["lost"])
    done = done_names(f)
    todo = [j for j in todo if j[0] not in done and j[0] not in lost]
    first = run([j for j in todo if j[0] not in once], f, w, fn) if todo else []
    again = first + [j for j in todo if j[0] in once]
    once |= {j[0] for j in first}
    state.write_text(json.dumps({"failed_once": sorted(once), "lost": sorted(lost)}))
    lost |= {j[0] for j in run(again, f, w, fn)} if again else set()
    state.write_text(json.dumps({"failed_once": sorted(once), "lost": sorted(lost)}))
    rows = {r["name"]: r for r in cma2.load(f)}
    if bad := sorted(n for n, r in rows.items() if r.get("fatal")):
        raise SystemExit(f"fatal health code in {bad[:5]}: the search stops (§6.5)")
    return {"rows": rows, "lost": lost}


def loss(A: dict, R: dict, cells: dict) -> dict:
    """§6.2. A, R: (cell id, seed) -> row of the candidate and of f08; cells: cell id -> the seeds read in it."""
    num, den, per = {k: 0.0 for k in KEYS}, {k: 0.0 for k in KEYS}, {}
    for ce, seeds in cells.items():
        if not seeds:
            continue
        a = {k: np.array([A[(ce, s)][k] for s in seeds], float) for k in KEYS}
        r = {k: np.array([R[(ce, s)][k] for s in seeds], float) for k in KEYS}
        for k in ("ttc3", "b451"):
            num[k] += float(np.median(a[k] - r[k]))
            den[k] += float(np.median(r[k]))
        per[ce] = 100.0 * float(np.median(a["all_delay"] - r["all_delay"])) / max(float(np.median(r["all_delay"])), 1.0)
    C = 100.0 * num["ttc3"] / max(den["ttc3"], 1.0)
    Bk = 100.0 * num["b451"] / max(den["b451"], 1.0)
    H = float(np.mean([max(0.0, d - HINGE) for d in per.values()]))
    return {"loss": C + W_BK * Bk + W_H * H, "C": C, "Bk": Bk, "H": H, "D": float(np.mean(list(per.values()))), "D_cell": per}


def score(names: list, seeds: list, block, rows: dict, lost: set) -> dict:
    """Each name's loss on the seeds whose reference is not lost; a name with a lost run gets None (the caller penalises or refuses it)."""
    R, keep = {}, {}
    for s in seeds:
        ce = cell_of(s, block)["id"]
        n = f"{ce}|{s}|{REF}"
        if n in rows and n not in lost:
            R[(ce, s)] = rows[n]
            keep.setdefault(ce, []).append(s)
    out = {}
    for m in names:
        need = [f"{ce}|{s}|{m}" for ce, ss in keep.items() for s in ss]
        if any(n in lost or n not in rows for n in need):
            out[m] = None
            continue
        A = {(ce, s): rows[f"{ce}|{s}|{m}"] for ce, ss in keep.items() for s in ss}
        out[m] = loss(A, R, keep)
    return out


def penalise(parts: dict) -> dict:
    """§6.5: a candidate with a lost run gets the generation's worst finite loss plus 100."""
    finite = [p["loss"] for p in parts.values() if p is not None]
    if not finite:
        raise SystemExit("every candidate of the generation lost a run")
    worst = max(finite) + 100.0
    return {m: p if p is not None else {"loss": worst, "penalised": True} for m, p in parts.items()}


def code_state() -> dict:
    """Plan B's check (pb.code_state): a git work tree, or a shipped copy proved by its COMMIT and MANIFEST; plus this search's files."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("pb_code", ROOT / "analysis" / "planb" / "pb.py")
    pb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pb)
    files = [Path(__file__), HERE / "s2.py", HERE / "s01.py", Path(cma2.__file__)]
    return {**pb.code_state(ROOT), "sha256": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}


def settings() -> dict:
    return {"pop": POP, "sigma": SIGMA, "gens": GENS, "cma_seed": CMA_SEED, "per_gen": PER_GEN, "check_at": list(CHECK_AT), "k_check": K_CHECK,
            "admit": ADMIT, "bound": BOUND, "w_bk": W_BK, "w_h": W_H, "hinge": HINGE, "lost_stop": LOST_STOP, "template": TEMPLATE,
            "pool": [s2.SEEDS_S[0], s2.SEEDS_S[-1]], "k": [s2.SEEDS_K[0], s2.SEEDS_K[-1]], "k2": [s2.SEEDS_K2[0], s2.SEEDS_K2[-1]],
            "cells": [c["id"] for c in s2.TUNE], "x0": [float(v) for v in cma2.encode(P333_ZONES)], "edges": list(cma2.EDGES)}


def check(n: int, recs: list, es, last_g: int, out: Path, w: int, prior: dict | None) -> dict:
    """§6.3: the 5 best distinct candidates since the last check (loss minus the generation median) and the CMA mean, on K."""
    mean = cma2.decode(es.result.xfavorite)
    key = lambda z: json.dumps(z, sort_keys=True)
    since = [r for r in recs if last_g <= r["gen"] < n and not r.get("penalised")]
    cands = [r for r in cma2.shortlist(since, K_CHECK + 1, "norm") if key(r["params"]) != key(mean)][:K_CHECK]
    named = {f"k{n:03d}_{r['name']}": r["params"] for r in cands} | {f"mean_g{n:03d}": mean}
    seeds = list(s2.SEEDS_K)
    b = run_batch(jobs_for({REF: None} | named, seeds, s2.SEEDS_K, str(out / "rd_check")), out / "check_runs.jsonl", out / "checks_state.json", w)
    parts = score(list(named), seeds, s2.SEEDS_K, b["rows"], b["lost"])
    rows = [{"name": m, "params": named[m], "lost_run": p is None, **({} if p is None else p), "admitted": p is not None and p["D"] <= ADMIT}
            for m, p in parts.items()]
    inc = prior
    best = sorted((r for r in rows if r["admitted"]), key=lambda r: r["loss"])
    if best and (inc is None or best[0]["loss"] < inc["loss"]):
        inc = {**best[0], "found_at": n}
    c = {"gen": n, "candidates": rows, "incumbent": inc}
    cma2.append(out / "checks.jsonl", c)
    return c


def search(out: Path, w: int, strict: bool = True) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    cs = code_state()
    if strict and not (cs["clean"] and cs["detached"]):
        raise SystemExit(f"run from a clean, detached worktree at the run commit (clean={cs['clean']}, detached={cs['detached']})")
    meta = {**settings(), "code": cs}
    mf = out / "meta.json"
    if mf.exists() and json.loads(mf.read_text()) != meta:
        old = json.loads(mf.read_text())
        raise SystemExit("settings or code differ from meta.json: " + ", ".join(k for k in meta if old.get(k) != meta[k]))
    cma2.write_json(mf, meta)
    recs = cma2.load(out / "evals.jsonl")
    done = {(r["gen"], r["idx"]): r for r in recs}
    checked = {c["gen"]: c for c in cma2.load(out / "checks.jsonl")}
    es = cma2.new_es(POP, SIGMA, CMA_SEED, cma2.encode(P333_ZONES))
    inc, last_g = None, 0
    for g in range(GENS):
        xs = es.ask()
        for i in range(POP):
            if (g, i) in done:
                stored = np.array(done[(g, i)]["x"])
                if stored.shape != xs[i].shape or not np.allclose(stored, xs[i], rtol=0.0, atol=cma2.REPLAY_ATOL):
                    raise SystemExit(f"generation {g} individual {i}: the stored vector differs from CMA-ES's; the search cannot be replayed")
                xs[i] = stored
        todo = [i for i in range(POP) if (g, i) not in done]
        if todo:
            seeds = window(g)
            names = {f"g{g:03d}i{i:02d}": cma2.decode(xs[i]) for i in range(POP)}
            b = run_batch(jobs_for({REF: None} | names, seeds, s2.SEEDS_S, str(out / "rd")), out / "runs.jsonl", out / "runs_state.json", w)
            mine = {f"{cell_of(s, s2.SEEDS_S)['id']}|{s}|{m}" for s in seeds for m in [REF, *names]}
            n_lost = len(mine & b["lost"])
            if n_lost > LOST_STOP * POP * PER_GEN and not (out / f"CONTINUE_{g:03d}").exists():
                raise SystemExit(f"generation {g}: {n_lost} lost runs, more than 1 %: stopped for a look (§6.5)")
            parts = penalise(score(list(names), seeds, s2.SEEDS_S, b["rows"], b["lost"]))
            for i in todo:
                m = f"g{g:03d}i{i:02d}"
                p = dict(parts[m])
                r = {"gen": g, "idx": i, "name": m, "x": [float(v) for v in xs[i]], "params": names[m], "seeds": seeds, "loss": p.pop("loss"),
                     "penalised": bool(p.pop("penalised", False)), "parts": p}
                cma2.append(out / "evals.jsonl", r)
                recs.append(r)
                done[(g, i)] = r
        es.tell(xs, [done[(g, i)]["loss"] for i in range(POP)])
        gl = [done[(g, i)]["loss"] for i in range(POP)]
        print(f"gen {g} best {min(gl):.2f} median {float(np.median(gl)):.2f} sigma {es.sigma:.4f}", flush=True)
        n = g + 1
        if n in CHECK_AT:
            c = checked.get(n) or check(n, recs, es, last_g, out, w, inc)
            checked[n] = c
            inc, last_g = c["incumbent"], n
    return {"es": es, "recs": recs, "checks": [checked[g] for g in sorted(checked)]}


def k2_candidates(es, checks: list) -> dict:
    """§6.3: the CMA mean at generation 100, the last five distinct incumbents and the six stored family members; at most 12."""
    key = lambda z: json.dumps(z, sort_keys=True)
    named = {f"mean_g{GENS:03d}": cma2.decode(es.result.xfavorite)}
    incs = []
    for c in checks:
        z = (c["incumbent"] or {}).get("params")
        if z is not None and key(z) not in [key(v) for v in incs]:
            incs.append(z)
    for k, z in enumerate(incs[-5:]):
        named[f"inc{k}"] = z
    for m in FAMILY:
        named[m] = m
    out, seen = {}, set()
    for m, z in named.items():
        k = key(zones_of(z) if isinstance(z, str) else z)
        if k not in seen:
            seen.add(k)
            out[m] = z
    return out


def pick(parts: dict) -> dict:
    """O2: the lowest loss among those with D at most 1 % on K2; if none, the lowest D, labelled outside the delay bound."""
    ok = {m: p for m, p in parts.items() if p is not None}
    inb = [m for m, p in ok.items() if p["D"] <= BOUND]
    if inb:
        m = min(inb, key=lambda m: ok[m]["loss"])
        return {"o2": m, "outside_delay_bound": False, "stored_member": m in FAMILY}
    m = min(ok, key=lambda m: ok[m]["D"])
    return {"o2": m, "outside_delay_bound": True, "stored_member": m in FAMILY}


def convergence(recs: list, checks_rows: dict, lost: set) -> dict:
    """§6.4. (i) generation median loss at g against g - 20, generations 81-100, SE = SD of the 20 differences over sqrt(20);
    (ii) the CMA mean's loss on K at 100 against 70, SE by a bootstrap over K's scenarios resampled within each cell."""
    med = {g: float(np.median([r["loss"] for r in recs if r["gen"] == g])) for g in {r["gen"] for r in recs}}
    d = np.array([med[g] - med[g - WINDOW_CYCLE] for g in range(GENS - WINDOW_CYCLE, GENS)])
    i_stat, i_se = float(d.mean()), float(d.std(ddof=1) / np.sqrt(len(d)))
    a, b = f"mean_g{GENS:03d}", f"mean_g{GENS - 30:03d}"
    R, cells = {}, {}
    for s in s2.SEEDS_K:
        ce = cell_of(s, s2.SEEDS_K)["id"]
        names = [f"{ce}|{s}|{m}" for m in (REF, a, b)]
        if all(n in checks_rows and n not in lost for n in names):
            cells.setdefault(ce, []).append(s)
    get = lambda m: {(ce, s): checks_rows[f"{ce}|{s}|{m}"] for ce, ss in cells.items() for s in ss}
    A, B, R = get(a), get(b), get(REF)
    ii_stat = loss(A, R, cells)["loss"] - loss(B, R, cells)["loss"]
    rng = np.random.default_rng(BOOT_SEED)
    boot = np.empty(BOOT)
    for k in range(BOOT):
        draw = {ce: [ss[j] for j in rng.integers(0, len(ss), len(ss))] for ce, ss in cells.items()}
        boot[k] = boot_loss(A, R, draw) - boot_loss(B, R, draw)
    ii_se = float(boot.std(ddof=1))
    conv = abs(i_stat) <= 2 * i_se and abs(ii_stat) <= 2 * ii_se
    x = max(2 * i_se, 2 * ii_se)
    return {"i": i_stat, "i_se": i_se, "ii": ii_stat, "ii_se": ii_se, "label": f"converged within {x:.1f} loss points" if conv else "still falling"}


def boot_loss(A: dict, R: dict, draw: dict) -> float:
    """The loss on a resample: draw maps a cell to its seeds, repeats allowed."""
    keep = {ce: list(range(len(ss))) for ce, ss in draw.items()}
    A2 = {(ce, j): A[(ce, s)] for ce, ss in draw.items() for j, s in enumerate(ss)}
    R2 = {(ce, j): R[(ce, s)] for ce, ss in draw.items() for j, s in enumerate(ss)}
    return loss(A2, R2, keep)["loss"]


def final(out: Path, w: int, res: dict) -> dict:
    named = k2_candidates(res["es"], res["checks"])
    seeds = list(s2.SEEDS_K2)
    b = run_batch(jobs_for({REF: None} | named, seeds, s2.SEEDS_K2, str(out / "rd_k2")), out / "k2_runs.jsonl", out / "k2_state.json", w)
    parts = score(list(named), seeds, s2.SEEDS_K2, b["rows"], b["lost"])
    cr = {r["name"]: r for r in cma2.load(out / "check_runs.jsonl")}
    cl = set(json.loads((out / "checks_state.json").read_text())["lost"]) if (out / "checks_state.json").exists() else set()
    res2 = {"candidates": {m: {"params": zones_of(z) if isinstance(z, str) else z, **(parts[m] or {"lost_run": True})} for m, z in named.items()}, **pick(parts),
            "convergence": convergence(res["recs"], cr, cl), "code": code_state()}
    z = named[res2["o2"]]
    res2["params"] = zones_of(z) if isinstance(z, str) else z
    cma2.write_json(out / "pick.json", res2)
    print(f"O2 {res2['o2']} (stored member: {res2['stored_member']}, outside the delay bound: {res2['outside_delay_bound']}); "
          f"{res2['convergence']['label']}", flush=True)
    return res2


def expected(t_rows: Path) -> dict:
    """B7: on T's rows, the bootstrap SE of one stored family member's loss against f08 at K's size (five scenarios per cell drawn
    from T's forty); the expected scale of (ii)'s noise for a single point. Rows named as s2.py writes them."""
    rows = {r["name"]: {k: r.get(k, 0) if k == "ttc3" else r[k] for k in KEYS} for r in map(json.loads, t_rows.read_text().splitlines())
            if r["name"].split("|")[0] in {c["id"] for c in s2.TUNE}}     # absent counts read as 0, as in slim()
    rng = np.random.default_rng(BOOT_SEED)
    out = {}
    for m in FAMILY:
        se = []
        for _ in range(200):
            draw = {c["id"]: [int(s) for s in rng.choice(list(s2.SEEDS_T), 5, replace=False)] for c in s2.TUNE}
            A = {(ce, s): rows[f"{ce}|{s}|{m}"] for ce, ss in draw.items() for s in ss}
            R = {(ce, s): rows[f"{ce}|{s}|p333"] for ce, ss in draw.items() for s in ss}
            se.append(loss(A, R, draw)["loss"])
        out[m] = {"loss_sd_at_k": float(np.std(se, ddof=1)), "loss_mean": float(np.mean(se))}
    return out


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "expected":
        print(json.dumps(expected(Path(sys.argv[2])), indent=1))
        sys.exit(0)
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    o, workers = Path(sys.argv[1]), int(sys.argv[2])
    r = search(o, workers)
    final(o, workers, r)
    sys.exit(0)
