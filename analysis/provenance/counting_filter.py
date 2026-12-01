"""Facts for audit finding D4: which opponents the delay filter admitted, per study stage and cell.

Usage: python analysis/provenance/counting_filter.py OUT.md [--date YYYY-MM-DD]

Reads the stored rows only. The filter is `decide3.py:50`: an opponent counts if its delay against p333, as the
median of paired differences in % of p333's median, is at least -2.0 on the stage's seeds. The statistic is
written out here, so the table does not depend on the readers' code. Plan B's report-only reading is quoted from
its stored output and not recomputed. Report-only: no verdict is recomputed."""
import argparse
import datetime
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

RUNS = Path("/home/catalin/work/phd/v5b1_runs")
GRID = {"X1": ["z33133", "lr400_13_2", "os0_10_10"], "X2": ["r4a1", "lr1000_16_2", "a4400_10_1", "os1_15_10"]}
SEARCHED = {"X1": ["3e", "3ex1"], "X2": ["3e", "3ex2"]}
DECIDING, RANKING, REPORT = "deciding reading", "ranking key at validation", "report-only"
STUDIES = [
    {"study": "Confirmatory 3 (V395)", "rows": ["conf3/eval_primary.jsonl"], "cells": ("X1", "X2"), "seeds": "seeds 7,440,200-219",
     "role": DECIDING, "stored": "`conf3/chain.log:83-84`, `counts` and `excluded`"},
    {"study": "Confirmatory 3b (V401)", "rows": ["conf3b/eval_x2.jsonl"], "cells": ("X2",), "seeds": "seeds 7,440,220-239",
     "role": DECIDING, "stored": "`conf3b/log.txt:16034`, `counts` and `excluded`"},
    {"study": "Confirmatory 3 and 3b pooled (V401)", "rows": ["conf3/eval_primary.jsonl", "conf3b/eval_x2.jsonl"], "cells": ("X2",),
     "seeds": "seeds 7,440,200-239", "role": REPORT, "stored": "`conf3b/log.txt:16036`, \"pooled 40 seeds, report-only, not the test\""},
    {"study": "Round 1 validation rows, read after the round", "rows": ["round1_remote/out/val/validation.jsonl"], "cells": ("X2",),
     "names": {"X2": ["os1_15_10"]}, "seeds": "seeds 7,440,400-439", "role": REPORT,
     "stored": "`round_2.md:182` states it (\"only p333 counted in either cell\"); no stored output of that reading was found",
     "note": "Round 1's validation did not apply the filter. These rows hold p333, os1_15_10 and no control only: none of X1's forms "
             "and one of X2's four ran on these seeds, so the reading had one candidate opponent."},
    {"study": "Round 1 test (V449)", "rows": ["round1_remote/out/test/test.jsonl"], "cells": ("X1", "X2"), "seeds": "seeds 7,440,500-539",
     "role": DECIDING, "stored": "`analysis/round1/report/test_result.json`, T2 `counts`"},
    {"study": "Round 2 validation (V464-V465)", "rows": ["round2/val/rows_6c49e7e.jsonl"], "cells": ("X1", "X2"), "searched": True,
     "seeds": "seeds 7,440,800-839", "role": RANKING,
     "stored": "`round2/val/validation.json`: `e3_status`, `v3w_round1_checkpoints_95` and each candidate's `count`; `round2/chain_remote.log:290`",
     "note": "The count of learners passing the tuned reading against the counting opponents is the finalists' first ranking key "
             "(`round_2.md:179-182`; `decide2.py:53`, `:60`, `:65`). Stored counts: tail 9, sw 7, the five other candidates 10. Only tail and sw "
             "advanced, and two finalists are allowed, so the count ordered them and removed nobody. `validation.json` stores 95 % intervals."},
    {"study": "Round 2 test (V465-V467)", "rows": ["round2/test/rows_6c49e7e.jsonl"], "cells": ("X1", "X2"), "searched": True,
     "seeds": "seeds 7,440,840-879", "role": DECIDING, "stored": "`round2/test_result.json`, T2 `counts` and `e3_status`"},
]
PLANB = "baseline_v5/runs/planb_s6_read_v23/read6_v23.json"
LIMIT = -2.0


