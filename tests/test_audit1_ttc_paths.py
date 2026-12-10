"""Audit finding B4 (V769): close-following (1-Hz samples with a closing TTC below 3 s, every vehicle on the network) has two
code paths, and their counts must be equal.

The two paths are the two copies of `_net_stats` that fill `ttc_net`: `MergeEnv._net_stats`, which `ZoneEnv` inherits and an
evaluation uses when its configuration names no per-vehicle rule or policy, and `CavEnv._net_stats`, which it uses otherwise.
One run goes through one of them only, so no stored row holds both. What a stored row does hold is the same count made again,
on the same second, by code that does not depend on the class: `ttc3` (`conflicts` in `evaluate.run_one`) and the measurement
pack's `m_ttc3_all` and `m_road_ttc3` (`Measure._pairs`).

- On a constructed second, both copies of `_net_stats` and the pack count the same vehicles.
- On stored rows, `ttc_net` equals every other count the row holds, in the rows of each class. This needs the run folder; without
  it the tests skip, and fail under V5B2_STRICT_SKIPS=1. All of them together read 1,032 MB in about 8 s (2026-12-01).

Not shown: the two copies on one simulated run, and `conflicts` on constructed data (it is a closure inside a run)."""
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import libsumo
import pytest

from v5b2.freeway import environments as be, measures as me
from v5b2.freeway.evaluate import RULE_KEYS

RUNS = Path("/home/catalin/work/phd/v5b1_runs")
MIN_GAP = 2.5 # the scripted getMinGap; getLeader's gap leaves it out
NO_LEADER = ("", -1.0) # what libsumo's getLeader gives without a leader

# follower: speed, getLeader's gap (NO_LEADER or None without a leader), leader speed, road, counted
CASES = {
    "closing_2.9s": (20.0, 26.5, 10.0, "3", 1),
    "exactly_3s": (20.0, 27.5, 10.0, "3", 0),
    "closing_3.05s": (20.0, 28.0, 10.0, "3", 0),
    "min_gap_makes_3.1s": (5.0, 0.6, 4.0, "4a", 0),
    "same_speed": (20.0, 1.0, 20.0, "3", 0),
    "opening": (10.0, 1.0, 20.0, "3", 0),
    "overlap_closing": (5.0, -3.0, 4.0, "2", 1),
    "stopped_queue": (0.0, 0.0, 0.0, "r", 0),
    "no_leader": (20.0, NO_LEADER, 0.0, "5", 0),
    "leader_none": (20.0, None, 0.0, "5", 0),
    "in_junction": (10.0, 2.5, 5.0, ":m_0", 1),
    "alks_behind_alks": (15.0, 7.5, 10.0, "3a", 1),
}
ALKS = {"alks_behind_alks", "l_alks_behind_alks"}
# Rules that differ from the counted one in one respect each.
VARIANTS = {
    "at most 3 s": lambda s, g, l: s - l > 0 and (g + MIN_GAP) / (s - l) <= 3.0,
    "gap without minGap": lambda s, g, l: s - l > 0 and g / (s - l) < 3.0,
    "opening pairs too": lambda s, g, l: s != l and (g + MIN_GAP) / (s - l) < 3.0,
    "positive gaps only": lambda s, g, l: s - l > 0 and 0.0 < (g + MIN_GAP) / (s - l) < 3.0,
}


