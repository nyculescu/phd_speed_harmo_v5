"""The findings and verdicts of the round-1 report verification (V452), taken from the workflow's stored result.

Usage:
  python analysis/provenance/verify_findings.py extract WORKFLOW.json OUT.json [--date YYYY-MM-DD]
  python analysis/provenance/verify_findings.py index FINDINGS.json OUT.md

`extract` copies the result of the workflow file word for word (per finder: what it checked, its findings, the
skeptics' verdicts) under a header that names the source file and its SHA-256. `index` writes one table row per
finding with its verdict, the skeptic's scripts stored beside it, and whether the report text the finding quotes
is still in the report after the commit that corrected it (a text comparison on the two tracked versions)."""
import argparse
import datetime
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VERIFY = REPO / "analysis/round1/report/verify"
REPORT = "docs/research/results/round_1_result.md"
BEFORE, AFTER = "047bfe6", "419611d"
FINDING_KEYS = {"id", "quote", "problem", "evidence", "severity", "fix"}


def check(groups):
    """Stops unless every finder's findings and verdicts pair up one to one and carry the expected fields."""
    for g in groups:
        ids = [f["id"] for f in g["findings"]]
        if len(set(ids)) != len(ids) or ids != [v["id"] for v in g["verdicts"]]:
            raise ValueError(f"{g['finder']}: findings and verdicts do not pair up")
        for f in g["findings"]:
            if set(f) != FINDING_KEYS:
                raise ValueError(f"{g['finder']} {f['id']}: unexpected fields {sorted(f)}")
        for v in g["verdicts"]:
            if not isinstance(v["refuted"], bool) or not v.get("reason"):
                raise ValueError(f"{g['finder']} {v['id']}: verdict without a yes or no and a reason")


def extract(src, date):
    data = Path(src).read_bytes()
    d = json.loads(data)
    check(d["result"])
    return {"what": "Findings and verdicts of the round-1 report verification (decision row V452), word for word",
            "source": str(src), "source_sha256": hashlib.sha256(data).hexdigest(), "source_bytes": len(data),
            "workflow": d["workflowName"], "run_id": d["runId"], "finished_utc": d["timestamp"], "agents": d["agentCount"],
            "extracted": date, "groups": d["result"]}


def counts(groups):
    findings = [(g["finder"], f) for g in groups for f in g["findings"]]
    refuted = [f"{g['finder']} {v['id']}" for g in groups for v in g["verdicts"] if v["refuted"]]
    return {"findings": len(findings), "per_finder": {g["finder"]: len(g["findings"]) for g in groups},
            "severity": {k: n for k in ("blocker", "major", "minor") if (n := Counter(f["severity"] for _, f in findings)[k])},
            "refuted": refuted}


def scripts(finder, fid, severity):
    """The skeptic's scripts for one finding: its own folder for a blocker or major, the finder's shared one for a minor."""
    label = fid if severity != "minor" else "minor"
    return sorted(p.name for p in VERIFY.glob(f"verify_{finder}_{label}__*.py"))


def report_text(commit):
    """The round-1 result report at a commit, with runs of white space made one space."""
    r = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{REPORT}"], capture_output=True, text=True)
    if r.returncode or not r.stdout:
        raise RuntimeError(f"{commit}:{REPORT} is not in this repository")
    return " ".join(r.stdout.split())


def quote_status(groups, before, after):
    """{(finder, id): "changed" or "unchanged"}; stops if a quote is not in the report before the correction."""
    out = {}
    for g in groups:
        for f in g["findings"]:
            quote = " ".join(f["quote"].split())
            if quote not in before:
                raise ValueError(f"{g['finder']} {f['id']}: the quoted text is not in the report at {BEFORE}")
            out[(g["finder"], f["id"])] = "unchanged" if quote in after else "changed"
    return out


def index(x, json_name, before, after):
    c = counts(x["groups"])
    status = quote_status(x["groups"], before, after)
    refuted = {(g["finder"], v["id"]) for g in x["groups"] for v in g["verdicts"] if v["refuted"]}
    kept = [k for k, v in status.items() if v == "unchanged"]
    cell = lambda s: " ".join(s.split()).replace("|", "\\|")
    lines = ["# Round-1 report verification: the findings and their verdicts (V452)", "",
             f"Made by `analysis/provenance/verify_findings.py` on {x['extracted']} from the workflow's stored result. "
             "The texts are the agents' own, word for word; nothing here was re-judged.", "",
             f"- Source: `{x['source']}`, SHA-256 `{x['source_sha256']}`, {x['source_bytes']:,} bytes. It is in the Claude session "
             "store, outside the repository.",
             f"- Workflow `{x['workflow']}`, run `{x['run_id']}`, finished {x['finished_utc']} (UTC), {x['agents']} agents: 3 finders, "
             "a skeptic for each blocker or major finding, and one skeptic per finder for its minor findings.",
             f"- {c['findings']} findings: " + ", ".join(f"{k} {v}" for k, v in c["per_finder"].items()) + ". Severity: "
             + ", ".join(f"{v} {k}" for k, v in c["severity"].items()) + ".",
             f"- Verdicts: {c['findings'] - len(c['refuted'])} not refuted, {len(c['refuted'])} refuted ({', '.join(c['refuted'])}).",
             f"- Full texts (quote, problem, evidence, fix; the verdict's reason and corrected fix; what each finder checked): `{json_name}`.",
             "- Scripts column: the skeptic's scripts stored in this folder. A finder's own scripts are named `<finder>__*.py`. "
             "A minor finding shares its finder's `minor` scripts.",
             f"- Quoted text column: every finding quotes the report as it was at `{BEFORE}` (all {len(status)} quotes are in that version). "
             f"\"changed\" means the quoted text is no longer in the report at `{AFTER}`, the commit that corrected it (V452); "
             "\"unchanged\" means it still is. A text comparison only: it does not judge whether a correction is right, "
             "and a fix made by adding lines leaves the quote unchanged.",
             f"- {len(status) - len(kept)} changed, {len(kept)} unchanged: the {len(refuted & set(kept))} refuted ones and "
             + ", ".join(f"{a} {b}" for a, b in kept if (a, b) not in refuted) + ".", ""]
    for g in x["groups"]:
        verdict = {v["id"]: "refuted" if v["refuted"] else "not refuted" for v in g["verdicts"]}
        lines += [f"## Finder: {g['finder']} ({len(g['findings'])} findings)", "",
                  "| ID | Severity | Verdict | Quoted text | Scripts | Problem |", "|---|---|---|---|---|---|"]
        for f in g["findings"]:
            names = scripts(g["finder"], f["id"], f["severity"])
            lines.append(f"| {f['id']} | {f['severity']} | {verdict[f['id']]} | "
                         f"{status[(g['finder'], f['id'])]} | {', '.join(f'`{n}`' for n in names) or '-'} | {cell(f['problem'])} |")
        lines.append("")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["extract", "index"])
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    a = ap.parse_args(argv)
    if a.cmd == "extract":
        x = extract(a.src, a.date)
        Path(a.out).write_text(json.dumps(x, indent=1, ensure_ascii=False) + "\n")
    else:
        x = json.loads(Path(a.src).read_text())
        check(x["groups"])
        Path(a.out).write_text("\n".join(index(x, Path(a.src).name, report_text(BEFORE), report_text(AFTER))) + "\n")
    c = counts(x["groups"])
    print(f"{a.out}: {c['findings']} findings, {len(c['refuted'])} refuted ({', '.join(c['refuted'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
