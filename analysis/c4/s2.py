"""Plant c4, v5b5 stage 2 (protocol docs/local/research/protocols/v5b5_s2.md): cells, arms and the jobs of O1, O1-L, the
references and block R (§5), the smoke with the queue identity (B1, B5) and the old-plant identity (B6). The search is search2.py.
usage: s2.py counts | b6rows | smoke OUT W | main OUT W | picks OUT W SEARCH_OUT MAIN_OUT"""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import s01     # noqa: E402

s16, s8 = s01.s16, s01.s16.s8
SEEDS_T = range(7_528_100, 7_528_140)
SEEDS_K = range(7_528_140, 7_528_180)
SEEDS_S = range(7_528_200, 7_528_840)
SEEDS_K2 = range(7_529_160, 7_529_320)
SEEDS_R = range(7_529_400, 7_529_420)
SEEDS_SMOKE = range(7_528_920, 7_528_930)
SMOKE_SEED = 7_528_925     # the first smoke seed whose run draws a slowdown
HIGH = 20     # stage 0's high ramp level (V869)
RATE = s01.RATE_NEW
TUNE = [s01.cell("R295", a, b, RATE) for a, b in ((5, 20), (10, 5), (10, 10), (10, 20), (20, 5), (20, 10), (20, 20), (15, 15))]
OLD_RATE = s01.cell("R295", 15, 15, s01.RATE_OLD)
ROOM = TUNE + [OLD_RATE]     # the 9 R295 cells with room (V870)
FLAGGED = {"R295-05-20-t05", "R295-10-10-t05", "R295-20-10-t05"}     # floor-dependent (V871)
R445 = s01.retest_cell()     # kept by its re-test (V876)
STORED = tuple(sorted(s8.ARMS["rules"]))     # the 27 arms of best_rules_v1.md
MPC2 = "MPC-F2"
O1 = (*STORED, MPC2, "na")
REFS = ("nc", "na", "p333", "p222")     # B2's S2: no control, no automated cars, f08, f10
ALIAS = {"p333": "f08", "p222": "f10", "lr400_16_1": "LA", "3ex1": "ZR1", "3ex2": "ZR2", MPC2: "PRS"}
GRID_L = [(r, th, lev) for r in (400, 1000) for th in (10, 13, 16, 19) for lev in (1, 2)]
LEVELS_R = (4500.0, 4750.0, 5000.0, 5250.0, 5500.0, 5750.0, 6000.0)     # T1107's stage R levels
SHARES_R = (0.25, 0.375, 0.5)
B6_ARMS = tuple(a for a in O1 if a not in ("nc", "lr400_16_1", "3ex1", "3ex2", "na"))     # stage 0's C1 covered those four
B6_ROWS = HERE / "data" / "b6_rows.json"
QUEUE = "m_main_pending_min"


def lname(r: int, th: int, lev: int) -> str:
    return f"L{r}_{th}_{lev}"


def stored_cfg(arm: str, x: dict | None, perturb: dict | None = s8.TRAINING_SLOWDOWNS) -> dict:
    """The arm's stored configuration on scenario x (None: a constant level, block R). O1-L's grid rules are LA's with its
    local_rule replaced, keys in the stored order."""
    share, ramp = (x["share"], (x["start"], x["end"])) if x else (0.5, None)
    if arm == MPC2:
        return s16.mpc_cfg(s16.mpc_spec(), x)
    if arm.startswith("L"):
        r, th, lev = (int(v) for v in arm[1:].split("_"))
        c = s8.arm_cfg("lr400_16_1", share, ramp, perturb)
        c["ctrl"]["local_rule"] = {"level": lev, "r": r, "th": th}
        return c
    c = s8.arm_cfg("nc" if arm == "na" else arm, share, ramp, perturb)
    if arm == "na":
        c["share"] = 0.0
    return c


def refused(c: dict) -> bool:
    from v5b2.freeway import evaluate as ev
    try:
        ev.geometry_guard(c, c.get("ctrl", {}).get("env", {}))
    except ValueError:
        return True
    return False


