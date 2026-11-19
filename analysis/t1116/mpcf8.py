"""T1116: MPC-F re-fitted for the benchmark (protocol t1116_mpc.md, fixed before data). The method is planb/mpcf.py's: data by held
actions, the same model and fit, the same gate. New: the actions (study.ACTIONS) and the scenarios (T1108's draws on fresh seeds).
usage: mpcf8.py smoke OUT | all OUT WORKERS"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from study import ACTIONS, NEW_MPC, SEEDS_FIT, SEEDS_GATE, actions, data_jobs, fixed_jobs, gate_jobs, mpc_cfg, scenario
from v5b2.freeway.supervisory import W_CF

# split and fit are planb/mpcf.py's, word for word (a test compares them): that module cannot be imported without files outside the repository
SPLIT_SEED, N_TEST, N_STOP = 20261108, 8, 4
EPOCHS, PATIENCE, BATCH, LR, WD = 400, 30, 256, 1e-3, 1e-5
MIN_SAMPLES = 3     # a 1,500-s run holds at least 3 full 300-s actions after any start offset


def split(seed_list: list) -> tuple:
    rng = np.random.default_rng(SPLIT_SEED)
    p = [int(x) for x in rng.permutation(seed_list)]
    return set(p[:N_TEST]), set(p[N_TEST:N_TEST + N_STOP]), [s for s in seed_list if s in set(p[N_TEST + N_STOP:])]


def fit(samples: list, n_act: int, train_seeds: list, stop_seeds: set, test_seeds: set) -> dict:
    import torch
    from v5b2.freeway.supervisory import Net, onehot_features
    torch.manual_seed(SPLIT_SEED)
    torch.set_num_threads(1)
    X = np.stack([onehot_features(np.asarray(x["x"], np.float32), x["a"], n_act) for x in samples]).astype(np.float32)
    Y = np.array([x["y"] for x in samples], np.float32)
    sd_of = np.array([x["seed"] for x in samples])
    tr, st, te = np.isin(sd_of, train_seeds), np.isin(sd_of, list(stop_seeds)), np.isin(sd_of, list(test_seeds))
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
    ymu, ysd = float(Y[tr].mean()), float(Y[tr].std() + 1e-6)
    Xt, Yt = torch.from_numpy((X - mu) / sd), torch.from_numpy((Y - ymu) / ysd).reshape(-1, 1)
    net = Net(X.shape[1]).m
    opt = torch.optim.Adam(net.parameters(), lr=LR, weight_decay=WD)
    rng = np.random.default_rng(SPLIT_SEED)
    idx_tr, idx_st, idx_te = (np.nonzero(m)[0] for m in (tr, st, te))
    best, best_state, bad, ep = np.inf, None, 0, 0
    for ep in range(EPOCHS):
        net.train()
        perm = rng.permutation(idx_tr)
        for i in range(0, len(perm), BATCH):
            b = perm[i:i + BATCH]
            opt.zero_grad()
            torch.nn.functional.mse_loss(net(Xt[b]), Yt[b]).backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            vl = float(torch.nn.functional.mse_loss(net(Xt[idx_st]), Yt[idx_st]))
        if vl < best - 1e-5:
            best, best_state, bad = vl, {k: v.clone() for k, v in net.state_dict().items()}, 0
        else:
            bad += 1
            if bad >= PATIENCE:
                break
    net.load_state_dict(best_state)
    with torch.no_grad():
        pv = net(Xt[idx_te]).numpy().reshape(-1) * ysd + ymu
    yv = Y[idx_te]
    mse = float(np.mean((pv - yv) ** 2))
    return {"state": net.state_dict(), "mu": mu, "sd": sd, "ymu": ymu, "ysd": ysd, "n_act": n_act,
            "report": {"n_train": int(tr.sum()), "n_stop": int(st.sum()), "n_test": int(te.sum()), "test_mse": mse,
                       "test_r2": 1.0 - mse / float(np.var(yv)) if len(yv) > 1 and np.var(yv) > 0 else None, "epochs": ep + 1}}


def execute(todo: list, f: Path, w: int) -> None:
    """Run the jobs not yet in f; a failed run is re-run once, a second failure stops the study."""
    from evaluate_slice import done_names, run
    f.parent.mkdir(parents=True, exist_ok=True)
    done = done_names(f)
    todo = [j for j in todo if j[0] not in done]
    failed = run(todo, f, w)
    if failed and run(failed, f, w):
        raise SystemExit(f"runs failed twice in {f.name}; start again to continue")


def rows(f: Path) -> dict:
    return {r["name"]: r for r in map(json.loads, f.read_text().splitlines())} if f.exists() else {}


def cost(row: dict) -> float:
    """MPC-F's cost over the run: delay vehicle-seconds + W_CF x close-following vehicle-seconds (planb pb.realised_cost)."""
    return row["delay_s"] + W_CF * row["ttc_net"]


def samples(R: dict) -> list:
    out = []
    for name, c, _, seed, _ in data_jobs(""):
        log = R[name]["ctrl_log"]
        if len(log) < MIN_SAMPLES:
            raise SystemExit(f"{name}: {len(log)} samples")
        out += [{"seed": seed, **x} for x in log]
    return out


