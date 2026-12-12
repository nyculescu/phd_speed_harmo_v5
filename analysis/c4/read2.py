"""Plant c4, v5b5 stage 2 (protocol docs/local/research/protocols/v5b5_s2.md §5): O1's best-rule sets per cell (§5.2), the pooled
equal-delay rule G1 uses to name its deciding candidates (v5b6_g1.md §3), O1-L's pick (§5.3), the medians of every arm and cell
with the main-entry queue (Q1, Q6), and block R's reference table (§5.4). All of it is read on T: "tuning rows".
usage: read2.py OUT             reads OUT/s2.jsonl and OUT/drops.json, writes OUT/reading2.json
       read2.py compare OUT     exit 0 if reading2.json and the second reader's reading2_b.json agree within 1e-9"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import s2     # noqa: E402

SEED, B = 20261210, 10_000
REF = "p333"
REPORTED = ("nc", "p111", "copy", "p222", "r4a1", "a4400_10_1", "na")     # listed whatever their result (§5.2)
BY_NAME = ("3E-L", "MPC-F2")
O1_CELLS = [*s2.ROOM, s2.R445]
GRID = [s2.lname(*g) for g in s2.GRID_L]
MEDIANS = ("all_delay", "ttc3", "ttc2", "ttc3_s_hi", "b451", "queue_s")
OPTIONAL = ("ttc3", "ttc2", "ttc3_s_hi")


def v(r: dict, k: str) -> float:
    if k == "queue_s":
        return float(sum(r.get(s2.QUEUE, [])))
    return float(r.get(k, 0) if k in OPTIONAL else r[k])


def series(rows: dict, ce: str, seeds: list, arm: str, k: str) -> np.ndarray:
    return np.array([v(rows[f"{ce}|{s}|{arm}"], k) for s in seeds])


def idx(n: int) -> np.ndarray:
    return np.random.default_rng(SEED).integers(0, n, size=(B, n))


def pct(d: np.ndarray, r: np.ndarray):
    den = float(np.median(r))
    return None if den <= 0 else 100.0 * float(np.median(d)) / den


def effect(d: np.ndarray, r: np.ndarray, seeds: list) -> dict:
    """§5.2: median paired difference over the reference's median, 95 % percentile interval (denominator not resampled), and the
    same statistic on even and odd seeds."""
    e = pct(d, r)
    if e is None:
        return {"e": None, "lo": None, "hi": None, "even": None, "odd": None}
    boot = 100.0 * np.median(d[idx(len(d))], axis=1) / float(np.median(r))
    lo, hi = np.percentile(boot, [2.5, 97.5])
    ev, od = np.array([s % 2 == 0 for s in seeds]), np.array([s % 2 == 1 for s in seeds])
    return {"e": e, "lo": float(lo), "hi": float(hi), "even": pct(d[ev], r[ev]), "odd": pct(d[od], r[od])}


def worse(x: dict) -> bool:
    return x["e"] is not None and x["e"] >= 1.0 and x["lo"] > 0 and x["even"] is not None and x["even"] > 0 and x["odd"] is not None and x["odd"] > 0


def kept(rows: dict, dropped: set, ce: str) -> list:
    return [s for s in s2.SEEDS_T if f"{ce}|{s}" not in dropped and all(f"{ce}|{s}|{a}" in rows for a in s2.O1)]


def o1_cell(rows: dict, dropped: set, ce: str) -> dict:
    ks = kept(rows, dropped, ce)
    r = series(rows, ce, ks, REF, "all_delay")
    eff = {a: effect(series(rows, ce, ks, a, "all_delay") - r, r, ks) for a in s2.O1 if a != REF}
    bad = sorted(a for a, x in eff.items() if worse(x))
    best = sorted({REF, *BY_NAME} | {a for a in s2.O1 if a != REF and a not in REPORTED and a not in bad})
    return {"kept": ks, "effects": eff, "worse": bad, "set": best}


def pooled(ds: list, rs: list) -> float | None:
    vals = [pct(d, r) for d, r in zip(ds, rs)]
    return None if any(x is None for x in vals) else float(np.mean(vals))


def equal_delay(rows: dict, dropped: set, arms=s2.O1) -> dict:
    """v5b6_g1.md §3 (G1h): the same rule on the pooled delay, the mean over the eight cells of the per-cell %; the cells share
    T's scenarios, so one resample draws the same scenarios in every cell. G1 reads its candidates outside O1 with their own arms."""
    cells = [c["id"] for c in s2.TUNE]
    ks = sorted(set.intersection(*(set(kept(rows, dropped, c)) for c in cells)))
    rs = [series(rows, c, ks, REF, "all_delay") for c in cells]
    ix = idx(len(ks))
    ev, od = np.array([s % 2 == 0 for s in ks]), np.array([s % 2 == 1 for s in ks])
    eff = {}
    for a in arms:
        if a == REF:
            continue
        ds = [series(rows, c, ks, a, "all_delay") - r for c, r in zip(cells, rs)]
        e = pooled(ds, rs)
        if e is None:
            eff[a] = {"e": None, "lo": None, "hi": None, "even": None, "odd": None}
            continue
        boot = np.mean([100.0 * np.median(d[ix], axis=1) / float(np.median(r)) for d, r in zip(ds, rs)], axis=0)
        lo, hi = np.percentile(boot, [2.5, 97.5])
        eff[a] = {"e": e, "lo": float(lo), "hi": float(hi), "even": pooled([d[ev] for d in ds], [r[ev] for r in rs]),
                  "odd": pooled([d[od] for d in ds], [r[od] for r in rs])}
    return {"kept": ks, "effects": eff, "worse": sorted(a for a, x in eff.items() if worse(x))}


