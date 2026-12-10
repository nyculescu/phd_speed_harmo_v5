"""G-B2 (v5b6_g1.md §2.1, §6): P-T, the teacher. M5's recipe (T1107: reward, hyperparameters, 5 learners x 3 environments x 500
updates) with N's action, N's clock, the inputs "priv", plant c4 at rate 0.05, family episodes over the eight R295 cells with room
and a no-control reference table per cell from stage 2's block R.
usage: pt.py tables S2_ROWS OUT_JSON | pt.py train OUT LEARNER TABLES_JSON | pt.py smoke OUT TABLES_JSON WORKERS
Runs only on a rental (V483)."""
import json
import multiprocessing as mp
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis" / "c4"), str(ROOT / "analysis" / "t1107"), str(ROOT / "analysis" / "g1")]
import importlib.util     # noqa: E402

import s01     # noqa: E402
import s2     # noqa: E402

_spec = importlib.util.spec_from_file_location("study_t1107", ROOT / "analysis" / "t1107" / "study.py")
t7 = importlib.util.module_from_spec(_spec)     # by path: the name "study" is T1116's module once s01 is imported
_spec.loader.exec_module(t7)

LEARNERS, ENVS, UPDATES, NET_SEED, GAMMA, LAM, LEVELS = t7.LEARNERS, t7.ENVS, t7.UPDATES, t7.NET_SEED, t7.GAMMA, t7.LAM, t7.LEVELS
PER_WORKER, FIRST_WORKER = t7.PER_WORKER, t7.FIRST_WORKER
TRAIN_FIRST, TRAIN_LAST = 7_530_000, 7_537_799     # §7, approved V879
SEED0 = TRAIN_FIRST - FIRST_WORKER * PER_WORKER
CELLS = s2.TUNE
SHARE_RANGE = t7.SHARE_RANGE["M5"]
SMOKE_SEEDS = list(range(7_528_920, 7_528_928))     # stage 2's smoke block; consecutive, so every cell's rest once
SMOKE_UPDATES = 6     # updates log seeds 1-6, 2-7 and 3-8 of the list (the pilot is not logged); the ninth wraps to the first


def ref_tables(rows: list) -> dict:
    """§5.4 of v5b5_s2.md: per cell, share and level the medians over seeds of braking at 3 m/s², close-following and vehicles in the
    system per second, rounded as T1107's stage R (stage_r.refs)."""
    T = defaultdict(list)
    for r in rows:
        if r["name"].startswith("R|"):
            _, cell, share, q, _ = r["name"].split("|")
            T[(cell, float(share), float(q))].append(r)
    out = {}
    for ce in CELLS:
        out[ce["id"]] = {}
        for share in s2.SHARES_R:
            out[ce["id"]][str(share)] = {}
            for q in s2.LEVELS_R:
                xs = T[(ce["id"], share, q)]
                if len(xs) != len(s2.SEEDS_R):
                    raise ValueError(f"block R {ce['id']} share {share} level {q}: {len(xs)} rows, not {len(s2.SEEDS_R)}")
                out[ce["id"]][str(share)][str(q)] = [round(float(np.median([float(x.get(k) or 0.0) / x["steps"] for x in xs])), d)
                                                     for k, d in (("brake3", 3), ("E30", 3), ("N", 1))]
    return out


def plant() -> dict:
    """The plant P-T's learners are evaluated on in an R295 rate-0.05 cell (g1.policy_cfg through evaluate.to_plant), without the
    ramp shares the family draws."""
    import g1
    from v5b2.freeway import evaluate as ev
    p = ev.to_plant(g1.policy_cfg("C0_final.pt", CELLS[0], s01.scenario(SMOKE_SEEDS[0])))
    p.pop("ramp_shares")
    return p


