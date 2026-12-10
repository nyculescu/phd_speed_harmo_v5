"""Plant c4, stage 1: the reading specified in READING.md (protocol v5b5_s01.md §7-§8). Writes reading.json and reading.md.
usage: read01.py OUT [--partial]"""
import json
import math
import sys
from pathlib import Path

import numpy as np

SEED, B = 20261209, 10_000
ARMS = ("nc", "na", "f12", "f11", "f10", "f09", "f08", "LA", "ZR1", "ZR2", "3E-L", "LP-F", "LP-R", "AP")
SEEDS = range(7_528_000, 7_528_040)
READINGS = ("all_delay", "ttc3", "ttc2", "b451", "ttc3_s_hi", "alks_b451_step", "end_stop", "end_stop2")
K1_READINGS = ("ttc3_s_hi", "ttc2", "b451")
OPTIONAL = ("ttc3", "ttc2", "ttc3_s_hi", "alks_b451_step")
REQUIRED = ("all_delay", "b451", "end_stop", "end_stop2")
FOUR = ("all_delay", "ttc3", "ttc2", "b451")
LINE = ("all_delay", "ttc3", "b451")
MAX_LOST, K0_E, K1_E, K_MIN, B451_MIN, LINE_E = 4, -10.0, 10.0, 20.0, 5.0, 5.0


def index(n: int) -> np.ndarray:
    return np.random.default_rng(SEED).integers(0, n, size=(B, n))


def cmp(d: np.ndarray, ref: np.ndarray, level: float = 95.0) -> dict:
    """median(d) over median(ref), in %, with the percentile interval over resampled seeds; the denominator is not resampled."""
    den = float(np.median(ref))
    if den <= 0:
        return {"e": None, "lo": None, "hi": None}
    boot = 100.0 * np.median(d[index(len(d))], axis=1) / den
    lo, hi = np.percentile(boot, [(100.0 - level) / 2, 100.0 - (100.0 - level) / 2])
    return {"e": float(100.0 * np.median(d) / den), "lo": float(lo), "hi": float(hi)}


def excludes0(c: dict) -> bool:
    return c["e"] is not None and (c["lo"] > 0 or c["hi"] < 0)


