"""Second reader of gate G1 (v5b6_g1.md), written from the protocol alone."""
import numpy as np

CELLS = [
    "R295-05-20-t05",
    "R295-10-05-t05",
    "R295-10-10-t05",
    "R295-10-20-t05",
    "R295-20-05-t05",
    "R295-20-10-t05",
    "R295-20-20-t05",
    "R295-15-15-t05",
]
SEEDS = list(range(7529000, 7529160)) + list(range(7538000, 7538160))
MAX_LOST = 32
RESAMPLE_SEED = 20261211
PERCENTILES = [1.25, 98.75]
KEYS = ["all_delay", "ttc3", "b451"]
ARMS = {
    "P-T": ["PTc%d" % i for i in range(5)],
    "P-R": ["PR"],
    "LP-R": ["M5c%d" % i for i in range(5)],
}
CHUNK_ELEMENTS = 4_000_000


def _arms(name):
    return ARMS.get(name, [name])


def _grid(rows, cell, arms, seeds, key):
    """Values of one metric as an array (arm, scenario)."""
    out = np.empty((len(arms), len(seeds)))
    for i, arm in enumerate(arms):
        for j, seed in enumerate(seeds):
            row = rows["%s|%d|%s" % (cell, seed, arm)]
            out[i, j] = row.get(key, 0.0) if key == "ttc3" else row[key]
    return out


def _median_diff(probe, opp):
    return np.median((opp[:, None, :] - probe[None, :, :]).ravel())


def _bootstrap_medians(probe, opp, si, li, mi):
    """Median paired difference in each resample, in chunks of resamples."""
    B = len(si)
    n, L, M = si.shape[1], li.shape[1], mi.shape[1]
    step = max(1, CHUNK_ELEMENTS // (M * L * n))
    out = np.empty(B)
    for a in range(0, B, step):
        s, l, m = si[a:a + step], li[a:a + step], mi[a:a + step]
        p = probe[l[:, :, None], s[:, None, :]]
        o = opp[m[:, :, None], s[:, None, :]]
        d = o[:, :, None, :] - p[:, None, :, :]
        out[a:a + step] = np.median(d.reshape(len(s), -1), axis=1)
    return out


def _reading(rows, key, probe_arms, opp_arms, seeds, draws):
    none = {"e": None, "lo": None, "hi": None}
    probe = [_grid(rows, c, probe_arms, seeds, key) for c in CELLS]
    opp = [_grid(rows, c, opp_arms, seeds, key) for c in CELLS]
    diffs = np.array([_median_diff(p, o) for p, o in zip(probe, opp)])
    denom = np.array([np.median(o) for o in opp])
    if key == "all_delay":
        if np.any(denom <= 0):
            return none
        weight = 100.0 / denom / len(CELLS)
    else:
        if denom.sum() <= 0:
            return none
        weight = np.full(len(CELLS), 100.0 / denom.sum())
    effect = float(np.sum(diffs * weight))
    boot = np.array([_bootstrap_medians(p, o, *draws) for p, o in zip(probe, opp)])
    lo, hi = np.percentile(np.sum(boot * weight[:, None], axis=0), PERCENTILES)
    return {"e": effect, "lo": float(lo), "hi": float(hi)}


def _compare(rows, probe, opponent, seeds, B, keys):
    probe_arms, opp_arms = _arms(probe), _arms(opponent)
    n, L, M = len(seeds), len(probe_arms), len(opp_arms)
    rng = np.random.default_rng(RESAMPLE_SEED)
    si = rng.integers(0, n, (B, n))
    li = rng.integers(0, L, (B, L))
    mi = rng.integers(0, M, (B, M))
    return {k: _reading(rows, k, probe_arms, opp_arms, seeds, (si, li, mi)) for k in keys}


def _failed(r):
    d, t, b = r["all_delay"], r["ttc3"], r["b451"]
    out = []
    if d["lo"] is None or d["lo"] <= -1:
        out.append("delay")
    if t["e"] is None or t["lo"] is None or t["e"] < 5 or t["lo"] <= 0:
        out.append("ttc3")
    if b["lo"] is None or b["lo"] <= -5:
        out.append("b451")
    return out


def _probe(rows, probe, deciding, slower, seeds, B):
    def read(names):
        out = {}
        for opp in names:
            r = _compare(rows, probe, opp, seeds, B, KEYS)
            r["failed"] = _failed(r)
            out[opp] = r
        return out

    dec = read(deciding)
    return {
        "deciding": dec,
        "slower": read(slower),
        "pass": bool(dec) and all(not r["failed"] for r in dec.values()),
        "ttc3_everywhere": bool(dec) and all("ttc3" not in r["failed"] for r in dec.values()),
    }


def reading_b(rows, deciding, slower, lost, B=10000):
    lost_seeds = {int(name.split("|")[1]) for name in lost}
    seeds = [s for s in SEEDS if s not in lost_seeds]
    res = {"kept": len(seeds), "void_by_losses": len(SEEDS) - len(seeds) > MAX_LOST}
    res["probes"] = {p: _probe(rows, p, deciding, slower, seeds, B) for p in ("P-T", "P-R")}
    v = _compare(rows, "P-T", "LP-R", seeds, B, ["ttc3"])["ttc3"]
    v["clearly_worse"] = v["hi"] is not None and v["hi"] < 0
    res["validity_3"] = v
    return res


def outcome_b(res, valid):
    if res["void_by_losses"]:
        return "void: more than %d of G's scenarios lost" % MAX_LOST
    if res["probes"]["P-R"]["pass"]:
        return "pass: P-R (the edge is reachable by a timed rule)"
    if not valid:
        return "void: P-T not valid, P-R does not pass"
    if res["probes"]["P-T"]["pass"]:
        return "pass: P-T"
    for p in res["probes"].values():
        if p["ttc3_everywhere"] and any(set(r["failed"]) & {"delay", "b451"} for r in p["deciding"].values()):
            return "trade-off (G1g): the author decides"
    return "stop: no room on this actuator"
