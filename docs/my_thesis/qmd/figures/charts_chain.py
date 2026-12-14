"""The chain of twelve studies in one compact strip, sized for a paper column pair; runs no simulation.

Each study is a node on the chain, in order, grouped into five phases. Its mark shows what the study found for the learned policies
against rules (classified from the Outcome column of tbl-ch6-chain in chapter 6); the line under it says what it handed to the next
(from that table's last column, shortened). No dates: the thesis gives no timelines (author, V711).
usage: python charts_chain.py      (writes charts/app_b_chain.svg and prints every plotted value)
"""
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import charts_style as S

PHASES = [("Single-ramp\nplant", 1, 2), ("Confirmatory\nstudies", 3, 5), ("Tuning-and-test\nrounds", 6, 7),
          ("Disturbance and\nconfirmation", 8, 9), ("Selection and\nbenchmark", 10, 12)]
# (study, outcome, handed on); outcome: full = advantage shown, part = in some cells, none = tie or null,
# lost = not replicated. Study 7 is none: its downstream cell is exploratory and not counted, its between-ramps cell was not met.
STUDIES = [(1, "none", "disturbances\nnext"), (2, "none", "a look-ahead\nrule was enough"),
           (3, "part", "the two-ramp\nplant"), (4, "part", "a replication\nasked for"),
           (5, "lost", "delay as the\nproblem"), (6, "part", "LP-E as the\nreference"),
           (7, "none", "the claim\nreview"), (8, "none", "close-following\nas the measure"),
           (9, "full", "scope: 295-m\nlanes"), (10, "none", "shares 25-50 %,\ndemand ramps"),
           (11, "none", "the arms,\npicked"), (12, "full", "headline\nevidence")]
GAP = 0.55


def xpos():
    x, out = 0.0, {}
    for _, a, b in PHASES:
        for k in range(a, b + 1):
            out[k] = x
            x += 1.0
        x += GAP
    return out


def mark(ax, x, y, kind):
    r = dict(ms=10, mew=1.6, zorder=3)
    if kind == "full":
        ax.plot(x, y, "o", color=S.LPF, mec=S.LPF, **r)
    elif kind == "part":
        ax.plot(x, y, "o", fillstyle="left", color=S.LPF, mfc=S.LPF, mfcalt=S.BG, mec=S.LPF, **r)
    elif kind == "none":
        ax.plot(x, y, "o", color=S.BG, mec=S.LPF, **r)
    else:
        ax.plot(x, y, "X", color=S.INK2, ms=9, mec=S.BG, mew=1.0, zorder=3)


def main():
    x = xpos()
    fig, ax = plt.subplots(figsize=(7.0, 2.2))
    ax.set_axis_off()
    y = 0.0
    ax.plot([x[1], x[12]], [y, y], color=S.GRID, lw=2.0, zorder=1)
    for name, a, b in PHASES:
        ax.add_patch(plt.Rectangle((x[a] - 0.48, -1.55), x[b] - x[a] + 0.96, 2.35, color="#f1f0ec", lw=0, zorder=0))
        ax.text((x[a] + x[b]) / 2, 0.9, name, ha="center", va="bottom", fontsize=7.6, color=S.INK, fontweight="bold", linespacing=1.0)
    print("# fig-ch6-chain: study, x, outcome, handed on (row)")
    for k, kind, handed in STUDIES:
        mark(ax, x[k], y, kind)
        ax.text(x[k], 0.3, str(k), ha="center", va="bottom", fontsize=6.8, color=S.INK2)
        low = k % 2 == 0
        ty = -1.0 if low else -0.36
        if low:
            ax.plot([x[k], x[k]], [-0.28, -0.95], color=S.GRID, lw=0.8, zorder=1)
        ax.text(x[k], ty, handed.replace("\n", " ") if False else handed, ha="center", va="top", fontsize=6.4, color=S.INK, linespacing=1.0)
        print(f"{k:2d} x={x[k]:.2f} {kind:5s} {'lower' if low else 'upper'} {handed!r}")
    handles = [Line2D([0], [0], ls="none", marker="o", ms=7, color=S.LPF, mec=S.LPF, label="learned policy ahead"),
               Line2D([0], [0], ls="none", marker="o", ms=7, fillstyle="left", color=S.LPF, mfcalt=S.BG, mec=S.LPF, label="ahead in some cells only"),
               Line2D([0], [0], ls="none", marker="o", ms=7, color=S.BG, mec=S.LPF, label="tie or null"),
               Line2D([0], [0], ls="none", marker="X", ms=7, color=S.INK2, label="not replicated")]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=7.0, handletextpad=0.3, columnspacing=1.6, bbox_to_anchor=(0.5, 0.0))
    ax.set_xlim(x[1] - 0.6, x[12] + 0.6)
    ax.set_ylim(-1.6, 1.35)
    fig.subplots_adjust(left=0.0, right=1.0, top=1.0, bottom=0.12)
    out = S.OUT / "app_b_chain.svg"
    fig.savefig(out)
    print("written", out)


if __name__ == "__main__":
    main()
