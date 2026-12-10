# Opponents admitted by the delay filter, per study stage and cell (audit finding D4, 2026-11-27)

Made by `analysis/provenance/counting_filter.py` from the stored rows. Facts only: no verdict is recomputed.

- Filter (`analysis/conf3/decide3.py:50`): an opponent counts if its delay against p333 is at least -2.0 % (point estimate: median of paired differences in % of p333's median; negative = more delay than p333).
- Interval: 97.5 % percentile bootstrap, 20,000 resamples, the readers' generator seed. The filter reads the point only.
- p333 always counts and is not listed. `copy` counts on this filter alone. `3e`, `3ex1`, `3ex2` are the searched rules 3E-T, 3E-X1, 3E-X2 of round 2.
- Paths are under `/home/catalin/work/phd/v5b1_runs/` unless they start with `analysis/`; `round_2.md` is the round's protocol.

## Where the filter was applied

| Study and stage | Seeds | Cells | Role of the counting set | Stored evidence |
|---|---|---|---|---|
| Confirmatory 3 (V395) | 7,440,200-219 | X1, X2 | deciding reading | `conf3/chain.log:83-84`, `counts` and `excluded` |
| Confirmatory 3b (V401) | 7,440,220-239 | X2 | deciding reading | `conf3b/log.txt:16034`, `counts` and `excluded` |
| Confirmatory 3 and 3b pooled (V401) | 7,440,200-239 | X2 | report-only | `conf3b/log.txt:16036`, "pooled 40 seeds, report-only, not the test" |
| Round 1 validation rows, read after the round | 7,440,400-439 | X2 | report-only | `round_2.md:182` states it ("only p333 counted in either cell"); no stored output of that reading was found |
| Round 1 test (V449) | 7,440,500-539 | X1, X2 | deciding reading | `analysis/round1/report/test_result.json`, T2 `counts` |
| Round 2 validation (V464-V465) | 7,440,800-839 | X1, X2 | ranking key at validation | `round2/val/validation.json`: `e3_status`, `v3w_round1_checkpoints_95` and each candidate's `count`; `round2/chain_remote.log:290` |
| Round 2 test (V465-V467) | 7,440,840-879 | X1, X2 | deciding reading | `round2/test_result.json`, T2 `counts` and `e3_status` |
| Plan B, S6 (V496-V502) | 7,480,400-639 | TRUCK | report-only; the deciding reading has no counting filter (`analysis/planb/repick.py:4`) | `baseline_v5/runs/planb_s6_read_v23/read6_v23.json`, `t2_counting_filter`, equal to the file tracked at tag `baseline-v5` |

Not in this table: the opponents' own selection on tuning seeds uses the same 2 % delay limit as an admission rule (`analysis/conf3/select_opp.py:11`, `analysis/planb/repick.py:24`); that is tuning, not counting on evaluation seeds. The E30 confirmation reads another, pre-registered rule on its evaluation seeds (CF-D3: a rule competes unless v3w is shown more than 1 % faster).

## Confirmatory 3 (V395), X1 at 5,300

Role: deciding reading. Rows: `conf3/eval_primary.jsonl` (seeds 7,440,200-219, n = 20). Counted beside p333: none. Excluded: z33133, lr400_13_2, os0_10_10, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| z33133 | -4.99 [-10.29, +0.66] | no | yes |
| lr400_13_2 | -3.19 [-14.46, +1.25] | no | yes |
| os0_10_10 | -3.30 [-9.85, +6.91] | no | yes |
| copy | -9.62 [-19.04, -2.27] | no | no |

## Confirmatory 3 (V395), X2 at 5,300

Role: deciding reading. Rows: `conf3/eval_primary.jsonl` (seeds 7,440,200-219, n = 20). Counted beside p333: r4a1, lr1000_16_2, os1_15_10. Excluded: a4400_10_1, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| r4a1 | +0.15 [-6.09, +7.64] | yes | yes |
| lr1000_16_2 | +0.46 [-6.60, +6.95] | yes | yes |
| a4400_10_1 | -4.60 [-7.98, -0.51] | no | yes |
| os1_15_10 | -0.66 [-3.16, +3.17] | yes | yes |
| copy | -8.60 [-12.01, -5.21] | no | no |

## Confirmatory 3b (V401), X2 at 5,300

Role: deciding reading. Rows: `conf3b/eval_x2.jsonl` (seeds 7,440,220-239, n = 20). Counted beside p333: os1_15_10. Excluded: r4a1, lr1000_16_2, a4400_10_1, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| r4a1 | -7.01 [-10.88, +0.65] | no | yes |
| lr1000_16_2 | -4.15 [-7.49, +5.87] | no | yes |
| a4400_10_1 | -8.31 [-13.51, -2.85] | no | no |
| os1_15_10 | +0.62 [-1.95, +6.82] | yes | no |
| copy | -11.71 [-13.52, -8.07] | no | no |

## Confirmatory 3 and 3b pooled (V401), X2 at 5,300

Role: report-only. Rows: `conf3/eval_primary.jsonl`, `conf3b/eval_x2.jsonl` (seeds 7,440,200-239, n = 40). Counted beside p333: lr1000_16_2, os1_15_10. Excluded: r4a1, a4400_10_1, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| r4a1 | -3.61 [-7.99, +1.37] | no | yes |
| lr1000_16_2 | -1.93 [-6.95, +3.07] | yes | yes |
| a4400_10_1 | -5.75 [-9.30, -2.76] | no | no |
| os1_15_10 | -0.52 [-1.96, +3.59] | yes | no |
| copy | -11.11 [-12.54, -7.82] | no | no |

## Round 1 validation rows, read after the round, X2 at 5,300

Role: report-only. Rows: `round1_remote/out/val/validation.jsonl` (seeds 7,440,400-439, n = 40). Counted beside p333: none. Excluded: os1_15_10. Round 1's validation did not apply the filter. These rows hold p333, os1_15_10 and no control only: none of X1's forms and one of X2's four ran on these seeds, so the reading had one candidate opponent.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| os1_15_10 | -2.21 [-4.13, -0.31] | no | yes |

## Round 1 test (V449), X1 at 5,300

Role: deciding reading. Rows: `round1_remote/out/test/test.jsonl` (seeds 7,440,500-539, n = 40). Counted beside p333: none. Excluded: z33133, lr400_13_2, os0_10_10, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| z33133 | -5.17 [-10.24, -3.03] | no | no |
| lr400_13_2 | -4.81 [-8.31, -3.03] | no | no |
| os0_10_10 | -5.14 [-8.09, -0.76] | no | yes |
| copy | -13.60 [-17.70, -9.15] | no | no |

## Round 1 test (V449), X2 at 5,300

Role: deciding reading. Rows: `round1_remote/out/test/test.jsonl` (seeds 7,440,500-539, n = 40). Counted beside p333: os1_15_10. Excluded: r4a1, lr1000_16_2, a4400_10_1, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| r4a1 | -3.08 [-5.99, -0.03] | no | yes |
| lr1000_16_2 | -2.91 [-3.89, +1.54] | no | yes |
| a4400_10_1 | -4.89 [-9.77, -2.07] | no | no |
| os1_15_10 | -1.25 [-3.02, +2.76] | yes | yes |
| copy | -10.27 [-12.60, -7.53] | no | no |

## Round 2 validation (V464-V465), X1 at 5,300

Role: ranking key at validation. Rows: `round2/val/rows_6c49e7e.jsonl` (seeds 7,440,800-839, n = 40). Counted beside p333: os0_10_10, 3e. Excluded: z33133, lr400_13_2, 3ex1, copy. The count of learners passing the tuned reading against the counting opponents is the finalists' first ranking key (`round_2.md:179-182`; `decide2.py:53`, `:60`, `:65`). Stored counts: tail 9, sw 7, the five other candidates 10. Only tail and sw advanced, and two finalists are allowed, so the count ordered them and removed nobody. `validation.json` stores 95 % intervals.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| z33133 | -2.30 [-7.07, +1.04] | no | yes |
| lr400_13_2 | -2.59 [-5.94, +0.93] | no | yes |
| os0_10_10 | -0.85 [-4.34, +1.57] | yes | yes |
| 3e | -0.86 [-4.31, +1.75] | yes | yes |
| 3ex1 | -2.24 [-7.32, +3.98] | no | yes |
| copy | -11.37 [-14.10, -7.07] | no | no |

## Round 2 validation (V464-V465), X2 at 5,300

Role: ranking key at validation. Rows: `round2/val/rows_6c49e7e.jsonl` (seeds 7,440,800-839, n = 40). Counted beside p333: os1_15_10, 3ex2. Excluded: r4a1, lr1000_16_2, a4400_10_1, 3e, copy. The count of learners passing the tuned reading against the counting opponents is the finalists' first ranking key (`round_2.md:179-182`; `decide2.py:53`, `:60`, `:65`). Stored counts: tail 9, sw 7, the five other candidates 10. Only tail and sw advanced, and two finalists are allowed, so the count ordered them and removed nobody. `validation.json` stores 95 % intervals.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| r4a1 | -7.04 [-10.13, -3.75] | no | no |
| lr1000_16_2 | -2.87 [-6.73, -0.93] | no | yes |
| a4400_10_1 | -8.25 [-11.37, -4.77] | no | no |
| os1_15_10 | -1.88 [-5.22, -0.17] | yes | yes |
| 3e | -3.44 [-5.59, -1.06] | no | yes |
| 3ex2 | +2.10 [-3.06, +5.08] | yes | yes |
| copy | -11.39 [-15.29, -8.08] | no | no |

## Round 2 test (V465-V467), X1 at 5,300

Role: deciding reading. Rows: `round2/test/rows_6c49e7e.jsonl` (seeds 7,440,840-879, n = 40). Counted beside p333: os0_10_10, 3e. Excluded: z33133, lr400_13_2, 3ex1, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| z33133 | -3.35 [-6.90, +1.37] | no | yes |
| lr400_13_2 | -4.26 [-6.88, +0.15] | no | yes |
| os0_10_10 | -1.43 [-3.31, +3.11] | yes | yes |
| 3e | -0.94 [-5.83, +2.68] | yes | yes |
| 3ex1 | -2.31 [-5.83, +0.88] | no | yes |
| copy | -7.21 [-13.39, -4.52] | no | no |

## Round 2 test (V465-V467), X2 at 5,300

Role: deciding reading. Rows: `round2/test/rows_6c49e7e.jsonl` (seeds 7,440,840-879, n = 40). Counted beside p333: lr1000_16_2, os1_15_10, 3e, 3ex2. Excluded: r4a1, a4400_10_1, copy.

| Opponent | Delay against p333, % | Counts | Interval contains the limit |
|---|---|---|---|
| r4a1 | -3.98 [-6.89, -0.15] | no | yes |
| lr1000_16_2 | -1.38 [-3.74, +1.87] | yes | yes |
| a4400_10_1 | -7.35 [-9.43, -3.80] | no | no |
| os1_15_10 | -1.80 [-4.81, +0.76] | yes | yes |
| 3e | -1.81 [-6.31, +0.73] | yes | yes |
| 3ex2 | +1.48 [-0.31, +4.02] | yes | no |
| copy | -7.56 [-10.36, -4.73] | no | no |

## Plan B, TRUCK at 5,300 (stored reading, not recomputed)

Role: report-only. File: `baseline_v5/runs/planb_s6_read_v23/read6_v23.json`, SHA-256 `bcc6aad570b24d750c041a11549b405ea361dc118e44f7995fea393042aca811`, key `cells.TRUCK.t2_counting_filter` (reader v2.3, V497-V502). The deciding reading uses all 23 opponents without a filter and reads T (V496).

- Round 2's universe in this cell (9): p333, grid_z31333, grid_r4a2, grid_lr400_13_1, grid_a41000_10_2, os0_10_10, 3e, 3E-C_TRUCK, 3E-D_TRUCK.
- Counted (6): 3E-C_TRUCK, 3E-D_TRUCK, grid_lr400_13_1, grid_z31333, os0_10_10, p333. Excluded: grid_r4a2, grid_a41000_10_2, 3e.
- Stored delay against p333 with its 95 % interval, for the 3E rules only: 3e -4.45 [-5.42, -3.92]; 3ex1 -3.64 [-4.32, -2.91]; 3ex2 -1.70 [-2.28, -1.02].
- Policies passing round 2's per-policy bar against the counted set: 5 of 5.
- The filter on the 23 deciding opponents instead: 14 counted, 5 of 5 policies pass. With 3E-X1 and 3E-X2 added to the universe: 7 counted.

## The same opponent across seed blocks

| Cell | Opponent | Counted in | Excluded in |
|---|---|---|---|
| X1 | 3e | Round 2 validation, Round 2 test | - |
| X1 | 3ex1 | - | Round 2 validation, Round 2 test |
| X1 | copy | - | Confirmatory 3, Round 1 test, Round 2 validation, Round 2 test |
| X1 | lr400_13_2 | - | Confirmatory 3, Round 1 test, Round 2 validation, Round 2 test |
| X1 | os0_10_10 | Round 2 validation, Round 2 test | Confirmatory 3, Round 1 test |
| X1 | z33133 | - | Confirmatory 3, Round 1 test, Round 2 validation, Round 2 test |
| X2 | 3e | Round 2 test | Round 2 validation |
| X2 | 3ex2 | Round 2 validation, Round 2 test | - |
| X2 | a4400_10_1 | - | Confirmatory 3, Confirmatory 3b, Confirmatory 3 and 3b pooled, Round 1 test, Round 2 validation, Round 2 test |
| X2 | copy | - | Confirmatory 3, Confirmatory 3b, Confirmatory 3 and 3b pooled, Round 1 test, Round 2 validation, Round 2 test |
| X2 | lr1000_16_2 | Confirmatory 3, Confirmatory 3 and 3b pooled, Round 2 test | Confirmatory 3b, Round 1 test, Round 2 validation |
| X2 | os1_15_10 | Confirmatory 3, Confirmatory 3b, Confirmatory 3 and 3b pooled, Round 1 test, Round 2 validation, Round 2 test | Round 1 validation rows, read after the round |
| X2 | r4a1 | Confirmatory 3 | Confirmatory 3b, Confirmatory 3 and 3b pooled, Round 1 test, Round 2 validation, Round 2 test |

## Totals

- Deciding readings (confirmatory 3, 3b, round 1 test, round 2 test): 36 opponent-cell readings, 25 excluded, 11 counted; in 22 the 97.5 % interval contains the limit of -2.0 %.
- Round 2 validation: 13 opponent-cell readings, 9 excluded, 4 counted; in 9 the 97.5 % interval contains the limit of -2.0 %.
- Report-only readings recomputed here: 6 opponent-cell readings, 4 excluded, 2 counted; in 3 the 97.5 % interval contains the limit of -2.0 %.
