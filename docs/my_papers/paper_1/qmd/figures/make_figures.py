"""Paper 1 figures from baseline v6's stored reading and, for the paired differences, its stored nominal rows.
usage: make_figures.py [READING_JSON] [ro]     with ro: the same figures with Romanian labels, as fig_*_ro.svg"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARGS = [a for a in sys.argv[1:] if a != "ro"]
RO = "ro" in sys.argv[1:]
READING = Path(ARGS[0]) if ARGS else Path("/home/catalin/work/phd/v5b1_runs/baseline_v6/reading/reading.json")
EVAL = Path("/home/catalin/work/phd/v5b1_runs/baseline_v6/eval_all")
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#dddcd6", "#fcfcfb"
SERIES = {"V0": "#2a78d6", "M5": "#eb6834"}
NAMES = {"lr400_16_1": "LA", "3ex1": "ZR1", "3ex2": "ZR2", "MPC-F2": "PRS"} # stored key -> name for readers
POLICY = {"V0": "LP-F", "M5": "LP-R"}
FONT = 'font-family="Helvetica, Arial, sans-serif"'
# English text -> Romanian text; a text absent here is the same in both
RO_TEXT = {
    "Paired effects of the two learned trainings against four controllers": "Efectele pereche ale celor două antrenări față de patru controlere",
    "mark: effect; line: 99 % interval; dashed: threshold": "marcaj: efect; linie: interval de încredere 99 %; întrerupt: prag",
    "(a) Close-following, effect in %": "(a) Mers prea aproape, efect în %", "(b) Delay, effect in %": "(b) Întârziere, efect în %",
    "effect ≥ +5 %": "efect ≥ +5 %", "lower end > −1 %": "capătul de jos > −1 %", "against": "față de",
    "Cumulative distribution of the paired differences in close-following per scenario and learner, for the two learned trainings against four controllers":
        "Distribuția cumulată a diferențelor pereche la mersul prea aproape, pe scenariu și rulare de antrenare, pentru cele două antrenări față de patru controlere",
    "curve: share of pairs at or below the value; mark: median (the effect)": "curbă: ponderea perechilor până la valoare; marcaj: mediana (efectul)",
    "paired difference, % of the controller's median": "diferență pereche, % din mediana controlerului",
    "learned policy more": "politica învățată: mai mult", "learned policy less close-following": "politica învățată: mai puțin mers prea aproape",
    "less in": "mai puțin în", "of pairs, median": "din perechi, mediană", "median": "mediană", "less close-following in": "mai puțin mers prea aproape în", "pairs": "perechi",
    "The synthetic freeway: three main lanes and two on-ramps with acceleration lanes that end without a taper":
        "Autostrada sintetică: trei benzi și două bretele de acces cu benzi de accelerare care se termină fără pană de racordare",
    "acceleration lane, 295 m, at 3.5 km": "bandă de accelerare, 295 m, la km 3,5", "acceleration lane, 295 m, at 5.0 km": "bandă de accelerare, 295 m, la km 5,0",
    "traffic →": "trafic →", "6.8 km, three main lanes, 100 km/h (not to scale)": "6,8 km, trei benzi, 100 km/h (nu la scară)",
    "automated car": "mașină automatizată", "human-driven car": "mașină condusă de om"}


def T(s: str) -> str:
    return RO_TEXT.get(s, s) if RO else s


def N(s: str) -> str:
    """A formatted number: decimal comma and a point for thousands in Romanian."""
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".") if RO else s


def effects() -> str:
    R = json.loads(READING.read_text())["nominal"]
    # measure, title, axis from, axis to, ticks, threshold, threshold label
    panels = [("TTC < 3 s", "(a) Close-following, effect in %", 0.0, 24.0, [0, 5, 10, 15, 20], 5.0, "effect ≥ +5 %"),
              ("delay", "(b) Delay, effect in %", -1.5, 2.5, [-1, 0, 1, 2], -1.0, "lower end > −1 %")]
    W, H, top, row, left, pw, gap = 760, 250, 58, 42, 86, 300, 50
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{T('Paired effects of the two learned trainings against four controllers')}">',
         f'<rect width="{W}" height="{H}" fill="{SURF}"/>']
    for k, (t, c) in enumerate(SERIES.items()):
        x = left + 150 * k
        mark = f'<circle cx="{x}" cy="16" r="4.5" fill="{c}"/>' if t == "V0" else f'<rect x="{x - 4.5}" y="11.5" width="9" height="9" fill="{c}"/>'
        o.append(f'{mark}<text x="{x + 10}" y="20" {FONT} font-size="12" fill="{INK2}">{POLICY[t]}</text>')
    o.append(f'<text x="{left + 300}" y="20" {FONT} font-size="12" fill="{INK2}">{T('mark: effect; line: 99 % interval; dashed: threshold')}</text>')
    for p, (m, title, lo, hi, ticks, bar, bar_label) in enumerate(panels):
        x0 = left + p * (pw + gap + 36)
        X = lambda v: x0 + pw * (min(max(v, lo), hi) - lo) / (hi - lo)
        o.append(f'<text x="{x0}" y="{top - 16}" {FONT} font-size="12.5" font-weight="600" fill="{INK}">{T(title)}</text>')
        for v in ticks:
            o.append(f'<line x1="{X(v):.1f}" y1="{top}" x2="{X(v):.1f}" y2="{top + 4 * row}" stroke="{GRID}" stroke-width="1"/>')
            o.append(f'<text x="{X(v):.1f}" y="{top + 4 * row + 16}" {FONT} font-size="11" fill="{INK2}" text-anchor="middle">{f"{v:+d}" if v else "0"}</text>')
        o.append(f'<line x1="{X(0):.1f}" y1="{top}" x2="{X(0):.1f}" y2="{top + 4 * row}" stroke="{INK2}" stroke-width="1"/>')
        o.append(f'<line x1="{X(bar):.1f}" y1="{top}" x2="{X(bar):.1f}" y2="{top + 4 * row}" stroke="{INK2}" stroke-width="1" stroke-dasharray="4 3"/>')
        o.append(f'<text x="{X(bar):.1f}" y="{top - 3}" {FONT} font-size="10" fill="{INK2}" text-anchor="middle">{T(bar_label)}</text>')
        for i, (opp, name) in enumerate(NAMES.items()):
            if p == 0:
                o.append(f'<text x="{x0 - 10}" y="{top + i * row + row / 2 + 4}" {FONT} font-size="12" fill="{INK}" text-anchor="end">{name}</text>')
            for j, (t, c) in enumerate(SERIES.items()):
                e = R[f"{t} vs {opp}"]["per"][m]
                assert lo <= e["lo"] and e["hi"] <= hi, f"{t} vs {opp}, {m}: the interval leaves the axis"
                y = top + i * row + 13 + j * 16
                tip = f"<title>{POLICY[t]} {T('against')} {name}: {N(f'{e['e']:+.1f}')} % [{N(f'{e['lo']:+.1f}')}; {N(f'{e['hi']:+.1f}')}]</title>" if RO else f"<title>{POLICY[t]} against {name}: {e['e']:+.1f} % [{e['lo']:+.1f}, {e['hi']:+.1f}]</title>"
                o.append(f'<g>{tip}<line x1="{X(e["lo"]):.1f}" y1="{y}" x2="{X(e["hi"]):.1f}" y2="{y}" stroke="{c}" stroke-width="2" stroke-linecap="round"/>')
                o.append(f'<circle cx="{X(e["e"]):.1f}" cy="{y}" r="5.5" fill="{c}" stroke="{SURF}" stroke-width="2"/></g>' if t == "V0" else
                         f'<rect x="{X(e["e"]) - 5:.1f}" y="{y - 5}" width="10" height="10" fill="{c}" stroke="{SURF}" stroke-width="2"/></g>')
    o.append("</svg>")
    return "\n".join(o)


def pair_values() -> dict:
    """(training, opponent) -> the sorted paired differences in close-following over scenarios and learners, in % of the opponent's
    median (the unit of the effect), with their median and the share of pairs in which the learner had less."""
    R = {}
    for f in sorted(EVAL.glob("b_*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            if r["name"].startswith("nominal|"):
                R[r["name"]] = r["ttc_net"]
    if not R:
        raise SystemExit(f"no nominal rows under {EVAL}")
    seeds = sorted({n.split("|")[1] for n in R})
    out = {}
    for t in SERIES:
        for o in NAMES:
            y = sorted(R[f"nominal|{s}|{o}"] for s in seeds)
            den = (y[len(y) // 2 - 1] + y[len(y) // 2]) / 2 if len(y) % 2 == 0 else y[len(y) // 2]
            if den <= 0:
                raise SystemExit(f"{o}: the median is not positive")
            d = sorted(100.0 * (R[f"nominal|{s}|{o}"] - R[f"nominal|{s}|{t}c{i}"]) / den for s in seeds for i in range(5))
            n = len(d)
            out[(t, o)] = {"d": d, "median": (d[n // 2 - 1] + d[n // 2]) / 2 if n % 2 == 0 else d[n // 2], "less": sum(x > 0 for x in d) / n}
    return out


def pairs() -> str:
    V = pair_values()
    stored = json.loads(READING.read_text())["nominal"]
    for (t, o), v in V.items():     # the curve's median is the stored effect
        assert abs(v["median"] - stored[f"{t} vs {o}"]["per"]["TTC < 3 s"]["e"]) < 1e-9, (t, o)
    lo, hi, W, H, left, top, pw, ph, gx, gy = -200.0, 300.0, 760, 420, 58, 62, 300, 118, 64, 66
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{T('Cumulative distribution of the paired differences in close-following per scenario and learner, for the two learned trainings against four controllers')}">',
         f'<rect width="{W}" height="{H}" fill="{SURF}"/>']
    for k, (t, c) in enumerate(SERIES.items()):
        x = left + 110 * k
        mark = f'<circle cx="{x}" cy="16" r="4.5" fill="{c}"/>' if t == "V0" else f'<rect x="{x - 4.5}" y="11.5" width="9" height="9" fill="{c}"/>'
        o.append(f'{mark}<text x="{x + 10}" y="20" {FONT} font-size="12" fill="{INK2}">{POLICY[t]}</text>')
    o.append(f'<text x="{left + 230}" y="20" {FONT} font-size="12" fill="{INK2}">{T('curve: share of pairs at or below the value; mark: median (the effect)')}</text>')
    for p, (opp, name) in enumerate(NAMES.items()):
        x0, y0 = left + (p % 2) * (pw + gx), top + (p // 2) * (ph + gy)
        X = lambda v: x0 + pw * (min(max(v, lo), hi) - lo) / (hi - lo)
        Y = lambda q: y0 + ph * (1.0 - q)
        o.append(f'<text x="{x0}" y="{y0 - 22}" {FONT} font-size="12.5" font-weight="600" fill="{INK}">({"abcd"[p]}) {T('against')} {name}</text>')
        for q in (0.0, 0.5, 1.0):
            o.append(f'<line x1="{x0}" y1="{Y(q):.1f}" x2="{x0 + pw}" y2="{Y(q):.1f}" stroke="{GRID}" stroke-width="1"/>')
            o.append(f'<text x="{x0 - 8}" y="{Y(q) + 4:.1f}" {FONT} font-size="11" fill="{INK2}" text-anchor="end">{100 * q:.0f} %</text>')
        for v in (-200, -100, 0, 100, 200, 300):
            o.append(f'<line x1="{X(v):.1f}" y1="{y0}" x2="{X(v):.1f}" y2="{y0 + ph}" stroke="{INK2 if v == 0 else GRID}" stroke-width="1"/>')
            o.append(f'<text x="{X(v):.1f}" y="{y0 + ph + 16}" {FONT} font-size="11" fill="{INK2}" text-anchor="middle">{f"{v:+d}" if v else "0"}</text>')
        if p >= 2:
            o.append(f'<text x="{x0 + pw / 2}" y="{y0 + ph + 34}" {FONT} font-size="11.5" fill="{INK2}" text-anchor="middle">{T("paired difference, % of the controller's median")}</text>')
        o.append(f'<text x="{X(0) - 6:.1f}" y="{y0 - 6}" {FONT} font-size="10" fill="{INK2}" text-anchor="end">{T('learned policy more')}</text>')
        o.append(f'<text x="{X(0) + 6:.1f}" y="{y0 - 6}" {FONT} font-size="10" fill="{INK2}">{T('learned policy less close-following')}</text>')
        for j, (t, c) in enumerate(SERIES.items()):
            v = V[(t, opp)]
            d, n = v["d"], len(v["d"])
            pts = [(x, (i + 1) / n) for i, x in enumerate(d) if lo <= x <= hi]
            if not pts:
                raise SystemExit(f"{t} against {opp}: no difference inside the axis")
            pts = [(lo, sum(x < lo for x in d) / n)] + pts[::5] + ([] if (len(pts) - 1) % 5 == 0 else [pts[-1]]) + [(hi, sum(x <= hi for x in d) / n)]
            xy = [f"{X(x):.1f},{Y(q):.1f}" for x, q in pts]
            path = " ".join(a for a, b in zip(xy, [None] + xy) if a != b)     # no vertex twice in a row
            tip = f"<title>{POLICY[t]} {T('against')} {name}: {T('median')} {N(f'{v['median']:+.1f}')} %; {T('less close-following in')} {N(f'{100 * v['less']:.1f}')} % {'din' if RO else 'of'} {N(f'{n:,}')} {T('pairs')}</title>"
            o.append(f'<g>{tip}<polyline points="{path}" fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>')
            o.append(f'<circle cx="{X(v["median"]):.1f}" cy="{Y(0.5):.1f}" r="5.5" fill="{c}" stroke="{SURF}" stroke-width="2"/></g>' if t == "V0" else
                     f'<rect x="{X(v["median"]) - 5:.1f}" y="{Y(0.5) - 5:.1f}" width="10" height="10" fill="{c}" stroke="{SURF}" stroke-width="2"/></g>')
            yl = y0 + ph - 30 + 15 * j
            mark = f'<circle cx="{x0 + pw - 178}" cy="{yl - 4}" r="4" fill="{c}"/>' if t == "V0" else f'<rect x="{x0 + pw - 182}" y="{yl - 8}" width="8" height="8" fill="{c}"/>'
            o.append(f'{mark}<text x="{x0 + pw - 170}" y="{yl}" {FONT} font-size="11" fill="{INK}">{T('less in')} {100 * v["less"]:.0f} %{"," if RO else ""} {T('median') if RO else 'of pairs, median'} {N(f'{v["median"]:+.1f}')} %</text>')
    o.append("</svg>")
    return "\n".join(o)


def plant() -> str:
    car = lambda x, y, auto: f'<rect x="{x}" y="{y}" width="22" height="10" rx="2" fill="{SERIES["V0"] if auto else "#8b8a84"}"/>'
    cars = [(40, 27, 0), (110, 27, 1), (200, 51, 0), (260, 75, 1), (330, 27, 0), (400, 51, 0), (470, 75, 1), (560, 51, 0), (620, 27, 1), (700, 75, 0),
            (232, 99, 0), (290, 99, 1), (552, 99, 0)]
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 176" width="800" height="176" role="img" aria-label="{T('The synthetic freeway: three main lanes and two on-ramps with acceleration lanes that end without a taper')}">',
        f'<rect width="800" height="176" fill="{SURF}"/>',
        f'<path d="M10 20 H790 M10 92 H210 M330 92 H520 M640 92 H790" stroke="{INK2}" stroke-width="2" fill="none"/>',
        f'<path d="M10 44 H790 M10 68 H790 M210 92 H330 M520 92 H640" stroke="{INK2}" stroke-width="1" stroke-dasharray="10 8" opacity="0.6" fill="none"/>',
        # each ramp: lower edge along the acceleration lane to its square end, and the upper edge up to the mainline
        f'<path d="M120 140 L210 116 H330 V92 M120 116 L210 92 M430 140 L520 116 H640 V92 M430 116 L520 92" stroke="{INK2}" stroke-width="2" fill="none"/>',
        *[car(*c) for c in cars],
        f'<text x="216" y="134" {FONT} font-size="12" fill="{INK2}">{T("acceleration lane, 295 m, at 3.5 km")}</text>',
        f'<text x="526" y="134" {FONT} font-size="12" fill="{INK2}">{T("acceleration lane, 295 m, at 5.0 km")}</text>',
        f'<text x="716" y="13" {FONT} font-size="12" fill="{INK2}">{T("traffic →")}</text>',
        f'<text x="12" y="13" {FONT} font-size="12" fill="{INK2}">{T("6.8 km, three main lanes, 100 km/h (not to scale)")}</text>',
        f'{car(12, 156, 1)}<text x="40" y="166" {FONT} font-size="12" fill="{INK2}">{T("automated car")}</text>',
        f'{car(190 if RO else 150, 156, 0)}<text x="{218 if RO else 178}" y="166" {FONT} font-size="12" fill="{INK2}">{T("human-driven car")}</text>',
        "</svg>"])


if __name__ == "__main__":
    tag = "_ro" if RO else ""
    (HERE / f"fig_effects{tag}.svg").write_text(effects())
    (HERE / f"fig_plant{tag}.svg").write_text(plant())
    (HERE / f"fig_pairs{tag}.svg").write_text(pairs())
    print("written:", sorted(p.name for p in HERE.glob("*.svg")))
