"""Plant c4, re-test of R445-20-10-t05 (protocol v5b5_s01.md §13): §7.2's room rule, read by both readers on the fresh seeds.
Writes OUT/retest.json. usage: retest01.py OUT"""
import json
import sys
from pathlib import Path

import read01 as ra
import read01_b as rb
import s01


def load(out: Path) -> tuple:
    rows = {}
    for line in (out / "s1r.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            rows[r["name"]] = r
    for n, r in rows.items():
        if lost := [k for k in ra.REQUIRED if k not in r]:
            raise SystemExit(f"row {n} lacks {lost}")
    return rows, set(json.loads((out / "drops.json").read_text()).get("dropped_scenarios", []))


def close(x, y) -> bool:
    if isinstance(x, dict):
        return isinstance(y, dict) and set(x) == set(y) and all(close(x[k], y[k]) for k in x)
    if isinstance(x, list):
        return isinstance(y, list) and len(x) == len(y) and all(close(a, b) for a, b in zip(x, y))
    if isinstance(x, float) or isinstance(y, float):
        return x is not None and y is not None and abs(x - y) <= 1e-9 * max(1.0, abs(x), abs(y))
    return x == y


def reading(rows: dict, dropped: set) -> dict:
    ce, seeds = s01.retest_cell()["id"], list(s01.SEEDS_RETEST)
    kept = [s for s in seeds if f"{ce}|{s}" not in dropped and all(f"{ce}|{s}|{a}" in rows for a in s01.RETEST_ARMS)]
    gone = [s for s in seeds if f"{ce}|{s}" in dropped]
    if miss := [s for s in seeds if s not in kept and s not in gone]:
        raise SystemExit(f"seeds neither complete nor dropped: {miss}")
    res = {"cell": ce, "seeds": [seeds[0], seeds[-1]], "kept": len(kept), "dropped": gone, "void": len(seeds) - len(kept) > ra.MAX_LOST}
    if res["void"]:
        return res | {"room": False, "label": "void", "agree": True}
    a = ra.room(lambda arm, m: ra.values(rows, ce, kept, arm, m))
    b = rb.room_cell({s: {arm: rows[f"{ce}|{s}|{arm}"] for arm in s01.RETEST_ARMS} for s in kept}, kept)
    a, b = json.loads(json.dumps(a)), json.loads(json.dumps(b))
    return res | a | {"agree": close(a, b), "second": b}


def main(out: Path) -> int:
    res = reading(*load(out))
    (out / "retest.json").write_text(json.dumps(res, indent=1))
    k = "" if res["void"] else f"; K0 {res['K0']['holds']}, K1 {res['K1']['readings']}, LA floors {res['K2']['LA_floor']}"
    print(f"re-test {res['cell']}: {res['label']}, kept {res['kept']}{k}; readers agree {res['agree']}", flush=True)
    return 0 if res["agree"] else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
