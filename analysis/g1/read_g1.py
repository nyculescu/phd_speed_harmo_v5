"""G-B4 (v5b6_g1.md §4.2-§4.3, §5): the reader of gate G1 on block G.
Rows are named cell|seed|arm. A probe or opponent is a list of arms: P-T and LP-R are five learners each, every other one arm.
Pooled over the eight rate-0.05 cells: counts (ttc3, b451, ttc3_s_hi, ttc2) as 100 x (sum over cells of the median paired difference)
/ (sum of the opponent's medians); delay as the mean over cells of 100 x median paired difference / the opponent's median. A cell's
median is over every (probe learner, opponent learner, scenario) triple of the same scenario; positive = the probe is better.
Bootstrap: B resamples from default_rng(SEED): first the scenario indices (B, n), then the probe's learner indices (B, L), then the
opponent's (B, M), drawn for every comparison, even with one learner; denominators are not resampled; the interval is the
2.5 % / 2 two-sided percentile interval (97.5 %).
usage: read_g1.py OUT SETUP_JSON     (SETUP_JSON: g_rows files, deciding, slower, lost, tb dirs)
       read_g1.py setup OUT_JSON CALIB_SETUP_JSON PT_DIR G_OUT...     writes SETUP_JSON; one G_OUT per machine"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis" / "c4")]
import s2     # noqa: E402

SEED, B, LEVEL = 20261211, 10_000, 97.5
SEEDS_G = [*range(7_529_000, 7_529_160), *range(7_538_000, 7_538_160)]     # §7, V907
MAX_LOST = 32
CELLS8 = [c["id"] for c in s2.TUNE]
CELLS10 = [c["id"] for c in s2.ROOM] + [s2.R445["id"]]
PT = [f"PTc{i}" for i in range(5)]
LPR = [f"M5c{i}" for i in range(5)]
PR = ["PR"]
COUNTS = ("ttc3", "b451", "ttc3_s_hi", "ttc2")
OPTIONAL = ("ttc3", "ttc2", "ttc3_s_hi")
CHUNK = 250


def val(r: dict, k: str) -> float:
    return float(r.get(k, 0) if k in OPTIONAL else r[k])


def arr(rows: dict, ce: str, seeds: list, arms: list, k: str) -> np.ndarray:
    return np.array([[val(rows[f"{ce}|{s}|{a}"], k) for s in seeds] for a in arms])


def draws(n: int, L: int, M: int, b: int | None = None, seed: int = SEED) -> tuple:
    b = B if b is None else b
    r = np.random.default_rng(seed)
    return r.integers(0, n, (b, n)), r.integers(0, L, (b, L)), r.integers(0, M, (b, M))


def cell_median(X: np.ndarray, Y: np.ndarray) -> float:
    return float(np.median(Y[None, :, :] - X[:, None, :]))


def boot_medians(X: np.ndarray, Y: np.ndarray, d: tuple) -> np.ndarray:
    """The cell's median paired difference in each resample."""
    si, li, mi = d
    out = np.empty(len(si))
    for a in range(0, len(si), CHUNK):
        s, l, m = si[a:a + CHUNK], li[a:a + CHUNK], mi[a:a + CHUNK]
        xs = np.take_along_axis(X[l], s[:, None, :].repeat(X.shape[0], 1), 2)     # (b, L, n)
        ys = np.take_along_axis(Y[m], s[:, None, :].repeat(Y.shape[0], 1), 2)     # (b, M, n)
        out[a:a + CHUNK] = np.median((ys[:, None, :, :] - xs[:, :, None, :]).reshape(len(s), -1), axis=1)
    return out


