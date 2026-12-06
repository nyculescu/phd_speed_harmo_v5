"""Gap level by speed: replay of stored benchmark runs with a read-only counter of each bound car's speed (decision V821).
The pick is fixed: the nominal scenario of the N lowest benchmark seeds under every arm except no control, which commands no
level. Each job is its stored row's own name, cfg, q and seed. The counter wraps the 1-s gap update and counts exactly where the
row's own `lv` counter counts (an automated car whose command binds, after warm-up), by speed bin, commanded level and applied
gap. A fresh row must equal its stored row on every stored key; it may add `health` and `spd_lv`, and the counter's totals per
level must equal the row's `lv`. Only rows that pass are read.
usage:
  speed_levels.py pick OUT [--scenarios N] [--stored ROWS]: writes OUT/stored.jsonl, the rows to ship
  speed_levels.py run OUT --workers W: runs what OUT/fresh.jsonl lacks, a failed run once more, then compares
  speed_levels.py compare OUT
  speed_levels.py read OUT"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "analysis" / "t1107", ROOT / "analysis" / "t1116", ROOT):     # t1116 ahead of t1107, so `study` is T1116's
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import replay_health as rh     # noqa: E402

SCENARIOS = 100
SKIP = ("nc",)
LEVELS = (1.6, 1.2, 1.0, 0.8)
BIN_KMH = 10.0
N_SPEED = 14     # 0-10, ..., 120-130 and the last bin for 130 km/h and above
GAPS = tuple(round(0.8 + 0.1 * i, 1) for i in range(9))     # applied gap 0.8-1.6 s in 0.1-s steps
KEY = "spd_lv"
GROUPS = {"lr400_16_1": "LA", "3ex1": "ZR1", "3ex2": "ZR2", "MPC-F2": "PRS"}
# UN R157 (00 and 01 series) 5.2.3.3: minimum time gap of an ALKS by speed, up to 60 km/h
R157 = ((7.2, 1.0), (10.0, 1.1), (20.0, 1.2), (30.0, 1.3), (40.0, 1.4), (50.0, 1.5), (60.0, 1.6))


def speed_bin(v_ms: float) -> int:
    return min(int(v_ms * 3.6 // BIN_KMH), N_SPEED - 1)


def gap_bin(tau: float) -> int:
    return min(max(int(round((tau - GAPS[0]) / 0.1)), 0), len(GAPS) - 1)


def empty() -> dict:
    return {"cmd": [[0] * len(LEVELS) for _ in range(N_SPEED)], "app": [[0] * len(GAPS) for _ in range(N_SPEED)]}


def group(arm: str) -> str:
    if arm.startswith("V0c"):
        return "LP-F"
    if arm.startswith("M5c"):
        return "LP-R"
    return GROUPS.get(arm, arm)


def counted(j: tuple) -> dict:
    """One run with the counter; the gap update itself is unchanged."""
    import libsumo as ls
    from v5b2.freeway import environments as be
    from v5b2.freeway import evaluate as ps
    h, orig = empty(), be.CavEnv._v2v

    def v2v(self):
        orig(self)
        if self.ep.get("lv") is None:     # the row's lv counter does not count during warm-up either
            return
        for v in self.on & set(ls.vehicle.getIDList()):
            b = speed_bin(ls.vehicle.getSpeed(v))
            h["cmd"][b][self._hw_level(v, self.lvl.get(v, 0))] += 1
            h["app"][b][gap_bin(self.v2v_cur.get(v, be.ALKS_TAU0))] += 1

    be.CavEnv._v2v = v2v
    try:
        row = ps.run_one(j)
    finally:
        be.CavEnv._v2v = orig
    row[KEY] = h
    return row


def lv_per_level(lv: list) -> list:
    return [sum(lv[z * len(LEVELS) + i] for z in range(len(lv) // len(LEVELS))) for i in range(len(LEVELS))]


def check_row(new: dict, old: dict) -> list:
    """Problems of one fresh row against its stored row; empty if it passes."""
    if KEY not in new:
        return [f"no {KEY}"]
    h = new[KEY]
    rest = {k: v for k, v in new.items() if k != KEY}
    out = [f"{k}: stored {rh.short(a)}, fresh {rh.short(b)}" for k, a, b in rh.differences(rest, old)]
    per = [sum(r[i] for r in h["cmd"]) for i in range(len(LEVELS))]
    if "lv" in old and per != lv_per_level(old["lv"]):
        out.append(f"counter per level {per} differs from lv {lv_per_level(old['lv'])}")
    if sum(map(sum, h["cmd"])) != sum(map(sum, h["app"])):
        out.append("commanded and applied totals differ")
    return out


def pick(rows: list, n: int) -> list:
    return [r for r in rh.pick(rows, n) if rh.parts(r["name"])[2] not in SKIP]


def fresh_rows(out: Path) -> dict:
    f = out / "fresh.jsonl"
    rows = {}
    if f.exists():
        for x in f.read_text().splitlines():
            try:
                r = json.loads(x)
            except json.JSONDecodeError:
                continue
            rows[r["name"]] = r
    return rows


def compare(out: Path) -> dict:
    picked = [json.loads(x) for x in (out / "stored.jsonl").read_text().splitlines()]
    fresh = fresh_rows(out)
    bad = {}
    for r in picked:
        n = r["name"]
        bad[n] = ["absent"] if n not in fresh else check_row(fresh[n], r)
    failed = {n: p for n, p in bad.items() if p}
    res = {"picked": len(picked), "fresh": sum(r["name"] in fresh for r in picked), "exact": len(picked) - len(failed),
           "failed": dict(list(failed.items())[:20]), "ok": not failed}
    (out / "compare.json").write_text(json.dumps(res, indent=1))
    print(f"{res['exact']} of {res['picked']} rows repeat their stored row and match lv; " + ("PASS" if res["ok"] else f"FAIL {list(failed.items())[:3]}"), flush=True)
    return res


def r157_min(kmh: float) -> float:
    """The table's value at the highest listed speed not above kmh; 1.0 s below 7.2 km/h."""
    m = R157[0][1]
    for s, t in R157:
        if kmh >= s:
            m = t
    return m


