"""T1107 figures (protocol §8): per window, delay and close-following against the drawn share, one line per training, the 25 rules'
range shaded. A point is the median over the window's scenarios in a T-D4 share bin; a training's value per scenario is the mean over its
5 learners. The plotted values go to figures.csv as the table view.
usage: figures.py EVAL_DIR OUT_DIR"""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from read import arm_rows, load, splits, val
from study import ARMS, TRAININGS, load_scenarios

PANELS = (("all_delay", "Delay (veh·s)"), ("ttc_net", "Close-following, ttc_net (veh·s)"))
# The validated categorical order, slots 1-6; three slots fall below 3:1 on the surface, so markers differ and figures.csv is the table view.
COLORS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300")
MARKERS = ("o", "s", "^", "D", "v", "P")
SURFACE, INK, INK2, GRID, BAND = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df", "#b9b8b3"
RULES = sorted(a for a in ARMS["rules"] if a != "nc")


def bins(part: str, rows: list) -> list:
    """(centre, scenario ids) per T-D4 share bin, the same bins as the reading's tables."""
    out = []
    for name, ids in splits(part, rows).items():
        if name.startswith("share 0") and ids:
            a, b = (float(x) for x in name.split()[1].split("-"))
            out.append(((a + b) / 2, ids))
    return out


def medians(T: dict, ids: list, arm: str, key: str) -> float:
    return float(np.median([val(r, key) for r in arm_rows(T, ids, arm).values()]))


def window(T: dict, part: str, rows: list) -> dict:
    B = bins(part, rows)
    x = [c for c, _ in B]
    res = {"x": x, "n": [len(ids) for _, ids in B], "ref": rows[0]["ref"]}
    for key, _ in PANELS:
        res[key] = {m: [medians(T, ids, m, key) for _, ids in B] for m in TRAININGS}
        r = np.array([[medians(T, ids, a, key) for _, ids in B] for a in RULES])
        res[key]["rules"] = (r.min(axis=0).tolist(), r.max(axis=0).tolist())
    return res


def plot(part: str, res: dict, out: Path) -> None:
    lo, hi = res["x"][0] - 0.0625, res["x"][-1] + 0.0625
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2), facecolor=SURFACE)
    for ax, (key, label) in zip(axes, PANELS):
        ax.set_facecolor(SURFACE)
        rmin, rmax = res[key]["rules"]
        ax.fill_between(res["x"], rmin, rmax, color=BAND, alpha=0.45, linewidth=0, label=f"{len(RULES)} rules, range")
        for m, c, mk in zip(TRAININGS, COLORS, MARKERS):
            ax.plot(res["x"], res[key][m], color=c, linewidth=2, marker=mk, markersize=8, markeredgecolor=SURFACE, markeredgewidth=2,
                    label=f"{m}{' (reference)' if m == res['ref'] else ''}")
        ax.set_xlim(lo, hi)
        ax.set_xticks(res["x"], [f"{c * 100:.1f}" for c in res["x"]])
        ax.set_xlabel("ALKS share, bin centre (%)", color=INK2)
        ax.set_ylabel(label, color=INK2)
        ax.grid(axis="y", color=GRID, linewidth=1)
        ax.tick_params(colors=INK2, length=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color(INK2)
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=7, frameon=False, fontsize=9, labelcolor=INK, bbox_to_anchor=(0.5, 0.94))
    fig.suptitle(f"{part}: median per share bin, n = {', '.join(map(str, res['n']))} scenarios", color=INK, fontsize=12, y=0.99)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(out / f"fig_{part}.png", dpi=200, facecolor=SURFACE)
    plt.close(fig)


def main(ev: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    T, drops = load(ev)
    scen = load_scenarios()
    table = []
    for part in sorted({x["part"] for x in scen if x["part"].startswith("W")}):
        rows = [x for x in scen if x["part"] == part and x["id"] not in drops]
        res = window(T, part, rows)
        plot(part, res, out)
        for key, _ in PANELS:
            for i, c in enumerate(res["x"]):
                rmin, rmax = res[key]["rules"]
                table.append({"window": part, "metric": key, "share_bin_centre": c, "n": res["n"][i],
                              **{m: round(res[key][m][i], 2) for m in TRAININGS}, "rules_min": round(rmin[i], 2), "rules_max": round(rmax[i], 2)})
    with open(out / "figures.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    print(f"wrote {len(table)} rows and 4 figures to {out}", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
