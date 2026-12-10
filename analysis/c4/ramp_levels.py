"""Plant c4: the low, normal and high ramp share from field counts, by the rule of `v5b5_ramp_levels.md` (V857, D3).
Reads stored MnDOT 30-s counts and the road configuration; no simulation.
usage: ramp_levels.py DATA_DIR OUT.json     (DATA_DIR holds metro_config.xml.gz and mayfly/<year>/<yyyymmdd>/<detector>.counts.json)"""
import datetime
import gzip
import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_KM = 1.5
LANE_KINDS = ("", "Auxiliary", "HOT")     # detectors of a station that count as lanes
STEP = 10     # 30-s samples per 5-minute interval
FIRST, LAST = 6 * 120, 19 * 120     # samples of 06:00 and 19:00
BUSY = (1500.0, 2000.0)     # vehicles per hour and lane
MIN_INTERVALS, MIN_SITES = 100, 10
PCT = (10.0, 50.0, 90.0)


def km(a: tuple, b: tuple) -> float:
    (lon1, lat1), (lon2, lat2) = a, b
    p, q = math.radians(lat1), math.radians(lat2)
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def percentile(x: list, p: float) -> float:
    """Linear interpolation between order statistics."""
    s = sorted(x)
    k = (len(s) - 1) * p / 100.0
    lo = int(math.floor(k))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def sites(root) -> list:
    """Each entrance with ramp detectors and its nearest mainline station downstream within MAX_KM, in corridor order."""
    out = []
    for cor in root.iter("corridor"):
        nodes = list(cor.iter("r_node"))
        for i, n in enumerate(nodes):
            if n.get("n_type") != "Entrance":
                continue
            kind = {}
            for d in n.iter("detector"):
                kind.setdefault(d.get("category", ""), []).append(d.get("name"))
            ramp = kind.get("Passage", []) + kind.get("Bypass", []) if kind.get("Passage") else kind.get("Merge", [])
            if not ramp:
                continue
            here = (float(n.get("lon")), float(n.get("lat")))
            exits = 0
            for m in nodes[i + 1:]:
                if m.get("n_type") == "Exit":
                    exits += 1
                if m.get("n_type") not in (None, "Station"):     # the configuration's DTD names a plain node "Station"
                    continue
                lanes = [d.get("name") for d in m.iter("detector") if d.get("category", "") in LANE_KINDS]
                if not lanes:
                    continue
                dist = km(here, (float(m.get("lon")), float(m.get("lat"))))
                if dist <= MAX_KM:
                    out.append({"corridor": f"{cor.get('route')} {cor.get('dir')}", "entrance": n.get("label") or n.get("name"), "station": m.get("station_id") or m.get("name"),
                                "ramp": ramp, "lanes": lanes, "km": round(dist, 3), "exits_between": exits})
                break
    return out


def five_min(x: list) -> list:
    """Sums per 5-minute interval between FIRST and LAST; None where a 30-s value is missing."""
    out = []
    for i in range(FIRST, LAST, STEP):
        part = x[i:i + STEP]
        out.append(None if len(part) < STEP or any(v is None or v < 0 for v in part) else sum(part))
    return out


def shares(ramp: list, station: list, n_lanes: int) -> list:
    """(share, ramp flow in veh/h) of each valid busy interval; `ramp` and `station` hold one 5-minute series per detector."""
    out = []
    for vals in zip(*ramp, *station):
        if any(v is None for v in vals):
            continue
        r, s = sum(vals[:len(ramp)]), sum(vals[len(ramp):])
        if s and BUSY[0] <= s * 12.0 / n_lanes <= BUSY[1]:
            out.append((r / s, r * 12.0))
    return out


def levels(medians: list) -> dict | None:
    if len(medians) < MIN_SITES:
        return None
    return dict(zip(("low", "normal", "high"), (round(percentile(medians, p), 2) for p in PCT)))


def read(data: Path) -> dict:
    root = ET.parse(gzip.open(data / "metro_config.xml.gz")).getroot()
    days = sorted(d for y in sorted((data / "mayfly").iterdir()) for d in y.iterdir()
                  if datetime.datetime.strptime(d.name, "%Y%m%d").weekday() < 5)
    rows, pooled = [], []
    for st in sites(root):
        got, n_days = [], 0
        for d in days:
            files = [d / f"{x}.counts.json" for x in st["ramp"] + st["lanes"]]
            if not all(f.exists() for f in files):
                continue
            series = [five_min(json.loads(f.read_text())) for f in files]
            n_days += 1
            got += shares(series[:len(st["ramp"])], series[len(st["ramp"]):], len(st["lanes"]))
        if len(got) < MIN_INTERVALS:
            continue
        sh = [g[0] for g in got]
        pooled += sh
        rows.append({**st, "n_lanes": len(st["lanes"]), "days": n_days, "intervals": len(got), "median": percentile(sh, 50.0), "p10": percentile(sh, 10.0),
                     "p90": percentile(sh, 90.0), "ramp_vph_median": percentile([g[1] for g in got], 50.0)})
    med = [r["median"] for r in rows]
    return {"weekdays": len(days), "sites": rows, "levels": levels(med),
            "pooled": {str(int(p)): percentile(pooled, p) for p in PCT} if pooled else None, "intervals": len(pooled)}


if __name__ == "__main__":
    res = read(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(res, indent=1))
    print(f"{len(res['sites'])} sites, {res['intervals']} intervals, levels {res['levels']}, pooled {res['pooled']}")
