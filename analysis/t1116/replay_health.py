"""T1116: replay of 300 stored benchmark runs with the run's health in the row (audit 2026-11-26, finding F2; decisions V722, V723).
The pick is fixed: the nominal scenario of the 20 lowest benchmark seeds (7,526,000-019), under all 15 arms. Their stored rows come
from slices 0-19, so from all seven machines of the benchmark. Each job is its stored row's own name, cfg, q and seed: no seed is
drawn and no configuration is rebuilt. A policy arm's file is the path in its cfg (`ctrl.pt`) and must have the SHA-256 pinned in
study.PINNED; the selector's model is `ctrl.mpcf.model` and must have the cfg's own `model_sha256`.
A fresh row must equal its stored row on every key, value by value, with the key order free; `health` is the one field a fresh row
may add, and it is reported apart. The exit status is 0 only if all 300 rows repeat exactly and none carries a fatal health code.
usage:
  replay_health.py pick OUT [--stored ROWS]: on the laptop, writes OUT/stored_300.jsonl, the rows to ship
  replay_health.py run OUT --workers W [--stored ROWS]: on the rented machine, runs what OUT/fresh.jsonl lacks, then compares
  replay_health.py compare OUT [--stored ROWS]: compares OUT/fresh.jsonl again
ROWS is a folder of b_*.jsonl files or one .jsonl file; the default is the read-only copy of the benchmark."""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from study import PINNED, SEEDS_BENCH, SLICES, bench_arms, s8

STORED = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6/eval_all")
SCENARIOS = 20
SEED0 = SEEDS_BENCH[0]
# slice -> machine and its CPU model. Rented machines: baseline_v6/machines/*/fetched/machine/status.txt. The laptop: slices from
# baseline_v6/laptop/status.txt, which names no CPU; the model string is its /proc/cpuinfo (baseline_v6/protocols/t1116_bench.md names the i9-13980HX).
MACHINES = {
    "b0": ("AMD EPYC 7K62 48-Core Processor", (16, 17, 18)),
    "b1": ("AMD EPYC 7B13 64-Core Processor", (5, 8, 9, 10)),
    "b2": ("AMD EPYC 7702 64-Core Processor", (0, 1, 2, 3)),
    "b3": ("AMD EPYC 7B13 64-Core Processor", (12, 13, 14, 15)),
    "b4": ("AMD EPYC 7R13 48-Core Processor", (7, 11, 19, 20, 21)),
    "b5": ("AMD EPYC 7K62 48-Core Processor", (6, 22, 23, 24)),
    "laptop": ("13th Gen Intel(R) Core(TM) i9-13980HX", (4, 25, 26, 27)),
}
MADE_ON = {k: (m, cpu) for m, (cpu, ks) in MACHINES.items() for k in ks}


def parts(name: str) -> tuple:
    cond, seed, arm = name.split("|")
    return cond, int(seed), arm


def load(src: Path) -> list:
    """The nominal rows of a rows folder or file."""
    files = sorted(src.glob("b_*.jsonl")) if src.is_dir() else [src]
    if not files or not all(f.is_file() for f in files):
        raise SystemExit(f"no stored rows at {src}")
    return [json.loads(x) for f in files for x in f.read_text().splitlines() if '"nominal|' in x]


def pick(rows: list) -> list:
    """The 300 rows: the 20 lowest seeds that have a nominal row, each under every arm once, by seed and then in the benchmark's arm order."""
    arms = bench_arms()
    by = {}
    for r in rows:
        cond, seed, arm = parts(r["name"])
        if cond != "nominal":
            continue
        if (seed, arm) in by:
            raise ValueError(f"two stored rows named {r['name']}")
        by[(seed, arm)] = r
    seeds = sorted({s for s, _ in by})[:SCENARIOS]
    missing = [f"nominal|{s}|{a}" for s in seeds for a in arms if (s, a) not in by]
    if len(seeds) < SCENARIOS or missing:
        raise ValueError(f"{len(seeds)} seeds with a nominal row, {SCENARIOS} needed; rows missing: {missing[:5]}")
    out = [by[(s, a)] for s in seeds for a in arms]
    bad = [r["name"] for r in out if r["seed"] != parts(r["name"])[1] or not isinstance(r.get("cfg"), dict)]
    if bad:
        raise ValueError(f"stored rows whose seed or cfg does not fit their name: {bad[:5]}")
    return out