def to_c4(c: dict, ce: dict) -> dict:
    """Plant c4 in cell ce, as s01.c4_cfg; on R445, x_remap exactly where the run guard refuses the arm without it (§3)."""
    c = copy.deepcopy(c)
    env = c.get("ctrl", {}).get("env", {})
    if "perturb" in env:
        env["perturb"] = {**env["perturb"], "geometry": "built"}
    c |= {"tau_rise": ce["rate"], "ramp_shares": [ce["ramp"][0] / 100.0, ce["ramp"][1] / 100.0], "x_built": True}
    L = s01.ROADS[ce["road"]]
    if L != 300.0:
        c |= {"accel_len": L, "accel2_len": L}
        if refused(c):
            c["x_remap"] = True
    return c


def cfg(arm: str, ce: dict, x: dict) -> dict:
    return to_c4(stored_cfg(arm, x), ce) | {"main_queue": True}


def job(name: str, c: dict, q: float, seed: int, rd: str) -> tuple:
    return (name, c, q, seed, rd)


def cell_jobs(ce: dict, arms, seeds, rd: str) -> list:
    return [job(f"{ce['id']}|{s}|{a}", cfg(a, ce, x), x["start"], s, rd) for s in seeds for x in [s01.scenario(s)] for a in arms]


def other_cells() -> list:
    """Stage 1's 22 cells less the 9 R295 cells with room and R445-20-10: 12 cells of references only."""
    keep = {c["id"] for c in ROOM} | {R445["id"]}
    return [c for c in s01.cells(HIGH) if c["id"] not in keep]


def block_r(rd: str) -> list:
    """§5.4: no control at constant levels and fixed shares, no slowdowns, as T1107's stage R; 8 x 7 x 3 x 20 = 3,360 runs."""
    out = []
    for ce in TUNE:
        for share in SHARES_R:
            c = to_c4(stored_cfg("nc", None, perturb=None) | {"share": share}, ce) | {"main_queue": True}
            out += [job(f"R|{ce['id']}|{share}|{q:.0f}|{s}", c, q, s, rd) for q in LEVELS_R for s in SEEDS_R]
    return out


def main_jobs(rd: str) -> dict:
    """§5.1 without the parts that wait for the search: O1 in the 9 cells, O1-L's grid in the 8, references in the other 12,
    O1 in R445-20-10, block R."""
    return {"o1": [j for ce in ROOM for j in cell_jobs(ce, O1, SEEDS_T, rd)],
            "o1l": [j for ce in TUNE for j in cell_jobs(ce, [lname(*g) for g in GRID_L], SEEDS_T, rd)],
            "refs": [j for ce in other_cells() for j in cell_jobs(ce, REFS, SEEDS_T, rd)],
            "r445": cell_jobs(R445, O1, SEEDS_T, rd),
            "r": block_r(rd)}


def picks_jobs(o2_zones: list, o1l: str, rd: str) -> list:
    """§5.1's runs that wait for the search and O1-L's pick: O2, O2 on the event clock and O1-L's pick on the event clock in the
    9 cells, O1-L's pick in the rate-0.2 cell, and O1-L's pick and O2 in R445-20-10: 1,080 + 40 + 80 = 1,200 runs."""
    import search2
    out = []
    for ce in [*ROOM, R445]:
        for s in SEEDS_T:
            x = s01.scenario(s)
            o2 = search2.zone_cfg(o2_zones, ce, x)
            ol = cfg(o1l, ce, x)
            named = {"O2": o2}
            if ce is OLD_RATE or ce is R445:
                named["O1L"] = ol
            if ce is not R445:
                named |= {"O2~clock": s01.on_clock(o2), "O1L~clock": s01.on_clock(ol)}
            out += [job(f"{ce['id']}|{s}|{n}", c, x["start"], s, rd) for n, c in named.items()]
    return out


def first_seed(j: tuple) -> bool:
    """§5.1: seed 7,528,100 in every cell and arm before the rest; block R has its own first seed."""
    return j[3] in (SEEDS_T[0], SEEDS_R[0])


def b6_scenario() -> dict:
    """The T1108 scenario B6 reruns: the first of the committed table."""
    return s8.load_scenarios()[0]


