"""T1113 reading (protocol t1113.md §4): the gain of a per-condition lookup over the one rule picked on the mix of conditions.
Picks are made on one half of the seeds and scored on the other half, in both directions, so that picking noise cannot pass as a gain.
For a measure other than delay only the arms known to be fast enough may be picked (study.FAST, fixed from stored rows).
Arrays are [condition, scenario, arm]; every measure here is better when lower."""
import numpy as np

# measure: row value, the smallest gain in % that counts
MEASURES = {
    "delay": (lambda r: r["all_delay"], 1.0),
    "TTC<3": (lambda r: r["ttc_net"], 10.0),
    "at limit": (lambda r: r.get("b449", 0.0), 5.0),
    "over limit": (lambda r: r.get("b451", 0.0), 10.0),
}
GUARD = 1.0     # a gain on another measure counts only if the lookup's scored delay is not more than 1 % worse
H, B, SPLIT_SEED, BOOT_SEED = 200, 200, 20261118, 20261119


def rel(X: np.ndarray, idx: np.ndarray, ref: int) -> np.ndarray:
    """Median paired difference to the reference arm over scenarios idx, as a share of the reference's median: [condition, arm]."""
    Y = X[:, idx, :]
    den = np.median(Y[:, :, ref], axis=1)
    return np.median(Y - Y[:, :, [ref]], axis=1) / np.where(den > 0, den, np.nan)[:, None]


def picks(X: np.ndarray, idx: np.ndarray, ref: int, cand: np.ndarray) -> tuple:
    """Among the candidate arms: the best arm of each condition, and the one best arm over the mix (conditions weighted equally)."""
    s = rel(X, idx, ref)
    per = np.where(cand & np.isfinite(s), s, np.inf).argmin(axis=1)
    sm = s.mean(axis=0)
    return per, int(np.where(cand & np.isfinite(sm), sm, np.inf).argmin())


def crossfit(X: np.ndarray, D: np.ndarray, ia: np.ndarray, ib: np.ndarray, ref: int, cand: np.ndarray) -> tuple:
    """Each half scored with the picks of the other. Per scenario, for the measure and for delay: the single pick's value minus the
    lookup's, and the single pick's value, as [condition, scenario] with half ib first; and whether a condition's pick is not the single pick."""
    c = np.arange(X.shape[0])
    dx, bx, dd, bd, diff = [], [], [], [], []
    for sel, sc in ((ia, ib), (ib, ia)):
        per, one = picks(X, sel, ref, cand)
        for Z, dz, bz in ((X, dx, bx), (D, dd, bd)):
            Y = Z[:, sc, :]
            dz.append(Y[:, :, one] - Y[c, :, per])
            bz.append(Y[:, :, one])
        diff.append(per != one)
    return tuple(np.concatenate(z, axis=1) for z in (dx, bx, dd, bd)) + (np.mean(diff, axis=0),)


def pct(d: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Median difference in % of the single pick's median over the last axis; + = the lookup is better."""
    den = np.median(b, axis=-1)
    return np.where(den > 0, np.median(d, axis=-1) / np.where(den > 0, den, 1.0) * 100.0, np.nan)


def gain(X: np.ndarray, D: np.ndarray, ref: int, cand: np.ndarray, h: int = H, b: int = B) -> dict:
    """Point = mean over h random halvings. Interval = mean over the halvings of the 2.5 and 97.5 % points of b resamples of the
    scored scenarios, each half resampled within itself with its picks held; its false-pass rate is measured by null_g.py."""
    S, half = X.shape[1], X.shape[1] // 2
    r = np.random.default_rng(SPLIT_SEED)
    rb = np.random.default_rng(BOOT_SEED)
    G, GD, DF, LO, HI, AL = [], [], [], [], [], []
    for _ in range(h):
        p = r.permutation(S)
        dx, bx, dd, bd, df = crossfit(X, D, p[:half], p[half:], ref, cand)
        G.append(pct(dx, bx)), GD.append(pct(dd, bd)), DF.append(df)
        n1 = S - half     # the first block holds the scenarios of the second half
        idx = np.concatenate([rb.integers(0, n1, (b, n1)), n1 + rb.integers(0, half, (b, half))], axis=1)
        gb = pct(dx[:, idx], bx[:, idx])     # [condition, resample]
        lo, hi = np.nanpercentile(gb, [2.5, 97.5], axis=1)
        LO.append(lo), HI.append(hi), AL.append(np.nanpercentile(np.nanmean(gb, axis=0), [2.5, 97.5]))
    G = np.nanmean(G, axis=0)
    al = np.mean(AL, axis=0)
    return {"G": G.tolist(), "lo": np.mean(LO, axis=0).tolist(), "hi": np.mean(HI, axis=0).tolist(), "delay": np.nanmean(GD, axis=0).tolist(),
            "differs": np.mean(DF, axis=0).tolist(), "all": [float(np.nanmean(G)), float(al[0]), float(al[1])]}


def passes(g: dict, bar: float, is_delay: bool, guard: bool = True) -> list:
    return [bool(x >= bar and lo > 0 and (is_delay or not guard or d >= -GUARD)) for x, lo, d in zip(g["G"], g["lo"], g["delay"])]


def verdicts(V: dict, ref: int, fast: np.ndarray, h: int = H, b: int = B, guard: bool = True) -> dict:
    """V: measure -> [condition, scenario, arm]. Delay is picked among all arms, every other measure among the fast arms only."""
    out = {}
    for m, (_, bar) in MEASURES.items():
        g = gain(V[m], V["delay"], ref, np.ones(len(fast), bool) if m == "delay" else fast, h, b)
        g["bar"], g["pass"] = bar, None
        g["pass"] = passes(g, bar, m == "delay", guard)
        out[m] = g
    return out