def load(out: Path) -> tuple:
    meta = json.loads((out / "cells.json").read_text())
    rows = {}
    for line in (out / "s1.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            rows[r["name"]] = r
    for n, r in rows.items():
        if lost := [k for k in REQUIRED if k not in r]:
            raise SystemExit(f"row {n} lacks {lost}")
    dropped = set(json.loads((out / "drops.json").read_text()).get("dropped_scenarios", []))
    return meta, rows, dropped


def kept(rows: dict, dropped: set, ce: str) -> tuple:
    ok = [s for s in SEEDS if f"{ce}|{s}" not in dropped and all(f"{ce}|{s}|{a}" in rows for a in ARMS)]
    drop = [s for s in SEEDS if f"{ce}|{s}" in dropped]
    return ok, drop, [s for s in SEEDS if s not in ok and s not in drop]


def values(rows: dict, ce: str, seeds: list, arm: str, m: str) -> np.ndarray:
    # Counts are written once touched, so an absent optional count is 0.
    return np.array([float(rows[f"{ce}|{s}|{arm}"].get(m, 0) if m in OPTIONAL else rows[f"{ce}|{s}|{arm}"][m]) for s in seeds])


def floor(v, arm: str, m: str) -> float:
    """The events an arm has to read on m: its median, or on b451 its paired excess over nc."""
    return float(np.median(v(arm, m) - v("nc", m))) if m == "b451" else float(np.median(v(arm, m)))


def floor_ok(m: str, x: float) -> bool:
    return x >= (B451_MIN if m == "b451" else K_MIN)


def room(v) -> dict:
    """v(arm, m) -> the cell's values over its kept seeds."""
    k0 = cmp(v("f08", "all_delay") - v("nc", "all_delay"), v("nc", "all_delay"))
    k0["holds"] = k0["e"] is not None and k0["e"] <= K0_E and k0["hi"] < 0
    k1, hold = {}, []
    for m in K1_READINGS:
        f08 = v("f08", m)
        r = {"f08_floor": floor(v, "f08", m), "nc": cmp(v("nc", m) - f08, f08, 99.0), "f12": cmp(v("f12", m) - f08, f08, 99.0)}
        r["holds"] = floor_ok(m, r["f08_floor"]) and any(excludes0(r[a]) and abs(r[a]["e"]) >= K1_E for a in ("nc", "f12"))
        k1[m] = r
        if r["holds"]:
            hold.append(m)
    k1 |= {"holds": bool(hold), "readings": hold}
    la = {m: floor(v, "LA", m) for m in K1_READINGS}
    k2 = {"LA_floor": la, "holds": any(floor_ok(m, la[m]) for m in hold)}
    ok = bool(k0["holds"] and k1["holds"] and k2["holds"])
    label = "room" if ok else "room not shown" if k0["holds"] and not k1["holds"] else "no room"
    return {"K0": k0, "K1": k1, "K2": k2, "room": ok, "label": label}


def line(v, mid: str, lo: str, hi: str) -> dict:
    out = {}
    for m in LINE:
        c = cmp(v(mid, m) - (v(lo, m) + v(hi, m)) / 2.0, v(lo, m))
        q = c["e"] is not None and abs(c["e"]) >= LINE_E and excludes0(c)
        out[m] = c | {"qualifies": q, "sign": int(np.sign(c["e"])) if q else 0}
    return out


def levels(rows: dict, ce: str, seeds: list, arm: str) -> list | None:
    have = [rows[f"{ce}|{s}|{arm}"]["lv"] for s in seeds if rows[f"{ce}|{s}|{arm}"].get("lv") is not None]
    if not have:
        return None
    lv = np.sum(have, axis=0)
    pooled = lv.reshape(3, -1).sum(0)
    return [float(x) for x in pooled / pooled.sum()] if pooled.sum() else []


def paired(rows: dict, a: str, b: str, seeds: list, arm: str, ms) -> dict:
    """arm in cell a against arm in cell b, paired by seed."""
    out = {}
    for m in ms:
        x, y = values(rows, a, seeds, arm, m), values(rows, b, seeds, arm, m)
        out[m] = cmp(x - y, y)
    return out


def reading(meta: dict, rows: dict, dropped: set, partial: bool = False) -> dict:
    cells = meta["cells"]
    K = {c["id"]: kept(rows, dropped, c["id"]) for c in cells}
    inc = {c: k[2] for c, k in K.items() if k[2]}
    if inc and not partial:
        raise SystemExit(f"seeds neither complete nor dropped: {sum(map(len, inc.values()))} in {len(inc)} cells, first {next(iter(inc.items()))}")
    res = {"seed": SEED, "B": B, "high": meta["high"], "partial": partial, "cells": {}}
    by = {m: {"plus": [], "minus": []} for m in LINE}
    counting, n_room = [], 0
    for c in cells:
        ce = c["id"]
        ok, drop, miss = K[ce]
        r = {"kept": len(ok), "dropped": drop, "incomplete": miss, "void": len(SEEDS) - len(ok) > MAX_LOST}
        res["cells"][ce] = r
        if r["void"]:
            r |= {"room": False, "label": "void"}
            continue
        v = lambda a, m, ce=ce, ok=ok: values(rows, ce, ok, a, m)
        r |= room(v)
        if r["room"]:
            r["line09"], r["line11"] = line(v, "f09", "f08", "f10"), line(v, "f11", "f10", "f12")
            for m, x in r["line09"].items():
                if x["qualifies"]:
                    by[m]["plus" if x["sign"] > 0 else "minus"].append(ce)
            if r["line09"]["b451"]["sign"] == -1:
                counting.append(ce)
            n_room += 1
        r["AP"] = {o: {m: cmp(v("AP", m) - v(o, m), v(o, m)) for m in FOUR} for o in ("f08", "LA")}
        r["medians"] = {a: {m: float(np.median(v(a, m))) for m in READINGS} for a in ARMS}
        r["levels"] = {a: lv for a in ARMS if (lv := levels(rows, ce, ok, a)) is not None}
    need = max(2, math.ceil(n_room / 4))
    res["line09"] = {"cells_with_room": n_room, "open": n_room >= 2, "needed": need, "counting": counting,
                     "off": n_room >= 2 and len(counting) >= need, "by_reading": by}
    live = {c["id"]: c for c in cells if not res["cells"][c["id"]]["void"]}
    both = lambda a, b: [s for s in K[a][0] if s in set(K[b][0])]
    res["rate"] = {}
    for road in sorted({c["road"] for c in cells}):
        a, b = f"{road}-15-15-t05", f"{road}-15-15-t20"
        if a in live and b in live:
            res["rate"][road] = {arm: paired(rows, a, b, both(a, b), arm, (*FOUR, "alks_b451_step")) for arm in ARMS}
    res["lane"] = {}
    for c in cells:
        if c["road"] != "R295":
            continue
        key = c["id"].split("-", 1)[1]
        a, b = f"R445-{key}", c["id"]
        if a in live and b in live:
            res["lane"][key] = {arm: paired(rows, a, b, both(a, b), arm, (*FOUR, "end_stop2")) for arm in ARMS}
    return res


def fmt(c: dict) -> str:
    return "-" if c["e"] is None else f"{c['e']:+.1f} [{c['lo']:+.1f}, {c['hi']:+.1f}]"


def report(res: dict) -> str:
    md = ["# Plant c4, stage 1: room scan", "", f"High ramp level {res['high']} %. Effects: median paired difference over the reference's median, in %; "
          "negative = lower than the reference. K0 at 95 %, K1 at 99 % (§7.2). Floors: median on ttc3_s_hi and ttc2 (>= 20), "
          "excess over nc on b451 (>= 5)." + (" Partial: incomplete seeds left out." if res["partial"] else ""), "",
          "| Cell | kept | K0 f08 vs nc, delay | K1 readings | K2 LA floors | label |", "|---|---|---|---|---|---|"]
    for ce, r in res["cells"].items():
        if r["void"]:
            md.append(f"| {ce} | {r['kept']} | | | | void |")
            continue
        md.append(f"| {ce} | {r['kept']} | {fmt(r['K0'])} | {', '.join(r['K1']['readings']) or 'none'} | "
                  f"{', '.join(f'{m} {x:.0f}' for m, x in r['K2']['LA_floor'].items())} | {r['label']} |")
    md += ["", "## K1 detail (99 %, reference f08)", "", "| Cell | reading | f08 floor | nc vs f08 | f12 vs f08 |", "|---|---|---|---|---|"]
    for ce, r in res["cells"].items():
        if not r["void"]:
            md += [f"| {ce} | {m} | {r['K1'][m]['f08_floor']:.1f} | {fmt(r['K1'][m]['nc'])} | {fmt(r['K1'][m]['f12'])} |" for m in K1_READINGS]
    off = res["line09"]
    gate = (f"{off['cells_with_room']} cells with room; gate {'open' if off['open'] else 'closed'}; b451 lower than the line "
            f"in {len(off['counting'])} of the {off['needed']} needed: {', '.join(off['counting']) or 'none'}.")
    md += ["", f"## The 0.9-s line (§7.3): {'off the line' if off['off'] else 'not shown off the line'}", "", gate, "",
           "| Cell | " + " | ".join(f"{m} f09" for m in LINE) + " | " + " | ".join(f"{m} f11 (report)" for m in LINE) + " |", "|---" * (1 + 2 * len(LINE)) + "|"]
    for ce, r in res["cells"].items():
        if r.get("room"):
            md.append(f"| {ce} | " + " | ".join(fmt(r["line09"][m]) for m in LINE) + " | " + " | ".join(fmt(r["line11"][m]) for m in LINE) + " |")
    md += ["", f"Qualifying cells by reading and sign (printed, decides nothing): {off['by_reading']}", "", "## Report only (95 %)", "", "### Return rate 0.05 against 0.2, 15/15 (V663 found 54-76 %)", ""]
    for road, arms in res["rate"].items():
        md += [f"{road}:", "", "| Arm | " + " | ".join(arms["nc"]) + " |", "|---" * (1 + len(arms["nc"])) + "|"]
        md += [f"| {a} | " + " | ".join(fmt(c) for c in ms.values()) + " |" for a, ms in arms.items()] + [""]
    md += ["### R445 against R295", ""]
    for key, arms in res["lane"].items():
        md += [f"{key}:", "", "| Arm | " + " | ".join(arms["nc"]) + " |", "|---" * (1 + len(arms["nc"])) + "|"]
        md += [f"| {a} | " + " | ".join(fmt(c) for c in ms.values()) + " |" for a, ms in arms.items()] + [""]
    md += ["### AP against f08 and LA", "", "| Cell | against | " + " | ".join(FOUR) + " |", "|---" * (2 + len(FOUR)) + "|"]
    for ce, r in res["cells"].items():
        if not r["void"]:
            md += [f"| {ce} | {o} | " + " | ".join(fmt(r["AP"][o][m]) for m in FOUR) + " |" for o in ("f08", "LA")]
    md += ["", "### Medians by ramp split (nc, f08, LA, LP-F)", "", "| Cell | arm | " + " | ".join(FOUR) + " |", "|---" * (2 + len(FOUR)) + "|"]
    for ce, r in res["cells"].items():
        if not r["void"]:
            md += [f"| {ce} | {a} | " + " | ".join(f"{r['medians'][a][m]:.1f}" for m in FOUR) + " |" for a in ("nc", "f08", "LA", "LP-F")]
    md += ["", "No ranking of arms 8-14 is made from the scan (§7.4)."]
    return "\n".join(md) + "\n"


def main(out: Path, partial: bool) -> int:
    res = reading(*load(out), partial)
    (out / "reading.json").write_text(json.dumps(res, indent=1))
    (out / "reading.md").write_text(report(res))
    print(f"cells with room: {[c for c, r in res['cells'].items() if r['room']]}; void: {[c for c, r in res['cells'].items() if r['void']]}; "
          f"0.9-s line {'off' if res['line09']['off'] else 'not shown off'}", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ["--partial"]):
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:] == ["--partial"]))
