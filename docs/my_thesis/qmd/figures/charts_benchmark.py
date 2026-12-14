"""Charts of the final benchmark's nominal reading and operating map, drawn from stored files only; runs no simulation.

Sources, read only:
  BASE/reading/reading.json            paired effects ("nominal", "regimes"), BASE = /home/catalin/work/phd/v5b1_runs/baseline_v6
  BASE/review_reading/flip_part*.json  cells that depend on the resampling seed (loader of ch06_tables.py)
  docs/local/research/t1116_extra/extra16.json  quartiles of close-following; rules against no control (computed after the data)
  docs/local/research/t1116_extra/brake16.md    braking beyond the limit, one-second samples against every step (computed after the data)
usage: python charts_benchmark.py      (writes charts/ch06_*.svg and charts/app_b_*.svg, prints every plotted number)
"""
import json
import re

import matplotlib.pyplot as plt

import ch06_tables as T
import charts_style as S

READ = json.loads((T.BASE / "reading" / "reading.json").read_text())
EXTRA = json.loads(T.EXTRA.read_text())
BRAKE = T.EXTRA.parent / "brake16.md"
OPP4 = ["lr400_16_1", "3ex1", "3ex2", "MPC-F2"]
TR = [("V0", "LP-F", S.LPF), ("M5", "LP-R", S.LPR)]
OFF = {"V0": -0.17, "M5": 0.17}
XT = {("TTC < 3 s", False): [0, 20, 40], ("TTC < 3 s", True): [-40, -20, 0, 20], ("delay", False): [0, 4, 8],
      ("delay", True): [0, 10, 20]}
XLAB = "Paired effect, % of the opponent's median (positive: the learned training is better)"


def span(vals, extra=(0.0,), pad=0.07):
    lo, hi = min(list(vals) + list(extra)), max(list(vals) + list(extra))
    d = (hi - lo) * pad
    return lo - d, hi + d


def legend_top(fig, handles, y=1.0, ncol=None):
    fig.legend(handles=handles, loc="outside upper left", ncol=ncol or len(handles), handlelength=2.2, columnspacing=1.6)


def effects():
    panels = [("delay", "Delay", -1, "main"), ("TTC < 3 s", "Close-following", 5, "main"),
              ("braking harder than the limit", "Braking beyond the limit", -5, "side"), ("served", "Served", -1, "side"),
              ("squared acceleration", "Squared acceleration", -2, "side"), ("jerk", "Jerk", -2, "side")]
    fig, axs = plt.subplots(2, 3, layout="constrained", figsize=(S.WIDTH, 4.9), sharey=True)
    print("\n# fig-ch6-effects: nominal, learned trainings against the four controllers (e [lo, hi], 99 %)")
    for ax, (m, title, thr, kind) in zip(axs.flat, panels):
        S.clean(ax)
        vals = []
        for i, o in enumerate(OPP4):
            for t, name, col in TR:
                p = READ["nominal"][f"{t} vs {o}"]["per"][m]
                S.point(ax, p["e"], i + OFF[t], p["lo"], p["hi"], color=col)
                vals += [p["lo"], p["hi"]]
                print(f"{title:24s} {name} vs {T.NAMES[o]:4s} {p['e']:+7.2f} [{p['lo']:+7.2f}, {p['hi']:+7.2f}]")
        S.refline(ax, 0)
        S.refline(ax, thr, dashed=True)
        ax.set_xlim(*span(vals, (0, thr)))
        S.ticks(ax)
        ax.set_title(f"{title} ({kind} condition)" if kind == "main" else title, fontsize=9)
        ax.set_yticks(range(4))
        ax.set_yticklabels([T.NAMES[o] for o in OPP4])
        ax.set_ylim(3.6, -0.6)
    fig.supxlabel(XLAB, fontsize=8.5, color=S.INK2)
    fig.get_layout_engine().set(wspace=0.07, hspace=0.08)
    legend_top(fig, [S.handle("LP-F", S.LPF), S.handle("LP-R", S.LPR),
                     plt.Line2D([0], [0], color=S.INK2, lw=0.8, ls=(0, (3, 2)), label="margin of the condition")])
    S.save(fig, "ch06_effects.svg")


