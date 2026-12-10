"""Plant c4, stage 0 (protocol docs/local/research/protocols/v5b5_s01.md §6): the judges of checks C1-C10 on what s01.py stage0
wrote. A check whose rows or traces are missing fails and says so.
usage: checks01.py OUT   (judges again from OUT and prints; s01.py stage0 calls judge itself)"""
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

LANE_TOL = 0.01     # m; netconvert writes lengths to the centimetre
R445_LANE = (444.0, 446.0)
C4_Z = 3.0
C6_BAR, C6_MAX = 10.0, 3     # worst-minute mean entry backlog in vehicles; scenarios of 20 allowed above it
C7_MIN, C7_PRESENT = 2.0, 10.0
C10_SHARE = 0.98
C10_TARGET = {"f09": (2, 0.9), "f11": (1, 1.1)}
_MISSING = object()


def differing(a: dict, b: dict, skip=("name",)) -> list:
    """Keys whose values differ; a key present in one row only differs."""
    return sorted(k for k in set(a) | set(b) if k not in skip and a.get(k, _MISSING) != b.get(k, _MISSING))


def result(ok: bool, note: str, **kw) -> dict:
    return {"pass": bool(ok), "note": note, **kw}


def c1(rows: dict, stored: list) -> dict:
    """Every stored key of each stored row equal in the fresh row; keys only the fresh row has are counted, not compared."""
    missing = [o["name"] for o in stored if o["name"] not in rows]
    diff = {o["name"]: [k for k in o if rows[o["name"]].get(k, _MISSING) != o[k]] for o in stored if o["name"] in rows}
    diff = {k: v for k, v in diff.items() if v}
    added = sorted({k for o in stored if o["name"] in rows for k in set(rows[o["name"]]) - set(o)})
    return result(not missing and not diff and len(stored) == 12, f"{len(stored) - len(missing)} of {len(stored)} rows; differing {diff}; "
                  f"missing {missing}; {len(added)} keys only in fresh rows", differ=diff, missing=missing, added=added)


def c2(rows: dict, cell: str, seeds, arms=("nc", "f08")) -> dict:
    pairs = [(f"C2|{cell}|{s}|{a}", f"C2|{cell}|{s}|{a}~absent") for s in seeds for a in arms]
    missing = [n for p in pairs for n in p if n not in rows]
    diff = {p[0]: differing(rows[p[0]], rows[p[1]], ("name", "cfg")) for p in pairs if not set(p) & set(missing)}
    diff = {k: v for k, v in diff.items() if v}
    return result(not missing and not diff, f"{len(pairs)} pairs; differing {diff}; missing {missing}", differ=diff, missing=missing)


def c3(lanes: dict) -> dict:
    """On R445 the acceleration lanes 3a_0 and 4a_0 are equal and 444-446 m; every lane outside edges 3a and 4a keeps its R295 length.
    The other lanes of 3a and 4a are printed."""
    a, b = lanes["R295"], lanes["R445"]
    same_ids = set(a) == set(b)
    l3, l4 = b.get("3a_0", math.nan), b.get("4a_0", math.nan)
    acc = abs(l3 - l4) <= LANE_TOL and R445_LANE[0] <= l3 <= R445_LANE[1]
    off = {k: (a[k], b.get(k)) for k in a if k.rsplit("_", 1)[0] not in ("3a", "4a") and (k not in b or abs(b[k] - a[k]) > LANE_TOL)}
    rest = {k: (a[k], b.get(k)) for k in sorted(a) if k.rsplit("_", 1)[0] in ("3a", "4a") and k not in ("3a_0", "4a_0")}
    return result(same_ids and acc and not off, f"R445 3a_0 {l3:.2f} m, 4a_0 {l4:.2f} m; lane ids equal {same_ids}; lanes off their R295 "
                  f"length {off}; other 3a/4a lanes (R295, R445) {rest}", off=off)


def c4(inp: dict) -> dict:
    """Each route's share over the 20 scenarios within C4_Z standard errors of its setting; per scenario, the demand list without
    its routes (and the entry lane and ramp lane-change values that follow the route) equal across the ramp pairs."""
    worst, bad = 0.0, []
    for key, cnt in inp["counts"].items():
        p1, p2 = (int(x) / 100.0 for x in key.split("-"))
        n = sum(cnt.values())
        for r, p in (("ramp", p1), ("ramp2", p2), ("main", 1.0 - p1 - p2)):
            z = (cnt.get(r, 0) / n - p) / math.sqrt(p * (1.0 - p) / n)
            worst = max(worst, abs(z))
            if abs(z) > C4_Z:
                bad.append((key, r, round(z, 2)))
    lists = list(inp["lists"].values())
    same = all(x == lists[0] for x in lists)
    return result(not bad and same and len(lists) == 10, f"{len(lists)} ramp pairs; largest |z| {worst:.2f}; over {C4_Z}: {bad}; lists equal across pairs {same}",
                  worst_z=worst)


