"""G1's runs (v5b6_g1.md §4.1): on G, P-T's 5 learners, P-R's pick, LP-R's 5 learners, the candidates of §3 (O1's 28 stored arms, nc
among them, O1-L's pick and O2 on the clock §2.2's rule chose on T) in the 9 R295 cells with room and R445-20-10; on T, LP-F and
LP-R (M5c0) in the eight rate-0.05 cells for §4.4. Rows are named cell|seed|arm. t and g run only on a rental (V483).
usage: g1.py setup OUT_JSON PT_DIR PR_OUT S2_MAIN_OUT S2_PICKS_OUT | g1.py t OUT WORKERS | g1.py g OUT SETUP_JSON WORKERS [BLOCK]
BLOCK 0 or 1 runs one of G's two seed blocks, so that two machines share G; without it both run."""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis" / "c4"), str(ROOT / "analysis" / "g1")]
import pr     # noqa: E402
import s01     # noqa: E402
import s2     # noqa: E402

BLOCKS_G = (range(7_529_000, 7_529_160), range(7_538_000, 7_538_160))     # §7: V877, and the growth block (V879, V907)
SEEDS_G = [*BLOCKS_G[0], *BLOCKS_G[1]]
CELLS = [*s2.ROOM, s2.R445]
ARGS = ("pt_dir", "pr_pick", "o1l", "o1l_clock", "o2_zones", "o2_clock")     # arms()'s arguments, as the setup file holds them


def policy_cfg(path: str, ce: dict, x: dict) -> dict:
    """A P-T learner on plant c4 as stage 1 ran LP-R, with its own checkpoint, which brings its options (act_env). fresh_obs: the
    first observation's smoothed flow, an actor input of "priv", starts at the demand level as in training (F12)."""
    c = s01.old_cfg("LP-R", x)
    c["ctrl"] = {"pt": path, "env": copy.deepcopy(c["ctrl"]["env"])}
    c["ctrl"]["env"].pop("hold", None)
    c["fresh_obs"] = True
    return s2.to_c4(c, ce)


def lpr_cfg(i: int, ce: dict, x: dict) -> dict:
    c = s01.c4_cfg("LP-R", ce, x)
    c["ctrl"]["pt"] = c["ctrl"]["pt"].replace("C0_final.pt", f"C{i}_final.pt")
    return c


def arms(pt_dir: str, pr_pick: str, o1l: str, o1l_clock: bool, o2_zones: list, o2_clock: bool) -> dict:
    """name -> cfg(ce, x)."""
    import search2
    out = {f"PTc{i}": (lambda ce, x, i=i: policy_cfg(f"{pt_dir}/C{i}_final.pt", ce, x)) for i in range(5)}
    out["PR"] = lambda ce, x: pr.cfg(pr_pick, ce, x)
    out |= {f"M5c{i}": (lambda ce, x, i=i: lpr_cfg(i, ce, x)) for i in range(5)}
    out |= {a: (lambda ce, x, a=a: s2.cfg(a, ce, x)) for a in s2.O1 if a != "na"}
    out["O1L"] = lambda ce, x: s01.on_clock(s2.cfg(o1l, ce, x)) if o1l_clock else s2.cfg(o1l, ce, x)
    out["O2"] = lambda ce, x: s01.on_clock(search2.zone_cfg(o2_zones, ce, x)) if o2_clock else search2.zone_cfg(o2_zones, ce, x)
    return out


def g_jobs(rd: str, seeds=SEEDS_G, **kw) -> list:
    a = arms(**kw)
    return [s2.job(f"{ce['id']}|{s}|{n}", f(ce, x), x["start"], s, rd) for ce in CELLS for s in seeds for x in [s01.scenario(s)] for n, f in a.items()]


def t_jobs(rd: str) -> list:
    """§4.1: LP-F and LP-R (M5c0) on T in the eight cells, 640 runs, for the calibration's null."""
    return [s2.job(f"{ce['id']}|{s}|{n}", s01.c4_cfg(a, ce, x), x["start"], s, rd) for ce in s2.TUNE for s in s2.SEEDS_T for x in [s01.scenario(s)]
            for a, n in (("LP-F", "V0c0"), ("LP-R", "M5c0"))]


def first_seed(j: tuple) -> bool:
    """§4.1: the first seed of each of G's blocks in every cell and arm first (and T's for the T job); any loss stops the job."""
    return j[3] in (BLOCKS_G[0][0], BLOCKS_G[1][0], s2.SEEDS_T[0])