def medians():
    q = EXTRA["close_following_quartiles"]
    arms = ["NC", "LA", "ZR1", "ZR2", "PC", "LP-F", "LP-R"]
    shown = {"PC": "PRS"}
    fig, ax = plt.subplots(layout="constrained", figsize=(S.WIDTH, 3.2))
    S.clean(ax)
    print("\n# fig-ch6-medians: close-following per run, follower-seconds (25 %, median, 75 %)")
    for i, a in enumerate(arms):
        lo, med, hi = q[a]
        col = S.ROLE.get(a, S.RULE)
        S.point(ax, med, i, lo, hi, color=col)
        print(f"{shown.get(a, a):5s} {lo:8.2f} {med:8.1f} {hi:8.2f}")
        if a in ("NC", "LP-F"):
            ax.annotate(f"median {med:,.1f}".replace(".0", ""), (med, i), xytext=(0, 7), textcoords="offset points", ha="center",
                        va="bottom", fontsize=8, color=S.INK2)
    ax.set_yticks(range(len(arms)))
    ax.set_yticklabels([shown.get(a, a) for a in arms])
    ax.set_ylim(len(arms) - 0.4, -0.75)
    ax.set_xlim(0, 1400)
    ax.set_xlabel("Close-following (time-to-collision below 3 s), follower-seconds per run", fontsize=8.5, color=S.INK2)
    ax.set_title("Medians are not paired effects: the paired statistic compares arms scenario by scenario", fontsize=8.5,
                 fontweight="normal", style="italic", color=S.INK2, pad=4)
    legend_top(fig, [S.handle("LP-F", S.LPF), S.handle("LP-R", S.LPR), S.handle("rules and PRS", S.RULE), S.handle("NC", S.NC),
                     plt.Line2D([0], [0], color=S.INK2, lw=S.LW, label="25 % to 75 % of runs")])
    S.save(fig, "ch06_medians.svg")


def versus_nc():
    rows = [("LA", "LA †", S.RULE), ("ZR1", "ZR1 †", S.RULE), ("ZR2", "ZR2 †", S.RULE), ("MPC-F2", "PRS", S.RULE),
            ("V0", "LP-F", S.LPF), ("M5", "LP-R", S.LPR)]
    panels = [("delay", "Delay", 10, "bar: at least 10 % less delay"), ("TTC < 3 s", "Close-following", -10, "harm: more than 10 % above"),
              ("braking harder than the limit", "Braking beyond the limit (totals)", None, None)]
    fig, axs = plt.subplots(1, 3, layout="constrained", figsize=(S.WIDTH, 2.8), sharey=True)
    print("\n# fig-ch6-nc: every controller against no control (e [lo, hi], 99 %; † computed after the data)")
    for ax, (m, title, thr, _) in zip(axs, panels):
        S.clean(ax)
        vals = []
        for i, (a, lab, col) in enumerate(rows):
            p = EXTRA["nominal_vs_no_control"][a][m] if a in ("LA", "ZR1", "ZR2") else READ["nominal"][f"{a} vs nc"]["per"][m]
            S.point(ax, p["e"], i, p["lo"], p["hi"], color=col)
            vals += [p["lo"], p["hi"]]
            print(f"{title:34s} {lab:6s} {p['e']:+7.2f} [{p['lo']:+7.2f}, {p['hi']:+7.2f}]")
        S.refline(ax, 0)
        if thr is not None:
            S.refline(ax, thr, dashed=True)
        ax.set_xlim(*span(vals, (0,) + ((thr,) if thr is not None else ())))
        S.ticks(ax)
        ax.set_title(title, fontsize=9)
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels([lab for _, lab, _ in rows])
        ax.set_ylim(len(rows) - 0.5, -0.5)
    fig.supxlabel("Paired effect, % of no control's median (positive: the controller is better)", fontsize=8.5, color=S.INK2)
    fig.get_layout_engine().set(wspace=0.06)
    legend_top(fig, [S.handle("LP-F", S.LPF), S.handle("LP-R", S.LPR), S.handle("rules and PRS", S.RULE),
                     plt.Line2D([0], [0], color=S.INK2, lw=0.8, ls=(0, (3, 2)), label="the thesis's bar against no control")])
    S.save(fig, "ch06_vs_nc.svg")