def c5(rows: dict, traces: dict, cells: dict, seeds, arms=("f08", "LP-F"), t5_cell: str = "") -> dict:
    """No applied gap rises faster than the rate in any second; at the old rate the c4 rows equal the old plant's on every key but
    the configuration. The traced f08 rows at the new rate against C2's untraced ones are printed (the trace reads only)."""
    names = [f"C5|{cells[r]}|{s}|{a}" for r in cells for s in seeds for a in arms]
    missing = [n for n in names if n not in rows or n not in traces]
    over = {n: traces[n]["n_over"] for n in names if n in traces and traces[n]["n_over"]}
    empty = [n for n in names if n in traces and not traces[n]["n_rise"]]
    old = [(f"C5|{cells['old']}|{s}|{a}", f"C5|old|{s}|{a}") for s in seeds for a in arms]
    missing += [o for _, o in old if o not in rows]
    diff = {n: differing(rows[n], rows[o], ("name", "cfg")) for n, o in old if n in rows and o in rows}
    diff = {k: v for k, v in diff.items() if v}
    rise = max((traces[n]["max_rise"] for n in names if n in traces), default=math.nan)
    ro = {s: len(differing(rows[f"C5|{cells['new']}|{s}|f08"], rows[f"C2|{t5_cell}|{s}|f08"], ("name", "cfg")))
          for s in seeds if f"C5|{cells['new']}|{s}|f08" in rows and f"C2|{t5_cell}|{s}|f08" in rows}
    return result(not missing and not over and not empty and not diff, f"largest rise {rise:.4f} s per second; seconds over the rate {over}; "
                  f"traces without a rise {empty}; old rate against the old plant differing {diff}; missing {missing}; "
                  f"traced against untraced f08 at the new rate, differing keys per seed {ro} (printed)", differ=diff, over=over, read_only=ro)


def worst_backlog(row: dict, ramp: int) -> float:
    return max(row["m_minute"][f"ramp{ramp}_pending"]) / 60.0


def c6(rows: dict, cell_of, roads, highs, seeds) -> dict:
    """A level passes if, on both roads and with either ramp high, at most C6_MAX of the scenarios have a worst-minute mean entry
    backlog above C6_BAR on the high ramp; a missing row counts as above. The high level is the largest level that passes."""
    table, passing = {}, []
    for h in highs:
        ok = True
        for road in roads:
            for k, (p1, p2) in ((1, (h, 10)), (2, (10, h))):
                ce = cell_of(road, p1, p2)
                n = sum(1 for s in seeds if f"C6|{ce}|{s}|nc" not in rows or worst_backlog(rows[f"C6|{ce}|{s}|nc"], k) > C6_BAR)
                table[f"{ce} ramp {k}"] = n
                ok &= n <= C6_MAX
        if ok:
            passing.append(h)
    high = max(passing) if passing else None
    return result(high is not None, f"scenarios above {C6_BAR:g} of {len(list(seeds))} per cell and high ramp {table}; passing levels {passing}; high level {high}",
                  high=high, table=table)


def c7(traces: dict, names: list, rows: dict, ref: dict) -> dict:
    """No car decides twice within C7_MIN s; every car present for C7_PRESENT s has decided; a level moves at most one step per
    decision. Printed: the longest time without a decision while present, and f08's level shares on the two clocks."""
    missing = [n for n in names if n not in traces]
    close, silent, moves, longest = {}, {}, {}, 0.0
    for n in names:
        if n not in traces:
            continue
        tr = traces[n]
        moves[n] = tr["max_move"]
        for v, c in tr["cars"].items():
            d = sorted(c["dec"])
            gaps = [b - a for a, b in zip(d, d[1:])]
            if gaps and min(gaps) < C7_MIN - 1e-9:
                close[n] = close.get(n, 0) + 1
            if c["last"] - c["first"] >= C7_PRESENT - 1e-9 and not d:
                silent[n] = silent.get(n, 0) + 1
            if d:
                longest = max([longest, d[0] - c["first"], c["last"] - d[-1]] + gaps)
    big = {n: m for n, m in moves.items() if m > 1}
    shares = {n: level_shares(rows[n]) for n in [*ref, *ref.values()] if n in rows}
    return result(not missing and not close and not silent and not big, f"cars deciding twice within {C7_MIN:g} s {close}; cars present "
                  f"{C7_PRESENT:g} s without a decision {silent}; level moves over one step {big}; longest present time without a decision "
                  f"{longest:.1f} s; f08 level shares, event clock against 10-s clock {shares} (printed); missing {missing}", longest=longest)


