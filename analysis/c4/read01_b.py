"""Second reader of plant c4, stage 1: writes OUT/reading_b.json as READING.md specifies."""

import argparse
import functools
import json
import math
import pathlib
import sys

import numpy as np

SEED = 20261209
B = 10000
SEEDS = list(range(7528000, 7528040))
ARMS = ["nc", "na", "f12", "f11", "f10", "f09", "f08", "LA", "ZR1", "ZR2", "3E-L", "LP-F", "LP-R", "AP"]
READINGS = ["all_delay", "ttc3", "ttc2", "b451", "ttc3_s_hi", "alks_b451_step", "end_stop", "end_stop2"]
REQUIRED = ["all_delay", "b451", "end_stop", "end_stop2"]
K1_READINGS = ["ttc3_s_hi", "ttc2", "b451"]
FLOOR_MIN = {"ttc3_s_hi": 20, "ttc2": 20, "b451": 5}
LINE_READINGS = ["all_delay", "ttc3", "b451"]
AP_READINGS = ["all_delay", "ttc3", "ttc2", "b451"]
RATE_READINGS = AP_READINGS + ["alks_b451_step"]
LANE_READINGS = AP_READINGS + ["end_stop2"]
MAX_NOT_KEPT = 4


class IncompleteSeeds(Exception):
    pass


class MissingReading(Exception):
    pass


def num(x):
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def value(x):
    return math.nan if x is None else float(x)


@functools.lru_cache(maxsize=None)
def resample_index(n):
    # The same seed for every n, so a cached matrix equals a fresh draw.
    return np.random.default_rng(SEED).integers(0, n, size=(B, n))


def stat(d, den, level):
    d = np.asarray(d, dtype=float)
    if len(d) == 0 or not den > 0:
        return {"e": None, "lo": None, "hi": None}
    e = 100 * np.median(d) / den
    boot = 100 * np.median(d[resample_index(len(d))], axis=1) / den
    lo, hi = np.percentile(boot, [(100 - level) / 2, 100 - (100 - level) / 2])
    return {"e": num(e), "lo": num(lo), "hi": num(hi)}


def compare(a, r, level):
    return stat(a - r, np.median(r), level)


def excludes_zero(c):
    return c["lo"] is not None and c["hi"] is not None and (c["lo"] > 0 or c["hi"] < 0)


def column(rows, seeds, arm, m):
    # A count is written only once touched, so an absent key is 0; load() has checked the required keys.
    return np.array([value(rows[s][arm].get(m, 0)) for s in seeds], dtype=float)


def load(out_dir):
    doc = json.loads((out_dir / "cells.json").read_text())
    rows = {}
    with open(out_dir / "s1.jsonl") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                rows[row["name"]] = row
    for name, row in rows.items():
        lacking = [m for m in REQUIRED if m not in row]
        if lacking:
            raise MissingReading(f"row {name} has no {', '.join(lacking)}")
    by_cell = {}
    for name, row in rows.items():
        cid, seed, arm = name.split("|")
        by_cell.setdefault(cid, {}).setdefault(int(seed), {})[arm] = row
    drops = json.loads((out_dir / "drops.json").read_text())
    dropped = set()
    for scenario in drops["dropped_scenarios"]:
        cid, seed = scenario.rsplit("|", 1)
        dropped.add((cid, int(seed)))
    return doc, by_cell, dropped


def line(rows, seeds, mid, low, high):
    out = {}
    for m in LINE_READINGS:
        lo_arm = column(rows, seeds, low, m)
        d = column(rows, seeds, mid, m) - (lo_arm + column(rows, seeds, high, m)) / 2
        c = stat(d, np.median(lo_arm), 95)
        qualifies = c["e"] is not None and abs(c["e"]) >= 5 and excludes_zero(c)
        sign = (1 if c["e"] > 0 else -1) if qualifies else 0
        out[m] = {**c, "qualifies": qualifies, "sign": sign}
    return out


def levels(rows, seeds):
    out = {}
    for arm in ARMS:
        lvs = [rows[s][arm].get("lv") for s in seeds]
        lvs = [v for v in lvs if v is not None]
        if not lvs:
            continue
        totals = [sum(v[i] for v in lvs) for i in range(12)]
        pooled = [totals[k] + totals[4 + k] + totals[8 + k] for k in range(4)]
        total = sum(pooled)
        out[arm] = [p / total for p in pooled] if total else []
    return out