def parse_brake():
    lines = BRAKE.read_text().splitlines()
    med, eff = {}, {}
    num = r"([+-]?\d+\.\d+)"
    cell = re.compile(rf"{num} \[{num}, {num}\]")
    for ln in lines:
        c = [x.strip() for x in ln.strip("|").split("|")]
        if len(c) == 5 and c[0] in ("NC", "LA", "ZR1", "ZR2", "PRS", "LP-F", "LP-R"):
            med[c[0]] = tuple(float(x) for x in c[1:])
        if len(c) == 4 and c[0] in ("LP-F", "LP-R"):
            eff[(c[0], c[1])] = [tuple(float(v) for v in cell.search(x).groups()) for x in c[2:]]
    return med, eff


def braking():
    med, eff = parse_brake()
    arms = ["NC", "LA", "ZR1", "ZR2", "PRS", "LP-F", "LP-R"]
    fig, (a1, a2) = plt.subplots(1, 2, layout="constrained", figsize=(S.WIDTH, 3.2), gridspec_kw={"width_ratios": [1, 1.15]})
    print("\n# fig-ch6-brake-step, left: automated cars, median per run: one-second samples (veh-s) and every step (s); ratio of sums")
    S.clean(a1)
    for i, a in enumerate(arms):
        _, one, step, ratio = med[a]
        col = S.ROLE.get(a, S.RULE)
        a1.plot([one, step], [i, i], color=col, lw=S.LW, zorder=2)
        S.point(a1, one, i, color=col, hollow=True)
        S.point(a1, step, i, color=col)
        print(f"{a:5s} {one:6.1f} {step:6.1f}  1 Hz / step {ratio:.3f}")
    a1.set_yticks(range(len(arms)))
    a1.set_yticklabels(arms)
    a1.set_ylim(len(arms) - 0.5, -0.5)
    a1.set_xlim(0, 50)
    a1.set_title("Automated cars, median per run", fontsize=9)
    a1.set_xlabel("Seconds beyond 4.51 m/s² per run", fontsize=8.5, color=S.INK2)
    print("\n# fig-ch6-brake-step, right: paired effect against the four controllers, 99 %: all vehicles at 1 Hz; automated cars every step")
    S.clean(a2)
    opp = ["LA", "ZR1", "ZR2", "PRS"]
    off = {("LP-F", 0): -0.27, ("LP-F", 1): -0.09, ("LP-R", 0): 0.09, ("LP-R", 1): 0.27}
    for i, o in enumerate(opp):
        for name, col in (("LP-F", S.LPF), ("LP-R", S.LPR)):
            for k in (0, 1):
                e, lo, hi = eff[(name, o)][k]
                S.point(a2, e, i + off[(name, k)], lo, hi, color=col, hollow=(k == 0))
                print(f"{name} vs {o:4s} {'1 Hz all' if k == 0 else 'step ALKS':9s} {e:+6.1f} [{lo:+6.1f}, {hi:+6.1f}]")
    S.refline(a2, 0)
    a2.set_yticks(range(len(opp)))
    a2.set_yticklabels(opp)
    a2.set_ylim(len(opp) - 0.5, -0.6)
    a2.set_xlim(-2, 35)
    a2.set_title("Paired effect of the learned trainings", fontsize=9)
    a2.set_xlabel("% of the controller's median (positive: learned lower)", fontsize=8.5, color=S.INK2)
    hs = [S.handle("one-second samples", S.INK2, hollow=True, line=False), S.handle("every simulation step", S.INK2, line=False),
          S.handle("LP-F", S.LPF), S.handle("LP-R", S.LPR), S.handle("rules and PRS", S.RULE), S.handle("NC", S.NC)]
    legend_top(fig, hs, ncol=6)
    S.save(fig, "ch06_braking.svg")