def reading(picked: list, fresh: dict) -> dict:
    """Shares per controller group over the rows that pass."""
    agg = {}
    for r in picked:
        n = r["name"]
        if n not in fresh or check_row(fresh[n], r):
            continue
        g = agg.setdefault(group(rh.parts(n)[2]), {"rows": 0, **empty()})
        g["rows"] += 1
        for k in ("cmd", "app"):
            for b, row in enumerate(fresh[n][KEY][k]):
                g[k][b] = [x + y for x, y in zip(g[k][b], row)]
    res = {}
    for name, g in agg.items():
        tot = sum(map(sum, g["cmd"]))
        by_speed = []
        for b in range(N_SPEED):
            n = sum(g["cmd"][b])
            lo = b * BIN_KMH
            by_speed.append({"kmh": f"{lo:.0f}-{lo + BIN_KMH:.0f}" if b < N_SPEED - 1 else f"{lo:.0f}+", "share_of_bound": n / tot if tot else 0.0,
                             "levels": [x / n if n else 0.0 for x in g["cmd"][b]]})
        low = [b for b in range(N_SPEED) if (b + 1) * BIN_KMH <= 60]     # bins wholly within the R157 table
        hi = [b for b in range(N_SPEED) if b * BIN_KMH >= 80]
        k08 = LEVELS.index(0.8)
        at08 = sum(g["cmd"][b][k08] for b in range(N_SPEED))
        below_r157 = sum(x for b in low for i, x in enumerate(g["app"][b]) if GAPS[i] < r157_min(b * BIN_KMH) - 1e-9)
        res[name] = {"rows": g["rows"], "bound": tot, "by_speed": by_speed,
                     "share_08_at_or_below_60": sum(g["cmd"][b][k08] for b in low) / at08 if at08 else 0.0,
                     "share_08_80_and_above": sum(g["cmd"][b][k08] for b in hi) / at08 if at08 else 0.0,
                     "applied_below_r157_table_share_of_bound": below_r157 / tot if tot else 0.0,
                     "applied_below_0.9_at_80_and_above_share_of_bound": sum(g["app"][b][0] for b in hi) / tot if tot else 0.0}
    return res


def read(out: Path) -> int:
    picked = [json.loads(x) for x in (out / "stored.jsonl").read_text().splitlines()]
    res = reading(picked, fresh_rows(out))
    (out / "reading.json").write_text(json.dumps(res, indent=1))
    for name in ("LP-F", "LP-R", "LA", "ZR1", "ZR2", "PRS"):
        if name not in res:
            continue
        r = res[name]
        print(f"== {name}: {r['rows']} rows, bound vehicle-seconds {r['bound']}")
        print("   km/h | share of bound time | 1.6 / 1.2 / 1.0 / 0.8 s")
        for s in r["by_speed"]:
            if s["share_of_bound"] > 0:
                print(f"   {s['kmh']:>7} | {s['share_of_bound'] * 100:5.1f} % | " + " / ".join(f"{x * 100:4.1f}" for x in s["levels"]))
        print(f"   0.8 s commanded: {r['share_08_at_or_below_60'] * 100:.1f} % at 0-60 km/h, {r['share_08_80_and_above'] * 100:.1f} % at 80 km/h and above; "
              f"applied gap below the R157 table (0-60 km/h, bin's lower edge): {r['applied_below_r157_table_share_of_bound'] * 100:.1f} % of bound time; "
              f"applied 0.8 s at 80 km/h and above: {r['applied_below_0.9_at_80_and_above_share_of_bound'] * 100:.1f} % of bound time", flush=True)
    return 0


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("pick", "run", "compare", "read"))
    ap.add_argument("out", type=Path)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--stored", type=Path, default=rh.STORED)
    ap.add_argument("--scenarios", type=int, default=SCENARIOS)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    if a.mode == "pick":
        picked = pick(rh.load(a.stored), a.scenarios)
        f = a.out / "stored.jsonl"
        f.write_text("".join(json.dumps(r) + "\n" for r in picked))
        seeds = sorted({r["seed"] for r in picked})
        print(f"{len(picked)} stored rows: seeds {seeds[0]}-{seeds[-1]}, {len(picked) // len(seeds)} arms; {f} SHA-256 {rh.hashlib.sha256(f.read_bytes()).hexdigest()}")
        return 1 if rh.models_bad(rh.model_files(picked)) else 0
    if a.mode == "run":
        if not a.workers or a.workers < 1:
            raise SystemExit("run needs --workers W")
        picked = [json.loads(x) for x in (a.out / "stored.jsonl").read_text().splitlines()]
        if rh.models_bad(rh.model_files(picked)):
            return 1
        from evaluate_slice import done_names, run
        f = a.out / "fresh.jsonl"
        done = done_names(f)
        todo = [rh.job(r, str(a.out / "rd")) for r in picked if r["name"] not in done]
        print(f"{len(picked)} picked, {len(todo)} runs to do, {a.workers} workers", flush=True)
        (a.out / "cpu.txt").write_text(rh.this_cpu() + "\n")
        failed = run(todo, f, a.workers, fn=counted)
        lost = run(failed, f, a.workers, fn=counted) if failed else []
        print(f"failed once {len(failed)}, failed twice {[j[0] for j in lost]}", flush=True)
    return 0 if compare(a.out)["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
