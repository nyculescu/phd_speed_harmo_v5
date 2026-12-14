"""The plant's road to scale along its length, drawn from the stored network file. Reads only; runs no simulation.
usage: venv/bin/python plant_geometry.py [PREVIEW.png]
Reads docs/local/research/baseline_v2/r2m3_net.xml (lane shapes and lengths) and r2m3_spec.json (signals), checks the
node positions against the network code at tag baseline-v6, writes charts/plant_geometry.svg and prints what it drew."""
import ast
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle

HERE = Path(__file__).resolve().parent
NET_DIR = HERE.parents[2] / "local" / "research" / "baseline_v2"
NET, SPEC = NET_DIR / "r2m3_net.xml", NET_DIR / "r2m3_spec.json"
CODE = Path("/home/catalin/work/phd/wt/t1116/v5b2/freeway/network.py")
OUT = HERE / "charts" / "plant_geometry.svg"

BG, TEXT, TEXT2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#dddcd6"
ROAD, ACCEL, MARK = "#c9c8c1", "#e6e5df", "#fcfcfb"
LANE_W = 3.2
V2V_RANGE = 150.0     # environments.py:38 at tag baseline-v6
NAMES = [("1", "Entry"), ("2", "Approach"), ("3a", "Merge 1"), ("3", "Link"), ("4a", "Merge 2"), ("4", "Downstream"), ("5", "Exit")]

