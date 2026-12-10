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
ROWS is a folder of b_*.jsonl files or one .jsonl file; the default is the read-only copy of the benchmark.

Options for the run with the measurement pack and the step trace (pre-run note B1_benchmark_pack.md; decisions V765, V772, V774):
  --scenarios N   the N lowest seeds instead of 20; 500 picks every nominal seed. pick writes OUT/stored_<rows>.jsonl.
  --pack          run: every job's cfg gets measure = OUT/st and trace_over = true; OUT/pack.json records both, and
                  OUT/wall.jsonl the runs and seconds of each call; a row of fresh.jsonl whose side file is absent runs again,
                  and the last complete line of a name holds. compare: a fresh row may also add keys starting with m_,
                  over_trace, cfg.measure (the recorded folder) and cfg.trace_over (true); it must name a side file that loads from
                  OUT/st and carry its trace. replay_health.json then lists the scenarios left out of the readings.
                  In a folder named *_pack_only or *_trace_only, run switches that one instrument on alone, and compare
                  allows and requires that one's additions only.
  --first-look    with --pack: the first-look checks on the fresh rows present, the rate and the time of the further runs,
                  also written to OUT/first_look.json. The exit status is then the first look's verdict.
  --price USD     with --first-look: the machine's price per hour, for the cost of the further runs.
  --first300 DIR  report-only: the fresh rows' health against the health in DIR/fresh.jsonl, an earlier replay."""
import argparse
import hashlib
import json
import os
import sys
import time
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


def pick(rows: list, n: int = SCENARIOS) -> list:
    """The picked rows (300 for n = 20): the n lowest seeds that have a nominal row, each under every arm once, by seed and then in the benchmark's arm order."""
    arms = bench_arms()
    by = {}
    for r in rows:
        cond, seed, arm = parts(r["name"])
        if cond != "nominal":
            continue
        if (seed, arm) in by:
            raise ValueError(f"two stored rows named {r['name']}")
        by[(seed, arm)] = r
    seeds = sorted({s for s, _ in by})[:n]
    missing = [f"nominal|{s}|{a}" for s in seeds for a in arms if (s, a) not in by]
    if len(seeds) < n or missing:
        raise ValueError(f"{len(seeds)} seeds with a nominal row, {n} needed; rows missing: {missing[:5]}")
    out = [by[(s, a)] for s in seeds for a in arms]
    bad = [r["name"] for r in out if r["seed"] != parts(r["name"])[1] or not isinstance(r.get("cfg"), dict)]
    if bad:
        raise ValueError(f"stored rows whose seed or cfg does not fit their name: {bad[:5]}")
    return out


def instruments(out: Path, st: str) -> dict:
    """What --pack switches on in this folder: the pack with its side-file folder and the trace, or one of them alone in a folder
    named *_pack_only or *_trace_only."""
    return {"measure": None if out.name.endswith("_trace_only") else st, "trace_over": not out.name.endswith("_pack_only")}


def switches(pack: dict | None) -> dict:
    """The cfg keys a job of this run carries beside the stored ones, with their values."""
    if pack is None:
        return {}
    return ({"measure": pack["measure"]} if pack["measure"] is not None else {}) | ({"trace_over": True} if pack["trace_over"] else {})


def job(r: dict, rd: str, pack: dict | None = None) -> tuple:
    """The stored row's own job; with `pack` (see instruments) it also carries the instruments' switches."""
    c = json.loads(json.dumps(r["cfg"]))
    if pack is not None:
        if "measure" in c or "trace_over" in c:
            raise ValueError(f"{r['name']}: the stored cfg already holds measure or trace_over")
        c |= switches(pack)
    return (r["name"], c, r["q"], r["seed"], rd)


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


def pack_key(k: str, v, on: dict) -> bool:
    """A top-level key an instrument that is on may add: any m_ key for the pack, over_trace as a list of trace records for the trace."""
    from brake_classes import FIELDS
    return ("measure" in on and k.startswith("m_")) or ("trace_over" in on and k == "over_trace" and isinstance(v, list) and all(isinstance(r, list) and len(r) == len(FIELDS) for r in v))