def env_kw(tables: dict) -> dict:
    """M5's environment (t1107 env_for) with the five changes of §2.1; the clock replaces M5's 10-s hold."""
    m5 = t7.env_for("M5", {})
    kw = {k: v for k, v in m5.items() if k not in ("plant", "share_range", "hold", "perturb")}
    cells = [{"id": ce["id"], "ramp_shares": [ce["ramp"][0] / 100.0, ce["ramp"][1] / 100.0], "ref_share": tables[ce["id"]]} for ce in CELLS]
    return kw | {"seed0": SEED0, "seeds_per_worker": PER_WORKER, "plant": plant(), "perturb": {"kind": "random", "geometry": "built"},
                 "family": {"cells": cells, "share": list(SHARE_RANGE), "q": list(t7.Q_RANGE)}, "q_follow": True,
                 "inputs": "priv", "move_action": True, "event_clock": dict(s01.EVENT_CLOCK), "decision": s01.CLOCK_STEP}


def train(out: Path, learner: int, tables: dict, updates: int = UPDATES, extra: dict | None = None) -> Path:
    from v5b2.freeway import train_per_cav as tp
    return tp.train(out, learner, updates, ENVS, {**env_kw(tables), **(extra or {})}, None, GAMMA, LAM, LEVELS, NET_SEED, None)


def expected_seed(learner: int, env: int, u: int) -> int:
    """As tbcheck.expected_seed: env i runs its pilot as episode i, so update u is its episode i + 1 + u."""
    return SEED0 + (FIRST_WORKER + learner * ENVS + env) * PER_WORKER + env + 1 + u


def log_faults(S: dict, learner: int, updates: int = UPDATES) -> list:
    """v5b6_g1.md §4.3 rule 1: tbcheck.log_faults with the level check replaced by the family draw (cell, start level, share)."""
    from v5b2.freeway import environments as be, train_per_cav as tp
    import tbcheck
    need = list(tbcheck.BASE_TAGS) + [f"ep/e{e}/{k}" for e in range(ENVS) for k in (*tp.EP_KEYS, "delay_s", "q", "share", "cell")]
    need += [f"in/{k}/{x}" for k in be.INPUTS["priv"] for x in ("clip", "dead")]
    out = [f"missing tag {t}" for t in need if t not in S]
    for t, xs in S.items():
        if [s for s, _ in xs] != list(range(updates)):
            out.append(f"{t}: updates are not 0-{updates - 1} once each")
        if not all(np.isfinite(v) for _, v in xs):
            out.append(f"{t}: non-finite value")
    for e in range(ENVS):
        seeds = [expected_seed(learner, e, u) for u in range(updates)]
        fam = [be.family_draw(s, t7.Q_RANGE, SHARE_RANGE) for s in seeds]
        for tag, want, tol in (("seed", seeds, 0.0), ("cell", [s % len(CELLS) for s in seeds], 0.0), ("q", [f[0] for f in fam], 0.0),
                               ("share", [f[2] for f in fam], 1e-6)):
            got = [v for _, v in S.get(f"ep/e{e}/{tag}", [])]
            if len(got) != len(want) or any(abs(a - np.float32(b)) > tol for a, b in zip(got, want)):
                bad = next((u for u, (a, b) in enumerate(zip(got, want)) if abs(a - np.float32(b)) > tol), len(got))
                out.append(f"env {e}: {tag} differs from update {bad}")
    if "ppo/scale" in S and len({v for _, v in S["ppo/scale"]}) != 1:
        out.append("ppo/scale is not constant")
    return out


def profile_level(env, t: float) -> float:
    from v5b2.freeway import environments as be
    if not env.demand_ramp:
        return env.q
    prof = be.ramp_profile(env.demand_ramp, env.warm, env.t_end)
    return next((q for a, b, q in prof if a <= t < b), prof[-1][2])


