"""Timing of one decision cycle for one automated car, drawn from the plant's settings. Reads only; runs no simulation.
usage: venv/bin/python system_timing.py [PREVIEW.png]
The settings are read from the code and configuration at tag baseline-v6 (/home/catalin/work/phd/wt/t1116): the gap levels and
the link range (v5b2/freeway/environments.py), the controller call (v5b2/freeway/evaluate.py), the simulation step
(v5b2/freeway/vehicles.py), the PRS re-pick interval (v5b2/freeway/supervisory.py), and the hold and the rise limit of the final
benchmark (analysis/t1107/data/env_v3.json). The clocks below follow CavEnv._obs, _apply and _v2v and Greedy.__call__. The
sequence of leaders is invented for the drawing; it is not a simulated run. Writes charts/system_timing.svg."""
import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
CODE = Path("/home/catalin/work/phd/wt/t1116")
OUT = HERE / "charts" / "system_timing.svg"

BG, TEXT, TEXT2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#dddcd6"
RULE, LEARNED = "#1baf7a", "#2a78d6"     # visual brief: every non-learning controller aqua, LP-F blue

plt.rcParams.update({"svg.fonttype": "none", "font.family": "sans-serif", "font.size": 7.5, "text.color": TEXT,
                     "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "xtick.color": TEXT2, "ytick.color": TEXT2,
                     "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG})


def grab(path, pattern):
    m = re.search(pattern, (CODE / path).read_text())
    if not m:
        raise SystemExit(f"{pattern!r} not found in {path}")
    return m.group(1)


def settings():
    env = json.loads((CODE / "analysis/t1107/data/env_v3.json").read_text())
    return {"levels": tuple(float(x) for x in grab("v5b2/freeway/environments.py", r"\nHEADWAYS_S = \(([^)]*)\)").split(",")),
            "range": float(grab("v5b2/freeway/environments.py", r"\nV2V_RANGE = ([0-9.]+)")),
            "call": float(grab("v5b2/freeway/evaluate.py", r'kw = \{"cav": True, "decision": ([0-9.]+)\}')),
            "step": float(grab("v5b2/freeway/vehicles.py", r"\nSTEP = ([0-9.]+)")),
            "repick": float(grab("v5b2/freeway/supervisory.py", r"HORIZON, REPICK, DATA_STEP = [0-9.]+, ([0-9.]+),")),
            "hold": float(env["hold"]), "rise": float(env["plant"]["tau_rise"])}


T_END = 45.0
CUT_IN, CUT_OUT = 30.4, 36.6     # invented: a human-driven car is this car's leader in between; before and after, the same automated car
WANT = 3     # both controllers request the shortest level, 0.8 s


def leader(t):
    return "human" if CUT_IN <= t < CUT_OUT else "auto"


def held_levels(s, policy):
    """Level index after each call, and each request with whether it moved the level (CavEnv._apply; Greedy asks only when due)."""
    lvl, moved, asked, steps, reqs = 0, -1e9, -1e9, [(0.0, 0)], []
    t = 0.0
    while t < T_END - 1e-9:
        due = t - asked >= s["hold"] - 1e-9     # CavEnv._obs: the 10-s ask clock, read at a call
        if due:
            asked = t
        if not policy or due:
            d = (WANT > lvl) - (WANT < lvl)
            ok = bool(d) and t - moved >= s["hold"] - 1e-9
            if ok:
                lvl, moved = lvl + d, t
                steps.append((t, lvl))
            reqs.append((t, ok))
        t += s["call"]
    return steps, reqs


def applied(s, steps):
    """The gap set at each 1-s update (CavEnv._v2v): bound only behind the same automated leader on two updates; rises limited."""
    cur, prev, out = s["levels"][0], "auto", [(0.0, s["levels"][0])]
    for k in range(1, int(T_END) + 1):
        t = float(k)
        lvl = max(l for tt, l in steps if tt < t - 1e-9) if any(tt < t - 1e-9 for tt, _ in steps) else 0
        ld = leader(t)
        on = ld == "auto" and prev == "auto"
        prev = ld
        want = s["levels"][lvl] if on else s["levels"][0]
        want = min(want, round(cur + s["rise"], 6))
        if want != cur:
            cur = want
            out.append((t, cur))
    return out


def stairs(points, t_end):
    xs, ys = [], []
    for i, (t, y) in enumerate(points):
        t1 = points[i + 1][0] if i + 1 < len(points) else t_end
        xs += [t, t1]
        ys += [y, y]
    return xs, ys


def main():
    s = settings()
    print("settings read:", s)
    steps_r, reqs_r = held_levels(s, policy=False)
    steps_p, reqs_p = held_levels(s, policy=True)
    print("held level moves, rule:", steps_r, "; learned policy:", steps_p, "; equal:", steps_r == steps_p)
    print("rule requests (t, moved):", reqs_r)
    print("policy requests (t, moved):", reqs_p)
    gap = applied(s, steps_r)
    print("applied gap (t, s):", gap)
    held = [(t, s["levels"][l]) for t, l in steps_r]

    fig = plt.figure(figsize=(7.5, 4.3))
    LEFT, W = 2.05, 7.5
    ax1 = fig.add_axes([LEFT / W, 2.2 / 4.3, (W - LEFT - 0.15) / W, 1.85 / 4.3])
    ax2 = fig.add_axes([LEFT / W, 0.42 / 4.3, (W - LEFT - 0.15) / W, 1.5 / 4.3], sharex=ax1)
    rows = ["Simulation step, every 0.1 s", "Environment update, every 1 s:\nlink check, applied gap",
            "Controller call, every 5 s", "Rule (here FG): a request\nfor every car at every call",
            "Learned policy: a request for\nthis car when its 10-s clock is due", "Leader of this car"]
    ys = list(range(len(rows)))[::-1]
    for x in [k * s["call"] for k in range(int(T_END / s["call"]) + 1)]:
        for ax in (ax1, ax2):
            ax.axvline(x, color=GRID, lw=0.6, zorder=0)
    y = ys[0]
    n = int(round(T_END / s["step"]))
    ax1.vlines([k * s["step"] for k in range(n + 1)], y - 0.18, y + 0.18, color=TEXT2, lw=0.25)
    y = ys[1]
    ax1.vlines(range(int(T_END) + 1), y - 0.25, y + 0.25, color=TEXT2, lw=0.8)
    y = ys[2]
    ax1.vlines([k * s["call"] for k in range(int(T_END / s["call"]) + 1)], y - 0.32, y + 0.32, color=TEXT, lw=1.4)
    for row, reqs, col in ((ys[3], reqs_r, RULE), (ys[4], reqs_p, LEARNED)):
        for t, ok in reqs:
            ax1.plot([t], [row], marker="o", ms=7, mew=1.6, mec=col, mfc=col if ok else BG, zorder=3)
    y = ys[5]
    segs = [(0.0, CUT_IN, "automated car, linked"), (CUT_IN, CUT_OUT, "human-driven\ncar cut in"), (CUT_OUT, T_END, "automated car")]
    for a, b, txt in segs:
        ax1.plot([a + 0.15, b - 0.15], [y, y], color=TEXT2 if "human" not in txt else TEXT, lw=5, solid_capstyle="butt", alpha=0.35 if "human" not in txt else 0.8)
        ax1.text((a + b) / 2, y - 0.3, txt, ha="center", va="top", fontsize=6.5, color=TEXT2, linespacing=1.0)
    ax1.set_yticks(ys)
    ax1.set_yticklabels(rows, fontsize=7)
    ax1.set_ylim(-1.15, len(rows) - 0.4)
    ax1.tick_params(axis="x", labelbottom=False, length=0)
    ax1.tick_params(axis="y", length=0)
    for sp in ax1.spines.values():
        sp.set_visible(False)

    hx, hy = stairs(held, T_END)
    gx, gy = stairs(gap, T_END)
    ax2.plot(hx, hy, color=TEXT2, lw=1.6, ls=(0, (3, 2)), label="held level", zorder=2)
    ax2.plot(gx, gy, color=TEXT, lw=2.0, label="applied time gap", zorder=3)
    ax2.set_yticks(sorted(set(s["levels"]) | {1.4}))
    ax2.set_ylim(0.55, 1.72)
    ax2.set_ylabel("Time gap, s", fontsize=7.5)
    ax2.set_xlim(-0.8, T_END + 0.5)
    ax2.set_xticks(range(0, int(T_END) + 1, 5))
    ax2.set_xlabel("Time, s", fontsize=7.5)
    ax2.grid(axis="y", color=GRID, lw=0.6)
    for sp in ("top", "right"):
        ax2.spines[sp].set_visible(False)
    ax2.legend(loc="upper left", bbox_to_anchor=(-0.38, 1.0), frameon=False, fontsize=7, handlelength=2.4)
    ax2.text(-0.375, 0.5, "Requests above:\nfilled, the level moved;\nhollow, no move (the 10-s\nhold, or already at the level)", transform=ax2.transAxes,
             fontsize=6.5, color=TEXT2, va="center", ha="left", linespacing=1.1)
    ax2.annotate("one level step per 10 s:\n1.6 s to 0.8 s takes 20 s", xy=(10.6, 1.0), xytext=(11.8, 1.45), fontsize=6.5, color=TEXT2,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.6), linespacing=1.05)
    ax2.annotate("applied at the next\n1-s update", xy=(1.0, 1.2), xytext=(2.0, 0.84), fontsize=6.5, color=TEXT2,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.6), linespacing=1.05)
    ax2.annotate(f"link lost: back to 1.6 s at\n+{s['rise']:g} s per second, in 4 s", xy=(32.0, 1.2), xytext=(23.2, 1.45), fontsize=6.5,
                 color=TEXT2, arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.6), linespacing=1.05, ha="left")
    ax2.annotate("same automated leader on two\nupdates: the shorter gap at once", xy=(38.0, 0.8), xytext=(29.0, 0.6), fontsize=6.5,
                 color=TEXT2, arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.6), linespacing=1.05, ha="left")
    OUT.parent.mkdir(exist_ok=True)
    fig.savefig(OUT, format="svg")
    print(f"wrote {OUT}")
    if len(sys.argv) > 1:
        fig.savefig(sys.argv[1], dpi=200)


if __name__ == "__main__":
    main()
