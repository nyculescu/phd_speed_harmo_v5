"""G-B3 (v5b6_g1.md §2.2, §6): P-R, the approach rule's grid on T in the eight cells with room, and its pick by the gate's lines
(read2.o1l's rule). Runs only on a rental (V483).
usage: pr.py run OUT WORKERS | pr.py pick OUT S2_MAIN_OUT"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analysis" / "c4")]
import s01     # noqa: E402
import s2     # noqa: E402

RULES = [(long, base, th) for long in (0, 1) for base in (2, 3) for th in (1, 2, 3, 4)]


def name(long: int, base: int, th: int) -> str:
    return f"PR_l{long}_b{base}_c{th}"


NAMES = [name(*r) for r in RULES]


def cfg(rule: str, ce: dict, x: dict) -> dict:
    """Stage 1's AP with the rule's levels and threshold; the clock's closing band equals the threshold."""
    long, base, th = RULES[NAMES.index(rule)]
    c = s01.old_cfg("AP", x)
    c["ctrl"]["approach"] = {"th": float(th), "long": long, "base": base}
    c["ctrl"]["env"]["event_clock"] = {**copy.deepcopy(s01.EVENT_CLOCK), "closing": float(th)}
    return s2.to_c4(c, ce)


def jobs(rd: str) -> list:
    """16 rules x 8 cells x T's 40 scenarios = 5,120 runs, named as stage 2's rows (cell|seed|arm)."""
    return [s2.job(f"{ce['id']}|{s}|{r}", cfg(r, ce, x), x["start"], s, rd) for ce in s2.TUNE for s in s2.SEEDS_T for x in [s01.scenario(s)]
            for r in NAMES]


def pick(rows: dict, dropped: set) -> dict:
    import read2
    return read2.o1l(rows, dropped, NAMES)


def main(argv: list) -> int:
    mode, out = argv[0], Path(argv[1])
    if mode == "run":
        from v5b2.freeway import evaluate as ps
        out.mkdir(parents=True, exist_ok=True)
        res = s01.run_jobs(jobs(str(out / "rd")), out / "pr.jsonl", int(argv[2]), ps.run_one, out / "runs_pr.json")
        (out / "drops_pr.json").write_text(json.dumps(res))
        return 0
    if mode == "pick":
        main_out = Path(argv[2])
        rows = {r["name"]: r for f in (out / "pr.jsonl", main_out / "s2.jsonl") for r in map(json.loads, f.read_text().splitlines())}
        lost = json.loads((out / "drops_pr.json").read_text())["lost"] + json.loads((main_out / "drops.json").read_text()).get("lost", [])
        dropped = {n.rsplit("|", 1)[0] for n in lost}
        res = pick(rows, dropped)
        (out / "pick_pr.json").write_text(json.dumps(res, indent=1))
        print(f"P-R pick {res['pick']} (fallback {res['fallback']})", flush=True)
        return 0
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
