"""T1107: extracts the small inputs the study reads into data/, so rented machines need no untracked folder.
Reads the laptop's stored files; runs no simulation.
  env_v3.json  baseline-v3's training environment (docs/local/research/baseline_v3/env.json)
  arms.json    E30's 25 rules and no control as stored S configs without their event (V559), and v3w's S config as the policy template
  t3_rows.json the stored rows T3 replays (§9.2): baseline-v3's d0 and os1_15_10 (X2, seed 7,440,200), baseline v2's no control (r2_p0d)
usage: make_data.py"""
import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "analysis" / d) for d in ("round1", "c1")]
import c1  # noqa: E402
import pb  # noqa: E402

LOCAL = ROOT / "docs/local/research"


def rows(path: Path, want: set) -> dict:
    out = {}
    for line in gzip.open(path, "rt"):
        r = json.loads(line)
        k = (r["name"], r["seed"], r["q"])
        if k in want:
            out["|".join(map(str, k))] = r
    return out


if __name__ == "__main__":
    data = HERE / "data"
    data.mkdir(exist_ok=True)
    (data / "env_v3.json").write_text((LOCAL / "baseline_v3/env.json").read_text())
    st = c1.stored_cf()
    rules = {n: pb.with_cond(c, "S") for n, c in st.items() if n not in pb.V3W}
    if len(rules) != 26 or "nc" not in rules:
        raise SystemExit(f"expected 25 rules and no control, found {sorted(rules)}")
    tpl = pb.with_cond(st[pb.V3W[0]], "S")
    (data / "arms.json").write_text(json.dumps({"rules": rules, "policy_template": tpl}, indent=1, sort_keys=True))
    t3 = rows(LOCAL / "baseline_v3/rows/conf3_eval_primary.jsonl.gz", {("X2|d0", 7_440_200, 5300.0), ("X2|os1_15_10", 7_440_200, 5300.0)})
    t3 |= rows(LOCAL / "p0c/check2_rows.jsonl.gz", {("r2_p0d", 7_440_045, 5300.0)})
    if len(t3) != 3:
        raise SystemExit(f"expected 3 stored rows, found {sorted(t3)}")
    (data / "t3_rows.json").write_text(json.dumps(t3, sort_keys=True))
    print("rules:", sorted(rules), "\ntemplate ctrl:", tpl["ctrl"], "\nT3 rows:", sorted(t3))
