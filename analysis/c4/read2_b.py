"""Second reader of v5b5_s2.md §5 written from the rules alone."""
import json
import os
import sys

import numpy as np

TUNE = [
    "R295-05-20-t05", "R295-10-05-t05", "R295-10-10-t05", "R295-10-20-t05",
    "R295-20-05-t05", "R295-20-10-t05", "R295-20-20-t05", "R295-15-15-t05",
]
O1_CELLS = TUNE[:] + ["R295-15-15-t20", "R445-20-10-t05"]
O1_ARMS = [
    "3E-C_TRUCK", "3E-D_TRUCK", "3E-L", "3e", "3ex1", "3ex2", "MPC-F",
    "a4400_10_1", "copy", "grid_a41000_10_2", "grid_lr400_13_1",
    "grid_os1_10_10", "grid_r4a2", "grid_z31333", "lr1000_10_1",
    "lr1000_16_2", "lr400_13_2", "lr400_16_1", "nc", "os0_10_10",
    "os1_10_0", "os1_15_10", "p111", "p222", "p333", "r4a1", "z33133",
    "MPC-F2", "na",
]
REF = "p333"
REPORTED_ONLY = {"nc", "p111", "copy", "p222", "r4a1", "a4400_10_1", "na"}
BY_NAME = {"3E-L", "MPC-F2"}
GRID_ARMS = [
    f"L{r}_{th}_{lev}"
    for r in (400, 1000) for th in (10, 13, 16, 19) for lev in (1, 2)
]
T_SEEDS = list(range(7528100, 7528140))
BOOT_SEED = 20261210
BOOT_N = 10000
READINGS = ["all_delay", "ttc3", "ttc2", "ttc3_s_hi", "b451", "queue_s"]


def num(row, key):
    return float(row.get(key) or 0.0)


def value(row, key):
    if key == "queue_s":
        return float(sum(row.get("m_main_pending_min") or []))
    return num(row, key)


def split_names(rows):
    """Cell-run rows keyed by (cell, seed_text, arm), and block R rows."""
    runs = {}
    block_r = []
    for name, row in rows.items():
        parts = name.split("|")
        if parts[0] == "R" and len(parts) == 5:
            block_r.append((parts[1], parts[2], row))
        elif len(parts) == 3:
            runs[(parts[0], parts[1], parts[2])] = row
    return runs, block_r


def med(x):
    return float(np.median(np.asarray(x, dtype=float)))


def half_effect(d, base, mask):
    if not mask.any():
        return None
    den = med(base[mask])
    if not den > 0:
        return None
    return 100.0 * med(d[mask]) / den


def blank():
    return {"e": None, "lo": None, "hi": None, "even": None, "odd": None}


def single_effect(d, base, seeds):
    n = len(seeds)
    if n == 0:
        return blank()
    den = med(base)
    if not den > 0:
        return blank()
    e = 100.0 * med(d) / den
    rng = np.random.default_rng(BOOT_SEED)
    idx = rng.integers(0, n, size=(BOOT_N, n))
    boot = 100.0 * np.median(d[idx], axis=1) / den
    lo, hi = np.percentile(boot, [2.5, 97.5])
    even = np.array([s % 2 == 0 for s in seeds])
    return {
        "e": float(e),
        "lo": float(lo),
        "hi": float(hi),
        "even": half_effect(d, base, even),
        "odd": half_effect(d, base, ~even),
    }


def pooled_half(ds, bases, mask):
    if not mask.any():
        return None
    vals = []
    for d, base in zip(ds, bases):
        den = med(base[mask])
        if not den > 0:
            return None
        vals.append(100.0 * med(d[mask]) / den)
    return float(np.mean(vals))


def pooled_effect(ds, bases, seeds):
    n = len(seeds)
    if n == 0:
        return blank()
    dens = [med(b) for b in bases]
    if any(not den > 0 for den in dens):
        return blank()
    e = float(np.mean([100.0 * med(d) / den for d, den in zip(ds, dens)]))
    rng = np.random.default_rng(BOOT_SEED)
    idx = rng.integers(0, n, size=(BOOT_N, n))
    per_cell = [
        100.0 * np.median(d[idx], axis=1) / den for d, den in zip(ds, dens)
    ]
    boot = np.mean(per_cell, axis=0)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    even = np.array([s % 2 == 0 for s in seeds])
    return {
        "e": e,
        "lo": float(lo),
        "hi": float(hi),
        "even": pooled_half(ds, bases, even),
        "odd": pooled_half(ds, bases, ~even),
    }


def clearly_worse(eff):
    if eff["e"] is None:
        return False
    return bool(
        eff["e"] >= 1.0
        and eff["lo"] > 0
        and eff["even"] is not None and eff["even"] > 0
        and eff["odd"] is not None and eff["odd"] > 0
    )


def kept_seeds(runs, dropped, cell):
    kept = []
    for s in T_SEEDS:
        if f"{cell}|{s}" in dropped:
            continue
        if all((cell, str(s), arm) in runs for arm in O1_ARMS):
            kept.append(s)
    return kept


def delays(runs, cell, arm, seeds):
    return np.array(
        [num(runs[(cell, str(s), arm)], "all_delay") for s in seeds],
        dtype=float,
    )