@pytest.fixture(autouse=True)
def no_sumo(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("SUMO was started")
    monkeypatch.setattr(libsumo, "start", refuse)


def script(monkeypatch, names: list) -> None:
    """Puts the named followers and their leaders on the network, in place of libsumo."""
    cars, leader = {}, {}
    for n in names:
        speed, gap, lead_speed, road, _ = CASES[n]
        cars[n] = (speed, road)
        leader[n] = (f"l_{n}", gap) if isinstance(gap, float) else gap
        if isinstance(gap, float):
            cars[f"l_{n}"] = (lead_speed, road)
    V = libsumo.vehicle
    for name, fn in (("getIDList", lambda: list(cars)), ("getSpeed", lambda v: cars[v][0]), ("getRoadID", lambda v: cars[v][1]),
                     ("getLeader", lambda v, d=0.0: leader.get(v, NO_LEADER)), ("getMinGap", lambda v: MIN_GAP), ("getLength", lambda v: 5.0),
                     ("getAcceleration", lambda v: 0.0), ("getLanePosition", lambda v: 100.0), ("getLaneID", lambda v: f"{cars[v][1]}_1")):
        monkeypatch.setattr(V, name, fn)


def three_counts(tmp_path) -> tuple:
    """The scripted second as ZoneEnv, CavEnv and the pack count it; the pack twice, as its total and as its split by road."""
    kw = {"run_dir": str(tmp_path), "report_net": True}
    zone, cav = be.make(zones=True, **kw), be.make(cav=True, **kw) # the two classes evaluate.run_one chooses between
    assert type(zone) is be.ZoneEnv and type(cav) is be.CavEnv
    for env in (zone, cav):
        env.ep, env.alks_all = {"gap25": 0, "stop_gap": 0}, set(ALKS)
    stub = SimpleNamespace(alks_all=set(ALKS), warm=300.0, t_end=1800.0, dem=SimpleNamespace(veh=[], route_of=[]))
    pack = me.Measure(stub, set(), {"main": ("1 2 3a 3 4a 4 5", 1.0, 3)}, lambda e: 1000.0, 0.1)
    pack._pairs(libsumo, 301.0, "rest")
    by_road = sum(v for x in pack.road_ttc.values() for v in x.values())
    return int(zone._net_stats()[0]), int(cav._net_stats()[0]), pack.ttc_all, by_road


@pytest.mark.parametrize("names", [[n] for n in CASES] + [list(CASES)], ids=[*CASES, "all"])
def test_both_classes_and_the_pack_count_the_same_vehicles(monkeypatch, tmp_path, names):
    script(monkeypatch, names)
    assert three_counts(tmp_path) == (sum(CASES[n][4] for n in names),) * 4


def test_the_thresholds_are_one_value():
    assert be.TTC_REWARD == me.TTC_S == 3.0


def test_the_cases_tell_a_different_rule_apart():
    """Each variant counts some case differently, so a copy that followed it would fail the test above."""
    pairs = {n: c for n, c in CASES.items() if isinstance(c[1], float)}
    for name, rule in VARIANTS.items():
        assert [n for n, (s, g, l, _, counted) in pairs.items() if bool(rule(s, g, l)) != bool(counted)], name


# stored rows

def env_class(r: dict) -> str:
    """The class that counted the row's `ttc_net`, read from the row in two ways that must agree."""
    if not isinstance(r.get("cfg"), dict):
        return "not stored" # a compact row keeps neither its configuration nor `lv`
    by_cfg = bool(set(RULE_KEYS) & set(r["cfg"].get("ctrl", {}))) # evaluate.run_one's choice
    by_row = "lv" in r # only CavEnv.reset creates it
    return ("CavEnv" if by_cfg else "ZoneEnv") if by_cfg == by_row else "unclear"


def compare(lines, where: str = "") -> tuple:
    """Counts of the rows read and compared, and one message per row whose close-following counts differ.

    A run without a counted sample has no `ttc3` key, because `conflicts` creates the key at the first one: where other rows of
    the same file hold `ttc3`, a full row (one with `E30`) without it is read as 0."""
    n, bad, late, any3 = Counter(), [], [], False

    def judge(who: str, cls: str, got: dict) -> None:
        if len(got) < 2:
            return
        n["compared"] += 1
        n[cls] += 1
        if cls == "unclear":
            bad.append(f"{who}: the configuration and the row disagree on the class")
        if len({float(v) for v in got.values()}) != 1:
            bad.append(f"{who} ({cls}): {got}")

    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        n["rows"] += 1
        if "ttc_net" not in r:
            continue
        got = {k: r[k] for k in ("ttc_net", "ttc3", "m_ttc3_all") if k in r}
        if "m_road_ttc3" in r:
            got["m_road_ttc3"] = sum(v for x in r["m_road_ttc3"].values() for v in x.values())
        item = (f"{where}: {r.get('name')} seed {r.get('seed')} q {r.get('q')}", env_class(r), got)
        any3 = any3 or "ttc3" in got
        if "ttc3" in got or "E30" not in r:
            judge(*item)
        else:
            late.append(item) # judged at the end, when the file has shown whether it holds `ttc3`
    for who, cls, got in late:
        judge(who, cls, got | ({"ttc3": 0} if any3 else {}))
    return dict(n), bad


def row(name: str, seed: int, net: float, cav: bool = True, **more) -> str:
    r = {"name": name, "seed": seed, "q": 5300.0, "cfg": {"ctrl": {"pt": "x.pt"} if cav else {"env": {}}}, "E30": 0.0, "ttc_net": net} | more
    return json.dumps(r | ({"lv": [0]} if cav else {}))


def test_compare_names_the_row_that_differs():
    lines = [row("S|nc", 1, 7.0, cav=False, ttc3=7.0, m_ttc3_all=7, m_road_ttc3={"3": {"rest": 4}, "4a": {"rest": 3}}),
             row("S|w0", 1, 5.0, ttc3=5.0),
             row("S|w0", 2, 5.0, ttc3=6.0),
             row("S|w1", 3, 9.0, ttc3=9.0, m_ttc3_all=9, m_road_ttc3={"3": {"rest": 8}}),
             row("S|w2", 4, 0.0),
             row("S|w2", 5, 2.0),
             json.dumps({"name": "S|p333", "seed": 6, "ttc_net": 3.0, "m_road_ttc3": {"3": {"hold": 3}}}),
             json.dumps({"name": "S|p333", "seed": 7, "ttc_net": 3.0, "m_road_ttc3": {"3": {"hold": 2}}}),
             json.dumps({"name": "note", "seed": 8}), ""]
    n, bad = compare(lines, "made up")
    assert n == {"rows": 9, "compared": 8, "ZoneEnv": 1, "CavEnv": 5, "not stored": 2}
    assert len(bad) == 4 and all(b.startswith("made up: ") for b in bad)
    assert "S|w0 seed 2 " in bad[0] and "'ttc3': 6.0" in bad[0]
    assert "S|w1 seed 3 " in bad[1] and "'m_road_ttc3': 8" in bad[1]
    assert "S|p333 seed 7 " in bad[2] and "'ttc3'" not in bad[2] # a compact row gets no `ttc3` of 0
    assert "S|w2 seed 5 " in bad[3] and "'ttc3': 0" in bad[3]


def test_compare_leaves_out_rows_with_one_count_only():
    n, bad = compare([row("S|w2", 4, 0.0), row("S|w2", 5, 2.0)])
    assert n == {"rows": 2} and not bad


def test_compare_reports_a_class_it_cannot_tell():
    r = json.loads(row("S|w0", 1, 5.0, ttc3=5.0))
    del r["lv"]
    n, bad = compare([json.dumps(r)], "made up")
    assert n == {"rows": 1, "compared": 1, "unclear": 1} and bad == ["made up: S|w0 seed 1 q 5300.0: the configuration and the row disagree on the class"]


C1, CF, VV, M2 = "c1_remote", "cf_remote", "vv_remote", "v505_remote"
STUDIES = {
    "plan_b_s6": ["planb_s56_remote/s6/s6_rows.jsonl"],
    "plan_b_s2_s5": ["planb_remote/s2/s2_runs.jsonl", "planb_s56_remote/s5/a/s6_rows.jsonl", "planb_s56_remote/s5/b/s6_rows.jsonl"],
    "c1": [f"{C1}/c1_{s}/s6_rows.jsonl" for s in ("ident", "gate", "rate", "pilot", "checks", "screen")],
    "cf": [f"{CF}/cf_{s}/s6_rows.jsonl" for s in ("ident", "screen")],
    "merge_vv": [f"{VV}/vv_{s}/s6_rows.jsonl" for s in ("replay", "trace", "screen")],
    "v505": [f"{M2}/{s}/s6_rows.jsonl" for s in ("ev_gate", "ev_size", "m2_trace", "m2_ident", "m2_pick")],
    "confirmatory_3": ["conf3/eval_primary.jsonl", "conf3/eval_map.jsonl", "conf3/eval_map_x.jsonl", "conf3b/eval_x2.jsonl"],
    "round_1": [f"round1_remote/out/{f}.jsonl" for f in ("val/validation", "test/test", "test/band")],
    "round_2": ["round2/test/rows_6c49e7e.jsonl", "round2/band/rows_6c49e7e.jsonl"],
    "t1116": [f"baseline_v6/eval_all/b_{i}.jsonl" for i in range(28)],
}
# rows read, rows compared, of them counted by ZoneEnv, by CavEnv, class not stored (2026-12-01)
STORED = {
    "plan_b_s6": (13920, 13920, 480, 13440, 0),
    "plan_b_s2_s5": (701, 701, 9, 252, 440),
    "c1": (8544, 8544, 1353, 7191, 0),
    "cf": (14967, 14967, 483, 14484, 0),
    "merge_vv": (8688, 8688, 972, 7716, 0),
    "v505": (1034, 1034, 490, 544, 0),
    "confirmatory_3": (2360, 2360, 220, 2140, 0),
    "round_1": (6980, 6980, 260, 6720, 0),
    "round_2": (5200, 5200, 180, 5020, 0),
    "t1116": (52500, 52500, 3500, 49000, 0),
}


def read_study(study: str) -> tuple:
    """One stored study, a line at a time: its counts in STORED's order, and the rows that differ."""
    total, bad = Counter(), []
    for f in STUDIES[study]:
        with open(RUNS / f) as lines:
            n, b = compare(lines, f)
        total.update(n)
        bad += b
    return tuple(total[k] for k in ("rows", "compared", "ZoneEnv", "CavEnv", "not stored")), bad


@pytest.mark.parametrize("study", STUDIES)
def test_stored_rows_hold_equal_counts(study):
    for f in STUDIES[study]:
        if not (RUNS / f).exists():
            pytest.skip(f"stored data not on this machine: {RUNS / f}")
    counts, bad = read_study(study)
    assert not bad, f"{len(bad)} of {counts[1]} compared rows differ: {bad[:20]}"
    assert counts[1] > 0 and counts == STORED[study], f"rows read, compared, ZoneEnv, CavEnv, class not stored: {counts}"
