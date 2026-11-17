"""T1107 §3.4: writes the scenario table data/scenarios.json with its SHA-256, to be committed before stage R.
usage: scenarios.py"""
import json
from collections import Counter

from study import DATA, scenarios, table_sha

if __name__ == "__main__":
    rows = json.loads(json.dumps(scenarios()))
    (DATA / "scenarios.json").write_text(json.dumps({"sha256": table_sha(rows), "rows": rows}, indent=0, sort_keys=True))
    n = Counter(x["part"] for x in rows)
    slow = Counter(x["part"] for x in rows if x["slowdown"]["kind"] == "slowdown")
    rising = Counter(x["part"] for x in rows if x["end"] > x["start"])
    print(len(rows), "scenarios; per part:", dict(n), "\nwith a slowdown:", dict(slow), "\nrising:", dict(rising), "\nsha256", table_sha(rows))
