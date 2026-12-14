"""Shared style for the thesis charts (visual brief, 2026-11-20): colours by role, hairline grid, thin marks, SVG with live text."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MaxNLocator

HERE = Path(__file__).resolve().parent
OUT = HERE / "charts"
PY = "/home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/venv/bin/python"

BG = "#fcfcfb"
INK = "#0b0b0b"
INK2 = "#52514e"
GRID = "#dddcd6"
LPF = "#2a78d6"
LPR = "#eb6834"
RULE = "#1baf7a"
NC = "#3f3e3a"
ROLE = {"LP-F": LPF, "LP-R": LPR, "LP-E": LPF, "NC": NC}
MARKER = {"LA": "o", "LA2": "s", "ZR1": "s", "ZR2": "^", "PRS": "D", "FG": "v", "FG-1.2": "P"}
WIDTH = 7.5
MS = 6.5  # marker size in points: about 8.7 px
RING = 1.5  # marker ring in points: 2 px
LW = 1.5  # line width in points: 2 px

plt.rcParams.update({
    "svg.fonttype": "none",
    "font.family": "sans-serif",
    "font.sans-serif": ["Liberation Sans", "Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 9,
    "text.color": INK,
    "axes.labelcolor": INK,
    "axes.edgecolor": GRID,
    "axes.facecolor": BG,
    "figure.facecolor": BG,
    "savefig.facecolor": BG,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "grid.linestyle": "-",
    "axes.axisbelow": True,
    "xtick.color": INK2,
    "ytick.color": INK2,
    "xtick.labelcolor": INK2,
    "ytick.labelcolor": INK,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "axes.titlesize": 9.5,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.titlepad": 6,
    "legend.frameon": False,
    "legend.fontsize": 8.5,
    "svg.hashsalt": "thesis",
})


def clean(ax, xgrid=True, ygrid=False):
    for s in ax.spines.values():
        s.set_visible(False)
    ax.grid(False)
    if xgrid:
        ax.xaxis.grid(True)
    if ygrid:
        ax.yaxis.grid(True)


def refline(ax, x, dashed=False, vertical=True):
    """Zero line in secondary ink; a threshold dashed."""
    kw = dict(color=INK2, lw=0.8, ls=(0, (3, 2)) if dashed else "-", zorder=1)
    (ax.axvline if vertical else ax.axhline)(x, **kw)


def point(ax, x, y, lo=None, hi=None, color=LPF, marker="o", hollow=False, vertical=False, z=3):
    """An estimate with its interval as a line through it."""
    if lo is not None:
        if vertical:
            ax.plot([x, x], [lo, hi], color=color, lw=LW, solid_capstyle="butt", zorder=z)
        else:
            ax.plot([lo, hi], [y, y], color=color, lw=LW, solid_capstyle="butt", zorder=z)
    ax.plot([x], [y], marker=marker, ms=MS, color=BG if hollow else color, mec=color if hollow else BG,
            mew=RING if not hollow else LW, ls="none", zorder=z + 1)


def handle(label, color, marker="o", hollow=False, line=True):
    return Line2D([0], [0], color=color, lw=LW if line else 0, marker=marker, ms=MS, mfc=BG if hollow else color,
                  mec=color if hollow else BG, mew=LW if hollow else RING, label=label)


def save(fig, name):
    OUT.mkdir(exist_ok=True)
    path = OUT / name
    fig.savefig(path, format="svg", metadata={"Date": None, "Creator": None})
    plt.close(fig)
    print(f"wrote {path}")
    return path


def ticks(ax, n=4, axis="x"):
    """Few ticks, no trailing zeros, true minus sign."""
    a = ax.xaxis if axis == "x" else ax.yaxis
    a.set_major_locator(MaxNLocator(nbins=n, steps=[1, 2, 2.5, 5, 10]))
    a.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.6g}".replace("-", "−")))


def fmt(x):
    return f"{x:+.1f}".replace("-", "−")