def room_cell(rows, kept):
    """K0, K1, K2 and the label of one cell."""
    col = functools.partial(column, rows, kept)
    out = {}

    k0 = compare(col("f08", "all_delay"), col("nc", "all_delay"), 95)
    k0["holds"] = k0["e"] is not None and k0["e"] <= -10 and k0["hi"] < 0
    out["K0"] = k0

    def floor(arm, m):
        x = col(arm, m)
        if m == "b451":
            x = x - col("nc", m)
        return num(np.median(x))

    def floor_holds(f, m):
        return f is not None and f >= FLOOR_MIN[m]

    k1 = {}
    readings = []
    for m in K1_READINGS:
        f08 = col("f08", m)
        f08_floor = floor("f08", m)
        entry = {"f08_floor": f08_floor}
        differs = False
        for arm in ("nc", "f12"):
            c = compare(col(arm, m), f08, 99)
            entry[arm] = c
            differs = differs or (c["e"] is not None and abs(c["e"]) >= 10 and excludes_zero(c))
        entry["holds"] = floor_holds(f08_floor, m) and differs
        if entry["holds"]:
            readings.append(m)
        k1[m] = entry
    k1["holds"] = bool(readings)
    k1["readings"] = readings
    out["K1"] = k1

    la = {m: floor("LA", m) for m in K1_READINGS}
    k2_holds = any(floor_holds(la[m], m) for m in readings)
    out["K2"] = {"LA_floor": la, "holds": k2_holds}

    out["room"] = k0["holds"] and k1["holds"] and k2_holds
    if out["room"]:
        out["label"] = "room"
    elif k0["holds"] and not k1["holds"]:
        out["label"] = "room not shown"
    else:
        out["label"] = "no room"
    return out


def read_cell(rows, kept):
    col = functools.partial(column, rows, kept)
    out = room_cell(rows, kept)
    if out["room"]:
        out["line09"] = line(rows, kept, "f09", "f08", "f10")
        out["line11"] = line(rows, kept, "f11", "f10", "f12")
    out["AP"] = {ref: {m: compare(col("AP", m), col(ref, m), 95) for m in AP_READINGS} for ref in ("f08", "LA")}
    out["medians"] = {arm: {m: num(np.median(col(arm, m))) for m in READINGS} for arm in ARMS}
    out["levels"] = levels(rows, kept)
    return out


def gate(cells):
    room = [cid for cid, entry in cells.items() if entry["room"]]
    by_reading = {m: {"plus": [], "minus": []} for m in LINE_READINGS}
    for cid in room:
        for m in LINE_READINGS:
            sign = cells[cid]["line09"][m]["sign"]
            if sign:
                by_reading[m]["plus" if sign > 0 else "minus"].append(cid)
    counting = [cid for cid in room if cells[cid]["line09"]["b451"]["sign"] == -1]
    n = len(room)
    needed = max(2, -(-n // 4))
    is_open = n >= 2
    return {"cells_with_room": n, "open": is_open, "needed": needed, "counting": counting,
            "off": is_open and len(counting) >= needed, "by_reading": by_reading}


def paired(rows_a, kept_a, rows_r, kept_r, readings):
    seeds = sorted(set(kept_a) & set(kept_r))
    out = {}
    for arm in ARMS:
        out[arm] = {m: compare(column(rows_a, seeds, arm, m), column(rows_r, seeds, arm, m), 95) for m in readings}
    return out


def reading(out_dir: pathlib.Path, partial: bool = False) -> dict:
    out_dir = pathlib.Path(out_dir)
    doc, by_cell, dropped = load(out_dir)
    cells = doc["cells"]

    status = {}
    for cell in cells:
        cid = cell["id"]
        rows = by_cell.get(cid, {})
        kept, gone, incomplete = [], [], []
        for s in SEEDS:
            if (cid, s) in dropped:
                gone.append(s)
            elif all(arm in rows.get(s, {}) for arm in ARMS):
                kept.append(s)
            else:
                incomplete.append(s)
        status[cid] = (rows, kept, gone, incomplete)

    lacking = [cid for cid, st in status.items() if st[3]]
    if lacking and not partial:
        raise IncompleteSeeds("incomplete seeds in cells " + ", ".join(lacking) + "; rerun with --partial")

    result = {"seed": SEED, "B": B, "high": doc["high"], "partial": partial, "cells": {}}
    usable = {}
    for cell in cells:
        cid = cell["id"]
        rows, kept, gone, incomplete = status[cid]
        void = len(SEEDS) - len(kept) > MAX_NOT_KEPT
        entry = {"kept": len(kept), "dropped": gone, "incomplete": incomplete, "void": void}
        if void:
            entry["room"] = False
            entry["label"] = "void"
        else:
            entry.update(read_cell(rows, kept))
            usable[cid] = (rows, kept)
        result["cells"][cid] = entry

    result["line09"] = gate(result["cells"])

    roads = list(dict.fromkeys(cell["road"] for cell in cells))
    rate = {}
    for road in roads:
        a, r = f"{road}-15-15-t05", f"{road}-15-15-t20"
        if a in usable and r in usable:
            rate[road] = paired(*usable[a], *usable[r], RATE_READINGS)
    result["rate"] = rate

    by_key = {}
    for cell in cells:
        by_key.setdefault(cell["id"].split("-", 1)[1], {})[cell["road"]] = cell["id"]
    lane = {}
    for key, ids in by_key.items():
        a, r = ids.get("R445"), ids.get("R295")
        if a in usable and r in usable:
            lane[key] = paired(*usable[a], *usable[r], LANE_READINGS)
    result["lane"] = lane

    (out_dir / "reading_b.json").write_text(json.dumps(result, indent=1, allow_nan=False) + "\n")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--partial", action="store_true", help="leave incomplete seeds out like dropped ones")
    args = p.parse_args()
    try:
        reading(args.out, args.partial)
    except (IncompleteSeeds, MissingReading) as exc:
        sys.exit(f"read01_b: {exc}")


if __name__ == "__main__":
    main()