def job(r: dict, rd: str) -> tuple:
    return (r["name"], json.loads(json.dumps(r["cfg"])), r["q"], r["seed"], rd)


def model_files(rows: list) -> dict:
    """Every model file the picked rows name, with the SHA-256 it must have."""
    out = {}
    for r in rows:
        ctrl = r["cfg"].get("ctrl", {})
        if "pt" in ctrl:
            rel = str(Path(ctrl["pt"]).relative_to(s8.RUNS))
            if rel not in PINNED:
                raise ValueError(f"{r['name']}: {ctrl['pt']} is not a pinned policy")
            out[ctrl["pt"]] = PINNED[rel]
        if "mpcf" in ctrl:
            out[ctrl["mpcf"]["model"]] = ctrl["mpcf"]["model_sha256"]
    return out


def models_bad(files: dict) -> list:
    bad = []
    for f, want in sorted(files.items()):
        got = hashlib.sha256(Path(f).read_bytes()).hexdigest() if Path(f).exists() else None
        if got != want:
            bad.append(f)
            print(f"FAIL {f}: here {got}, expected {want}", flush=True)
    print(f"{len(files)} model files; " + ("ALL PASS" if not bad else f"{len(bad)} FAILED"), flush=True)
    return bad


def first_diff(new, old, path: str = ""):
    """None if equal in type and value at every leaf, else (path, stored, fresh) of the first leaf that differs."""
    if isinstance(old, dict) and isinstance(new, dict):
        for k in sorted(set(old) | set(new)):
            if k not in old or k not in new:
                return (f"{path}.{k}", old.get(k, "<absent>"), new.get(k, "<absent>"))
            if d := first_diff(new[k], old[k], f"{path}.{k}"):
                return d
        return None
    if isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            return (f"{path}.len", len(old), len(new))
        for i, (a, b) in enumerate(zip(old, new)):
            if d := first_diff(b, a, f"{path}[{i}]"):
                return d
        return None
    return None if type(old) is type(new) and repr(old) == repr(new) else (path, old, new)


def differences(new: dict, old: dict) -> list:
    """(key or path, stored, fresh) for every key of either row whose value differs; `health` in the fresh row alone is no difference."""
    new = json.loads(json.dumps(new))
    out = []
    for k in list(old) + [k for k in new if k not in old and k != "health"]:
        if k not in new:
            out.append((k, old[k], "<absent>"))
        elif k not in old:
            out.append((k, "<absent>", new[k]))
        elif d := first_diff(new[k], old[k], k):
            out.append(d)
    return out


def short(x) -> str:
    s = json.dumps(x)
    return s if len(s) <= 80 else s[:77] + "..."