def opmap(measure, name, thr, fname, title):
    groups = [("All 500 scenarios", ["nominal"])] + [(k[0].upper() + k[1:], v) for k, v in T.SPLITS.items()]
    rows = []
    for head, gs in groups:
        if head != "All 500 scenarios":
            rows.append(("head", head))
        rows += [("row", g) for g in gs]
    flip = T.flips()
    opps = OPP4 + ["nc"]
    fig, axs = plt.subplots(1, 5, layout="constrained", figsize=(S.WIDTH, 5.4), sharey=True, gridspec_kw={"width_ratios": [1, 1, 1, 1, 1.15]})
    print(f"\n# {fname}: operating map, {name} (e [lo, hi], 99 %; ‡ depends on the resampling seed)")
    ctrl_vals = []
    for g in [r[1] for r in rows if r[0] == "row"]:
        for o in OPP4:
            for t, _, _ in TR:
                p = (READ["nominal"][f"{t} vs {o}"] if g == "nominal" else READ["regimes"][g][f"{t} vs {o}"])["per"][measure]
                ctrl_vals += [p["lo"], p["hi"]]
    for ax, o in zip(axs, opps):
        S.clean(ax)
        vals = []
        for y, (kind, g) in enumerate(rows):
            if kind == "head":
                continue
            for t, tn, col in TR:
                pair = f"{t} vs {o}"
                p = (READ["nominal"][pair] if g == "nominal" else READ["regimes"][g][pair])["per"][measure]
                S.point(ax, p["e"], y + OFF[t], p["lo"], p["hi"], color=col)
                vals += [p["lo"], p["hi"]]
                mark = measure in flip.get((g, pair), {})
                if mark:
                    ax.text(p["hi"], y + OFF[t], " ‡", va="center", ha="left", fontsize=8, color=S.INK)
                lab = "all 500" if g == "nominal" else T.LABEL[g]
                print(f"{T.NAMES[o]:3s} {lab:22s} {tn} {p['e']:+7.2f} [{p['lo']:+7.2f}, {p['hi']:+7.2f}]" + (" ‡" if mark else ""))
        S.refline(ax, 0)
        S.refline(ax, thr, dashed=True)
        ax.set_xlim(*span(vals if o == "nc" else ctrl_vals, (0, thr)))
        ax.set_xticks(XT[(measure, o == "nc")])
        ax.set_title(T.NAMES[o], fontsize=9, loc="center")
    labels = [("" if k == "head" else ("all 500 scenarios" if g == "nominal" else f"{T.LABEL[g]} ({T.SIZES[g]})")) for k, g in rows]
    axs[0].set_yticks(range(len(rows)))
    axs[0].set_yticklabels(labels, fontsize=8.5)
    axs[0].set_ylim(len(rows) - 0.5, -0.6)
    for y, (k, g) in enumerate(rows):
        if k == "head":
            axs[0].text(-0.04, y + 0.1, g, transform=axs[0].get_yaxis_transform(), ha="right", va="center", fontsize=8.5,
                        fontweight="bold", color=S.INK2)
            for ax in axs:
                ax.axhline(y - 0.5, color=S.GRID, lw=0.6, zorder=0)
    fig.supxlabel(f"{title}: paired effect, % of the opponent's median (positive: the learned training is better)", fontsize=8.5,
                  color=S.INK2)
    legend_top(fig, [S.handle("LP-F", S.LPF), S.handle("LP-R", S.LPR),
                     plt.Line2D([0], [0], color=S.INK2, lw=0.8, ls=(0, (3, 2)), label="margin of the condition")], y=1.0)
    S.save(fig, fname)


if __name__ == "__main__":
    effects()
    medians()
    versus_nc()
    braking()
    opmap("TTC < 3 s", "close-following", 5, "app_b_map_close.svg", "Close-following")
    opmap("delay", "delay", -1, "app_b_map_delay.svg", "Delay")
