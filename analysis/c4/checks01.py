"""Plant c4, stage 0 (protocol docs/local/research/protocols/v5b5_s01.md §6): the judges of checks C1-C11, and the C6b report, on
what s01.py stage0 wrote. A check whose rows or traces are missing fails and says so.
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
C1_ROWS, C4_PAIRS = 24, 24
C4_Z = 3.0
C6_BAR, C6_HEAVY_MAX = 10.0, 2     # worst-minute mean entry backlog in vehicles; heavy scenarios allowed above it, none of the others
RISE_TOL = 1e-6
C7_MIN, C7_PRESENT, C7_MAX = 2.0, 10.0, 10.0
C10_SHARE = 0.98
C10_TARGET = {"f09": (3, 0.9), "f11": (2, 1.1)}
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
    return result(not missing and not diff and len(stored) == C1_ROWS, f"{len(stored) - len(missing)} of {len(stored)} rows; differing {diff}; "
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
    return result(not bad and same and len(lists) == C4_PAIRS, f"{len(lists)} ramp pairs; largest |z| {worst:.2f}; over {C4_Z}: {bad}; lists equal across pairs {same}",
                  worst_z=worst)


def c5(rows: dict, traces: dict, cells: dict, rates: dict, seeds, arms=("f08", "LP-F"), t5_cell: str = "") -> dict:
    """Each run reads its cell's rate in the plant; no applied gap rises faster than it in any second, and per rate some gap rises
    at it; at the old rate the c4 rows equal the old plant's on every key but the configuration; the traced f08 rows at the new rate
    equal C2's untraced ones (the trace reads only). cells: {"new": id, "old": id}, rates: the same keys -> rate."""
    names = [f"C5|{cells[r]}|{s}|{a}" for r in ("new", "old") for s in seeds for a in arms]
    rate_of = {f"C5|{cells[r]}|{s}|{a}": rates[r] for r in ("new", "old") for s in seeds for a in arms}
    missing = [n for n in names if n not in rows or n not in traces]
    wrong = {n: traces[n]["rate"] for n in names if n in traces and (traces[n]["rate"] is None or abs(traces[n]["rate"] - rate_of[n]) > 1e-12)}
    over = {n: traces[n]["n_over"] for n in names if n in traces and traces[n]["n_over"]}
    empty = [n for n in names if n in traces and not traces[n]["n_rise"]]
    rise = {r: max((traces[n]["max_rise"] for n in names if n in traces and rate_of[n] == rates[r]), default=math.nan) for r in ("new", "old")}
    slow = {r: x for r, x in rise.items() if not abs(x - rates[r]) <= RISE_TOL}
    old = [(f"C5|{cells['old']}|{s}|{a}", f"C5|old|{s}|{a}") for s in seeds for a in arms]
    missing += [o for _, o in old if o not in rows]
    diff = {n: differing(rows[n], rows[o], ("name", "cfg")) for n, o in old if n in rows and o in rows}
    diff = {k: v for k, v in diff.items() if v}
    ro_pairs = [(f"C5|{cells['new']}|{s}|f08", f"C2|{t5_cell}|{s}|f08") for s in seeds]
    missing += [n for p in ro_pairs for n in p if n not in rows]
    ro = {a: differing(rows[a], rows[b], ("name", "cfg")) for a, b in ro_pairs if a in rows and b in rows}
    ro = {k: v for k, v in ro.items() if v}
    ok = not missing and not wrong and not over and not empty and not slow and not diff and not ro
    return result(ok, f"rate read in the plant, where it differs from the cell's {wrong}; largest rise per rate "
                  f"{ {rates[r]: round(x, 6) for r, x in rise.items()} } s per second, short of the rate {slow}; seconds over the rate {over}; "
                  f"traces without a rise {empty}; old rate against the old plant differing {diff}; traced against untraced f08 at the new "
                  f"rate differing {ro}; missing {missing}", differ=diff, over=over, read_only=ro, rise={str(rates[r]): x for r, x in rise.items()})


def worst_backlog(row: dict, ramp: int) -> float:
    return max(row["m_minute"][f"ramp{ramp}_pending"]) / 60.0


