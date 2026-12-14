"""Chapter 6 tables, drawn from the stored reading of the final benchmark. Reads only; runs no simulation.
usage: python3 ch06_tables.py [BASELINE_V6_DIR] > ch06_tables.md
       python3 ch06_tables.py --check FILE.qmd [FILE.qmd ...]     (every row of ch06_tables.md must stand in one of the files:
                                                                   chapter 6 and appendix B, which holds the operating-map tables)
Also writes ch06_operating_map.csv (every subset, pair and measure) beside this file."""
import csv
import glob
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECK = sys.argv[2:] if len(sys.argv) > 2 and sys.argv[1] == "--check" else None
BASE = Path(sys.argv[1]) if len(sys.argv) > 1 and not CHECK else Path("/home/catalin/work/phd/v5b1_runs/baseline_v6")
EXTRA = HERE.parents[2] / "local" / "research" / "t1116_extra" / "extra16.json"

NAMES = {"lr400_16_1": "LA", "3ex1": "ZR1", "3ex2": "ZR2", "MPC-F2": "PRS", "nc": "NC", "V0": "LP-F", "M5": "LP-R"}
MEASURES = {"delay": "Delay", "TTC < 3 s": "Close-following", "served": "Served", "braking harder than the limit": "Braking beyond the limit",
            "squared acceleration": "Squared acceleration", "jerk": "Jerk"}
SHORT = {"delay": "delay", "TTC < 3 s": "close-following", "served": "served", "braking harder than the limit": "braking",
         "squared acceleration": "squared acceleration", "jerk": "jerk"}
FLIP_KEYS = {"delay": "delay", "ttc3": "TTC < 3 s", "served": "served", "b451": "braking harder than the limit", "a2": "squared acceleration", "jerk": "jerk"}
NOT_READ = "collisions"     # the protocol's further line, which the texts do not read (brief, open decision 1)
SPLITS = {"share of automated cars": ["share 25-37.5 %", "share 37.5-50 %"],
          "mean demand": ["demand 4,500-5,000", "demand 5,000-5,500", "demand 5,500-6,000"],
          "direction of demand": ["rising demand", "falling demand"],
          "slowdown": ["with a slowdown", "no slowdown"]}
SIZES = {"share 25-37.5 %": 260, "share 37.5-50 %": 240, "demand 4,500-5,000": 125, "demand 5,000-5,500": 263, "demand 5,500-6,000": 112,
         "rising demand": 257, "falling demand": 243, "with a slowdown": 342, "no slowdown": 158}
LABEL = {"share 25-37.5 %": "25-37.5 %", "share 37.5-50 %": "37.5-50 %", "demand 4,500-5,000": "4,500-5,000 veh/h", "demand 5,000-5,500": "5,000-5,500 veh/h",
         "demand 5,500-6,000": "5,500-6,000 veh/h", "rising demand": "rising", "falling demand": "falling", "with a slowdown": "with a slowdown",
         "no slowdown": "no slowdown"}
OPP = ["lr400_16_1", "3ex1", "3ex2", "MPC-F2", "nc"]
TRAININGS = ["V0", "M5"]
# reading.md's medians table: stored column -> reader's heading (columns not listed are left out)
MEDIANS = {"delay": "Delay, veh-s", "served": "Served, vehicles", "TTC < 2 s": "TTC < 2 s, follower-s", "braking >= 3": "Braking of 3 m/s² or harder, veh-s",
           "braking at the limit or harder": "Braking at the limit or harder, veh-s", "braking harder than the limit": "Braking beyond the limit, veh-s",
           "jerk": "Jerk, m/s³", "squared acceleration": "Squared acceleration, m²/s⁴",
           "automated seconds over the limit": "Automated cars beyond the limit, every step, s"}


def num(x: float) -> str:
    s = f"{x:+.1f}"
    if s in ("-0.0", "+0.0"):
        return "0.0"
    return s.replace("-", "−")