def differences(new: dict, old: dict, pack: dict | None = None) -> list:
    """(key or path, stored, fresh) for every key of either row whose value differs; `health` and the wide braking counters
    (evaluate.WIDE_BRAKE, added after the benchmark) in the fresh row alone are no difference.
    With `pack` (see instruments) a fresh row may also add the keys of the instruments that are on, and its cfg must hold their
    switches: `measure` equal to the folder the tool set, `trace_over` true."""
    new = json.loads(json.dumps(new))
    out, on = [], switches(pack)
    if isinstance(new.get("cfg"), dict) and isinstance(old.get("cfg"), dict):
        for k, want in on.items():
            if k not in old["cfg"]:
                got = new["cfg"].pop(k, "<absent>")
                if type(got) is not type(want) or got != want:
                    out.append((f"cfg.{k}", f"<the tool set {json.dumps(want)}>", got))
    from v5b2.freeway.evaluate import WIDE_BRAKE
    fresh_only = {"health", *WIDE_BRAKE}
    for k in list(old) + [k for k in new if k not in old and k not in fresh_only and not pack_key(k, new[k], on)]:
        if k not in new:
            out.append((k, old[k], "<absent>"))
        elif k not in old:
            out.append((k, "<absent>", new[k]))
        elif d := first_diff(new[k], old[k], k):
            out.append(d)
    return out


def trace_absent(row: dict):
    """Why the row lacks its trace; None if over_trace is there, and not empty when alks_b451_step is above 0."""
    if "over_trace" not in row:
        return "no over_trace"
    if not row["over_trace"] and row.get("alks_b451_step", 0.0) > 0: # the counter is absent only if no automated car braked at 3 m/s² or more
        return f"over_trace is empty, alks_b451_step is {row['alks_b451_step']}"
    return None


def short(x) -> str:
    s = json.dumps(x)
    return s if len(s) <= 80 else s[:77] + "..."