def this_cpu() -> str:
    try:
        return next(x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name"))
    except (OSError, StopIteration):
        return "unknown"


def compare(picked: list, fresh: dict, cpu: str = "") -> dict:
    """Prints the reading and returns it; res["ok"] is the verdict."""
    res = {"picked": len(picked), "cpu": cpu, "fresh": 0, "missing": [], "exact": 0, "differing": {}, "no_health": [], "fatal": {}, "codes": Counter(),
           "sumo_errors": 0, "stuck_max": 0, "time_to_teleport": Counter(), "identity_not_zero": []}
    for old in picked:
        n = old["name"]
        new = fresh.get(n)
        if new is None:
            res["missing"].append(n)
            continue
        res["fresh"] += 1
        d = differences(new, old)
        if d:
            res["differing"][n] = [[k, a, b] for k, a, b in d]
        res["exact"] += not d
        h = new.get("health")
        if not isinstance(h, dict):
            res["no_health"].append(n)
            continue
        if h["fatal"]:
            res["fatal"][n] = {"codes": h["fatal"], "first_fail": h["first_fail"], "log": h.get("log")}
        res["codes"].update(list(h["codes"]))
        res["sumo_errors"] += h["sumo_errors"]
        res["stuck_max"] = max(res["stuck_max"], h["stuck_max"])
        res["time_to_teleport"][str(h["time_to_teleport"])] += 1
        ids = h["identities_end"]
        if ids["I1"] != 0 or (ids["I2_plain"] != 0 and ids["I2_minus_teleporting"] != 0):
            res["identity_not_zero"].append(n)
    res["codes"], res["time_to_teleport"] = dict(sorted(res["codes"].items())), dict(res["time_to_teleport"])
    res["ok"] = res["fresh"] == res["exact"] == len(picked) and not res["no_health"] and not res["fatal"]
    print(f"replay on {cpu or 'an unnamed CPU'}: {res['fresh']} fresh rows of {len(picked)} picked; no fresh row for {len(res['missing'])} {res['missing'][:5]}")
    print(f"rows that repeat exactly (every stored key, type and value; no key added but health): {res['exact']} of {res['fresh']}")
    for n, d in res["differing"].items():
        _, seed, arm = parts(n)
        m, mcpu = MADE_ON.get((seed - SEED0) % SLICES, ("?", "?"))
        print(f"DIFFERS {n} ({'policy' if 'pt' in fresh[n]['cfg'].get('ctrl', {}) else 'no policy'}; stored on {m}, {mcpu}): {len(d)} keys")
        for k, a, b in d:
            print(f"  {k}: stored {short(a)}, fresh {short(b)}")
    with_h = res["fresh"] - len(res["no_health"])
    print(f"health (listed apart, not compared): {with_h} of {res['fresh']} fresh rows carry it; rows with a fatal code: {len(res['fatal'])}")
    for n, x in res["fatal"].items():
        print(f"FATAL {n}: {x['codes']}; first failure of each {x['first_fail']}; SUMO log {x['log']}")
    print(f"health codes, rows per code: {res['codes']}; SUMO errors {res['sumo_errors']}; most stuck vehicles at a checkpoint {res['stuck_max']}; "
          f"time-to-teleport {res['time_to_teleport']}; rows with an end identity not 0: {len(res['identity_not_zero'])}")
    print("ALL PASS" if res["ok"] else "FAILED", flush=True)
    return res


def read_fresh(out: Path) -> dict:
    f = out / "fresh.jsonl"
    return {r["name"]: r for r in map(json.loads, f.read_text().splitlines())} if f.exists() else {}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("pick", "run", "compare"))
    ap.add_argument("out", type=Path)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--stored", type=Path, default=STORED)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    picked = pick(load(a.stored))
    if a.mode == "pick":
        f = a.out / "stored_300.jsonl"
        f.write_text("".join(json.dumps(r) + "\n" for r in picked))
        seeds = sorted({r["seed"] for r in picked})
        print(f"{len(picked)} stored rows: seeds {seeds[0]}-{seeds[-1]}, arms {bench_arms()}")
        print("stored on: " + ", ".join(f"{s} {MADE_ON[(s - SEED0) % SLICES][0]}" for s in seeds))
        print(f"{f} SHA-256 {hashlib.sha256(f.read_bytes()).hexdigest()}")
        return 1 if models_bad(model_files(picked)) else 0
    if a.mode == "run":
        if not a.workers or a.workers < 1:
            raise SystemExit("run needs --workers W")
        if models_bad(model_files(picked)):
            return 1
        from evaluate_slice import done_names, run
        f = a.out / "fresh.jsonl"
        done = done_names(f)
        todo = [job(r, str(a.out / "rd")) for r in picked if r["name"] not in done]
        print(f"{len(picked)} picked, {len(todo)} runs to do, {a.workers} workers", flush=True)
        (a.out / "cpu.txt").write_text(this_cpu() + "\n")
        failed = run(todo, f, a.workers)
        print(f"runs that raised: {len(failed)} {[j[0] for j in failed][:5]}", flush=True)
    cpu = a.out / "cpu.txt"
    res = compare(picked, read_fresh(a.out), cpu.read_text().strip() if cpu.exists() else "")
    (a.out / "replay_health.json").write_text(json.dumps(res, indent=1))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