def c6(rows: dict, cell_of, roads, highs, seeds, heavy: set) -> dict:
    """A level passes if, on both roads and with either ramp high, at most C6_HEAVY_MAX of the heavy scenarios and none of the others
    have a worst-minute mean entry backlog above C6_BAR on the high ramp; a missing row counts as above. The high level is the
    largest tried level such that it and every lower tried level pass; if none, stage 0 fails and the author decides."""
    table, ok_of = {}, {}
    for h in sorted(highs):
        ok = True
        for road in roads:
            for k, (p1, p2) in ((1, (h, 10)), (2, (10, h))):
                ce = cell_of(road, p1, p2)
                b = {s: worst_backlog(rows[f"C6|{ce}|{s}|nc"], k) if f"C6|{ce}|{s}|nc" in rows else math.inf for s in seeds}
                hv = sum(b[s] > C6_BAR for s in seeds if s in heavy)
                lt = sum(b[s] > C6_BAR for s in seeds if s not in heavy)
                table[f"{ce} ramp {k}"] = {"heavy_above": hv, "other_above": lt, "max": round(max(b.values()), 2),
                                           "median": round(sorted(b.values())[len(b) // 2], 2)}
                ok &= hv <= C6_HEAVY_MAX and lt == 0
        ok_of[h] = ok
    passing = []
    for h in sorted(highs):
        if not ok_of[h]:
            break
        passing.append(h)
    high = max(passing) if passing else None
    return result(high is not None, f"per cell and high ramp, scenarios above {C6_BAR:g} vehicles (heavy of {len(heavy)}, others of "
                  f"{len(list(seeds)) - len(heavy)}), largest and median backlog {table}; pass by level {ok_of}; chain from the lowest {passing}; high level {high}",
                  high=high, table=table)


def c6b(rows: dict, names: list) -> dict:
    """Report only: the worst-minute mean main-line entry backlog of no control in the low cells."""
    have = {n: max(rows[n]["m_main_pending_min"]) / 60.0 for n in names if n in rows}
    by = {}
    for n, x in have.items():
        by.setdefault(n.split("|")[1], []).append(x)
    tab = {ce: {"median": round(sorted(v)[len(v) // 2], 2), "max": round(max(v), 2), "above": sum(x > C6_BAR for x in v), "n": len(v)}
           for ce, v in by.items()}
    return result(True, f"main-line entry, worst-minute mean backlog in vehicles {tab}; missing {[n for n in names if n not in rows]} "
                  "(report only)", table=tab, report=True)


def c7(traces: dict, names: list, rows: dict, ref: dict, ap: list) -> dict:
    """Each trace holds cars and decisions; no present car waits more than C7_MAX s for a decision; in AP's traces some decisions
    come sooner than C7_MAX s after the car's last one (events trigger). Printed: cars deciding twice within C7_MIN s, cars present
    C7_PRESENT s without a decision, level moves over one step (none can occur by construction), and f08's level shares on the
    two clocks."""
    missing = [n for n in names if n not in traces]
    close, silent, moves, longest = {}, {}, {}, 0.0
    empty = [n for n in names if n in traces and not any(c["dec"] for c in traces[n]["cars"].values())]
    lag = {n: traces[n]["lag"] for n in names if n in traces}
    late = {n: x for n, x in lag.items() if x > C7_MAX + 1e-6}
    early = {}
    for n in ap:
        if n in traces:
            g = [b - a for c in traces[n]["cars"].values() for a, b in zip(sorted(c["dec"]), sorted(c["dec"])[1:])]
            early[n] = round(sum(x < C7_MAX - 1e-9 for x in g) / len(g), 4) if g else 0.0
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
    no_event = [n for n in ap if early.get(n, 0.0) <= 0.0]
    ok = not missing and not empty and not late and not no_event
    return result(ok, f"traces without a decision {empty}; longest wait of a present car {lag} s, over {C7_MAX:g} s {late}; AP's share of "
                  f"decisions sooner than {C7_MAX:g} s after the last {early}, none in {no_event}; printed: cars deciding twice within "
                  f"{C7_MIN:g} s {close}, cars present {C7_PRESENT:g} s without a decision {silent}, level moves over one step {big}, longest "
                  f"gap between decisions {longest:.1f} s, f08 level shares, event clock against 10-s clock {shares}; missing {missing}",
                  longest=longest, lag=lag, early=early)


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
    """pairs: (na name, nc name). The trace read seconds and vehicles, and no automated car was in the network in any second; the
    delay against no control is printed."""
    missing = [a for a, _ in pairs if a not in traces or a not in rows]
    alks = {a: traces[a]["alks_s"] for a, _ in pairs if a in traces}
    seen = {a: (traces[a]["n_s"], traces[a]["veh_s"]) for a, _ in pairs if a in traces}
    dead = [a for a, (n, v) in seen.items() if not n or not v]
    delay = {a: (rows[a]["all_delay"], rows[b]["all_delay"]) for a, b in pairs if a in rows and b in rows}
    return result(not missing and not dead and not any(alks.values()), f"seconds and vehicle-seconds read {seen}, none in {dead}; automated "
                  f"vehicle-seconds {alks}; delay without automated cars against no control {delay} (printed); missing {missing}", alks=alks)


def c10(traces: dict, names: dict) -> dict:
    """names: trace name -> arm. A settled second is a bound car's second at the arm's level; the applied gap must be the arm's gap
    in at least C10_SHARE of them."""
    missing = [n for n in names if n not in traces]
    share, at = {}, {}
    for n, a in names.items():
        if n not in traces:
            continue
        lev, gap = C10_TARGET[a]
        h = traces[n]["hist"]
        settled = sum(c for k, c in h.items() if int(k.split(":")[0]) == lev)
        share[n] = h.get(f"{lev}:{gap:.3f}", 0) / settled if settled else 0.0
        at[n] = round(settled / sum(h.values()), 4) if h else 0.0
    low = {n: s for n, s in share.items() if s < C10_SHARE}
    return result(not missing and not low, f"share of settled seconds at the arm's gap {share}; share of bound seconds at the arm's level "
                  f"{at} (printed); missing {missing}", share=share, at_level=at)


def c11(rows: dict, names: list) -> dict:
    """Every arm on both roads: a row for each run, none with a fatal health code. Printed per run: delay, ttc3, b451, level shares
    and the share of bound seconds whose applied gap matched the level."""
    from v5b2.freeway import evaluate as ps
    missing = [n for n in names if n not in rows]
    fatal = {n: ps.health_fatal(rows[n]) for n in names if n in rows and ps.health_fatal(rows[n])}
    tab = {n: {"all_delay": round(r["all_delay"]), "ttc3": r.get("ttc3", 0), "b451": r["b451"], "lv": level_shares(r),
               "tau_match": round(r["tau_on_match"] / r["tau_on_n"], 4) if r.get("tau_on_n") else None}
           for n in names if (r := rows.get(n)) is not None}
    return result(not missing and not fatal, f"{len(names) - len(missing)} of {len(names)} runs; fatal {fatal}; missing {missing}; "
                  f"readings {tab} (printed)", fatal=fatal, table=tab)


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
    two = list(s01.TWO)
    t5, t20, t445 = s01.twin()["id"], s01.twin(rate=s01.RATE_OLD)["id"], s01.twin("R445")["id"]
    stored = json.loads(s01.C1_ROWS.read_text())["rows"]
    res = {
        "C1": c1(rows, stored),
        "C2": c2(rows, t5, two),
        "C3": c3(json.loads((out / "c3.json").read_text())),
        "C4": c4(json.loads((out / "c4.json").read_text())),
        "C5": c5(rows, traces, {"new": t5, "old": t20}, {"new": s01.RATE_NEW, "old": s01.RATE_OLD}, two, t5_cell=t5),
        "C6": c6(rows, lambda r, a, b: s01.cell(r, a, b, s01.RATE_NEW)["id"], s01.ROADS, s01.HIGH_TRY, s01.SEEDS_SMOKE,
                 {s for s in s01.SEEDS_SMOKE if s01.heavy(s)}),
        "C6b": c6b(rows, [f"C6b|{s01.cell(r, p, p, s01.RATE_NEW)['id']}|{s}|nc" for r in s01.ROADS for p in (5, 10) for s in s01.SEEDS_SMOKE]),
        "C7": c7(traces, [f"C7|{t5}|{s}|{a}" for s in two for a in ("AP", "f08~clock")], rows,
                 {f"C7|{t5}|{s}|f08~clock": f"C2|{t5}|{s}|f08" for s in two}, [f"C7|{t5}|{s}|AP" for s in two]),
        "C8": c8(rows, [f"C8|{t445}|{two[1]}|{a}" for a in ("nc", "f08", "LP-F")]),
        "C9": c9(rows, traces, [(f"C9|{t5}|{s}|na", f"C2|{t5}|{s}|nc") for s in two]),
        "C10": c10(traces, {f"C10|{t5}|{s}|{a}": a for s in two for a in ("f09", "f11")}),
        "C11": c11(rows, [f"C11|{ce['id']}|{s01.C11_SEED}|{a}" for ce in s01.c11_cells() for a in s01.ARMS]),
    }
    return {"checks": res, "high": res["C6"]["high"], "pass": all(r["pass"] for r in res.values() if not r.get("report"))}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    r = judge(Path(sys.argv[1]))
    for k, x in r["checks"].items():
        print(f"{'PASS' if x['pass'] else 'FAIL'} {k}: {x['note']}")
    print(f"high level {r['high']}; stage 0 {'PASS' if r['pass'] else 'FAIL'}")
