"""Provenance records in analysis/provenance: they parse, and they match the folders that are present."""
import hashlib
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PROV = ROOT / "analysis/provenance"
RAW = ["conf3", "conf3b", "round1", "round1_remote", "round2", "round2_remote", "round2_evalremote",
       "planb_remote", "planb_s34_remote", "planb_s56_remote"]
SESSION = "/home/catalin/.claude/projects/-srv-shared-Workspace-phd-phd-speed-harmo-v5b1/c4867d1d-43c1-49b3-9d3d-2670d22d8fc3"
LISTED = {"protocols": "docs/local/research/protocols",
          "conf3_verify_scripts": "/home/catalin/work/phd/v5b1_runs/baseline_v3/verify_scripts",
          "round1_verify_workflow": SESSION}
VERIFY = ROOT / "analysis/round1/report/verify"
WORKFLOW = "workflows/wf_f2ba2090-978.json"


def load(name):
    spec = importlib.util.spec_from_file_location(f"provenance_{name}", PROV / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


manifest = load("manifest")
record = load("record")
rederive = load("rederive")
counting = load("counting_filter")
findings = load("verify_findings")


def make_tree(root):
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_text("alpha\n")
    (root / "sub/b.bin").write_bytes(bytes(range(256)))


def test_write_then_verify_round_trip(tmp_path):
    make_tree(tmp_path / "data")
    out = tmp_path / "data.sha256"
    assert manifest.write(str(tmp_path / "data"), out, "2026-11-27") == (2, 262)
    meta, entries = manifest.parse(out)
    assert meta == {"folder": str(tmp_path / "data"), "date": "2026-11-27", "scope": "every file",
                    "files": "2", "bytes": "262"}
    assert entries == {"a.txt": hashlib.sha256(b"alpha\n").hexdigest(),
                       "sub/b.bin": hashlib.sha256(bytes(range(256))).hexdigest()}
    assert manifest.verify(out) == {"missing": [], "changed": [], "extra": []}
    assert manifest.main(["verify", str(out)]) == 0


def test_verify_reports_changed_missing_and_extra(tmp_path):
    make_tree(tmp_path / "data")
    out = tmp_path / "data.sha256"
    manifest.write(str(tmp_path / "data"), out, "2026-11-27")
    (tmp_path / "data/a.txt").write_text("alphb\n")
    (tmp_path / "data/sub/b.bin").unlink()
    (tmp_path / "data/new.txt").write_text("x")
    assert manifest.verify(out) == {"missing": ["sub/b.bin"], "changed": ["a.txt"], "extra": ["new.txt"]}
    assert manifest.main(["verify", str(out)]) == 1


def test_listed_files_scope_ignores_other_files(tmp_path):
    make_tree(tmp_path / "data")
    out = tmp_path / "data.sha256"
    manifest.write(str(tmp_path / "data"), out, "2026-11-27", files=["a.txt"])
    assert manifest.verify(out) == {"missing": [], "changed": [], "extra": []}
    (tmp_path / "data/a.txt").write_text("changed")
    assert manifest.verify(out)["changed"] == ["a.txt"]


@pytest.mark.parametrize("bad", [
    "0" * 64 + " a.txt",
    "0" * 64 + "  ../a.txt",
    "0" * 64 + "  /abs/a.txt",
    "0" * 63 + "  a.txt",
    "0" * 64 + "  a.txt\n" + "1" * 64 + "  a.txt",
    "0" * 64 + "  b.txt\n" + "1" * 64 + "  a.txt",
])
def test_parse_refuses_malformed_manifest(tmp_path, bad):
    out = tmp_path / "m.sha256"
    n = len(bad.splitlines())
    out.write_text("# folder: /x\n# state on 2026-11-27, not proof of the state at fetch time\n"
                   f"# scope: every file\n# files: {n}\n# bytes: 0\n{bad}\n")
    with pytest.raises(ValueError):
        manifest.parse(out)


def test_parse_refuses_wrong_count_and_missing_header(tmp_path):
    out = tmp_path / "m.sha256"
    line = "0" * 64 + "  a.txt\n"
    head = "# folder: /x\n# state on 2026-11-27, not proof of the state at fetch time\n# scope: every file\n"
    out.write_text(head + "# files: 2\n# bytes: 0\n" + line)
    with pytest.raises(ValueError, match="2 files, 1 listed"):
        manifest.parse(out)
    out.write_text("# folder: /x\n# scope: every file\n# files: 1\n# bytes: 0\n" + line)
    with pytest.raises(ValueError, match="header line missing: date"):
        manifest.parse(out)


def test_every_raw_folder_has_a_manifest():
    assert sorted(p.stem for p in PROV.glob("*.sha256")) == sorted(RAW + list(LISTED))


@pytest.mark.parametrize("name", RAW + list(LISTED))
def test_manifest_parses(name):
    meta, entries = manifest.parse(PROV / f"{name}.sha256")
    assert entries
    assert meta["date"] == "2026-11-27"
    if name in LISTED:
        assert meta["folder"] == LISTED[name] and meta["scope"] == "listed files only"
    else:
        assert meta["folder"] == f"/home/catalin/work/phd/v5b1_runs/{name}" and meta["scope"] == "every file"


@pytest.mark.parametrize("name", RAW + list(LISTED))
def test_manifest_matches_its_folder(name):
    path = PROV / f"{name}.sha256"
    if not manifest.resolve(manifest.parse(path)[0]["folder"]).is_dir():
        pytest.skip("folder not on this machine")
    res = manifest.verify(path)
    if name == "round1_verify_workflow" and res["missing"] and not res["changed"]:
        pytest.skip("the session store no longer holds every file of the workflow")
    assert res == {"missing": [], "changed": [], "extra": []}


def test_round1_report_source_is_linked_to_its_manifest():
    src = json.loads((ROOT / "analysis/round1/report/source.json").read_text())
    path = ROOT / src["manifest"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == src["manifest_sha256"]
    meta, entries = manifest.parse(path)
    sub = Path(src["source"]).relative_to(meta["folder"]).as_posix()
    assert sorted(src["inputs"]) == ["test/band.jsonl", "test/test.jsonl", "test/test_result.json", "val/validation.json"]
    assert all(entries[f"{sub}/{f}"] == h for f, h in src["inputs"].items())
    for f in ("test/test_result.json", "val/validation.json"):
        stored = ROOT / "analysis/round1/report" / Path(f).name
        assert hashlib.sha256(stored.read_bytes()).hexdigest() == src["inputs"][f]


def test_earlier_checksums_agree_with_manifests():
    table = json.loads((PROV / "earlier_checksums.json").read_text())
    assert {t["manifest"] for t in table} == {"conf3", "conf3b", "planb_remote", "planb_s34_remote",
                                              "planb_s56_remote", "round2_evalremote"}
    for t in table:
        ref = Path(t["checksums"])
        if not ref.is_file():
            continue
        entries = manifest.parse(PROV / f"{t['manifest']}.sha256")[1]
        earlier = {}
        for line in ref.read_text().splitlines():
            h, p = line.split("  ", 1)
            p = p.removeprefix("./")
            if p.startswith(t["prefix"]):
                earlier[p[len(t["prefix"]):]] = h
        both = set(entries) & set(earlier)
        assert len(both) == t["in_both"] == len(earlier)
        assert all(entries[p] == earlier[p] for p in both)


def test_git_anchors_are_recorded_equal_and_still_hold():
    stored = json.loads((PROV / "git_anchors.json").read_text())
    assert len(stored) == 21 and all(a["equal"] for a in stored)
    assert {a["manifest"] for a in stored} == {"conf3", "conf3b", "round1_remote", "round2", "planb_s56_remote", "planb_s34_remote"}
    if any(not record.git("rev-parse", "-q", "--verify", f"{t}^{{commit}}") for t in ("baseline-v3", "baseline-v5", "v5b1-final")):
        pytest.skip("needs the tags baseline-v3, baseline-v5 and v5b1-final")
    assert record.git_anchors() == stored


def test_every_round1_check_has_a_stored_output():
    scripts = [p for p in sorted(VERIFY.glob("*.py")) if p.name != "numbers__lib.py"]
    assert len(scripts) == 40
    for script in scripts:
        outputs = [script.with_name(script.stem + "_out.txt"), *VERIFY.glob(script.stem + "_out_20??-??-??.txt")]
        outputs = [o for o in outputs if o.is_file()]
        assert outputs, f"no stored output for {script.name}"
        for o in outputs:
            if not o.name.endswith("_out.txt"):
                head = o.read_text().splitlines()[:4]
                assert head[0].startswith("# re-run on ") and head[3] == "# exit code: 0", o.name
    index = (VERIFY / "rerun_2026-11-27.md").read_text()
    assert "40 scripts, 0 failed or differing." in index
    assert index.count("equal to the stored output") == 14 and index.count("stored as `") == 26


def test_round1_findings_list_is_stored():
    """The 45 findings of the round-1 report verification (V452), with the three the skeptics refuted."""
    x = json.loads((VERIFY / "findings_2026-11-07.json").read_text())
    findings.check(x["groups"])
    c = findings.counts(x["groups"])
    assert c == {"findings": 45, "per_finder": {"numbers": 15, "claims": 18, "semantics": 12},
                 "severity": {"blocker": 1, "major": 17, "minor": 27}, "refuted": ["claims F4", "semantics S7", "semantics S11"]}
    assert all(f["quote"] and f["problem"] and f["evidence"] for g in x["groups"] for f in g["findings"])
    assert x["workflow"] == "verify-round1-report" and x["finished_utc"].startswith("2026-11-07T16:58") and x["agents"] == 24
    assert x["source"] == f"{SESSION}/{WORKFLOW}"
    assert x["source_sha256"] == manifest.parse(PROV / "round1_verify_workflow.sha256")[1][WORKFLOW]
    index = (VERIFY / "findings_2026-11-07.md").read_text()
    rows = [line.split(" | ") for line in index.splitlines() if line.startswith(("| F", "| S"))]
    assert len(rows) == 45 and sum(r[2] == "refuted" for r in rows) == 3 and sum(r[2] == "not refuted" for r in rows) == 42
    assert all(r[4] != "-" for r in rows), "a finding without a skeptic's script"
    assert sum(r[3] == "changed" for r in rows) == 37 and all(r[3] == "unchanged" for r in rows if r[2] == "refuted")
    assert "- 37 changed, 8 unchanged: the 3 refuted ones and numbers F13, claims F10, claims F15, claims F18, semantics S10." in index
    if Path(x["source"]).is_file():
        assert findings.extract(x["source"], x["extracted"]) == x
    if not all(record.git("rev-parse", "-q", "--verify", f"{c}^{{commit}}") for c in (findings.BEFORE, findings.AFTER)):
        pytest.skip("the report's two commits are not in this repository")
    assert index == "\n".join(findings.index(x, "findings_2026-11-07.json", findings.report_text(findings.BEFORE),
                                               findings.report_text(findings.AFTER))) + "\n"
    today = ROOT / "docs/local/research/results/round_1_result.md"
    if today.is_file():
        assert record.git("hash-object", str(today)) == record.blob(findings.AFTER, findings.REPORT)


def test_quote_status_is_a_text_comparison():
    groups = [{"finder": "numbers", "findings": [{"id": "F1", "quote": "the  old\nsentence"}, {"id": "F2", "quote": "kept line"}]}]
    assert findings.quote_status(groups, "a the old sentence b kept line", "a new sentence b kept line") == {
        ("numbers", "F1"): "changed", ("numbers", "F2"): "unchanged"}
    with pytest.raises(ValueError, match="numbers F1"):
        findings.quote_status(groups, "no such text; kept line", "")


def test_findings_check_refuses_unpaired_verdicts():
    f = {"id": "F1", "quote": "q", "problem": "p", "evidence": "e", "severity": "major", "fix": "x"}
    ok = [{"finder": "numbers", "checked": [], "findings": [f], "verdicts": [{"id": "F1", "refuted": False, "reason": "r"}]}]
    findings.check(ok)
    assert findings.counts(ok) == {"findings": 1, "per_finder": {"numbers": 1}, "severity": {"major": 1}, "refuted": []}
    for bad in ([{**ok[0], "verdicts": []}], [{**ok[0], "verdicts": [{"id": "F2", "refuted": False, "reason": "r"}]}],
                [{**ok[0], "verdicts": [{"id": "F1", "refuted": "no", "reason": "r"}]}], [{**ok[0], "findings": [f | {"extra": 1}]}]):
        with pytest.raises(ValueError):
            findings.check(bad)


def test_stored_tables_are_rederived_from_the_stored_rows():
    assert (PROV / "rederive_2026-11-27.txt").read_text().rstrip().endswith("9 files compared, 0 differ")
    if not (rederive.RUNS / "round1_remote/out").is_dir() or not (rederive.RUNS / "conf3").is_dir():
        pytest.skip("run folders not on this machine")
    res = rederive.rederive()
    assert len(res) >= 7 and all(ok for _, ok in res), [label for label, ok in res if not ok]


def test_counting_filter_facts_agree_with_the_stored_readings():
    text = (PROV / "counting_filter_2026-11-27.md").read_text()
    for line in ("- Deciding readings (confirmatory 3, 3b, round 1 test, round 2 test): 36 opponent-cell readings, 25 excluded, 11 counted; "
                 "in 22 the 97.5 % interval contains the limit of -2.0 %.",
                 "- Round 2 validation: 13 opponent-cell readings, 9 excluded, 4 counted; in 9 the 97.5 % interval contains the limit of -2.0 %.",
                 "- Report-only readings recomputed here: 6 opponent-cell readings, 4 excluded, 2 counted; "
                 "in 3 the 97.5 % interval contains the limit of -2.0 %."):
        assert line in text.splitlines()
    stages = [line.split(" | ")[0].removeprefix("| ") for line in text.split("## Where the filter was applied")[1].split("\n## ")[0].splitlines()
              if line.startswith("| ") and not line.startswith("| Study")]
    assert stages == [*[s["study"] for s in counting.STUDIES], "Plan B, S6 (V496-V502)"] and len(stages) == 8
    if not all((counting.RUNS / p).is_file() for s in counting.STUDIES for p in s["rows"]) or not (counting.RUNS / counting.PLANB).is_file():
        pytest.skip("run folders not on this machine")
    rows = counting.rows()
    counted = lambda study, cell: [r["opponent"] for r in rows if r["study"] == study and r["cell"] == cell and r["counts"]]
    mine = lambda study, cell, name: next(r for r in rows if r["study"] == study and r["cell"] == cell and r["opponent"] == name)
    stored = json.loads((ROOT / "analysis/round1/report/test_result.json").read_text())["finalists"]["v3w"]
    for cell in ("X1", "X2"):
        assert ["p333", *counted("Round 1 test (V449)", cell)] == stored[cell]["T2"]["counts"]
    r2 = json.loads((counting.RUNS / "round2/test_result.json").read_text())
    val = json.loads((counting.RUNS / "round2/val/validation.json").read_text())
    for cell in ("X1", "X2"):
        assert ["p333", *counted("Round 2 test (V465-V467)", cell)] == r2["arms"]["v3w"]["T2"][cell]["counts"]
        assert ["p333", *counted("Round 2 validation (V464-V465)", cell)] == val["v3w_round1_checkpoints_95"][cell]["counts"]
        for study, e3 in (("Round 2 test (V465-V467)", r2["e3_status"]), ("Round 2 validation (V464-V465)", val["e3_status"])):
            for name, e in e3[cell].items():
                m = mine(study, cell, name)
                assert m["counts"] == e["counts"] and m["delay"] == pytest.approx(e["delay_vs_p333"][0], abs=1e-9)
    assert not mine("Round 2 validation (V464-V465)", "X2", "3e")["counts"] and mine("Round 2 test (V465-V467)", "X2", "3e")["counts"]
    assert {k: r["count"] for k, r in val["results"].items()} == {"2b": 10, "1b": 10, "1d": 10, "ahead": 10, "rep": 10, "tail": 9, "sw": 7}
    assert val["finalists"] == ["tail", "sw"] == [k for k, r in val["results"].items() if r["advances"]]
    assert counted("Confirmatory 3 (V395)", "X1") == [] and counted("Confirmatory 3 (V395)", "X2") == ["r4a1", "lr1000_16_2", "os1_15_10"]
    assert counted("Confirmatory 3b (V401)", "X2") == ["os1_15_10"]
    assert counted("Confirmatory 3 and 3b pooled (V401)", "X2") == ["lr1000_16_2", "os1_15_10"]
    log = (counting.RUNS / "conf3b/log.txt").read_text(errors="replace").splitlines()
    assert log[16035] == "pooled 40 seeds, report-only, not the test: 4 of 5; counts ['p333', 'lr1000_16_2', 'os1_15_10']"
    assert counted("Round 1 validation rows, read after the round", "X2") == []
    names = {json.loads(line)["name"] for line in open(counting.RUNS / "round1_remote/out/val/validation.jsonl")}
    assert [f"{c}|{n}" for c in ("X1", "X2") for n in counting.GRID[c] if f"{c}|{n}" in names] == ["X2|os1_15_10"]
    p = counting.planb()
    assert p["outcome"] == "T" and len(p["universe"]) == 9 and p["excluded"] == ["grid_r4a2", "grid_a41000_10_2", "3e"]
    assert p["policies"] == 5 and len(p["deciding_counted"]) == 14 and p["sha256"] in text
    full = json.loads((counting.RUNS / counting.PLANB).read_text())["cells"]["TRUCK"]
    assert len(full["comparisons"]) == 23
    tagged = subprocess.run(["git", "-C", str(ROOT), "show", "baseline-v5:docs/research/baseline_v5/readings/read6_v23_supplement.json"],
                            capture_output=True).stdout
    if tagged:
        assert hashlib.sha256(tagged).hexdigest() == p["sha256"]


def test_decision_rows_record_parses():
    rows = record.read_rows(PROV / "decisions_rows.tsv")
    ids = [r[1] for r in rows]
    assert ids[7] == "V1" and "V713" in ids and len(rows) >= 734
    head = (PROV / "decisions_rows.tsv").read_text().splitlines()[:9]
    assert re.fullmatch(r"# state on \d{4}-\d{2}-\d{2}, not proof of when a row was written", head[1]) # refreshed with each commit (V745)
    assert head[6].startswith("# lines 1-567 (through V546) equal v5b1-final:docs/record/decisions.md")
    assert all(line.startswith("#") for line in head) and not (PROV / "decisions_rows.tsv").read_text().splitlines()[9].startswith("#")


def test_recorded_decision_rows_are_still_in_the_log():
    if not (ROOT / record.LOG).is_file():
        pytest.skip("docs/local is not on this machine")
    state = (PROV / "decisions_rows.tsv").read_text().splitlines()[1].split()[3].rstrip(",")
    changed = [(n, rid) for n, rid, date in record.check_rows(PROV / "decisions_rows.tsv") if date < state]
    assert changed == []


def test_check_rows_flags_an_edited_and_a_removed_row(tmp_path):
    log = tmp_path / "log.md"
    log.write_text("# log\n| V1 | 2026-10-13 | first | decided |\n| V2 | 2026-10-14 | second | decided |\n")
    rec = tmp_path / "rows.tsv"
    lines = record.log_lines(log)
    rec.write_text("# test\n" + "".join(
        f"{n}\t{record.row_id(x)[0]}\t{record.row_id(x)[1]}\t{hashlib.sha256(x.encode()).hexdigest()}\n"
        for n, x in enumerate(lines, 1)))
    assert record.check_rows(rec, log) == []
    log.write_text(log.read_text() + "| V3 | 2026-10-15 | appended | decided |\n")
    assert record.check_rows(rec, log) == []
    log.write_text("# log\n| V1 | 2026-10-13 | first, edited | decided |\n")
    assert record.check_rows(rec, log) == [(2, "V1", "2026-10-13"), (3, "V2", "2026-10-14")]


def table(section):
    """Cells of the data rows of the first Markdown table in a section."""
    return [[c.strip() for c in line.strip("|").split("|")] for line in section.splitlines()
            if line.startswith("| ") and not line.startswith(("| File", "| Ref"))]


def test_protocol_table_matches_git_and_disk():
    text = (PROV / "protocol_commits.md").read_text()
    rows = table(text.split("\n## ")[0])
    assert len(rows) == 65
    tracked = [r for r in rows if r[4] == "yes"]
    assert len(tracked) == 49 and all(r[4] == "never tracked" for r in rows if r not in tracked)
    tag = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", "v5b1-final^{commit}"],
                         capture_output=True, text=True)
    if tag.returncode != 0 or not (ROOT / record.PROTOCOLS).is_dir():
        pytest.skip("needs the tag v5b1-final and docs/local")
    for r in tracked:
        blob = record.blob("v5b1-final", f"{record.MOVED}/{r[0]}")
        assert blob and blob == record.git("hash-object", str(ROOT / record.PROTOCOLS / r[0])), r[0]
        assert r[3] == record.git("log", "-1", "--format=%h %cI", "v5b1-final^", "--", f"{record.OLD}/{r[0]}")
        assert record.last_commit("refs/tags/v5b1-final", r[0]) == r[3], r[0]


def test_protocol_table_covers_every_ref_that_holds_a_protocol():
    text = (PROV / "protocol_commits.md").read_text()
    section = text.split("\n## Every ref that holds a protocol file\n")[1]
    refs = table(section.split("\n## ")[0])
    assert len(refs) == 25 and "25 refs:" in section
    names = [r[0] for r in refs]
    assert {"v5b1-final", "v5b1", "origin/v5b1", "baseline-v0", "baseline-v1", "baseline-v2", "baseline-v3", "baseline-v5", "planb/read6-v23",
            "r2/1b-gate-mask", "r2/1d-brake-10hz", "r2/2b-anneal", "r2/3e-cmaes", "r2/ahead-lookahead", "r2/loo-centre", "r2/rep-slow"} <= set(names)
    assert all(r[5] in ("-", "yes") for r in refs), "a ref holds a protocol version that is not in the tag's history"
    assert {r[0]: r[4] for r in refs if r[4] != "-"} == {"baseline-v2": "confirmatory_3.md", **{
        f"r2/{b}": "round_2_prereg.md" for b in ("1b-gate-mask", "1d-brake-10hz", "2b-anneal", "3e-cmaes", "ahead-lookahead", "loo-centre", "rep-slow")}}
    per_file = [line for line in section.split("\n## Last commit of each file on each ref\n")[1].splitlines() if line.startswith("- `")]
    assert len(per_file) == 49
    if not (ROOT / record.PROTOCOLS).is_dir() or [record.short(r) for r, _ in record.protocol_refs()] != names:
        pytest.skip("needs docs/local and the same branches and tags as the record")
    assert record.ref_lines() == ("## Every ref that holds a protocol file\n" + section).rstrip("\n").split("\n")


def new_column(text, first, last):
    """Leading integers of the New column of the table rows whose id runs from D<first> to D<last>."""
    out = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) > 3 and cells[1].startswith("D") and cells[1][1:].isdigit() and first <= int(cells[1][1:]) <= last:
            out.append(int(cells[3].split()[0]))
    return out