def episode(job: tuple) -> dict:
    """One environment episode as training runs it, with random moves; records what §6's G-B2 smoke checks."""
    tag, kw, seed, act_seed = job
    from v5b2.freeway import environments as be, train_per_cav as tp, vehicles as fl
    env = be.make(**{**tp.ENV, "share": 0.5, **kw, "levels": kw.get("levels", LEVELS), "seeds": [seed], "run_dir": f"/tmp/g1pt_{tag}_{seed}"})
    rng = np.random.default_rng(act_seed)
    rec = {"tag": tag, "seed": seed, "ref_bad": 0, "sum_bad": 0, "terms": defaultdict(int), "q_err": 0.0, "steps": 0, "rewards": [], "due_dt": set()}
    orig = env._shared

    def shared(passed, vbar, n):
        g = orig(passed, vbar, n)
        tab = env.ref_share[min(env.ref_share, key=lambda k: abs(k - env.share))] if env.ref_share else env.ref
        lvl = min(tab, key=lambda k: abs(k - env.q))
        ref = env._ref()
        rec["ref_bad"] += int(env.ref is not tab or ref != tab[lvl] or not all(np.isfinite(ref)) or ref[2] <= 0)
        f, s, k = env.flow_ema / (env.q / 3600.0) - 1.0, vbar / fl.LIMIT - 1.0, -env.w_n * (n / ref[2] - 1.0)
        rec["sum_bad"] += int(abs(f + s + k - g) > 1e-9)
        for name, x in (("shared_flow", f), ("shared_speed", s), ("shared_n", k)):
            rec["terms"][name] += int(x != 0.0)
        return g

    env._shared = shared
    o, _ = env.reset()
    rec["cell_i"], rec["ramp_shares"], rec["fl_ramp_shares"] = env.cell_i, env.plant.get("ramp_shares"), fl.RAMP_SHARES
    rec["share"], rec["ramp"] = env.share, env.demand_ramp
    asked = {}
    while True:
        t0 = env.sim.t
        for v, d in zip(o[0], o[3]):
            if d:
                if v in asked:
                    rec["due_dt"].add(round(t0 - asked[v], 6))
                asked[v] = t0
        a = {v: int(rng.integers(3)) for v, d in zip(o[0], o[3]) if d}
        o, r, _, trunc, info = env.step(a)
        rec["q_err"] = max(rec["q_err"], abs(env.q - profile_level(env, t0)))
        rec["steps"] += 1
        if tag != "family":
            rec["rewards"].append(sorted((v, float(x)) for v, x in r.items()))
        for sp, near, q, ttc, ft, fh, hard, *_ in env.stats.values():
            for name, x in (("own", sp < fl.LIMIT), ("near", near < fl.LIMIT), ("own_flow", q > 0), ("ttc", ttc > 0), ("hard", hard > 0),
                            ("fol_ttc", ft > 0), ("fol_hard", fh > 0)):
                rec["terms"][name] += int(x)
        if trunc:
            break
    ep = info["ep"]
    env.close()
    rec["terms"]["moves"] = int(ep.get("changes", 0))
    rec["ep"] = {k: v for k, v in ep.items() if isinstance(v, (int, float))}
    rec["due_dt"] = sorted(rec["due_dt"])
    rec["terms"] = dict(rec["terms"])
    return rec


