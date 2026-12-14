"""The systems-engineering elements of the thesis on a Vee, with the chapters that hold them. Reads no data; runs no simulation.
usage: venv/bin/python system_vee.py [PREVIEW.png]
The elements and chapters are those of the table "The systems-engineering elements and where they sit" in
chapters/ch01_introduction.qmd (tbl-intro-se); the implementation box is the identity table of appendix A (tbl-plant-identity).
Writes charts/system_vee.svg and prints the boxes it drew."""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

HERE = Path(__file__).resolve().parent
OUT = HERE / "charts" / "system_vee.svg"

BG, TEXT, TEXT2, GRID, FILL = "#fcfcfb", "#0b0b0b", "#52514e", "#dddcd6", "#f1f0eb"

plt.rcParams.update({"svg.fonttype": "none", "font.family": "sans-serif", "font.size": 7.5, "text.color": TEXT,
                     "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG})

# (title, text, chapters, dashed outline): left arm from the top down, then the base, then the right arm from the bottom up
LEFT = [("Need", "does a learned gap controller do\nbetter than rules, and where?", "Ch. 1, 5", False),
        ("Stated use", "compare gap controllers on paired\ndifferences; 50 % automated cars,\nsteady traffic or two fixed slowdowns", "Ch. 5, App. A", False),
        ("Requirements", "28 on the plant;\nR1 to R5 on an evaluation", "Ch. 5, App. A, Ch. 2", False),
        ("Architecture and design", "scenario, environment layer, simulator,\nmeasurement, controller; the rules,\nthe selector and the learned policy", "Ch. 5, 6, 7", False)]
BASE = ("Implementation", "frozen code, plant file and policies,\nwith checksums", "App. A", False)
RIGHT = [("Evaluation", "chain of studies, final benchmark,\noperating map, stress conditions\nand plant changes", "Ch. 6, 7, 8", False),
         ("Validation for the stated use", "comparison with field knowledge where\nit exists; partial. Against an operational\nsystem it is impossible", "Ch. 4, 5", True),
         ("Verification of the plant", "determinism, read-backs of inputs,\ntraces of what a counter counts,\nrecomputation of readings", "Ch. 3, 5, App. A", False),
         ("Unit tests and tool checks", "unit tests of the code;\ntool checks before a study", "Ch. 5, App. A", False)]


def box(ax, x, y, w, h, title, text, chap, dashed):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0,rounding_size=0.06", facecolor=FILL,
                                edgecolor=TEXT2, lw=0.9, ls=(0, (3, 2)) if dashed else "-", zorder=2))
    ax.text(x - w / 2 + 0.08, y + h / 2 - 0.07, title, ha="left", va="top", fontsize=7.5, fontweight="bold", zorder=3)
    ax.text(x - w / 2 + 0.08, y + h / 2 - 0.25, text, ha="left", va="top", fontsize=6.6, color=TEXT, linespacing=1.15, zorder=3)
    ax.text(x + w / 2 - 0.08, y - h / 2 + 0.06, chap, ha="right", va="bottom", fontsize=6.6, color=TEXT2, zorder=3)
    print(f"box: {title} | {text.replace(chr(10), ' ')} | {chap}{' | dashed' if dashed else ''}")


def main():
    W, H = 7.5, 5.4
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")
    bw, bh = 2.05, 0.82
    tops = [4.8, 3.8, 2.8, 1.8]
    xl = [1.2, 1.6, 2.0, 2.4]
    xr = [W - x for x in xl]
    yb, hb = 0.9, 0.6
    for (t, s, c, d), x, y in zip(LEFT, xl, tops):
        box(ax, x, y, bw, bh, t, s, c, d)
    box(ax, W / 2, yb, 2.4, hb, *BASE)
    for (t, s, c, d), x, y in zip(RIGHT, xr, tops):
        box(ax, x, y, bw, bh, t, s, c, d)
    for i in range(len(tops) - 1):     # the arms of the Vee
        ax.annotate("", xy=(xl[i + 1] - 0.45, tops[i + 1] + bh / 2), xytext=(xl[i] - 0.45, tops[i] - bh / 2),
                    arrowprops=dict(arrowstyle="-|>", color=TEXT2, lw=0.9), zorder=1)
        ax.annotate("", xy=(xr[i] + 0.45, tops[i] - bh / 2), xytext=(xr[i + 1] + 0.45, tops[i + 1] + bh / 2),
                    arrowprops=dict(arrowstyle="-|>", color=TEXT2, lw=0.9), zorder=1)
    ax.annotate("", xy=(W / 2 - 0.9, yb + hb / 2), xytext=(xl[-1] - 0.45, tops[-1] - bh / 2),
                arrowprops=dict(arrowstyle="-|>", color=TEXT2, lw=0.9), zorder=1)
    ax.annotate("", xy=(xr[-1] + 0.45, tops[-1] - bh / 2), xytext=(W / 2 + 0.9, yb + hb / 2),
                arrowprops=dict(arrowstyle="-|>", color=TEXT2, lw=0.9), zorder=1)
    for x0, x1, y in zip(xl, xr, tops):     # each element on the left and the element that checks it on the right
        ax.plot([x0 + bw / 2 + 0.04, x1 - bw / 2 - 0.04], [y, y], color=TEXT2, lw=0.8, ls=(0, (2, 2)), zorder=1)
    ax.text(W / 2, tops[0] + 0.08, "answers", ha="center", va="bottom", fontsize=6.6, color=TEXT2)
    ax.text(W / 2, tops[1] + 0.08, "assessed against field\nknowledge, for the use", ha="center", va="bottom", fontsize=6.6, color=TEXT2, linespacing=1.05)
    ax.text(W / 2, tops[2] + 0.08, "verified\nagainst", ha="center", va="bottom", fontsize=6.6, color=TEXT2, linespacing=1.05)
    ax.text(W / 2, tops[3] + 0.08, "tested\nagainst", ha="center", va="bottom", fontsize=6.6, color=TEXT2, linespacing=1.05)
    ax.text(0.15, H - 0.1, "Specification", fontsize=7.5, color=TEXT2, ha="left", va="center")
    ax.text(W - 0.15, H - 0.1, "Checks and evaluation", fontsize=7.5, color=TEXT2, ha="right", va="center")
    band = "Across all levels: traceability (each number names its stored source; each result row is tied to frozen code, a plant file\nand a scenario) and the decision record (the dated log, its corrections, the lines stopped, killed or withdrawn; Ch. 3, 9)"
    ax.add_patch(FancyBboxPatch((0.15, 0.1), W - 0.3, 0.42, boxstyle="round,pad=0,rounding_size=0.05", facecolor=BG, edgecolor=GRID, lw=0.9))
    ax.text(W / 2, 0.31, band, ha="center", va="center", fontsize=6.6, color=TEXT2, linespacing=1.15)
    print("band:", band.replace("\n", " "))
    OUT.parent.mkdir(exist_ok=True)
    fig.savefig(OUT, format="svg")
    print(f"wrote {OUT}")
    if len(sys.argv) > 1:
        fig.savefig(sys.argv[1], dpi=200)


if __name__ == "__main__":
    main()
