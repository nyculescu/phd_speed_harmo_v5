"""G1's runs (v5b6_g1.md §4.1): on G, P-T's 5 learners, P-R's pick, LP-R's 5 learners, the candidates of §3 (O1's 28 stored arms, nc
among them, O1-L's pick and O2 on the clock §2.2's rule chose on T) in the 9 R295 cells with room and R445-20-10; on T, LP-F and
LP-R (M5c0) in the eight rate-0.05 cells for §4.4. Rows are named cell|seed|arm. Runs only on a rental (V483)."""
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis" / "c4"), str(ROOT / "analysis" / "g1")]
import pr     # noqa: E402
import s01     # noqa: E402
import s2     # noqa: E402

SEEDS_G = range(7_529_000, 7_529_160)     # §7, approved V877
CELLS = [*s2.ROOM, s2.R445]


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


def g_jobs(rd: str, **kw) -> list:
    a = arms(**kw)
    return [s2.job(f"{ce['id']}|{s}|{n}", f(ce, x), x["start"], s, rd) for ce in CELLS for s in SEEDS_G for x in [s01.scenario(s)] for n, f in a.items()]


def t_jobs(rd: str) -> list:
    """§4.1: LP-F and LP-R (M5c0) on T in the eight cells, 640 runs, for the calibration's null."""
    return [s2.job(f"{ce['id']}|{s}|{n}", s01.c4_cfg(a, ce, x), x["start"], s, rd) for ce in s2.TUNE for s in s2.SEEDS_T for x in [s01.scenario(s)]
            for a, n in (("LP-F", "V0c0"), ("LP-R", "M5c0"))]


def first_seed(j: tuple) -> bool:
    """§4.1: seed 7,529,000 in every cell and arm first (and T's first seed for the T job); any loss stops the job."""
    return j[3] in (SEEDS_G[0], s2.SEEDS_T[0])