def test_cells_list_keeps_the_old_text_and_lists_the_later_cells():
    text = (ROOT / "analysis/planb/cells_tested.md").read_text()
    assert text.startswith("80 cells on r2m3 (plant_c3), counted as distinct perturbation spec x demand level")
    for kept in ("## Counting convention and the count (V482)", "No Plan B evaluation row exists.", "S1 not started",
                 "New cells in section A: 10 (A1-A10) + 45 (A13) + 4 (A14-A17) + 21 (A18) = 80."):
        assert kept in text
    assert "## Update of 2026-11-27 (audit finding D5)" in text and "## D. After 2026-11-08 (added 2026-11-27, audit finding D5)" in text
    fixed, families = new_column(text, 1, 9), new_column(text, 10, 19)
    assert len(fixed) == 9 and sum(fixed) == 3 and len(families) == 10 and sum(families) == 33
    assert "90 + 3 = 93; the log's count is 95" in text and "8 + 2 + 1 + 1 + 5 + 3 + 13 = 33" in text


@pytest.mark.parametrize("path,old,new", [
    ("analysis/planb/s0_deviations.md", "no V# records as a deviation yet (review F26)", "Added 2026-11-27 (audit finding D10): the last clause is out of date. V482"),
    ("analysis/round1/review/r1_review_findings.md", "**B1. Every 2C learner fails the log check because of `lagr/J`.**", "Added 2026-11-27 (audit finding D10), on the `file:line` anchors below."),
    ("analysis/conf3/verification_rev4.md", "Scripts: `/home/catalin/work/phd/v5b1_runs/phase3/scratch/verify/`, outside git.", "Added 2026-11-27 (audit finding D6): where the scripts are, checked today."),
    ("analysis/planb/cells_tested.md", "- RPT3 = reports/2026-11-05_19-22/drl_results_2026-11-05_19-22.html", "- Added 2026-11-27 (audit finding D10): where these paths are now."),
])
def test_notes_keep_their_text_and_carry_a_dated_correction(path, old, new):
    text = (ROOT / path).read_text()
    assert old in text and new in text


