"""Diagnostic, not a committed tool: one benchmark row that differed in the 7,500-run replay (key lv_sum_1), run again on this
machine without the instruments and with both, to see what the difference follows."""
import json, sys
from pathlib import Path
import replay_health as rh
from evaluate_slice import run
R = Path("/home/catalin/work/phd/v5b1_runs/audit_v5b2_2026-11-26/replay_t1116_pack")
D = Path("/home/catalin/work/phd/v5b1_runs/audit_v5b2_2026-11-26/diag_7526361")


def main():
    name = sys.argv[1]
    r = next(x for x in map(json.loads, open(R / "stored_7500.jsonl")) if x["name"] == name)
    for tag in sys.argv[2:]:
        out = D / (name.replace("|", "__") + "_" + tag)
        out.mkdir(parents=True, exist_ok=True)
        on = rh.instruments(out, str((out / "st").resolve())) if tag.startswith("both") else None
        run([rh.job(r, str(out / "rd"), on)], out / "fresh.jsonl", 1)
        f = json.loads((out / "fresh.jsonl").read_text().splitlines()[-1])
        diff = sorted(k for k in r if k != "cfg" and f.get(k) != r[k])
        print(tag, "| lv_sum_1 fresh", f.get("lv_sum_1"), "stored", r["lv_sum_1"], "| stored keys that differ:", diff, flush=True)


if __name__ == "__main__":
    main()
