"""Tracked evidence for the untracked pre-registration record (docs/local).

Usage:
  python analysis/provenance/record.py protocols OUT.md [--date YYYY-MM-DD]
  python analysis/provenance/record.py rows OUT.tsv [--date YYYY-MM-DD]
  python analysis/provenance/record.py check-rows RECORD.tsv
  python analysis/provenance/record.py earlier OUT.json
  python analysis/provenance/record.py anchors OUT.json

`protocols` lists, per protocol file, its first and last tracked commit and where
the file on disk equals a tracked blob, then every ref that holds a protocol file
and each file's last commit on each of them. `rows` records one SHA-256 per line of the
decision log; `check-rows` fails when a recorded line is no longer in the log.
`earlier` compares the folder manifests with checksum files made earlier, and
`anchors` with content that git tracks at a tag."""
import argparse
import datetime
import gzip
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PROTOCOLS = "docs/local/research/protocols"
LOG = "docs/local/decisions.md"
TAG = "v5b1-final"
OLD = "docs/research/protocols"
MOVED = "docs/record/research/protocols"
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
COPY_V6 = RUNS / "baseline_v6"
EARLIER = [("conf3", "baseline_v3/SHA256SUMS", "conf3/"), ("conf3b", "baseline_v3/SHA256SUMS", "conf3b/"),
           ("planb_remote", "baseline_v5/SHA256SUMS", "runs/planb_remote/"),
           ("planb_s34_remote", "baseline_v5/SHA256SUMS", "runs/planb_s34_remote/"),
           ("planb_s56_remote", "baseline_v5/SHA256SUMS", "runs/planb_s56_remote/"),
           ("round2_evalremote", "round2_evalremote.local_sums", "")]
V3, V5 = "docs/research/baseline_v3", "docs/research/baseline_v5/readings"
ANCHORS = [("conf3", f"{f}.jsonl", "baseline-v3", f"{V3}/rows/conf3_{f}.jsonl.gz", "gzip")
           for f in ("eval_primary", "eval_map", "eval_map_x", "trace", "tune", "tune_copy", "tune_nc", "u250")]
ANCHORS += [("conf3b", "eval_x2.jsonl", "baseline-v3", f"{V3}/rows/conf3b_eval_x2.jsonl.gz", "gzip")]
ANCHORS += [("conf3", f, "baseline-v3", f"{V3}/{f}", "blob")
            for f in ("decide3_table.csv", "decide3_map.csv", "opponents.json", "env.json", "copy_rule.json")]
ANCHORS += [("round1_remote", f"out/{d}/{f}", f"{TAG}^", f"docs/research/round1/report/{f}", "blob")
            for d, f in (("test", "test_result.json"), ("val", "validation.json"))]
ANCHORS += [("round2", "test_result.json", f"{TAG}^", "docs/research/round2/report/test_result.json", "blob"),
            ("planb_s56_remote", "s6/s6_rows.jsonl", "baseline-v5", f"{V5}/read6_v1_inputs.sha256", "hash list"),
            ("planb_s56_remote", "jobs/read6_config.json", "baseline-v5", f"{V5}/read6_v1_inputs.sha256", "hash list"),
            ("planb_s56_remote", "s6/drops.json", "baseline-v5", f"{V5}/read6_v1_inputs.sha256", "hash list"),
            ("planb_s34_remote", "s3a/repick.json", "baseline-v5", f"{V5}/read6_v23_inputs.sha256", "hash list")]