def pooled(Xs: list, Ys: list, k: str, d: tuple | None = None) -> dict:
    """Point effect and, with draws d, the 97.5 % interval; None where a denominator is not positive."""
    dens = [float(np.median(Y)) for Y in Ys]
    meds = [cell_median(X, Y) for X, Y in zip(Xs, Ys)]
    if k == "all_delay":
        if min(dens) <= 0:
            return {"e": None, "lo": None, "hi": None}
        e = float(np.mean([100.0 * m / den for m, den in zip(meds, dens)]))
    else:
        if sum(dens) <= 0:
            return {"e": None, "lo": None, "hi": None}
        e = 100.0 * sum(meds) / sum(dens)
    if d is None:
        return {"e": e, "lo": None, "hi": None}
    bm = [boot_medians(X, Y, d) for X, Y in zip(Xs, Ys)]
    bs = np.mean([100.0 * m / den for m, den in zip(bm, dens)], axis=0) if k == "all_delay" else 100.0 * np.sum(bm, axis=0) / sum(dens)
    a = (100.0 - LEVEL) / 2.0
    lo, hi = np.percentile(bs, [a, 100.0 - a])
    return {"e": e, "lo": float(lo), "hi": float(hi)}


def lines(r: dict) -> list:
    """T1116 §4.1's lines that fail; empty means the probe beats the opponent."""
    out = []
    if r["all_delay"]["lo"] is None or r["all_delay"]["lo"] <= -1.0:
        out.append("delay")
    t = r["ttc3"]
    if t["e"] is None or t["e"] < 5.0 or t["lo"] <= 0.0:
        out.append("ttc3")
    if r["b451"]["lo"] is None or r["b451"]["lo"] <= -5.0:
        out.append("b451")
    return out


def compare(rows: dict, cells: list, seeds: list, probe: list, opp: list, keys=("all_delay", "ttc3", "b451"), boot: bool = True) -> dict:
    d = draws(len(seeds), len(probe), len(opp)) if boot else None
    return {k: pooled([arr(rows, c, seeds, probe, k) for c in cells], [arr(rows, c, seeds, opp, k) for c in cells], k, d) for k in keys}


def dropped(lost: list) -> set:
    """A scenario lost in any cell or arm leaves every cell and arm (§4.1)."""
    return {int(n.split("|")[1]) for n in lost}


def arms_of(name: str) -> list:
    return {"P-T": PT, "P-R": PR, "LP-R": LPR}.get(name, [name])


def reading(rows: dict, deciding: list, slower: list, lost: list) -> dict:
    gone = dropped(lost) & set(SEEDS_G)     # only G's scenarios count toward MAX_LOST
    seeds = [s for s in SEEDS_G if s not in gone]
    out = {"lost_scenarios": sorted(gone), "kept": len(seeds), "void_by_losses": len(gone) > MAX_LOST, "probes": {}}
    for p in ("P-T", "P-R"):
        res = {"deciding": {}, "slower": {}, "nc": None, "per_cell": {}}
        for o in deciding:
            r = compare(rows, CELLS8, seeds, arms_of(p), arms_of(o))
            res["deciding"][o] = {**r, "failed": lines(r)}
        for o in slower:
            r = compare(rows, CELLS8, seeds, arms_of(p), arms_of(o))
            res["slower"][o] = {**r, "failed": lines(r)}
        r = compare(rows, CELLS8, seeds, arms_of(p), ["nc"])
        res["nc"] = {**r, "failed": lines(r)}
        res["extra"] = {o: compare(rows, CELLS8, seeds, arms_of(p), arms_of(o), ("ttc3_s_hi", "ttc2"), boot=False) for o in deciding}
        for c in CELLS10:
            res["per_cell"][c] = {}
            for o in deciding:
                r = compare(rows, [c], seeds, arms_of(p), arms_of(o), boot=False)
                small = {k: float(np.median(arr(rows, c, seeds, arms_of(o), k))) < 20.0 for k in ("ttc3", "b451")}
                res["per_cell"][c][o] = {**r, "small": small, "flagged": c in s2.FLAGGED, "tuning": False}
        dens = {c: float(np.median(arr(rows, c, seeds, ["p333"], "ttc3"))) for c in CELLS8}
        res["weights_ttc3_f08"] = {c: x / sum(dens.values()) if sum(dens.values()) > 0 else None for c, x in dens.items()}
        res["pass"] = bool(deciding) and all(not v["failed"] for v in res["deciding"].values())
        res["ttc3_everywhere"] = bool(deciding) and all("ttc3" not in v["failed"] for v in res["deciding"].values())
        out["probes"][p] = res
    r3 = compare(rows, CELLS8, seeds, PT, LPR, ("ttc3",))["ttc3"]
    out["validity_3"] = {**r3, "clearly_worse": r3["hi"] is not None and r3["hi"] < 0.0}
    return out