def level_shares(row: dict) -> list:
    """Share of bound seconds at each level, the zones pooled (row key lv: zones x levels)."""
    lv = row.get("lv") or []
    n = len(lv) // 3
    tot = [sum(lv[z * n + k] for z in range(3)) for k in range(n)]
    s = sum(tot)
    return [round(x / s, 4) for x in tot] if s else []


def c8(rows: dict, names: list) -> dict:
    missing = [n for b in names for n in (b, f"{b}~2") if n not in rows]
    diff = {b: differing(rows[b], rows[f"{b}~2"]) for b in names if b in rows and f"{b}~2" in rows}
    diff = {k: v for k, v in diff.items() if v}
    return result(not missing and not diff, f"{len(names)} pairs; differing {diff}; missing {missing}", differ=diff)


def c9(rows: dict, traces: dict, pairs: list) -> dict:
    """pairs: (na name, nc name). No automated car in the network in any second; the delay against no control is printed."""
    missing = [a for a, _ in pairs if a not in traces or a not in rows]
    alks = {a: traces[a]["alks_s"] for a, _ in pairs if a in traces}
    delay = {a: (rows[a]["all_delay"], rows[b]["all_delay"]) for a, b in pairs if a in rows and b in rows}
    return result(not missing and not any(alks.values()), f"automated vehicle-seconds {alks}; delay without automated cars against no control {delay} "
                  f"(printed); missing {missing}", alks=alks)


def c10(traces: dict, names: dict) -> dict:
    """names: trace name -> arm. A settled second is a bound car's second at the arm's level; the applied gap must be the arm's gap
    in at least C10_SHARE of them."""
    missing = [n for n in names if n not in traces]
    share = {}
    for n, a in names.items():
        if n not in traces:
            continue
        lev, gap = C10_TARGET[a]
        h = traces[n]["hist"]
        settled = sum(c for k, c in h.items() if int(k.split(":")[0]) == lev)
        share[n] = h.get(f"{lev}:{gap:.3f}", 0) / settled if settled else 0.0
    low = {n: s for n, s in share.items() if s < C10_SHARE}
    return result(not missing and not low, f"share of settled seconds at the arm's gap {share}; missing {missing}", share=share)


def load_rows(f: Path) -> dict:
    out = {}
    if f.exists():
        for line in f.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["name"]] = r
    return out


def load_traces(d: Path) -> dict:
    return {p.stem.replace("__", "|"): json.loads(p.read_text()) for p in sorted(d.glob("*.json"))} if d.exists() else {}


def judge(out: Path) -> dict:
    import s01
    rows, traces = load_rows(out / "stage0.jsonl"), load_traces(out / "trace")
    two = list(s01.SEEDS_SMOKE)[:2]
    t5, t20, t445 = s01.twin()["id"], s01.twin(rate=s01.RATE_OLD)["id"], s01.twin("R445")["id"]
    stored = json.loads(s01.C1_ROWS.read_text())["rows"]
    res = {
        "C1": c1(rows, stored),
        "C2": c2(rows, t5, two),
        "C3": c3(json.loads((out / "c3.json").read_text())),
        "C4": c4(json.loads((out / "c4.json").read_text())),
        "C5": c5(rows, traces, {"new": t5, "old": t20}, two, t5_cell=t5),
        "C6": c6(rows, lambda r, a, b: s01.cell(r, a, b, s01.RATE_NEW)["id"], s01.ROADS, s01.HIGH_TRY, s01.SEEDS_SMOKE),
        "C7": c7(traces, [f"C7|{t5}|{s}|{a}" for s in two for a in ("AP", "f08~clock")], rows,
                 {f"C7|{t5}|{s}|f08~clock": f"C2|{t5}|{s}|f08" for s in two}),
        "C8": c8(rows, [f"C8|{t445}|{two[0]}|{a}" for a in ("nc", "f08", "LP-F")]),
        "C9": c9(rows, traces, [(f"C9|{t5}|{s}|na", f"C2|{t5}|{s}|nc") for s in two]),
        "C10": c10(traces, {f"C10|{t5}|{s}|{a}": a for s in two for a in ("f09", "f11")}),
    }
    return {"checks": res, "high": res["C6"]["high"], "pass": all(r["pass"] for r in res.values())}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    r = judge(Path(sys.argv[1]))
    for k, x in r["checks"].items():
        print(f"{'PASS' if x['pass'] else 'FAIL'} {k}: {x['note']}")
    print(f"high level {r['high']}; stage 0 {'PASS' if r['pass'] else 'FAIL'}")
