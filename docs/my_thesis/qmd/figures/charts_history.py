"""Timelines of the earlier lines (chapter 9) and of the chain of studies (appendix B), from dated log entries; runs no simulation.

Sources, read only:
  docs/local/decisions.md, date column of the entries named below
  git show claude/day-pattern-core:docs/plans/day_pattern_decisions_v0.md   dates of the corridor line (D5.14, D6.0)
  git show claude/day-pattern-core:docs/lab/t1_meter_r6.md                  first dated step of the corridor line
A span runs from the first to the last named entry; each day is drawn whole, so a one-day span has the width of a day.
usage: python charts_history.py      (writes charts/ch09_dates.svg and charts/app_b_chain_dates.svg, prints every plotted date)
"""
import datetime as dt
import re
import subprocess

import matplotlib.dates as mdates
import matplotlib.pyplot as plt

import charts_style as S

REPO = S.HERE.parents[3]
LOG = REPO / "docs" / "local" / "decisions.md"
LIGHT = "#a9a8a2"


def log_dates():
    out = {}
    for line in LOG.read_text().splitlines():
        m = re.match(r"\|\s*V(\d+)\s*\|\s*(\d{4}-\d{2}-\d{2})", line)
        if m:
            out[int(m.group(1))] = dt.date.fromisoformat(m.group(2))
    return out


def git_text(path):
    return subprocess.run(["git", "-C", str(REPO), "show", f"claude/day-pattern-core:{path}"], capture_output=True, text=True,
                          check=True).stdout


def corridor():
    dec = git_text("docs/plans/day_pattern_decisions_v0.md")
    row = {m.group(1): m.group(0) for m in re.finditer(r"^\| (D[\d.]+) \|.*$", dec, re.M)}
    kill = dt.date.fromisoformat(re.search(r"\*\*KILL[^,]*\*\*, (\d{4}-\d{2}-\d{2})", row["D5.14"]).group(1))
    closed = re.search(r"(\d{4}-\d{2})-(\d{2})/(\d{2})", row["D6.0"])
    end = dt.date.fromisoformat(f"{closed.group(1)}-{closed.group(3)}")
    first = re.search(r"\*(\d{4}-\d{2}-\d{2}) ", git_text("docs/lab/t1_meter_r6.md")).group(1)
    return dt.date.fromisoformat(first), end, kill


def rng(a, b):
    return list(range(a, b + 1))


def timeline(rows, fname, height, xlim, ticks, legend=None):
    fig, ax = plt.subplots(figsize=(S.WIDTH, height))
    S.clean(ax)
    for y, r in enumerate(rows):
        start, end = mdates.date2num(r["start"]), mdates.date2num(r["end"] + dt.timedelta(days=1))
        ax.barh(y, end - start, left=start, height=0.56, color=r.get("color", S.NC), lw=0, zorder=2)
        for d in r.get("marks", []):
            ax.plot([mdates.date2num(d) + 0.5], [y], marker="D", ms=S.MS, color=S.BG, mec=S.INK, mew=1.0, zorder=3)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r["label"] for r in rows])
    ax.set_ylim(len(rows) - 0.4, -0.6)
    ax.set_xlim(mdates.date2num(xlim[0]), mdates.date2num(xlim[1]))
    ax.set_xticks([mdates.date2num(t) for t in ticks])
    ax.set_xticklabels([f"{t.day} {t.strftime('%b')}" for t in ticks])
    ax.set_xlabel("date, 2026", fontsize=8.5, color=S.INK2)
    if legend:
        ax.legend(handles=legend, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=len(legend), handlelength=1.8,
                  columnspacing=1.6, borderaxespad=0.3)
    fig.tight_layout()
    S.save(fig, fname)


def earlier():
    d = log_dates()
    c0, c1, ck = corridor()
    lines = [("6. Corridor line", None, None, None),
             ("1. Safety margin, car-following", rng(79, 86), [85], "confirmatory study closed"),
             ("2. Other adaptive margins", [82, 86, 87], [82], "signal screen stopped"),
             ("3. Detector faults and incidents", rng(89, 101), [101], "both screens run again after the bug"),
             ("4. Metering with incident information", [99] + rng(102, 116) + rng(130, 149) + [154, 155], [149], "metering claim killed"),
             ("5. Withdrawal of mobility results", rng(236, 256), [256], "results withdrawn as claims")]
    rows = []
    print("\n# fig-earlier-dates: first and last dated entry, and the decisive step")
    for label, vs, marks, what in lines:
        if vs is None:
            rows.append({"label": label, "start": c0, "end": c1, "marks": [ck]})
            print(f"{label:40s} {c0} to {c1}; KILL (D5.14) {ck}")
            continue
        ds = [d[v] for v in vs if v in d]
        rows.append({"label": label, "start": min(ds), "end": max(ds), "marks": [d[v] for v in marks]})
        print(f"{label:40s} {min(ds)} to {max(ds)}; {what} (V{marks[0]}) {d[marks[0]]}")
    m0, m1 = d[332], d[685]
    rows.append({"label": "Main study (chain of Appendix B)", "start": m0, "end": m1, "color": LIGHT})
    print(f"{'Main study, chain of Appendix B':40s} {m0} to {m1} (V332 to V685)")
    ticks = [dt.date(2026, 10, 1) + dt.timedelta(days=7 * k) for k in range(8)]
    leg = [plt.Rectangle((0, 0), 1, 1, color=S.NC, label="first to last dated entry"),
           plt.Line2D([0], [0], ls="none", marker="D", ms=S.MS, color=S.BG, mec=S.INK, mew=1.0, label="stop, kill or withdrawal"),
           plt.Rectangle((0, 0), 1, 1, color=LIGHT, label="main study, for comparison")]
    timeline(rows, "ch09_dates.svg", 2.9, (dt.date(2026, 10, 1), dt.date(2026, 11, 21)), ticks, leg)


def chain():
    d = log_dates()
    steps = [("1 Initial phases, single-ramp plant", 332, 339), ("2 Disturbance screen, single-ramp plant", 340, 351),
             ("3 Two-plant confirmatory study", 356, 359), ("4 Rule-family confirmatory study", 376, 395),
             ("5 Replication on 20 unused seeds", 400, 401), ("6 Earlier tuning-and-test round", 415, 449),
             ("7 Later tuning-and-test round", 440, 467), ("8 Earlier disturbance study", 478, 496),
             ("9 Earlier confirmation study", 525, 531), ("10 Share-range training study", 553, 607),
             ("11 300-scenario study", 614, 656), ("12 Final benchmark", 666, 685)]
    rows = []
    print("\n# fig-app-chain-dates: first and last dated entry of each study")
    for label, a, b in steps:
        rows.append({"label": label, "start": d[a], "end": d[b]})
        print(f"{label:42s} V{a} {d[a]} to V{b} {d[b]}")
    ticks = [dt.date(2026, 11, 3) + dt.timedelta(days=2 * k) for k in range(9)]
    timeline(rows, "app_b_chain_dates.svg", 3.6, (dt.date(2026, 11, 2), dt.date(2026, 11, 21)), ticks)


if __name__ == "__main__":
    earlier()
    chain()