CELL_PERIOD = 8     # an update's three episodes are cells (u + 1 + e) mod 8: an 8-update cycle, taken out as T1107's level cycle


def collapse_ok(r: list) -> bool:
    """§4.3 rule 2: tbcheck.collapse with the cell cycle's period."""
    sys.path.insert(0, str(ROOT / "analysis" / "t1107"))
    import tbcheck
    return bool(tbcheck.collapse(np.asarray(r), CELL_PERIOD)[3])


def outcome(res: dict, valid: bool) -> str:
    """§1 and §5: a P-R pass counts whatever P-T's validity; else an invalid teacher voids G1."""
    if res["void_by_losses"]:
        return f"void: more than {MAX_LOST} of G's scenarios lost"
    pt, pr = res["probes"]["P-T"], res["probes"]["P-R"]
    if pr["pass"]:
        return "pass: P-R (the edge is reachable by a timed rule)"
    if not valid:
        return "void: P-T not valid, P-R does not pass"
    if pt["pass"]:
        return "pass: P-T"
    if pt["ttc3_everywhere"] or pr["ttc3_everywhere"]:
        return "trade-off (G1g): the author decides"
    return "stop: no room on this actuator"


def validity_logs(tb: list) -> dict:
    """§4.3 rules 1 and 2 from the five learners' TensorBoard directories."""
    sys.path[:0] = [str(ROOT / "analysis" / "t1107"), str(ROOT / "analysis" / "g1")]
    import pt
    import tbcheck
    faults, ok2 = [], []
    for i, d in enumerate(tb):
        S = tbcheck.read(Path(d))
        faults += [f"C{i}: {f}" for f in pt.log_faults(S, i)]
        ok2.append(collapse_ok([v for _, v in S.get("ppo/reward_per_decision", [])]) if "ppo/reward_per_decision" in S else False)
    return {"faults": faults, "collapse": ok2}


def make_setup(cal: dict, pt_dir: Path, g_outs: list) -> dict:
    """The setup file: the calibration's deciding and slower lists, fixed on T before G ran, under the names the arms have on G."""
    lost = sorted(n for d in g_outs for n in json.loads((d / "drops_g.json").read_text())["lost"])
    return {"g_rows": [str(d / "g.jsonl") for d in g_outs], "lost": lost, "tb": [str(pt_dir / "tb" / f"C{i}") for i in range(5)],
            **{k: [cal["on_g"].get(a, a) for a in cal[k]] for k in ("deciding", "slower")}}


if __name__ == "__main__":
    if sys.argv[1] == "setup":
        st = make_setup(json.loads(Path(sys.argv[3]).read_text()), Path(sys.argv[4]), [Path(d) for d in sys.argv[5:]])
        Path(sys.argv[2]).write_text(json.dumps(st, indent=1))
        print(f"deciding {len(st['deciding'])}, slower {len(st['slower'])}, lost {len(st['lost'])}, files {len(st['g_rows'])}", flush=True)
        sys.exit(0)
    out, st = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())
    rows = {r["name"]: r for f in st["g_rows"] for r in map(json.loads, Path(f).read_text().splitlines())}
    res = reading(rows, st["deciding"], st["slower"], st["lost"])
    res["validity"] = validity_logs(st["tb"])
    valid = not res["validity"]["faults"] and sum(res["validity"]["collapse"]) >= 3 and not res["validity_3"]["clearly_worse"]
    res["valid"] = valid
    res["outcome"] = outcome(res, valid)
    (out / "reading_g1.json").write_text(json.dumps(res, indent=1))
    print(res["outcome"], flush=True)