def b6_jobs(rd: str) -> list:
    """B6: the 24 O1 arms outside C1 on the old plant, one run each; MPC-F2 on T1116's first benchmark seed (it has no T1108 row)."""
    x = b6_scenario()
    out = [(f"{x['id']}|{a}", s8.arm_cfg(a, x["share"], (x["start"], x["end"])), x["start"], x["seed"], rd) for a in B6_ARMS if a != MPC2]
    xb = s16.bench_scenario(s16.SEEDS_BENCH[0])
    return out + [(f"nominal|{xb['seed']}|{MPC2}", s16.bench_cfg(MPC2, xb), xb["start"], xb["seed"], rd)]


def smoke_jobs(rd: str) -> list:
    """B1: nc and p333 with and without the counter, and with the measurement pack; B5: every distinct arm in two R295 cells and
    R445-20-10, nc and p333 in every cell; all on the smoke seed with a slowdown."""
    s, x, ce = SMOKE_SEED, s01.scenario(SMOKE_SEED), TUNE[-1]
    out = []
    for a in ("nc", "p333"):
        c = to_c4(stored_cfg(a, x), ce)
        out += [job(f"B1|{ce['id']}|{s}|{a}{t}", c | e, x["start"], s, rd) for t, e in (("", {}), ("~q", {"main_queue": True}), ("~m", {"measure": True}))]
    arms = [*O1, *(lname(*g) for g in GRID_L)]
    for c5 in (TUNE[0], TUNE[6], R445):
        out += cell_jobs(c5, arms, [s], rd)
    for a in ("3E-D_TRUCK", "lr400_16_1"):     # the two families on the event clock, as O2 and O1-L's pick will run
        out.append(job(f"{TUNE[0]['id']}|{s}|{a}~clock", s01.on_clock(cfg(a, TUNE[0], x)), x["start"], s, rd))
    done = {TUNE[0]["id"], TUNE[6]["id"], R445["id"]}
    for c5 in s01.cells(HIGH):
        if c5["id"] not in done:
            out += cell_jobs(c5, ("nc", "p333"), [s], rd)
    return out


def b1_identity(rows: dict) -> dict:
    """The counter changes no other key, and it equals the measurement pack's count."""
    import checks01 as ck
    out = {}
    for a in ("nc", "p333"):
        base = f"B1|{TUNE[-1]['id']}|{SMOKE_SEED}|{a}"
        r0, rq, rm = rows.get(base), rows.get(base + "~q"), rows.get(base + "~m")
        if not (r0 and rq and rm):
            out[a] = {"pass": False, "note": "missing rows"}
            continue
        diff = ck.differing(r0, rq, skip=("name", "cfg", QUEUE))
        same = rq[QUEUE] == rm[QUEUE]
        out[a] = {"pass": not diff and same and QUEUE not in r0, "differ": diff, "equals_pack": same, "sum": sum(rq[QUEUE])}
    return out


def b6_identity(rows: dict) -> dict:
    import checks01 as ck
    stored = json.loads(B6_ROWS.read_text())["rows"]
    r = ck.c1(rows, stored)
    return {"pass": not r["missing"] and not r["differ"] and len(stored) == len(B6_ARMS), "note": r["note"]}


def extract_b6(t1108: Path, bench: Path) -> dict:
    """The stored rows B6 compares with, taken once on the laptop and shipped with the code."""
    want = {n for n, *_ in b6_jobs("")}
    rows = {}
    for f in sorted([*t1108.glob("eval/rules_*.jsonl"), *bench.glob("eval_all/b_*.jsonl")]):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            if r["name"] in want:
                rows[r["name"]] = r
    return {"source": f"{t1108} eval/rules_*.jsonl; {bench} eval_all (tag baseline-v6)", "rows": [rows[n] for n in sorted(rows)]}


def counts() -> dict:
    m = main_jobs("")
    return {**{k: len(v) for k, v in m.items()}, "main": sum(len(v) for v in m.values()), "smoke": len(smoke_jobs("")), "b6": len(b6_jobs(""))}