def o1l(rows: dict, dropped: set, arms: list = GRID) -> dict:
    """§5.3: §6.2's statistics on T for each grid rule; the pick by the gate's lines, the loss as fallback. G1's P-R grid uses the
    same rule with its own arms (v5b6_g1.md §2.2)."""
    import search2
    out = {}
    for a in arms:
        cells, A, R = {}, {}, {}
        for c in s2.TUNE:
            ce = c["id"]
            ss = [s for s in s2.SEEDS_T if f"{ce}|{s}" not in dropped and f"{ce}|{s}|{a}" in rows and f"{ce}|{s}|{REF}" in rows]
            cells[ce] = ss
            for s in ss:
                A[(ce, s)] = {k: v(rows[f"{ce}|{s}|{a}"], k) for k in search2.KEYS}
                R[(ce, s)] = {k: v(rows[f"{ce}|{s}|{REF}"], k) for k in search2.KEYS}
        p = search2.loss(A, R, cells)
        out[a] = {k: p[k] for k in ("C", "Bk", "D", "loss")}
    ok = sorted((a for a, p in out.items() if p["D"] <= 0.5 and p["Bk"] <= 5.0), key=lambda a: (out[a]["C"], a))
    if ok:
        return {"rules": out, "pick": ok[0], "fallback": False}
    return {"rules": out, "pick": min(sorted(out), key=lambda a: out[a]["loss"]), "fallback": True}


def medians(rows: dict, dropped: set) -> dict:
    by = {}
    for n, r in rows.items():
        if n.startswith("R|"):
            continue
        ce, s, a = n.rsplit("|", 2)
        if f"{ce}|{s}" not in dropped:
            by.setdefault(ce, {}).setdefault(a, []).append(r)
    return {ce: {a: {k: float(np.median([v(r, k) for r in rs])) for k in MEDIANS} for a, rs in arms.items()} for ce, arms in by.items()}


def table_r(rows: dict) -> dict:
    """§5.4, as T1107's stage R: per cell, share and level, the medians per step of braking at 3 m/s², close-following and vehicles."""
    by = {}
    for n, r in rows.items():
        if n.startswith("R|"):
            _, ce, sh, _, _ = n.split("|")
            by.setdefault(ce, {}).setdefault(str(float(sh)), {}).setdefault(str(float(r["q"])), []).append(r)
    val = lambda r, k: float(r.get(k) or 0.0)
    return {ce: {sh: {q: [round(float(np.median([val(r, k) / r["steps"] for r in rs])), d) for k, d in (("brake3", 3), ("E30", 3), ("N", 1))]
                      for q, rs in lv.items()} for sh, lv in shs.items()} for ce, shs in by.items()}


def reading(rows: dict, dropped: set) -> dict:
    cells = {n.split("|")[0] for n in rows}
    return {"o1": {c["id"]: o1_cell(rows, dropped, c["id"]) for c in O1_CELLS if c["id"] in cells},
            "equal_delay": equal_delay(rows, dropped), "o1l": o1l(rows, dropped), "medians": medians(rows, dropped), "r": table_r(rows)}


def void_cells(res: dict) -> list:
    """§7 (as stage 1): a cell with more than 4 of T's 40 scenarios dropped is void; its sets decide nothing."""
    return sorted(ce for ce, x in res["o1"].items() if len(x["kept"]) < len(s2.SEEDS_T) - 4)


def load(out: Path) -> tuple:
    rows = {}
    for line in (out / "s2.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            rows[r["name"]] = r
    return rows, set(json.loads((out / "drops.json").read_text()).get("dropped_scenarios", []))


def differ(x, y, path: str = "") -> list:
    """Paths where two JSON values differ by more than 1e-9."""
    if isinstance(x, dict) and isinstance(y, dict):
        if set(x) != set(y):
            return [f"{path}: keys {sorted(set(x) ^ set(y))[:5]}"]
        return [p for k in x for p in differ(x[k], y[k], f"{path}/{k}")]
    if isinstance(x, list) and isinstance(y, list):
        return [f"{path}: lengths"] if len(x) != len(y) else [p for i, (a, b) in enumerate(zip(x, y)) for p in differ(a, b, f"{path}/{i}")]
    if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool) and not isinstance(y, bool):
        return [] if abs(x - y) <= 1e-9 else [f"{path}: {x} {y}"]
    return [] if x == y else [f"{path}: {x!r} {y!r}"]


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "compare":
        o = Path(sys.argv[2])
        a = json.loads((o / "reading2.json").read_text())
        a.pop("void", None)
        d = differ(a, json.loads((o / "reading2_b.json").read_text()))
        print("readers agree" if not d else f"READERS DIFFER: {d[:10]}", flush=True)
        sys.exit(1 if d else 0)
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    o = Path(sys.argv[1])
    res = reading(*load(o))
    res["void"] = void_cells(res)
    (o / "reading2.json").write_text(json.dumps(res, indent=1, sort_keys=True))
    if res["void"]:
        print(f"void cells: {res['void']}", flush=True)
    for ce, x in res["o1"].items():
        print(f"{ce}: best rules {len(x['set'])}, clearly slower than f08 {x['worse']} (tuning rows)", flush=True)
    print(f"G1h equal delay, pooled: slower {res['equal_delay']['worse']}; O1-L pick {res['o1l']['pick']}"
          f"{' (fallback)' if res['o1l']['fallback'] else ''}", flush=True)
