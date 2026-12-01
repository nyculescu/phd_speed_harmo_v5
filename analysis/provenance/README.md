# Provenance records (audit of 2026-11-26, findings D3, D4, D6, D7, D10)

Tracked evidence that links raw run folders, the untracked record under `docs/local/` and the reported tables. Everything here was made on 2026-11-27 by the scripts in this folder, reading only. A manifest gives the state on that day; it is not proof of the state at fetch time. `tests/test_provenance.py` checks every file here, and checks the folders when they are on the machine.

Python: `/home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/venv/bin/python`, run from the repository root.

## Raw folders

| File | Made by | Says |
|---|---|---|
| `conf3`, `conf3b`, `round1`, `round1_remote`, `round2`, `round2_remote`, `round2_evalremote`, `planb_remote`, `planb_s34_remote`, `planb_s56_remote` (`.sha256`) | `manifest.py write FOLDER FILE --date 2026-11-27` | SHA-256 of every file of `/home/catalin/work/phd/v5b1_runs/<name>`, 42,411 files in all. `sha256sum -c` reads them too |
| `conf3_verify_scripts.sha256` | `manifest.py write ... --files` | The 115 files of confirmatory 3's verification outside its unpacked code trees, in `baseline_v3/verify_scripts` |
| `earlier_checksums.json` | `record.py earlier` | Each manifest against a checksum file made earlier: `baseline_v3/SHA256SUMS` (2026-11-05), `baseline_v5/SHA256SUMS` (2026-11-10), round 2's fetch sums (2026-11-07). 29,365 of 29,365 shared files equal |
| `git_anchors.json` | `record.py anchors` | 21 files of the manifests against content git tracks at `baseline-v3`, `baseline-v5` and before `v5b1-final`: all equal |
| `rederive_2026-11-27.txt` | `rederive.py` | `report1.py` and `decide3.py`, run again on the stored rows, give the stored files byte for byte: 9 comparisons, 7 of recomputed output and 2 of files `report1.py` copies (`test_result.json`, `validation.json`) |

Verify one folder: `python analysis/provenance/manifest.py verify analysis/provenance/round1_remote.sha256`.

No earlier checksum exists for `round1`, `round1_remote`, `round2` (beyond the 23 fetched files) and `round2_remote`. For these the links are the result files tracked since 2026-11-07 (`git_anchors.json`) and, for round 1, the re-derived tables.

## The record under `docs/local/`

| File | Made by | Says |
|---|---|---|
| `protocols.sha256` | `manifest.py write docs/local/research/protocols ... --files` | SHA-256 of the 65 protocol files |
| `protocol_commits.md` | `record.py protocols` | Per protocol: first and last tracked commit with times, and whether the file on disk equals the blob at `v5b1-final`. 49 of 49 tracked files equal; 16 were never tracked (T1107-T1116, `best_rules_v1.md`, 3 reviews). Then the 25 branches, tags and remote-tracking refs that hold a protocol file, and each file's last commit on each of them. Two files have an earlier version on some refs (`round_2_prereg.md` on seven `r2/` branches, `confirmatory_3.md` at `baseline-v2`); both versions are in the tag's history |
| `decisions_rows.tsv` | `record.py rows` | One SHA-256 per line of `docs/local/decisions.md`. Lines 1-567 (through V546) equal the last tracked version; V547 and later have no git timestamp |

Check the log against the record: `python analysis/provenance/record.py check-rows analysis/provenance/decisions_rows.tsv`. Rows added after the record pass; an edited or removed row fails.

For the never-tracked protocols the only evidence of their time is the file time, a read-only copy of four of them made on 2026-11-19 after the benchmark, and the commit times of the study's code. For T1116, `git log t1116/core` gives the reader at `e5b4ba9` (11:04) and `92a3909` (11:19) on 2026-11-19, before the first benchmark slice (11:33, V674).

## Checks and facts

| File | Made by | Says |
|---|---|---|
| `../round1/report/verify/rerun_2026-11-27.md` and 26 `*_out_2026-11-27.txt` | `rerun_verify.py` | All 40 round-1 report checks run again: 14 equal their stored output, 26 had none and now have one |
| `../round1/report/verify/findings_2026-11-07.json` and `.md` | `verify_findings.py extract`, then `index` | The 45 findings of the round-1 report verification (V452) with the skeptics' verdicts, word for word from the workflow's stored result: 42 not refuted, 3 refuted (claims F4, semantics S7 and S11). The index also says, per finding, whether the report text it quotes is still there after the correcting commit `419611d`: 37 changed, 8 unchanged (a text comparison, not a judgement) |
| `round1_verify_workflow.sha256` | `manifest.py write ... --files` | The workflow's result file and its 49 transcript files (24 agents) in the Claude session store, 50 files, 16.0 MB |
| `counting_filter_2026-11-27.md` | `counting_filter.py` | Finding D4, facts only: which opponents the delay filter admitted, per study stage and cell. Deciding readings (confirmatory 3, 3b, round 1 test, round 2 test), round 2's validation, where the count ranks the finalists, and the report-only readings (3b pooled, round 1's validation rows, Plan B) |
| `bib/thesis_2026-11-27.txt`, `bib/paper_1_2026-11-27.txt`, `bib/paper_2_2026-11-27.txt` | `toolchain/writing/verify_bib_crossref.py FILE.bib` | Crossref metadata check. Thesis: 162 entries, 92 OK, 24 to check, 43 without a DOI, 3 not found at Crossref, 0 unparsed. Paper 1: 48, 21, 8, 19, 0, 0. Paper 2: no entry. Run twice on 2026-11-27 (before and after the parser fix): the entry lines are identical |

## Limits

- A hash made today cannot show that a file was unchanged between its fetch and today. Where an earlier checksum or a tracked blob exists, the files compared are equal.
- `/home/catalin/work/phd/v5b1_runs/baseline_v4` is the one baseline folder still writable (its 45 policy files verify against its `SHA256SUMS`).
- The 45-finding list of the round-1 report verification (V452) is not under `docs/local` or `v5b1_runs`. It was found in the Claude session store and is now tracked (above). The session store is outside the repository and the client may clean it; a copy of the 50 files is in the audit scratch folder, `v5b1_runs/audit_v5b2_2026-11-26/scratch/provenance/round1_verify_workflow/`, and verifies against the manifest with `--folder`.
- Round 2's remote commit record and job log were not fetched (V465) and cannot be recovered.