plt.rcParams.update({"svg.fonttype": "none", "font.family": "sans-serif", "font.size": 7.5, "text.color": TEXT,
                     "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT2, "xtick.color": TEXT2, "ytick.color": TEXT2,
                     "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG})


def lanes():
    out = {}
    for ln in ET.parse(NET).getroot().iter("lane"):
        pts = [tuple(map(float, p.split(","))) for p in ln.get("shape").split()]
        out[ln.get("id")] = {"len": float(ln.get("length")), "pts": pts, "accel": ln.get("acceleration") == "1"}
    return out


def code_nodes():
    """Node positions of the two-ramp road as network.build places them with 300-m lanes, read from the code's literals."""
    vals = {}
    for node in ast.parse(CODE.read_text()).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ("NODES", "R2_NODES"):
            vals[node.targets[0].id] = ast.literal_eval(node.value)
    r2 = vals["R2_NODES"]
    nodes = [(n, *r2.get(n, (x, y))) for n, x, y in vals["NODES"]] + [(n, *r2[n]) for n in ("e2", "r02", "rm2")]
    return sorted((n, float(x), float(y)) for n, x, y in nodes)


def straight_lane(ax, lane, fill):
    (x0, y0), (x1, _) = lane["pts"][0], lane["pts"][-1]
    ax.add_patch(Rectangle((x0, y0 - LANE_W / 2), x1 - x0, LANE_W, facecolor=fill, edgecolor="none", zorder=1))


def ramp_band(ax, start, end):
    """A straight band from the ramp's true start to the start of its acceleration lane; its lateral course is schematic."""
    (xa, ya), (xb, yb) = start, end
    h = LANE_W / 2
    ax.add_patch(Polygon([(xa, ya - h), (xb, yb - h), (xb, yb + h), (xa, ya + h)], closed=True, facecolor=ROAD, edgecolor="none", zorder=1))


def draw_road(ax, L, marks):
    for lid, lane in L.items():
        if lid.startswith(":"):
            if all(abs(p[1] - lane["pts"][0][1]) < 1e-6 for p in lane["pts"]):     # straight junction lanes join the sections
                straight_lane(ax, lane, ROAD)
            continue
        if lid.startswith(("r", "rj")):
            continue
        straight_lane(ax, lane, ACCEL if lane["accel"] else ROAD)
    for r, acc in (("r_0", "3a_0"), ("r2_0", "4a_0")):
        ramp_band(ax, L[r]["pts"][0], L[acc]["pts"][0])
    if marks:     # dashed lane lines between the main lanes and beside the acceleration lanes
        for e in ("1", "2", "3a", "3", "4a", "4", "5"):
            n = 4 if e in ("3a", "4a") else 3
            for i in range(n - 1):
                (x0, y0), (x1, _) = L[f"{e}_{i}"]["pts"][0], L[f"{e}_{i}"]["pts"][-1]
                ax.plot([x0, x1], [y0 + LANE_W / 2] * 2, color=MARK, lw=0.6, ls=(0, (4, 4)), zorder=2)
    for acc in ("3a_0", "4a_0"):     # the dead end: the lane stops at full width
        (x1, y1) = L[acc]["pts"][-1]
        ax.plot([x1, x1], [y1 - LANE_W / 2, y1 + LANE_W / 2], color=TEXT, lw=1.4, solid_capstyle="butt", zorder=3)


def ramp_point(L, ramp, acc, x):
    (xa, ya), (xb, yb) = L[ramp]["pts"][0], L[acc]["pts"][0]
    return x, ya + (yb - ya) * (x - xa) / (xb - xa)


def main():
    L = lanes()
    spec = json.loads(SPEC.read_text())
    stored = sorted((n, float(x), float(y)) for n, x, y in spec["nodes"])
    same = stored == code_nodes()
    print(f"node positions of the stored spec equal network.py at {CODE.parent.parent.parent.name}: {same}")
    if not same:
        raise SystemExit("the stored network spec and the network code disagree; not drawing")
    offset_y = 40.0     # netOffset of the stored file: node y = 0 lies at 40 m in the lane shapes
    start = {e: L[f"{e}_1"]["pts"][0][0] for e, _ in NAMES}
    length = {e: L[f"{e}_1"]["len"] for e, _ in NAMES}
    print("section, start x (m), length (m):")
    for e, name in NAMES:
        print(f"  {name}: {start[e]:.2f}, {length[e]:.2f}")
    print(f"acceleration lanes: 3a_0 {L['3a_0']['len']:.2f} m from x {L['3a_0']['pts'][0][0]:.2f}; 4a_0 {L['4a_0']['len']:.2f} m from x {L['4a_0']['pts'][0][0]:.2f}; flagged as acceleration lanes: {L['3a_0']['accel']}, {L['4a_0']['accel']}")
    print(f"ramps: r_0 {L['r_0']['len']:.2f} m + rj_0 {L['rj_0']['len']:.2f} m; r2_0 {L['r2_0']['len']:.2f} m + rj2_0 {L['rj2_0']['len']:.2f} m; signals {spec['tls']}")
    print(f"lane width {L['1_1']['pts'][0][1] - L['1_0']['pts'][0][1]:.2f} m; road end x {L['5_0']['pts'][-1][0]:.2f} m")
    print(f"end of merge 1 to start of merge 2: {L['4a_0']['pts'][0][0] - L['3a_0']['pts'][-1][0]:.2f} m; ramp junctions {[n for n in spec['nodes'] if n[0] in ('m', 'd')]}")

    W, LEFT = 7.5, 0.25
    H = 4.35
    fig = plt.figure(figsize=(W, H))
    axw = W - LEFT - 0.2
    ylo, yhi = -6.0, 47.0     # metres across the road, in the stored file's coordinates
    # (a) the whole road
    xa0, xa1 = -60.0, 6860.0
    ha = 0.95
    axa = fig.add_axes([LEFT / W, 2.62 / H, axw / W, ha / H])
    # (b) merge 1
    xb0, xb1 = 2960.0, 4110.0
    hb = 1.55
    axb = fig.add_axes([LEFT / W, 0.42 / H, axw / W, hb / H])
    ex_a = ((xa1 - xa0) / axw) / ((yhi - ylo) / ha)
    ex_b = ((xb1 - xb0) / axw) / ((yhi - ylo) / hb)
    print(f"lateral exaggeration: (a) {ex_a:.1f} times, (b) {ex_b:.1f} times")

    for ax, (x0, x1), marks in ((axa, (xa0, xa1), False), (axb, (xb0, xb1), True)):
        draw_road(ax, L, marks)
        ax.set_xlim(x0, x1)
        ax.set_ylim(ylo, yhi)
        ax.set_yticks([])
        for s in ("left", "right", "top"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color(GRID)

    top = 40.0
    for i, (e, name) in enumerate(NAMES):
        x0 = start[e]
        axa.plot([x0, x0], [top + 0.5, top + 3.5], color=TEXT2, lw=0.6)
        row = 0 if e in ("1", "3a", "4a", "5") else 1
        axa.text(x0 + length[e] / 2, top + (21.0 if row == 0 else 5.0), f"{name}\n{length[e]:,.0f} m", ha="center", va="bottom",
                 fontsize=7, color=TEXT, linespacing=1.1)
    axa.plot([L["5_0"]["pts"][-1][0]] * 2, [top + 0.5, top + 3.5], color=TEXT2, lw=0.6)
    for r, acc, txt in (("r_0", "3a_0", "Ramp 1, with a signal\nset to green"), ("r2_0", "4a_0", "Ramp 2,\nno signal")):
        x, y = L[r]["pts"][0]
        axa.text(x - 40, y + 1.0, txt, ha="right", va="center", fontsize=7, color=TEXT2, linespacing=1.1)
    axa.annotate("", xy=(700, 22.0), xytext=(80, 22.0), arrowprops=dict(arrowstyle="-|>", color=TEXT2, lw=0.8))
    axa.text(760, 22.0, "direction of travel", va="center", fontsize=7, color=TEXT2)
    axa.set_xticks([k * 1000.0 for k in range(7)] + [6800.0])
    axa.set_xticklabels([f"{k}" for k in range(7)] + ["6.8"])
    axa.set_xlabel("Distance along the road, km", fontsize=7.5)
    axa.text(xa0, top + 38.0, "(a) The whole road", fontsize=8, fontweight="bold", ha="left", va="bottom", clip_on=False)

    # (b) annotations
    acc0, acc1 = L["3a_0"]["pts"][0][0], L["3a_0"]["pts"][-1][0]
    yacc = L["3a_0"]["pts"][0][1]
    axb.annotate("", xy=(acc0, yacc - 5.0), xytext=(acc1, yacc - 5.0), arrowprops=dict(arrowstyle="<->", color=TEXT2, lw=0.7))
    axb.text((acc0 + acc1) / 2, yacc - 6.5, f"acceleration lane, {L['3a_0']['len']:.2f} m, full width", ha="center", va="top", fontsize=7, color=TEXT)
    axb.annotate("dead end, no taper", xy=(acc1, yacc - LANE_W / 2), xytext=(acc1 + 60, yacc - 14.0), fontsize=7, color=TEXT,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.6), va="top")
    sx, sy = ramp_point(L, "r_0", "3a_0", L["r_0"]["pts"][-1][0])
    axb.plot([sx], [sy], marker="s", ms=4.5, color=TEXT, zorder=4)
    axb.annotate("ramp signal, set to green\nat the start of every run", xy=(sx, sy), xytext=(sx - 30, sy - 13.0), ha="right", va="top", fontsize=7,
                 color=TEXT, arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.6), linespacing=1.1)
    rx, ry = L["r_0"]["pts"][0]
    axb.text(rx + 15, ry + 6.0, f"ramp 1, one lane:\n{L['r_0']['len']:.1f} + {L['rj_0']['len']:.1f} m", ha="right", va="bottom", fontsize=7, color=TEXT2,
             linespacing=1.1)
    axb.text(xb0 + 8, 42.0, "3 main lanes, 3.2 m wide, 100 km/h", ha="left", va="bottom", fontsize=7, color=TEXT)
    axb.text(3880, 42.0, "link between the merges", ha="left", va="bottom", fontsize=7, color=TEXT2)
    bx = 3900.0
    axb.plot([bx, bx + V2V_RANGE], [8.0, 8.0], color=TEXT, lw=1.2, solid_capstyle="butt")
    for x in (bx, bx + V2V_RANGE):
        axb.plot([x, x], [6.8, 9.2], color=TEXT, lw=1.0)
    axb.text(bx + V2V_RANGE / 2, 6.0, f"{V2V_RANGE:.0f} m, the range of the link\nbetween automated cars", ha="center", va="top", fontsize=7,
             color=TEXT2, linespacing=1.1)
    axb.set_xticks(range(3000, 4101, 100))
    axb.set_xticklabels([f"{x:,}" for x in range(3000, 4101, 100)])
    axb.set_xlabel("Distance along the road, m", fontsize=7.5)
    axb.text(xb0, yhi + 3.0, "(b) Merge 1 in detail (merge 2 is built the same way, without a signal)", fontsize=8, fontweight="bold",
             ha="left", va="bottom", clip_on=False)
    print(f"merge 1 signal drawn at x {sx:.2f} m; offset of the stored file's y axis {offset_y} m")
    OUT.parent.mkdir(exist_ok=True)
    fig.savefig(OUT, format="svg")
    print(f"wrote {OUT}")
    if len(sys.argv) > 1:
        fig.savefig(sys.argv[1], dpi=200)


if __name__ == "__main__":
    main()