def read_o1(runs, dropped):
    out = {}
    kept_by_cell = {}
    for cell in O1_CELLS:
        kept = kept_seeds(runs, dropped, cell)
        kept_by_cell[cell] = kept
        if not any(c == cell for (c, _, _) in runs):
            continue
        base = delays(runs, cell, REF, kept)
        effects = {}
        worse = []
        for arm in O1_ARMS:
            if arm == REF:
                continue
            d = delays(runs, cell, arm, kept) - base
            effects[arm] = single_effect(d, base, kept)
            if clearly_worse(effects[arm]):
                worse.append(arm)
        members = {REF} | BY_NAME
        for arm in O1_ARMS:
            if arm not in REPORTED_ONLY and arm not in worse:
                members.add(arm)
        out[cell] = {
            "kept": kept,
            "effects": effects,
            "worse": sorted(worse),
            "set": sorted(members),
        }
    return out, kept_by_cell


def read_equal_delay(runs, kept_by_cell):
    kept = [
        s for s in T_SEEDS
        if all(s in kept_by_cell.get(c, []) for c in TUNE)
    ]
    bases = [delays(runs, c, REF, kept) for c in TUNE] if kept else []
    effects = {}
    worse = []
    for arm in O1_ARMS:
        if arm == REF:
            continue
        if kept:
            ds = [
                delays(runs, c, arm, kept) - b for c, b in zip(TUNE, bases)
            ]
        else:
            ds = []
        effects[arm] = pooled_effect(ds, bases, kept)
        if clearly_worse(effects[arm]):
            worse.append(arm)
    return {"kept": kept, "effects": effects, "worse": sorted(worse)}


def read_o1l(runs, dropped):
    rules = {}
    for arm in GRID_ARMS:
        sum_c, sum_c_ref = 0.0, 0.0
        sum_b, sum_b_ref = 0.0, 0.0
        d_cells = []
        for cell in TUNE:
            seeds = [
                s for s in T_SEEDS
                if f"{cell}|{s}" not in dropped
                and (cell, str(s), arm) in runs
                and (cell, str(s), REF) in runs
            ]
            if not seeds:
                continue
            a = [runs[(cell, str(s), arm)] for s in seeds]
            r = [runs[(cell, str(s), REF)] for s in seeds]
            for key, which in (("ttc3", "c"), ("b451", "b")):
                av = np.array([num(x, key) for x in a])
                rv = np.array([num(x, key) for x in r])
                if which == "c":
                    sum_c += med(av - rv)
                    sum_c_ref += med(rv)
                else:
                    sum_b += med(av - rv)
                    sum_b_ref += med(rv)
            av = np.array([num(x, "all_delay") for x in a])
            rv = np.array([num(x, "all_delay") for x in r])
            d_cells.append(100.0 * med(av - rv) / max(med(rv), 1.0))
        if not d_cells:
            continue
        c_val = 100.0 * sum_c / max(sum_c_ref, 1.0)
        bk = 100.0 * sum_b / max(sum_b_ref, 1.0)
        d_val = float(np.mean(d_cells))
        h_val = float(np.mean([max(0.0, x - 1.0) for x in d_cells]))
        rules[arm] = {
            "C": float(c_val),
            "Bk": float(bk),
            "D": d_val,
            "loss": float(c_val + 0.5 * bk + 10.0 * h_val),
        }
    ok = [a for a in rules if rules[a]["D"] <= 0.5 and rules[a]["Bk"] <= 5.0]
    if ok:
        pick = min(ok, key=lambda a: (rules[a]["C"], a))
        fallback = False
    elif rules:
        pick = min(rules, key=lambda a: (rules[a]["loss"], a))
        fallback = True
    else:
        pick = None
        fallback = True
    return {"rules": rules, "pick": pick, "fallback": fallback}


def read_medians(runs, dropped):
    groups = {}
    for (cell, seed, arm), row in runs.items():
        if f"{cell}|{seed}" in dropped:
            continue
        groups.setdefault(cell, {}).setdefault(arm, []).append(row)
    out = {}
    for cell, arms in groups.items():
        out[cell] = {
            arm: {k: med([value(r, k) for r in rs]) for k in READINGS}
            for arm, rs in arms.items()
        }
    return out


def read_r(block_r):
    groups = {}
    for cell, share, row in block_r:
        steps = num(row, "steps")
        if steps <= 0:
            continue
        key = (cell, str(float(share)), str(float(row["q"])))
        groups.setdefault(key, []).append((
            num(row, "brake3") / steps,
            num(row, "E30") / steps,
            num(row, "N") / steps,
        ))
    out = {}
    for (cell, share, level), vals in groups.items():
        cols = list(zip(*vals))
        out.setdefault(cell, {}).setdefault(share, {})[level] = [
            round(med(cols[0]), 3),
            round(med(cols[1]), 3),
            round(med(cols[2]), 1),
        ]
    return out


def reading(rows, dropped):
    runs, block_r = split_names(rows)
    o1, kept_by_cell = read_o1(runs, dropped)
    return {
        "o1": o1,
        "equal_delay": read_equal_delay(runs, kept_by_cell),
        "o1l": read_o1l(runs, dropped),
        "medians": read_medians(runs, dropped),
        "r": read_r(block_r),
    }


def main(out_dir):
    rows = {}
    with open(os.path.join(out_dir, "s2.jsonl")) as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                rows[row["name"]] = row
    with open(os.path.join(out_dir, "drops.json")) as f:
        dropped = set(json.load(f)["dropped_scenarios"])
    result = reading(rows, dropped)
    with open(os.path.join(out_dir, "reading2_b.json"), "w") as f:
        f.write(json.dumps(result, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1])