def load(*paths):
    T = defaultdict(dict)
    for path in paths:
        with open(path) as h:
            for line in h:
                r = json.loads(line)
                if r["seed"] in T[r["name"]]:
                    raise ValueError(f"duplicate row {r['name']} {r['seed']} in {path}")
                T[r["name"]][r["seed"]] = r
    return T


def delay_effect(A, B, pct=(1.25, 98.75)):
    """Median of paired differences over the reference's median, in %, higher is better; fixed denominator."""
    seeds = sorted(set(A) & set(B))
    ref = float(np.median([B[s]["all_delay"] for s in seeds]))
    d = np.array([-(A[s]["all_delay"] - B[s]["all_delay"]) / ref * 100 for s in seeds])
    rng = np.random.default_rng(20261104)
    lo, hi = np.percentile(np.median(d[rng.integers(0, len(d), (20000, len(d)))], axis=1), pct)
    return float(np.median(d)), float(lo), float(hi), len(seeds)


def rows():
    out = []
    for s in STUDIES:
        T = load(*[RUNS / p for p in s["rows"]])
        for cell in s["cells"]:
            names = s.get("names", {}).get(cell) or GRID[cell] + (SEARCHED[cell] if s.get("searched") else []) + ["copy"]
            for name in names:
                e = delay_effect(T[f"{cell}|{name}"], T[f"{cell}|p333"])
                out.append({"study": s["study"], "role": s["role"], "cell": cell, "opponent": name, "n": e[3],
                            "delay": e[0], "lo": e[1], "hi": e[2], "counts": e[0] >= LIMIT,
                            "interval_spans_limit": e[1] < LIMIT <= e[2]})
    return out


def planb():
    """Plan B's stored report-only filter reading in TRUCK, with the stored file's SHA-256."""
    data = (RUNS / PLANB).read_bytes()
    cell = json.loads(data)["cells"]["TRUCK"]
    f = cell["t2_counting_filter"]
    return {"sha256": hashlib.sha256(data).hexdigest(), "outcome": cell["outcome"], "universe": f["universe"], "counted": f["counted"],
            "excluded": [o for o in f["universe"] if o not in f["counted"]], "policies": f["policies"],
            "excluded_3e": {o: e["delay_vs_p333"] for o, e in f["excluded_3e"].items()},
            "deciding_counted": f["v1_value"]["counted"], "deciding_policies": f["v1_value"]["policies"],
            "transfer": f["transfer_3e"]["delay_vs_p333"], "counted_if_included": f["transfer_3e"]["counted_if_included"]}


