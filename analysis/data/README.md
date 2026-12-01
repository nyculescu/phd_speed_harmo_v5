# Tracked data that the code loads

Byte copies of the files that code under `analysis/`, `v5b2/` and `tests/` loads, kept in git so that a clone holds them and a commit fixes them. The sources stay where they are.

| Folder | Copy of | Loaded by |
|---|---|---|
| `research/` | `docs/local/research/` (git-ignored) | see below |
| `runs/` | `/home/catalin/work/phd/v5b1_runs/` | not loaded from here: see "Policies" |
| `commits/<sha>/<path>` | `git show <sha>:<path>`, for a commit that is not an ancestor of this branch | see below |

`SHA256SUMS` lists every file here except itself. Check it with `sha256sum -c --quiet SHA256SUMS` in this folder. After adding a file, remake it there with `find . -type f ! -path ./SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS`. `tests/test_tracked_data.py` checks the same, and compares each copy with its source when the source is on the machine.

## research/

| File | Loaded by |
|---|---|
| `baseline_v3/opponents.json`, `baseline_v3/env.json` | `analysis/round1/common1.py` at import |
| `baseline_v3/rows/conf3_eval_primary.jsonl.gz` | `analysis/round1/checks1.py`, `tests/test_round1.py` |
| `baseline_v4/SHA256SUMS` | `analysis/planb/run6.py`, `analysis/round2/common2e.py` |
| `p0c/check2_rows.jsonl.gz` | `analysis/round1/checks1.py` |
| `baseline_v2/check2_rows.jsonl.gz`, `phase3/shot_policies/C0_final.pt` | `analysis/conf3/prerun_all.sh` |
| `phase3/runs.py`, `phase3/shot_rows.jsonl.gz`, `phase3/shot_table.csv` | `tests/test_conf3.py` (still reads `docs/local`) |

`phase3/runs.py` is a record of an earlier run script. It is read as text and never imported.

## Policies

`runs/baseline_v3/conf3/train/` holds baseline-v3's 55 checkpoints and `runs/baseline_v4/policies/` holds baseline-v4's 45 files. The comparisons keep loading them from the run folder, not from here: the path of a policy is part of each stored row's `cfg` and of the job files that `analysis/c1/data.sha256` and `analysis/v505/data.sha256` pin, so the path cannot change. On a machine without the run folder, copy `runs/` to `/home/catalin/work/phd/v5b1_runs/`.

The MPC-F model is not here: it travels inside `analysis/planb/s6_picks.json` (`mpcf.model_b64`, with its SHA-256).

## commits/

`commits/d2d0d04/docs/research/round2/cma2.py` is 3E's own search script. `analysis/round2/check2.py` compares the per-zone rule class with it, and its SHA-256 is the `cma2_sha256` that `analysis/round2/3e/meta.json` and `final.json` record, with no commit.

## confirmatory_settings.json

The training settings of the confirmatory runs, in one place, with the code defaults they replace.