def this_cpu() -> str:
    try:
        return next(x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name"))
    except (OSError, StopIteration):
        return "unknown"


LOOK = {"side file": "the side file loads", "brk": "the side file holds brk", "bind": "the side file binds to its row (the audit's rule)",
        "event seconds": "event seconds equal b3_step and alks_b3_step", "trace": "the row holds over_trace and every record is a trace record",
        "binding": "traced steps equal alks_b451_step", "whole seconds": "trace records at whole seconds equal alks_b451"}


def compare(picked: list, fresh, cpu: str = "", pack: dict | None = None) -> dict:
    """Prints the reading and returns it; res["ok"] is the verdict. `pack` holds what the run switched on (see instruments) and `st`,
    the folder to load side files from: those instruments' additions are then allowed and their presence rules apply. With
    `first_look` in it res["first_look"] holds the first-look checks."""
    res = {"picked": len(picked), "cpu": cpu, "fresh": 0, "missing": [], "exact": 0, "differing": {}, "no_health": [], "fatal": {}, "codes": Counter(),
           "sumo_errors": 0, "stuck_max": 0, "time_to_teleport": Counter(), "identity_not_zero": []}
    look = None
    if pack:
        import brake_classes as bc
        res |= {"pack": {k: pack[k] for k in ("measure", "trace_over")}, "pack_rows": 0, "side_files": 0, "no_pack": {}, "no_trace": {}}
        look = {"failed": {}, "limit_steps": {}} if pack.get("first_look") else None
    for old in picked:
        n = old["name"]
        new = fresh.get(n)
        if new is None:
            res["missing"].append(n)
            continue
        res["fresh"] += 1
        d = differences(new, old, pack)
        if d:
            res["differing"][n] = [[k, a, b] for k, a, b in d]
        res["exact"] += not d
        if pack:
            arrays = None
            if pack["measure"] is not None:
                res["pack_rows"] += "m_st_file" in new
                try:
                    arrays = bc.side(pack["st"], new)
                    res["side_files"] += 1
                except bc.SIDE_ERRORS as x:
                    res["no_pack"][n] = repr(x)[:200]
            if pack["trace_over"] and (why := trace_absent(new)):
                res["no_trace"][n] = why
            if look is not None:
                for check, why in bc.first_look(new, arrays).items():
                    look["failed"].setdefault(check, {})[n] = why
                _, seed, arm = parts(n)
                if bc.slowdown(seed) is not None:
                    try:
                        steps = bc.trace(new)["in_slowdown"] if "over_trace" in new else 0
                    except ValueError: # a bad trace is named by the trace check
                        steps = 0
                    look["limit_steps"].setdefault(str(seed), {})[arm] = steps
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
    if pack:
        res["ok"] = res["ok"] and not res["no_pack"] and not res["no_trace"]
        left = {}
        for n in (*res["missing"], *res["differing"], *res["no_pack"], *res["no_trace"]):
            names = left.setdefault(str(parts(n)[1]), [])
            if n not in names:
                names.append(n)
        res["left_out"] = dict(sorted(left.items()))
    if look is not None:
        none = sorted(s for s, x in look["limit_steps"].items() if not any(x.values()))
        look |= {"rows": res["fresh"], "slowdown_scenarios": len(look["limit_steps"]), "scenarios_without_limit_step": none,
                 "runs_without_limit_step": sorted(f"nominal|{s}|{a}" for s, x in look["limit_steps"].items() for a, k in x.items() if not k)}
        del look["limit_steps"]
        look["ok"] = bool(res["ok"] and not look["failed"] and not none)
        res["first_look"] = look
    print(f"replay on {cpu or 'an unnamed CPU'}: {res['fresh']} fresh rows of {len(picked)} picked; no fresh row for {len(res['missing'])} {res['missing'][:5]}")
    more = "".join(x for k, x in (("measure", ", m_* and cfg.measure"), ("trace_over", ", over_trace and cfg.trace_over")) if k in switches(pack))
    print(f"rows that repeat exactly (every stored key, type and value; no key added but health{more}): {res['exact']} of {res['fresh']}")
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
    if not pack:
        print("ALL PASS" if res["ok"] else "FAILED", flush=True)
        return res
    what = " and ".join(x for k, x in (("measure", "pack"), ("trace_over", "trace")) if k in switches(pack))
    if getattr(fresh, "cut", None) is not None:
        res["cut_last_line"] = fresh.cut
        print(f"the last line of fresh.jsonl does not parse and is no row: {fresh.cut or 'no name in it'}")
    if pack["measure"] is not None:
        print(f"pack: {res['pack_rows']} of {res['fresh']} fresh rows name a side file; {res['side_files']} side files load from {pack['st']}")
    if pack["trace_over"]:
        print(f"trace: {res['fresh'] - len(res['no_trace'])} of {res['fresh']} fresh rows carry it")
    for kind, x in (("NO PACK", res["no_pack"]), ("NO TRACE", res["no_trace"])):
        for n, why in x.items():
            print(f"{kind} {n}: {why}")
    print(f"scenarios left out of the readings (a row differs, is missing, or lacks its pack or trace): {len(res['left_out'])} {list(res['left_out'])[:20]}")
    if res["fresh"] and res["exact"] == res["fresh"]:
        print(f"{what} changed no stored value in these runs on this CPU model ({res['fresh']} runs; {cpu or 'an unnamed CPU'})")
    print(("ALL PASS" if res["ok"] else "FAILED") + f": the identity verdict only (stored values, health, {what} present); it judges no reading", flush=True)
    return res


def same_health(picked: list, fresh, first: Path) -> dict:
    """Report-only: the fresh rows' health against an earlier replay's, for the rows both hold."""
    old = read_fresh(first)
    both = [r["name"] for r in picked if r["name"] in old and r["name"] in fresh]
    diff = {}
    for n in both:
        if d := first_diff(fresh[n].get("health"), old[n].get("health"), "health"):
            diff[n] = list(d)
    print(f"health against the replay in {first} (report-only): equal in {len(both) - len(diff)} of the {len(both)} rows both hold")
    for n, (k, a, b) in list(diff.items())[:20]:
        print(f"  HEALTH DIFFERS {n} {k}: there {short(a)}, here {short(b)}")
    return {"dir": str(first), "rows": len(both), "equal": len(both) - len(diff), "differing": diff}


def rate(out: Path):
    """(runs, seconds) over the `run --pack` calls recorded in this folder; None if none is."""
    f = out / "wall.jsonl"
    calls = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    runs, sec = sum(c["runs"] for c in calls), sum(c["seconds"] for c in calls)
    return (runs, sec) if runs and sec > 0 else None


def first_look_end(res: dict, out: Path, stored_rows: int, price) -> None:
    """Prints the first look and its verdict, with the rate and the time and cost of the stored rows that have no fresh row yet."""
    look = res["first_look"]
    print(f"first look over the {look['rows']} fresh rows of {res['picked']} picked:")
    for check, what in LOOK.items():
        bad = look["failed"].get(check, {})
        print(f"  {what}: {len(bad)} rows fail" + "".join(f"\n    {n}: {why}" for n, why in list(bad.items())[:3]))
    print(f"  a step at -4.51 in the slowdown's taper or hold, under at least one arm: {look['slowdown_scenarios'] - len(look['scenarios_without_limit_step'])} of {look['slowdown_scenarios']} "
          f"scenarios with a slowdown; without one {look['scenarios_without_limit_step']}; runs without one (not part of the verdict): {len(look['runs_without_limit_step'])}")
    further, r = stored_rows - res["fresh"], rate(out)
    if r is None:
        print(f"rate: no run time is recorded in {out / 'wall.jsonl'}; further runs {further}")
        look["rate"] = None
    else:
        per_h = r[0] / r[1] * 3600.0
        hours = further / per_h
        look["rate"] = {"runs": r[0], "seconds": r[1], "runs_per_hour": per_h, "further_runs": further, "hours": hours, "usd_per_hour": price, "usd": None if price is None else hours * price}
        print(f"rate with both instruments on: {per_h:.0f} runs per hour ({r[0]} runs in {r[1]:.0f} s, as run recorded); {further} further runs of the {stored_rows} stored: {hours:.2f} h; "
              + (f"at {price} USD per hour: {hours * price:.2f} USD" if price is not None else "no --price given, so no cost") + " (run time only: deploy, fetch and idle time are not in it)")
    print("FIRST LOOK PASS" if look["ok"] else "FIRST LOOK FAILED", flush=True)


def read_fresh(out: Path) -> dict:
    f = out / "fresh.jsonl"
    return {r["name"]: r for r in map(json.loads, f.read_text().splitlines())} if f.exists() else {}


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("pick", "run", "compare"))
    ap.add_argument("out", type=Path)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--stored", type=Path, default=STORED)
    ap.add_argument("--scenarios", type=int, default=SCENARIOS)
    ap.add_argument("--pack", action="store_true")
    ap.add_argument("--first-look", action="store_true")
    ap.add_argument("--price", type=float)
    ap.add_argument("--first300", type=Path)
    a = ap.parse_args(argv)
    if a.first_look and (not a.pack or a.mode == "pick"):
        raise SystemExit("--first-look needs run or compare with --pack")
    if a.price is not None and not a.first_look:
        raise SystemExit("--price needs --first-look")
    a.out.mkdir(parents=True, exist_ok=True)
    rows = load(a.stored)
    picked = pick(rows, a.scenarios)
    if a.mode == "pick":
        f = a.out / f"stored_{len(picked)}.jsonl"
        f.write_text("".join(json.dumps(r) + "\n" for r in picked))
        seeds = sorted({r["seed"] for r in picked})
        print(f"{len(picked)} stored rows: seeds {seeds[0]}-{seeds[-1]}, arms {bench_arms()}")
        if len(seeds) <= SCENARIOS:
            print("stored on: " + ", ".join(f"{s} {MADE_ON[(s - SEED0) % SLICES][0]}" for s in seeds))
        else:
            print(f"stored on, scenarios per machine: {dict(sorted(Counter(MADE_ON[(s - SEED0) % SLICES][0] for s in seeds).items()))}")
        print(f"{f} SHA-256 {hashlib.sha256(f.read_bytes()).hexdigest()}")
        return 1 if models_bad(model_files(picked)) else 0
    if a.mode == "run":
        if not a.workers or a.workers < 1:
            raise SystemExit("run needs --workers W")
        if models_bad(model_files(picked)):
            return 1
        from evaluate_slice import done_names, run
        f, pj, on = a.out / "fresh.jsonl", a.out / "pack.json", None
        if a.pack:
            on = instruments(a.out, os.path.abspath(a.out / "st"))
            if a.first_look and len(switches(on)) < 2:
                raise SystemExit("--first-look needs both instruments; this folder's name switches one on")
            if pj.exists() and json.loads(pj.read_text()) != on:
                raise SystemExit(f"{pj} records other instruments or another side-file folder than {on}")
            pj.write_text(json.dumps(on) + "\n")
        elif pj.exists():
            raise SystemExit(f"{pj} exists: this folder's runs were started with --pack")
        done = done_names(f)
        if on and on["measure"] is not None and done:
            import brake_classes as bc
            old = bc.Fresh(f)
            gone = sorted(n for n in done if not (a.out / "st" / Path(str(old[n].get("m_st_file", ""))).name).is_file())
            done -= set(gone) # the new row is a later line of the same name, and the last complete line of a name holds
            if gone:
                print(f"{len(gone)} rows of fresh.jsonl have no side file in {a.out / 'st'} and run again: {gone[:5]}", flush=True)
        todo = [job(r, str(a.out / "rd"), on) for r in picked if r["name"] not in done]
        print(f"{len(picked)} picked, {len(todo)} runs to do, {a.workers} workers", flush=True)
        (a.out / "cpu.txt").write_text(this_cpu() + "\n")
        t0 = time.monotonic()
        failed = run(todo, f, a.workers)
        if a.pack and len(todo) > len(failed):
            with (a.out / "wall.jsonl").open("a") as h:
                h.write(json.dumps({"runs": len(todo) - len(failed), "seconds": time.monotonic() - t0, "workers": a.workers}) + "\n")
        print(f"runs that raised: {len(failed)} {[j[0] for j in failed][:5]}", flush=True)
    cpu = a.out / "cpu.txt"
    pack, fresh = None, None
    if a.pack:
        import brake_classes as bc
        pj = a.out / "pack.json"
        if not pj.exists():
            raise SystemExit(f"no {pj}: this folder was not made by run --pack")
        pack = json.loads(pj.read_text()) | {"st": a.out / "st", "first_look": a.first_look}
        if a.first_look and len(switches(pack)) < 2:
            raise SystemExit("--first-look needs both instruments; this folder's runs have one")
        fresh = bc.Fresh(a.out / "fresh.jsonl")
    else:
        fresh = read_fresh(a.out)
    res = compare(picked, fresh, cpu.read_text().strip() if cpu.exists() else "", pack)
    if a.pack:
        res["fresh_sha256"] = bc.sha(a.out / "fresh.jsonl") if (a.out / "fresh.jsonl").exists() else None # the reader checks its rows are the compared ones
    if a.first300:
        res["first300"] = same_health(picked, fresh, a.first300)
    if a.first_look:
        first_look_end(res, a.out, len(rows), a.price)
        keep = {k: res[k] for k in ("picked", "cpu", "fresh", "exact", "ok", "pack", "left_out", "fresh_sha256")}
        (a.out / "first_look.json").write_text(json.dumps(keep | {"first_look": res["first_look"]}, indent=1)) # a later compare rewrites replay_health.json
    (a.out / "replay_health.json").write_text(json.dumps(res, indent=1))
    return 0 if res["ok"] and (not a.first_look or res["first_look"]["ok"]) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
