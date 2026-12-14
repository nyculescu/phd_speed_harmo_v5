"""Charts of the disturbed plants (chapter 8, appendix C), drawn from stored files only; runs no simulation.

Sources, read only:
  BASE/reading/reading.json   stress pairs of the final benchmark, BASE = /home/catalin/work/phd/v5b1_runs/baseline_v6
  BASE/review_reading/flip_part*.json   cells that depend on the resampling seed (loader of ch06_tables.py)
  docs/local/research/results/merge_vv/run/vv_screen/v3.json   lane-length study: effects of LP-E at 295 m and 600 m, and the change
  /home/catalin/work/phd/v5b1_runs/vv_remote/vv_trace/s6_rows.jsonl   traced runs of the lane-length study: every vehicle on the
                                                                     acceleration lanes once per second (end_trace)
usage: python charts_stress.py      (writes charts/ch08_*.svg, prints every plotted number)
"""
import json

import matplotlib.pyplot as plt

import ch06_tables as T
import charts_style as S

READ = json.loads((T.BASE / "reading" / "reading.json").read_text())
V3 = T.HERE.parents[2] / "local" / "research" / "results" / "merge_vv" / "run" / "vv_screen" / "v3.json"
TRACE = T.BASE.parent / "vv_remote" / "vv_trace" / "s6_rows.jsonl"
COND = [("surge", "Surge"), ("oscillation", "Oscillation"), ("bursts", "Bursts"), ("slow_trucks", "Slow trucks"),
        ("phantom", "Phantom braking"), ("outage", "Link outage"), ("bold", "Bold drivers"), ("close", "Close drivers"),
        ("rain", "Rain"), ("hard_slowdown", "Hard slowdown"), ("overload", "Overload"), ("few_alks", "Few automated cars")]
OPPS = ["lr400_16_1", "3ex1", "3ex2", "MPC-F2", "nc"]
TR = [("V0", "LP-F", S.LPF), ("M5", "LP-R", S.LPR)]
OFF = {"V0": -0.17, "M5": 0.17}


def stress_close():
    flip = T.flips()
    fig, axs = plt.subplots(1, 5, layout="constrained", figsize=(S.WIDTH, 4.6), sharey=True, sharex=True)
    print("\n# fig-disturbed-close: close-following under the twelve stress conditions (e [lo, hi], 99 %; ‡ depends on the resampling seed)")
    for ax, o in zip(axs, OPPS):
        S.clean(ax)
        for y, (c, cn) in enumerate(COND):
            for t, tn, col in TR:
                pair = f"{t} vs {o}"
                p = READ["stress"][c]["pairs"][pair]["per"]["TTC < 3 s"]
                S.point(ax, p["e"], y + OFF[t], p["lo"], p["hi"], color=col)
                mark = "TTC < 3 s" in flip.get((c, pair), {})
                if mark:
                    ax.text(p["hi"], y + OFF[t], " ‡", va="center", ha="left", fontsize=8, color=S.INK)
                print(f"{T.NAMES[o]:3s} {cn:20s} {tn} {p['e']:+6.1f} [{p['lo']:+6.1f}, {p['hi']:+6.1f}]" + (" ‡" if mark else ""))
        S.refline(ax, 0)
        S.refline(ax, 5, dashed=True)
        ax.set_title(T.NAMES[o], fontsize=9, loc="center")
        ax.set_xticks([-20, 0, 20])
    axs[0].set_xlim(-21, 33)
    fig.get_layout_engine().set(wspace=0.06)
    axs[0].set_yticks(range(len(COND)))
    axs[0].set_yticklabels([cn for _, cn in COND])
    axs[0].set_ylim(len(COND) - 0.5, -0.6)
    fig.supxlabel("Close-following: paired effect, % of the opponent's median (positive: the learned policy is better)", fontsize=8.5,
                  color=S.INK2)
    fig.legend(handles=[S.handle("LP-F", S.LPF), S.handle("LP-R", S.LPR),
                        plt.Line2D([0], [0], color=S.INK2, lw=0.8, ls=(0, (3, 2)), label="+5 %, margin of the condition")],
               loc="outside upper left", ncol=3, handlelength=2.2, columnspacing=1.6)
    S.save(fig, "ch08_stress_close.svg")