def test_cells_list_names_the_commit_that_holds_the_protocol():
    text = (ROOT / "analysis/planb/cells_tested.md").read_text()
    assert "PB:n is a line of `planb.md` as it was at `b6dbea6`" in text and "as it was at `8baf628`" not in text
    if not record.git("rev-parse", "-q", "--verify", "b6dbea6^{commit}") or not record.git("rev-parse", "-q", "--verify", "8baf628^{commit}"):
        pytest.skip("commits b6dbea6 and 8baf628 are not in this repository")
    old = record.git("show", "b6dbea6:docs/research/protocols/planb.md").split("\n")
    assert len(old) == 609 and record.blob("8baf628", "docs/research/protocols/planb.md") == ""
    if not (ROOT / record.PROTOCOLS / "planb.md").is_file():
        pytest.skip("docs/local is not on this machine")
    new = (ROOT / record.PROTOCOLS / "planb.md").read_text().split("\n")
    for was, now in ((5, 5), (163, 164), (276, 277), (284, 285), (285, 286), (288, 289)):
        assert old[was - 1] == new[now - 1], was


def test_conf3_verification_note_gives_the_folder_counts():
    text = (ROOT / "analysis/conf3/verification_rev4.md").read_text()
    assert "3,153 files in 15 folders" in text and "lists 3,145 of them" in text and "3,154 files in 16 folders" in text
    copy, work = Path(LISTED["conf3_verify_scripts"]), Path("/home/catalin/work/phd/v5b1_runs/phase3/scratch/verify")
    if not copy.is_dir() or not work.is_dir():
        pytest.skip("folders not on this machine")
    files = lambda root: {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    c, w = files(copy), files(work)
    listed = {line.split("  ", 1)[1].removeprefix("./").removeprefix("verify_scripts/")
              for line in (copy.parent / "SHA256SUMS").read_text().splitlines() if "verify_scripts/" in line}
    assert (len(c), len(w), len(listed)) == (3153, 3154, 3145) and w - c == {"stray/fae4620.tar"} and listed <= c
    assert len(c - listed) == 8 and all(p.endswith("/SHA256SUMS") for p in c - listed)


def test_review_anchors_resolve_at_the_reviewed_commit():
    """The dated note of r1_review_findings.md names dd7e0ce; two of its anchors are read there."""
    if not record.git("rev-parse", "-q", "--verify", "dd7e0ce^{commit}"):
        pytest.skip("commit dd7e0ce is not in this repository")
    lines = record.git("show", "dd7e0ce:v5b/fleet/c_train.py").split("\n")
    assert 'put("lagr/J", j)' in lines[326] and 'cfg_l["freeze"]' in lines[400]
    chain = record.git("show", "dd7e0ce:docs/research/round1/chain1.sh").split("\n")
    assert len(chain) < 113 and "OUT OF THE ROUND" in chain[59]


@pytest.mark.parametrize("name,summary", [
    ("thesis", "SUMMARY entries=162 ok=92 check=24 no_doi=43 doi_fail=3 unparsed=0"),
    ("paper_1", "SUMMARY entries=48 ok=21 check=8 no_doi=19 doi_fail=0 unparsed=0"),
    ("paper_2", "SUMMARY entries=0 ok=0 check=0 no_doi=0 doi_fail=0 unparsed=0"),
])
def test_bibliography_runs_are_stored(name, summary):
    lines = (PROV / f"bib/{name}_2026-11-27.txt").read_text().splitlines()
    assert lines[-1] == summary
    counts = dict(kv.split("=") for kv in summary.split()[1:])
    assert len(lines) - 1 == max(int(counts["entries"]), 1)