def clock(rows: dict, dropped: set, plain: str, timed: str) -> dict:
    """§3: the better of an opponent's two clocks on T, by §2.2's pick rule over the two arms."""
    import read2
    r = read2.o1l(rows, dropped, [plain, timed])
    return {**r, "event_clock": r["pick"] == timed}


def setup(pt_dir: str, pr_out: Path, main_out: Path, picks_out: Path) -> dict:
    """arms()'s arguments from the stored outputs: P-R's pick, and O1-L's pick and O2, each with the clock §3 gives it."""
    pk = json.loads((picks_out / "drops_picks.json").read_text())
    rows = {r["name"]: r for f in (main_out / "s2.jsonl", picks_out / "picks.jsonl") for r in map(json.loads, f.read_text().splitlines())}
    lost = json.loads((main_out / "drops.json").read_text()).get("lost", []) + pk["lost"]
    dropped = {n.rsplit("|", 1)[0] for n in lost}
    clocks = {"O1L": clock(rows, dropped, pk["o1l"], "O1L~clock"), "O2": clock(rows, dropped, "O2", "O2~clock")}
    return {"pt_dir": pt_dir, "pr_pick": json.loads((pr_out / "pick_pr.json").read_text())["pick"], "o1l": pk["o1l"],
            "o1l_clock": clocks["O1L"]["event_clock"], "o2_zones": pk["o2"], "o2_clock": clocks["O2"]["event_clock"], "clocks": clocks}


def lpr_pinned() -> list:
    """LP-R's learners 1-4 whose file is absent or differs from the benchmark's; s01.pinned covers learner 0."""
    runs, ks = s01.s16.s8.RUNS, [s01.POLICIES["LP-R"].replace("C0_final.pt", f"C{i}_final.pt") for i in range(1, 5)]
    return [k for k in ks if not (runs / k).is_file() or s01.sha(runs / k) != s01.s16.PINNED[k]]


def run(out: Path, w: int, jobs: list, tag: str) -> int:
    """§4.1, failures as v5b5_s2.md §7: the first-seed batch, where any loss stops the job, then the rest."""
    from v5b2.freeway import evaluate as ps
    f, state = out / f"{tag}.jsonl", out / f"runs_{tag}.json"
    res = s01.run_jobs([j for j in jobs if first_seed(j)], f, w, ps.run_one, state)
    if res["lost"]:
        (out / f"drops_{tag}.json").write_text(json.dumps({**res, "stopped": "first batch"}))
        print(f"G1 {tag} stops: the first batch lost {res['lost']}", flush=True)
        return 1
    res = s01.run_jobs(jobs, f, w, ps.run_one, state)
    drops = sorted({int(n.split("|")[1]) for n in res["lost"]})     # a lost scenario leaves every cell and arm
    (out / f"drops_{tag}.json").write_text(json.dumps({**res, "dropped_scenarios": drops}))
    print(f"G1 {tag}: {len(jobs)} runs, failed once {len(res['failed_once'])}, dropped scenarios {drops}", flush=True)
    return 0


def main(argv: list) -> int:
    mode = argv[0] if argv else ""
    if mode == "setup":
        st = setup(argv[2], Path(argv[3]), Path(argv[4]), Path(argv[5]))
        Path(argv[1]).write_text(json.dumps(st, indent=1))
        print(f"P-R {st['pr_pick']}; O1-L {st['o1l']} event clock {st['o1l_clock']}; O2 event clock {st['o2_clock']}", flush=True)
        return 0
    if mode not in ("t", "g"):
        sys.exit(__doc__)
    out, bad = Path(argv[1]), s01.pinned()
    if mode == "g":
        st = json.loads(Path(argv[2]).read_text())
        kw = {k: st[k] for k in ARGS}
        bad += lpr_pinned() + [f for f in (f"{kw['pt_dir']}/C{i}_final.pt" for i in range(5)) if not Path(f).is_file()]
    if bad:
        print(f"FAIL policy files absent or not the stored ones: {bad}", flush=True)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    if mode == "t":
        return run(out, int(argv[2]), t_jobs(str(out / "rd")), "t")
    (out / "setup_g.json").write_text(json.dumps(st, indent=1))     # what this folder's rows were run with
    seeds = BLOCKS_G[int(argv[4])] if len(argv) > 4 else SEEDS_G
    return run(out, int(argv[3]), g_jobs(str(out / "rd"), seeds, **kw), "g")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