def smoke(out: Path, tables: dict, w: int) -> int:
    """§6 G-B2 in training mode (V294): every reward term present, decisions at events, every cell drawn, the reference found for
    every step, the level of each step equal to the profile's; on a constant level the reward with q_follow equals the stored one.
    Then the trainer itself for SMOKE_UPDATES updates: every cell in its logs, no dead input, gradient steps taken."""
    out.mkdir(parents=True, exist_ok=True)
    kw = env_kw(tables)
    const = {k: v for k, v in kw.items() if k != "family"} | {"share": 0.375, "levels": (5000.0,), "ramp": (5000.0, 5000.0),
                                                              "plant": {**kw["plant"], "ramp_shares": kw["family"]["cells"][0]["ramp_shares"],
                                                                        "ref_share": kw["family"]["cells"][0]["ref_share"]}}
    jobs = [("family", kw, s, 1) for s in SMOKE_SEEDS] + [("q_follow", const, SMOKE_SEEDS[0], 2), ("stored", const | {"q_follow": False}, SMOKE_SEEDS[0], 2)]
    with mp.get_context("spawn").Pool(min(w, len(jobs))) as p:
        eps = p.map(episode, jobs)
    fam = [e for e in eps if e["tag"] == "family"]
    qf, st = (next(e for e in eps if e["tag"] == t) for t in ("q_follow", "stored"))
    cells = sorted(e["cell_i"] for e in fam)
    terms = {k: sum(e["terms"].get(k, 0) for e in fam) for k in ("shared_flow", "shared_speed", "shared_n", "own", "near", "own_flow", "ttc", "hard",
                                                                 "fol_ttc", "fol_hard", "moves")}
    dts = sorted({x for e in fam for x in e["due_dt"]})
    clock = s01.EVENT_CLOCK
    v = {"cells": cells, "cell_shares_ok": all(e["ramp_shares"] == kw["family"]["cells"][e["cell_i"]]["ramp_shares"]
                                                and list(e["fl_ramp_shares"]) == e["ramp_shares"] for e in fam),
         "shares_in_range": all(SHARE_RANGE[0] <= e["share"] <= SHARE_RANGE[1] for e in fam),
         "ref_bad": sum(e["ref_bad"] for e in eps), "sum_bad": sum(e["sum_bad"] for e in eps), "q_err": max(e["q_err"] for e in eps),
         "terms": terms, "due_dt": {"n": len(dts), "min": dts[0] if dts else None, "max": dts[-1] if dts else None},
         "constant_level_equal": qf["rewards"] == st["rewards"] and qf["ep"] == st["ep"]}
    v["env_pass"] = bool(cells == list(range(len(CELLS))) and v["cell_shares_ok"] and v["shares_in_range"] and not v["ref_bad"] and not v["sum_bad"]
                         and v["q_err"] == 0.0 and all(terms.values()) and len(dts) > 1 and dts[0] >= clock["min_s"] - 1e-9
                         and dts[-1] <= clock["max_s"] + s01.CLOCK_STEP + 1e-9 and v["constant_level_equal"])
    sys.path.insert(0, str(ROOT / "analysis" / "t1107"))
    import tbcheck
    train(out / "train", 0, tables, SMOKE_UPDATES, {"seeds": SMOKE_SEEDS})
    S = tbcheck.read(out / "train" / "tb" / "C0")
    seen = sorted({int(x) for e in range(ENVS) for _, x in S.get(f"ep/e{e}/cell", [])})
    dead = sorted({t.split("/")[1] for t, xs in S.items() if t.startswith("in/") and t.endswith("/dead") and all(x > 0.5 for _, x in xs)})
    steps = [x for _, x in S.get("ppo/minibatches", [])]
    finite = all(np.isfinite(x) for xs in S.values() for _, x in xs)
    v["train"] = {"cells_logged": seen, "dead_every_update": dead, "minibatches": steps, "finite": finite,
                  "clip_max": {t.split("/")[1]: max(x for _, x in xs) for t, xs in S.items() if t.startswith("in/") and t.endswith("/clip")}}
    v["train_pass"] = bool(seen == cells and not dead and steps and min(steps) > 0 and finite)
    v["pass"] = v["env_pass"] and v["train_pass"]
    (out / "pt_smoke.json").write_text(json.dumps(v, indent=1, default=list))
    print(f"P-T smoke {'PASS' if v['pass'] else 'FAIL'}: cells {cells}, ref_bad {v['ref_bad']}, q_err {v['q_err']}, terms {terms}, due {v['due_dt']}, "
          f"constant {v['constant_level_equal']}, train {v['train_pass']} (cells {seen}, dead {dead}, minibatches {steps})", flush=True)
    return 0 if v["pass"] else 1


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "tables":
        rows = [json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines()]
        Path(sys.argv[3]).write_text(json.dumps(ref_tables(rows), indent=1))
    elif mode == "train":
        train(Path(sys.argv[2]), int(sys.argv[3]), json.loads(Path(sys.argv[4]).read_text()))
    elif mode == "smoke":
        sys.exit(smoke(Path(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text()), int(sys.argv[4])))
    else:
        sys.exit(__doc__)