def totals(R, role):
    sub = [r for r in R if r["role"] == role]
    n_out = sum(not r["counts"] for r in sub)
    return len(sub), n_out, len(sub) - n_out, sum(r["interval_spans_limit"] for r in sub)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    a = ap.parse_args(argv)
    R = rows()
    lines = [f"# Opponents admitted by the delay filter, per study stage and cell (audit finding D4, {a.date})", "",
             "Made by `analysis/provenance/counting_filter.py` from the stored rows. Facts only: no verdict is recomputed.", "",
             f"- Filter (`analysis/conf3/decide3.py:50`): an opponent counts if its delay against p333 is at least {LIMIT} % "
             "(point estimate: median of paired differences in % of p333's median; negative = more delay than p333).",
             "- Interval: 97.5 % percentile bootstrap, 20,000 resamples, the readers' generator seed. The filter reads the point only.",
             "- p333 always counts and is not listed. `copy` counts on this filter alone. "
             "`3e`, `3ex1`, `3ex2` are the searched rules 3E-T, 3E-X1, 3E-X2 of round 2.",
             "- Paths are under `/home/catalin/work/phd/v5b1_runs/` unless they start with `analysis/`; `round_2.md` is the round's protocol.",
             "", "## Where the filter was applied", "",
             "| Study and stage | Seeds | Cells | Role of the counting set | Stored evidence |", "|---|---|---|---|---|"]
    lines += [f"| {s['study']} | {s['seeds'].removeprefix('seeds ')} | {', '.join(s['cells'])} | {s['role']} | {s['stored']} |" for s in STUDIES]
    lines += ["| Plan B, S6 (V496-V502) | 7,480,400-639 | TRUCK | report-only; the deciding reading has no counting filter "
              f"(`analysis/planb/repick.py:4`) | `{PLANB}`, `t2_counting_filter`, equal to the file tracked at tag `baseline-v5` |", "",
              "Not in this table: the opponents' own selection on tuning seeds uses the same 2 % delay limit as an admission rule "
              "(`analysis/conf3/select_opp.py:11`, `analysis/planb/repick.py:24`); that is tuning, not counting on evaluation seeds. "
              "The E30 confirmation reads another, pre-registered rule on its evaluation seeds (CF-D3: a rule competes unless v3w is "
              "shown more than 1 % faster).", ""]
    for s in STUDIES:
        for cell in s["cells"]:
            sub = [r for r in R if r["study"] == s["study"] and r["cell"] == cell]
            inn = [r["opponent"] for r in sub if r["counts"]]
            out = [r["opponent"] for r in sub if not r["counts"]]
            lines += [f"## {s['study']}, {cell} at 5,300", "",
                      f"Role: {s['role']}. Rows: {', '.join(f'`{p}`' for p in s['rows'])} ({s['seeds']}, n = {sub[0]['n']}). "
                      f"Counted beside p333: {', '.join(inn) or 'none'}. Excluded: {', '.join(out) or 'none'}."
                      + (f" {s['note']}" if "note" in s else ""), "",
                      "| Opponent | Delay against p333, % | Counts | Interval contains the limit |", "|---|---|---|---|"]
            lines += [f"| {r['opponent']} | {r['delay']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] | {'yes' if r['counts'] else 'no'} | "
                      f"{'yes' if r['interval_spans_limit'] else 'no'} |" for r in sub]
            lines.append("")
    p = planb()
    fmt = lambda e: f"{e[0]:+.2f} [{e[1]:+.2f}, {e[2]:+.2f}]"
    lines += ["## Plan B, TRUCK at 5,300 (stored reading, not recomputed)", "",
              f"Role: report-only. File: `{PLANB}`, SHA-256 `{p['sha256']}`, key `cells.TRUCK.t2_counting_filter` (reader v2.3, V497-V502). "
              f"The deciding reading uses all 23 opponents without a filter and reads {p['outcome']} (V496).", "",
              f"- Round 2's universe in this cell ({len(p['universe'])}): {', '.join(p['universe'])}.",
              f"- Counted ({len(p['counted'])}): {', '.join(p['counted'])}. Excluded: {', '.join(p['excluded'])}.",
              "- Stored delay against p333 with its 95 % interval, for the 3E rules only: "
              + "; ".join(f"{o} {fmt(e)}" for o, e in {**p["excluded_3e"], **p["transfer"]}.items()) + ".",
              f"- Policies passing round 2's per-policy bar against the counted set: {p['policies']} of 5.",
              f"- The filter on the 23 deciding opponents instead: {len(p['deciding_counted'])} counted, "
              f"{p['deciding_policies']} of 5 policies pass. With 3E-X1 and 3E-X2 added to the universe: "
              f"{len(p['counted_if_included'])} counted.", ""]
    by = defaultdict(list)
    for r in R:
        by[(r["cell"], r["opponent"])].append((r["study"].split(" (")[0], r["counts"]))
    lines += ["## The same opponent across seed blocks", "",
              "| Cell | Opponent | Counted in | Excluded in |", "|---|---|---|---|"]
    for (cell, name), xs in sorted(by.items()):
        lines.append(f"| {cell} | {name} | {', '.join(s for s, c in xs if c) or '-'} | {', '.join(s for s, c in xs if not c) or '-'} |")
    lines += ["", "## Totals", ""]
    for role, label in ((DECIDING, "Deciding readings (confirmatory 3, 3b, round 1 test, round 2 test)"),
                        (RANKING, "Round 2 validation"), (REPORT, "Report-only readings recomputed here")):
        n, n_out, n_in, n_span = totals(R, role)
        lines.append(f"- {label}: {n} opponent-cell readings, {n_out} excluded, {n_in} counted; "
                     f"in {n_span} the 97.5 % interval contains the limit of {LIMIT} %.")
    Path(a.out).write_text("\n".join(lines) + "\n")
    n, n_out, _, n_span = totals(R, DECIDING)
    print(f"{a.out}: {len(R)} readings in all; deciding {n}, {n_out} excluded, {n_span} with the limit inside the interval")
    return 0


if __name__ == "__main__":
    sys.exit(main())