def manifest_entries(name):
    """{relative path: sha256} of a manifest beside this script, read with manifest.py's own parser."""
    here = Path(__file__).parent
    spec = importlib.util.spec_from_file_location("provenance_manifest", here / "manifest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.parse(here / f"{name}.sha256")[1]


def git(*args):
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def blob(ref, path):
    return git("rev-parse", "-q", "--verify", f"{ref}:{path}")


def protocol_refs():
    """(full ref name, folder) of every branch, tag and remote-tracking ref that holds a protocol file."""
    out = []
    for ref in git("for-each-ref", "--format=%(refname)", "refs/heads", "refs/tags", "refs/remotes").splitlines():
        for folder in (OLD, MOVED):
            if git("ls-tree", "--name-only", ref, "--", folder + "/"):
                out.append((ref, folder))
    return out


def short(ref):
    return ref.split("/", 2)[2]


def ref_blobs(ref, folder):
    """{protocol file: blob id} at a ref or commit."""
    out = {}
    for line in git("ls-tree", "-r", ref, "--", folder).splitlines():
        meta, path = line.split("\t")
        out[path[len(folder) + 1:]] = meta.split()[2]
    return out


def history_blobs():
    """{protocol file: every blob id it had in the tag's history}."""
    out = defaultdict(set)
    for commit in git("log", "--format=%H", TAG, "--", OLD, MOVED).splitlines():
        for folder in (OLD, MOVED):
            for f, b in ref_blobs(commit, folder).items():
                out[f].add(b)
    return out


def last_commit(ref, f):
    """Last commit on a ref that added or changed the file's text; the move of the folder is not one."""
    found = [git("log", "-1", "--diff-filter=AM", "--format=%ct %h %cI", ref, "--", f"{OLD}/{f}"),
             git("log", "-1", "--diff-filter=M", "--format=%ct %h %cI", ref, "--", f"{MOVED}/{f}")]
    found = sorted((x for x in found if x), key=lambda x: int(x.split()[0]))
    return found[-1].split(" ", 1)[1] if found else "-"


def ref_lines():
    """Markdown lines: every ref that holds a protocol file, then each file's last commit on each ref."""
    root = REPO / PROTOCOLS
    disk = {q.relative_to(root).as_posix(): git("hash-object", str(q)) for q in root.rglob("*") if q.is_file()}
    hist = history_blobs()
    refs = protocol_refs()
    lines = ["## Every ref that holds a protocol file", "",
             f"{len(refs)} refs: every branch, tag and remote-tracking ref of this repository with a file under `{OLD}` or `{MOVED}`. "
             "Other version: files whose blob differs from the file on disk. In the tag's history: every such blob is a version "
             f"the file had in a commit of `{TAG}`.", "",
             "| Ref | Tip | Protocol files | Equal to the file on disk | Other version | In the tag's history | Last commit to the folder on this ref |",
             "|---|---|---|---|---|---|---|"]
    last = defaultdict(lambda: defaultdict(list))
    for ref, folder in refs:
        files = ref_blobs(ref, folder)
        other = sorted(f for f, b in files.items() if disk.get(f) != b)
        known = "-" if not other else ("yes" if all(files[f] in hist[f] for f in other) else "NO")
        lines.append(f"| {short(ref)} | {git('log', '-1', '--format=%h %cI', ref)} | {len(files)} | {len(files) - len(other)} | "
                     f"{', '.join(other) or '-'} | {known} | {git('log', '-1', '--format=%h %cI', ref, '--', folder)} |")
        for f in files:
            last[f][last_commit(ref, f)].append(short(ref))
    lines += ["", "## Last commit of each file on each ref", "",
              "Per file: the last commit that added or changed its text (`git log -1 --diff-filter=AM REF -- FILE`), "
              "with the refs on which that commit is the last one. The commit that moved the folder is not counted.", ""]
    for f in sorted(last):
        groups = sorted(last[f].items(), key=lambda kv: kv[0].split()[-1])
        lines.append(f"- `{f}`: " + "; ".join(f"{c} at {', '.join(r)}" for c, r in groups))
    return lines


def row_id(line):
    m = re.match(r"\| (V\d+) \| (\d{4}-\d{2}-\d{2}) \|", line)
    return (m.group(1), m.group(2)) if m else ("-", "-")


def protocol_rows():
    """One dict per protocol file on disk, from git log on the tag and every ref that holds a protocol file."""
    root = REPO / PROTOCOLS
    sums = {}
    if (COPY_V6 / "SHA256SUMS").is_file():
        for line in (COPY_V6 / "SHA256SUMS").read_text().splitlines():
            h, p = line.split("  ", 1)
            sums[p.removeprefix("./")] = h
    at = {short(ref): ref_blobs(ref, folder) for ref, folder in protocol_refs()}
    out = []
    for p in sorted(q.relative_to(root).as_posix() for q in root.rglob("*") if q.is_file()):
        cur = git("hash-object", str(root / p))
        log = git("log", "--format=%h %cI", f"{TAG}^", "--", f"{OLD}/{p}").splitlines()
        tagged = blob(TAG, f"{MOVED}/{p}")
        same = [r for r, files in at.items() if files.get(p) == cur]
        older = [r for r, files in at.items() if files.get(p, cur) != cur]
        sha = hashlib.sha256((root / p).read_bytes()).hexdigest()
        v6 = sums.get(f"protocols/{p}")
        mtime = datetime.datetime.fromtimestamp((root / p).stat().st_mtime).astimezone().isoformat(timespec="seconds")
        out.append({"file": p, "log": log, "equal_tag": bool(tagged) and tagged == cur, "tracked": bool(tagged),
                    "same": same, "older": older, "mtime": mtime,
                    "v6": "" if v6 is None else ("equal" if v6 == sha else "differs")})
    return out


def write_protocols(out, date):
    rows = protocol_rows()
    tag = git("log", "-1", "--format=%h %cI", TAG)
    untrack = git("log", "-1", "--format=%h %cI", "20b4786")
    tracked = [r for r in rows if r["tracked"]]
    lines = [
        f"# Protocols: last tracked commit of each file (state on {date})",
        "",
        f"Made by `analysis/provenance/record.py protocols`. Folder: `{PROTOCOLS}` (git-ignored since `{untrack}`).",
        f"Tag `{TAG}` is `{tag}`; there the folder is `{MOVED}`, moved from `{OLD}` by that commit.",
        "",
        f"- Files on disk: {len(rows)}. Tracked at `{TAG}`: {len(tracked)}; "
        f"byte-equal to the tagged blob today: {sum(r['equal_tag'] for r in tracked)}.",
        f"- Never tracked in git: {len(rows) - len(tracked)}. "
        f"`baseline_v6` column: the file against the read-only copy `{COPY_V6}/protocols` (its `SHA256SUMS`).",
        "- First and last commit: `git log` on the tag for the file's path before the move; times are commit times.",
        "- Same blob at: how many refs hold a file equal to the one on disk, of the refs that hold the file "
        "(listed under \"Every ref that holds a protocol file\"). Other blob at: refs that hold another version.",
        "- File time: the file system's modification time, given only for files never tracked; it is weak evidence.",
        "- A commit time bounds when the text existed; it does not prove when data were first read.",
        "",
        "| File | Commits | First commit | Last commit | Equal to tag | Same blob at | Other blob at | baseline_v6 copy | File time |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        log = r["log"]
        eq = "yes" if r["equal_tag"] else ("no" if r["tracked"] else "never tracked")
        held = len(r["same"]) + len(r["older"])
        same = f"{len(r['same'])} of {held}" if held else "-"
        lines.append(f"| {r['file']} | {len(log)} | {log[-1] if log else '-'} | {log[0] if log else '-'} | {eq} | "
                     f"{same} | {', '.join(r['older']) or '-'} | {r['v6'] or '-'} | "
                     f"{'-' if r['tracked'] else r['mtime']} |")
    lines += ["", "## Every commit of the files with more than one", ""]
    for r in rows:
        if len(r["log"]) > 1:
            lines.append(f"- `{r['file']}`:")
            lines += [f"  - {c}" for c in git("log", "--format=%h %cI %s", f"{TAG}^", "--",
                                               f"{OLD}/{r['file']}").splitlines()[::-1]]
    lines += ["", *ref_lines()]
    Path(out).write_text("\n".join(lines) + "\n")
    return rows


def log_lines(path):
    lines = Path(path).read_text().split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def write_rows(out, date):
    data = (REPO / LOG).read_bytes()
    lines = log_lines(REPO / LOG)
    tagged = git("show", f"{TAG}:docs/record/decisions.md").split("\n")
    prefix = 0
    while prefix < min(len(tagged), len(lines)) and tagged[prefix] == lines[prefix]:
        prefix += 1
    ids = [row_id(x)[0] for x in lines]
    last_tagged = next((i for i in reversed(ids[:prefix]) if i != "-"), "-")
    last = next((i for i in reversed(ids) if i != "-"), "-")
    head = [f"# file: {LOG}", f"# state on {date}, not proof of when a row was written",
            f"# sha256: {hashlib.sha256(data).hexdigest()}", f"# bytes: {len(data)}",
            f"# lines: {len(lines)}", f"# last row: {last}",
            f"# lines 1-{prefix} (through {last_tagged}) equal {TAG}:docs/record/decisions.md "
            f"({git('log', '-1', '--format=%h %cI', TAG)}); later rows have no git timestamp",
            f"# rows dated {date} may still be edited on that day; tests/test_provenance.py checks the earlier ones",
            "# line\trow\tdate\tsha256 of the line"]
    body = [f"{n}\t{row_id(x)[0]}\t{row_id(x)[1]}\t{hashlib.sha256(x.encode()).hexdigest()}"
            for n, x in enumerate(lines, 1)]
    Path(out).write_text("\n".join(head + body) + "\n")
    return len(lines), prefix


def read_rows(record):
    out = []
    for line in Path(record).read_text().splitlines():
        if line.startswith("#"):
            continue
        n, rid, date, sha = line.split("\t")
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError(f"{record}: bad sha256 on line {n}")
        out.append((int(n), rid, date, sha))
    if [r[0] for r in out] != list(range(1, len(out) + 1)):
        raise ValueError(f"{record}: line numbers are not 1..{len(out)}")
    return out


def check_rows(record, log=None):
    """Recorded lines that are missing or changed in the log; rows added after them are allowed."""
    lines = log_lines(log or REPO / LOG)
    return [(n, rid, date) for n, rid, date, sha in read_rows(record)
            if n > len(lines) or hashlib.sha256(lines[n - 1].encode()).hexdigest() != sha]


def earlier_checksums():
    """Each manifest against a checksum file made earlier for the same files."""
    out = []
    for name, ref, prefix in EARLIER:
        entries = manifest_entries(name)
        earlier = {}
        for line in (RUNS / ref).read_text().splitlines():
            h, path = line.split("  ", 1)
            path = path.removeprefix("./")
            if path.startswith(prefix):
                earlier[path[len(prefix):]] = h
        both = set(entries) & set(earlier)
        made = datetime.datetime.fromtimestamp((RUNS / ref).stat().st_mtime).astimezone().isoformat(timespec="seconds")
        out.append({"manifest": name, "checksums": str(RUNS / ref), "prefix": prefix, "checksums_file_time": made,
                    "in_manifest": len(entries), "in_checksums": len(earlier), "in_both": len(both),
                    "equal": sum(entries[k] == earlier[k] for k in both),
                    "only_in_manifest": len(set(entries) - set(earlier))})
    return out


def git_anchors():
    """Files of the folder manifests against content tracked in git: a blob, a gzipped blob or a tracked hash list."""
    out = []
    for name, rel, ref, path, kind in ANCHORS:
        today = manifest_entries(name)[rel]
        data = subprocess.run(["git", "-C", str(REPO), "show", f"{ref}:{path}"], capture_output=True).stdout
        if kind == "gzip":
            tracked = hashlib.sha256(gzip.decompress(data)).hexdigest()
        elif kind == "blob":
            tracked = hashlib.sha256(data).hexdigest()
        else:
            listed = dict(line.split("  ", 1)[::-1] for line in data.decode().splitlines())
            tracked = listed.get(f"{RUNS / name / rel}", "")
        out.append({"manifest": name, "file": rel, "ref": ref, "tracked": path, "kind": kind,
                    "commit": git("log", "-1", "--format=%h %cI", ref, "--", path), "equal": bool(data) and tracked == today})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["protocols", "rows", "check-rows", "earlier", "anchors"])
    ap.add_argument("path")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    a = ap.parse_args(argv)
    if a.cmd == "protocols":
        rows = write_protocols(a.path, a.date)
        print(f"{a.path}: {len(rows)} files, {sum(r['equal_tag'] for r in rows)} equal to {TAG}")
        return 0
    if a.cmd == "rows":
        n, prefix = write_rows(a.path, a.date)
        print(f"{a.path}: {n} lines, first {prefix} equal to {TAG}")
        return 0
    if a.cmd == "earlier":
        table = earlier_checksums()
        Path(a.path).write_text(json.dumps(table, indent=1) + "\n")
        for t in table:
            print(f"{t['manifest']}: {t['equal']} of {t['in_checksums']} earlier checksums equal, "
                  f"{t['only_in_manifest']} files only in the manifest")
        return 0 if all(t["equal"] == t["in_checksums"] for t in table) else 1
    if a.cmd == "anchors":
        table = git_anchors()
        Path(a.path).write_text(json.dumps(table, indent=1) + "\n")
        for t in table:
            print(f"{t['manifest']}/{t['file']}: {'equal to' if t['equal'] else 'DIFFERS from'} {t['ref']}:{t['tracked']} ({t['commit']})")
        return 0 if all(t["equal"] for t in table) else 1
    bad = check_rows(a.path)
    for n, rid, _ in bad:
        print(f"CHANGED  line {n} ({rid})")
    print(f"{a.path}: {'OK' if not bad else 'FAILED'}, {len(bad)} recorded lines missing or changed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