def length():
    v = json.loads(V3.read_text())
    rules = [("lr400_16_1", "LA", "o", -0.05), ("grid_lr400_13_1", "LA2", "s", 0.05)]
    fig, (a1, a2) = plt.subplots(1, 2, layout="constrained", figsize=(S.WIDTH, 3.1), gridspec_kw={"width_ratios": [1.6, 1]})
    print("\n# fig-disturbed-length: LP-E against LA and LA2, close-following, 480 scenarios, 50 % automated cars")
    S.clean(a1, xgrid=False, ygrid=True)
    for key, name, mk, dx in rules:
        p3 = v["v3a"]["replication"][key]
        p6 = v["v3b"]["holds"][key]
        a1.plot([0 + dx, 1 + dx], [p3["pt"], p6["pt"]], color=S.LPF, lw=1.0, ls=(0, (4, 2)), zorder=2)
        S.point(a1, 0 + dx, p3["pt"], p3["lo"], p3["hi"], color=S.LPF, marker=mk, hollow=True, vertical=True)
        S.point(a1, 1 + dx, p6["pt"], p6["lo"], p6["hi"], color=S.LPF, marker=mk, hollow=True, vertical=True)
        a1.annotate(f"against {name}", (1 + dx, p6["pt"]), xytext=(10, 0), textcoords="offset points", va="center", fontsize=8.5,
                    color=S.INK)
        print(f"{name:3s} 295 m {p3['pt']:+6.1f} [97.5 %: {p3['lo']:+6.1f}, {p3['hi']:+6.1f}]   "
              f"600 m {p6['pt']:+6.1f} [97.5 %: {p6['lo']:+6.1f}, {p6['hi']:+6.1f}]")
    w = v["v3b"]["worse"]["lr400_16_1"]
    print(f"LA  600 m, 98.75 % interval used for 'worse': [{w['lo']:+6.1f}, {w['hi']:+6.1f}]")
    S.refline(a1, 0, vertical=False)
    a1.set_xticks([0, 1])
    a1.set_xticklabels(["295-m lanes", "600-m lanes"], color=S.INK)
    a1.set_xlim(-0.35, 1.6)
    a1.set_ylim(-32, 28)
    a1.set_ylabel("% of the rule's median\n(positive: LP-E has less)", fontsize=8.5, color=S.INK2)
    a1.set_title("Close-following of LP-E against two rules (97.5 % intervals)", fontsize=9)
    a1.legend(handles=[S.handle("against LA", S.LPF, "o", hollow=True), S.handle("against LA2", S.LPF, "s", hollow=True)],
              loc="lower left", handlelength=1.8)
    S.clean(a2, xgrid=False, ygrid=True)
    print("change, 600 m minus 295 m, points [95 %]")
    for i, (key, name, mk, _) in enumerate(rules):
        c = v["v3b"]["change"][key]
        S.point(a2, i, c["pt"], c["lo"], c["hi"], color=S.LPF, marker=mk, hollow=True, vertical=True)
        print(f"{name:3s} {c['pt']:+6.1f} [{c['lo']:+6.1f}, {c['hi']:+6.1f}]")
    S.refline(a2, 0, vertical=False)
    a2.set_xticks([0, 1])
    a2.set_xticklabels(["against LA", "against LA2"], color=S.INK)
    a2.set_xlim(-0.6, 1.6)
    a2.set_ylim(-50, 5)
    a2.set_ylabel("percentage points", fontsize=8.5, color=S.INK2)
    a2.set_title("Change, 600 m minus 295 m (95 %)", fontsize=9)
    S.save(fig, "ch08_length.svg")


def standing_trace(name="lr400_16_1", seed=7493001, lane="3a_0"):
    runs = {}
    for line in open(TRACE):
        r = json.loads(line)
        if r["seed"] == seed and r["name"] in (f"L300|{name}~trace", f"L600|{name}~trace"):
            runs[r["name"][:4]] = r
    fig, axs = plt.subplots(2, 1, layout="constrained", figsize=(S.WIDTH, 4.6), sharex=True, gridspec_kw={"height_ratios": [1, 1.25]})
    print(f"\n# fig-disturbed-trace: {T.NAMES.get(name, name)}, scenario {seed}, upstream acceleration lane, every vehicle once per second")
    for ax, key in zip(axs, ("L300", "L600")):
        r = runs[key]
        paths, stand, who = {}, [], set()
        L = None
        for t, ln, L_, vs in r["end_trace"]:
            if ln != lane:
                continue
            L = L_
            for vid, pos, sp in vs:
                paths.setdefault(vid, []).append((t, pos))
                if sp < 1.0 and pos > L - 30.0:
                    stand.append((t, pos))
                    who.add(vid)
        S.clean(ax, xgrid=True, ygrid=True)
        ax.axhspan(L - 30, L, color=S.GRID, alpha=0.6, lw=0, zorder=0)
        for pts in paths.values():
            segs = [[pts[0]]]
            for a, b in zip(pts, pts[1:]):
                (segs[-1].append(b) if b[0] - a[0] <= 1.0 + 1e-6 else segs.append([b]))
            for s in segs:
                ax.plot([x for x, _ in s], [y for _, y in s], color=S.INK2, lw=0.5, alpha=0.8, zorder=2)
        if stand:
            ax.plot([x for x, _ in stand], [y for _, y in stand], ls="none", marker="s", ms=2.0, color=S.INK, mew=0, zorder=3)
        stop = r["end_stop"] if lane == "3a_0" else r["end_stop2"]
        print(f"{key}: lane {L:.2f} m long in the trace, vehicles {len(paths)}, standing vehicle-seconds {len(stand)} (stored count {stop}), "
              f"standing vehicles {len(who)}, first/last standing second {stand[0][0] if stand else '-'} / {stand[-1][0] if stand else '-'}")
        ax.set_ylim(0, L + 8)
        ax.set_ylabel("position on the lane, m", fontsize=8.5, color=S.INK2)
        ax.set_title(f"{ {'L300': 295, 'L600': 600}[key]}-m acceleration lanes: {len(stand):,} vehicle-seconds standing at the end of this lane", fontsize=9)
        onset, dur = r["pert_log"][0][1], r["pert_log"][0][2]
        ax.axvspan(onset, onset + dur, color=S.GRID, alpha=0.25, lw=0, zorder=0)
    axs[-1].set_xlim(300, 1800)
    axs[-1].set_xlabel("simulation time, s", fontsize=8.5, color=S.INK2)
    hs = [plt.Line2D([0], [0], color=S.INK2, lw=0.8, label="path of one vehicle"),
          plt.Line2D([0], [0], color=S.INK, ls="none", marker="s", ms=4, label="standing: below 1 m/s in the last 30 m"),
          plt.Rectangle((0, 0), 1, 1, color=S.GRID, alpha=0.6, label="last 30 m of the lane"),
          plt.Rectangle((0, 0), 1, 1, color=S.GRID, alpha=0.25, label="slowdown before the upstream merge")]
    fig.legend(handles=hs, loc="outside upper left", ncol=2, handlelength=1.6, columnspacing=1.2)
    S.save(fig, "ch08_standing_trace.svg")


if __name__ == "__main__":
    stress_close()
    length()
    standing_trace()