def medians(R: dict, names: list, seeds) -> dict:
    return {n: float(np.median([cost(R[f"{scenario(s)['id']}|{n}"]) for s in seeds])) for n in names}


def smoke(out: Path) -> int:
    """One data run: the samples must carry the actions and the roadside state."""
    j = data_jobs(str(out / "rd"))[:1]
    execute(j, out / "data_runs.jsonl", 1)
    log = rows(out / "data_runs.jsonl")[j[0][0]]["ctrl_log"]
    ok = len(log) >= MIN_SAMPLES and all(0 <= x["a"] < len(ACTIONS) and len(x["x"]) == len(log[0]["x"]) > 0 and np.isfinite(x["y"]) for x in log)
    print(f"{j[0][0]}: {len(log)} samples, actions {[x['a'] for x in log]}, {len(log[0]['x']) if log else 0} inputs; " + ("ALL PASS" if ok else "FAILED"), flush=True)
    return 0 if ok else 1


def all_steps(out: Path, w: int) -> dict:
    """Fit once: a stored fit record and its model are reused (their SHA-256 checked), never refitted; gate rows are named by the
    model's SHA, so a resumed gate cannot mix models."""
    import torch
    out.mkdir(parents=True, exist_ok=True)
    rd = str(out / "rd")
    execute(data_jobs(rd), out / "data_runs.jsonl", w)
    smp = samples(rows(out / "data_runs.jsonl"))
    execute(fixed_jobs(SEEDS_FIT, rd), out / "fixed_runs.jsonl", w)
    fixed = medians(rows(out / "fixed_runs.jsonl"), list(ACTIONS), SEEDS_FIT)
    best_fixed = min(ACTIONS, key=lambda n: (fixed[n], n))
    model, fitf = out / "mpcf_model.pt", out / "fit.json"
    if fitf.exists():
        fr = json.loads(fitf.read_text())
        if not model.exists() or hashlib.sha256(model.read_bytes()).hexdigest() != fr["model_sha256"]:
            raise SystemExit(f"{model} differs from {fitf}; use a new folder")
    else:
        if model.exists():
            raise SystemExit(f"{model} has no fit record; use a new folder")
        test, stop, train = split(list(SEEDS_FIT))
        m_half = fit(smp, len(ACTIONS), sorted(train)[:len(train) // 2], stop, test)
        m_full = fit(smp, len(ACTIONS), train, stop, test)
        torch.save({k: v for k, v in m_full.items() if k != "report"}, model)
        fr = {"model_sha256": hashlib.sha256(model.read_bytes()).hexdigest(), "split": {"test": sorted(test), "stop": sorted(stop), "train": train},
              "fit_half": m_half["report"], "fit_full": m_full["report"]}
        fitf.write_text(json.dumps(fr, indent=1))
    sha = fr["model_sha256"]
    tag = f"mpcf_{sha[:12]}"
    execute(gate_jobs(str(model), sha, rd), out / "gate_runs.jsonl", w)
    G = rows(out / "gate_runs.jsonl")
    gate = medians(G, [tag] + list(ACTIONS), SEEDS_GATE)
    gate[NEW_MPC] = gate.pop(tag)
    picks = np.zeros(len(ACTIONS), int)     # how often each action was switched to, over the gate runs
    for s in SEEDS_GATE:
        log = G[f"{scenario(s)['id']}|{tag}"]["ctrl_log"]
        if not log:
            raise SystemExit(f"gate seed {s}: MPC-F made no pick")
        for _, a in log:
            picks[a] += 1
    res = {"actions": list(ACTIONS), "n_samples": len(smp), "samples_per_action": np.bincount([x["a"] for x in smp], minlength=len(ACTIONS)).tolist(),
           "fixed_on_fit_seeds": fixed, "best_fixed": best_fixed, "split": fr["split"], "fit_half": fr["fit_half"], "fit_full": fr["fit_full"],
           "model": str(model), "model_sha256": sha, "gate": gate, "gate_picks": dict(zip(ACTIONS, picks.tolist())),
           "gate_passed": bool(gate[NEW_MPC] <= gate[best_fixed])}
    (out / "mpcf.json").write_text(json.dumps(res, indent=1))
    arm = mpc_cfg({"model": str(model), "model_sha256": sha}, {"share": 0.375, "start": 0.0, "end": 0.0})
    (out / "arm.json").write_text(json.dumps({NEW_MPC: {k: v for k, v in arm.items() if k not in ("share", "ramp", "t1107")}}, indent=1))
    return res


if __name__ == "__main__":
    mode, out = sys.argv[1], Path(sys.argv[2])
    if mode == "smoke":
        sys.exit(smoke(out))
    elif mode == "all":
        r = all_steps(out, int(sys.argv[3]))
        print(f"fixed on fit seeds {r['fixed_on_fit_seeds']}; best {r['best_fixed']}\nfit {r['fit_half']} -> {r['fit_full']}\ngate {r['gate']}; picks {r['gate_picks']}")
        print("MPC-F2 gate", "passed" if r["gate_passed"] else "FAILED (disclosed failed build)", "model", r["model_sha256"][:12], flush=True)
    else:
        sys.exit(__doc__)