def cell(p: dict) -> str:
    return f"{num(p['e'])} [{num(p['lo'])}, {num(p['hi'])}]" + (" (totals)" if p.get("totals") else "")


def unmet(pair: dict) -> list:
    return [m for m in pair["failed"] if m != NOT_READ]


def flips() -> dict:
    """(group, pair) -> {measure: repeats of 40 in which its reported condition was not met}, for conditions that change between repeats."""
    out = {}
    for f in sorted(glob.glob(str(BASE / "review_reading" / "flip_part*.json"))):
        for x in json.loads(Path(f).read_text()):
            sets = []
            for k, n in x["of_40"].items():
                inside = k[k.index("[") + 1:k.index("]")]
                lines = {FLIP_KEYS[a.strip()] for a in inside.split(",") if a.strip() and a.strip() != NOT_READ}
                sets.append((lines, n))
            every = set.union(*(s for s, _ in sets)) if sets else set()
            moving = {m for m in every if any(m not in s for s, _ in sets)}
            if moving:
                out[(x["group"], x["pair"])] = {m: sum(n for s, n in sets if m in s) for m in moving}
    return out


def table(head: list, rows: list) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def main() -> None:
    read = json.loads((BASE / "reading" / "reading.json").read_text())
    extra = json.loads(EXTRA.read_text())
    flip = flips()

    print("## Nominal: the learned trainings against each controller and no control\n")
    rows = []
    for o in OPP:
        for t in TRAININGS:
            p = read["nominal"][f"{t} vs {o}"]
            rows.append([NAMES[o], NAMES[t]] + [cell(p["per"][m]) for m in MEASURES] + [", ".join(SHORT[m] for m in unmet(p)) or "none"])
    print(table(["Opponent", "Training"] + list(MEASURES.values()) + ["Reported conditions not met"], rows))

    print("\n## Nominal: medians per run\n")
    lines = (BASE / "reading" / "reading.md").read_text().splitlines()
    i = lines.index("### Medians per run") + 2
    head = [c.strip() for c in lines[i].strip("|").split("|")]
    q = extra["close_following_quartiles"]
    body = []
    j = i + 2
    while j < len(lines) and lines[j].startswith("|"):
        c = dict(zip(head, (x.strip() for x in lines[j].strip("|").split("|"))))
        a = NAMES.get(c["arm"], c["arm"])
        row = [a]
        for k, h in MEDIANS.items():
            row.append(f"{round(float(c[k])):,}" if k == "delay" else c[k])
            if k == "served":
                row.append(" / ".join(f"{round(v):,}" if n != 1 else f"{v:,g}" for n, v in enumerate(q["PC" if a == "PRS" else a])))
        body.append(row)
        j += 1
    order = ["NC", "LA", "ZR1", "ZR2", "PRS", "LP-F", "LP-R"]
    body.sort(key=lambda r: order.index(r[0]))
    heads = ["Arm"]
    for k, h in MEDIANS.items():
        heads.append(h)
        if k == "served":
            heads.append("Close-following, follower-s (quartiles)")
    print(table(heads, body))

    print("\n## Nominal: every controller against no control\n")
    rows = []
    for a in ("LA", "ZR1", "ZR2"):
        p = extra["nominal_vs_no_control"][a]
        rows.append([a + " †"] + [cell(p[m]) for m in MEASURES])
    for a in ("MPC-F2", "V0", "M5"):
        p = read["nominal"][f"{a} vs nc"]["per"]
        rows.append([NAMES[a]] + [cell(p[m]) for m in MEASURES])
    print(table(["Controller"] + list(MEASURES.values()), rows))

    full = []
    for name, groups in SPLITS.items():
        print(f"\n## Operating map by {name}\n")
        rows = []
        for g in groups:
            for o in OPP:
                r = [f"{LABEL[g]} ({SIZES[g]})", NAMES[o]]
                notes = []
                for t in TRAININGS:
                    pair = f"{t} vs {o}"
                    p = read["regimes"][g][pair]
                    mark = flip.get((g, pair), {})
                    for m in ("delay", "TTC < 3 s", "braking harder than the limit"):
                        r.append(cell(p["per"][m]) + (" ‡" if m in mark else ""))
                    u = [SHORT[m] + (" ‡" if m in mark else "") for m in unmet(p)]
                    u += [f"{SHORT[m]} met ‡" for m in mark if m not in unmet(p) and m not in ("delay", "TTC < 3 s", "braking harder than the limit")]
                    notes.append(f"{NAMES[t]}: " + (", ".join(u) or "none"))
                    for m in MEASURES:
                        x = p["per"][m]
                        full.append([g, SIZES[g], NAMES[t], NAMES[o], MEASURES[m], round(x["e"], 3), round(x["lo"], 3), round(x["hi"], 3),
                                     int(bool(x.get("totals"))), int(m in unmet(p)), mark.get(m, "")])
                r.append("none" if all(n.endswith(": none") for n in notes) else "; ".join(notes))
                rows.append(r)
        print(table(["Subset (scenarios)", "Opponent", "LP-F delay", "LP-F close-following", "LP-F braking", "LP-R delay", "LP-R close-following",
                     "LP-R braking", "Reported conditions not met"], rows))

    print("\n## Cells that change between repeated resamplings (learned trainings, subsets)\n")
    for (g, pair), m in sorted(flip.items()):
        t, o = pair.split(" vs ")
        if g in SIZES and t in TRAININGS:
            print(f"- {g}, {NAMES[t]} vs {NAMES[o]}: " + "; ".join(f"{SHORT[k]} condition not met in {n} of 40" for k, n in m.items()))

    print("\n## Counts of the four controllers against which the reported conditions held\n")
    rows = []
    for g in SIZES:
        s = extra["subsets"][g]
        rows.append([LABEL[g], str(s["n"])] + [str(s[t][k]) for t in ("LP-F", "LP-R") for k in ("main_of_4", "all_reported_of_4")])
    print(table(["Subset", "Scenarios", "LP-F, main", "LP-F, main and side", "LP-R, main", "LP-R, main and side"], rows))

    print("\n## Time per decision\n")
    tm = json.loads((BASE / "timing" / "timing.json").read_text())
    tn = {"lr400_16_1": "LA", "3ex1": "ZR1", "3ex2": "ZR2", "MPC-F2": "PRS", "V0c0": "LP-F, one learner", "M5c0": "LP-R, one learner"}
    rows = [[tn[a], f"{x['calls']:,}", f"{x['mean_ms']:.3f}", f"{x['median_ms']:.3f}", f"{x['p99_ms']:.3f}", f"{x['max_ms']:.3f}", f"{x['per_vehicle_us']:.1f}",
             f"{x['max_share_pct']:.3f}"] for a, x in tm.items()]
    print(table(["Controller", "Calls", "Mean, ms", "Median, ms", "99th percentile, ms", "Maximum, ms", "Median per car decided, µs",
                 "Maximum, % of the 5-s interval"], rows))

    with open(HERE / "ch06_operating_map.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["subset", "n", "training", "opponent", "measure", "effect_pct", "lower_99", "upper_99", "on_totals", "condition_not_met",
                    "not_met_in_n_of_40_repeats"])
        w.writerows(full)


def check(files: list) -> None:
    text = "\n".join(Path(f).read_text() for f in files)
    rows = [x for x in (HERE / "ch06_tables.md").read_text().splitlines() if x.startswith("| ") and any(c.isdigit() for c in x)]
    missing = [x for x in rows if x not in text]
    print(f"{len(rows) - len(missing)} of {len(rows)} generated rows stand in {' + '.join(files)}")
    for x in missing:
        print("MISSING", x[:160])
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    check(CHECK) if CHECK else main()