def smoke(out: Path, w: int) -> int:
    from v5b2.freeway import evaluate as ps
    if s01.pinned():
        print(f"FAIL policy files differ from the benchmark's: {s01.pinned()}", flush=True)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    f = out / "smoke.jsonl"
    res = {"smoke": s01.run_jobs(smoke_jobs(str(out / "rd")), f, w, ps.run_one, out / "runs_smoke.json"),
           "b6": s01.run_jobs(b6_jobs(str(out / "rd")), out / "b6.jsonl", w, ps.run_one, out / "runs_b6.json")}
    rows = {r["name"]: r for r in map(json.loads, f.read_text().splitlines())}
    b6 = {r["name"]: r for r in map(json.loads, (out / "b6.jsonl").read_text().splitlines())}
    carry = [n for n, c, *_ in smoke_jobs("") if n in rows and rows[n]["cfg"] != json.loads(json.dumps(c))]
    queue = [n for n, c, *_ in smoke_jobs("") if n in rows and c.get("main_queue") and QUEUE not in rows[n]]
    verdict = {"lost": res, "b1": b1_identity(rows), "b6": b6_identity(b6), "cfg_differs": carry, "queue_missing": queue}
    ok = (not res["smoke"]["lost"] and not res["b6"]["lost"] and all(v["pass"] for v in verdict["b1"].values()) and verdict["b6"]["pass"]
          and not carry and not queue)
    verdict["pass"] = ok
    (out / "smoke.json").write_text(json.dumps(verdict, indent=1))
    print(f"smoke {'PASS' if ok else 'FAIL'}: B1 {verdict['b1']}; B6 {verdict['b6']['note']}; cfg differs {carry}; queue missing {queue}", flush=True)
    return 0 if ok else 1


def main(out: Path, w: int) -> int:
    from v5b2.freeway import evaluate as ps
    if s01.pinned():
        print(f"FAIL policy files differ from the benchmark's: {s01.pinned()}", flush=True)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    jobs = [j for v in main_jobs(str(out / "rd")).values() for j in v]
    f, state = out / "s2.jsonl", out / "runs.json"
    res = s01.run_jobs([j for j in jobs if first_seed(j)], f, w, ps.run_one, state)
    if res["lost"]:
        (out / "drops.json").write_text(json.dumps({**res, "stopped": "first batch"}))
        print(f"stage 2 stops: the first batch lost {res['lost']}", flush=True)
        return 1
    res = s01.run_jobs(jobs, f, w, ps.run_one, state)
    drops = sorted({n.rsplit("|", 1)[0] for n in res["lost"]})
    (out / "drops.json").write_text(json.dumps({**res, "dropped_scenarios": drops}))
    print(f"stage 2 main: failed once {len(res['failed_once'])}, dropped scenarios {drops}", flush=True)
    return 0


def picks(out: Path, w: int, search_out: Path, main_out: Path) -> int:
    from v5b2.freeway import evaluate as ps
    o2 = json.loads((search_out / "pick.json").read_text())["params"]
    o1l = json.loads((main_out / "reading2.json").read_text())["o1l"]["pick"]
    out.mkdir(parents=True, exist_ok=True)
    res = s01.run_jobs(picks_jobs(o2, o1l, str(out / "rd")), out / "picks.jsonl", w, ps.run_one, out / "runs_picks.json")
    drops = sorted({n.rsplit("|", 1)[0] for n in res["lost"]})
    (out / "drops_picks.json").write_text(json.dumps({**res, "dropped_scenarios": drops, "o2": o2, "o1l": o1l}))
    print(f"picks: O1-L {o1l}; failed once {len(res['failed_once'])}, dropped scenarios {drops}", flush=True)
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "counts":
        print(json.dumps(counts()))
        sys.exit(0)
    if mode == "b6rows":
        B6_ROWS.write_text(json.dumps(extract_b6(Path("/home/catalin/work/phd/v5b1_runs/t1108"), Path("/home/catalin/work/phd/v5b1_runs/baseline_v6"))))
        sys.exit(0)
    if mode == "smoke":
        sys.exit(smoke(Path(sys.argv[2]), int(sys.argv[3])))
    if mode == "main":
        sys.exit(main(Path(sys.argv[2]), int(sys.argv[3])))
    if mode == "picks":
        sys.exit(picks(Path(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5])))
    sys.exit(__doc__)
