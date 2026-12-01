"""Diagnostic, not a committed tool: the differing row run with the benchmark code at tag baseline-v6 (6df3256), on this machine,
so that the health port and the replay tool take no part. The job is the stored row itself: name, cfg, q, seed."""
import json, sys
from pathlib import Path
from evaluate_slice import run
R = Path("/home/catalin/work/phd/v5b1_runs/audit_v5b2_2026-11-26/replay_t1116_pack")
D = Path("/home/catalin/work/phd/v5b1_runs/audit_v5b2_2026-11-26/diag_7526361")


def main():
    name = sys.argv[1]
    r = next(x for x in map(json.loads, open(R / "stored_7500.jsonl")) if x["name"] == name)
    for tag in sys.argv[2:]:
        out = D / (name.replace("|", "__") + "_" + tag)
        out.mkdir(parents=True, exist_ok=True)
        run([(r["name"], json.loads(json.dumps(r["cfg"])), r["q"], r["seed"], str(out / "rd"))], out / "fresh.jsonl", 1)
        f = json.loads((out / "fresh.jsonl").read_text().splitlines()[-1])
        print(tag, "| code", Path("COMMIT").read_text().strip()[:7], "| lv_sum_1 fresh", f.get("lv_sum_1"), "stored", r["lv_sum_1"],
              "| stored keys that differ:", sorted(k for k in r if k != "cfg" and f.get(k) != r[k]), "| keys only in fresh:", sorted(k for k in f if k not in r), flush=True)


if __name__ == "__main__":
    main()
