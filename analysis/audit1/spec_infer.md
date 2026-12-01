# Audit 1, inference: specification (post hoc, audit 2026-11-26)

Written 2026-11-27, before any sensitivity number was computed. Only stored readings and row counts were looked at before this text. Code: `analysis/audit1/infer.py`. Results: `analysis/audit1/results/infer_*.json`.

Status of everything below: report-only and post hoc. No registered verdict is replaced. Each registered verdict is printed beside each variant.

## 1. Scope and inputs

No simulation, no new seed. Stored rows are read, never written. Scratch: `/home/catalin/work/phd/v5b1_runs/audit_v5b2_2026-11-26/scratch/audit1_infer/`. At most 6 worker processes.

| Study | Rows (under `/home/catalin/work/phd/v5b1_runs/`) | Seeds read | Stored reading compared in step 0 |
|---|---|---|---|
| conf3 | `conf3/eval_primary.jsonl`, `eval_map_x.jsonl`, `eval_map.jsonl` | 7,440,200-219 (20) | the two cell lines and "harm cells" in `conf3/chain.log` |
| conf3b | `conf3b/eval_x2.jsonl` | 7,440,220-239 (20) | the cell line in `conf3b/log.txt` and the pooled 40-seed line |
| round 1 | `round1_remote/out/val/validation.jsonl`, `test/test.jsonl`, `test/band.jsonl` | 7,440,400-439, 500-539, 540-559 | `val/validation.json`, `test/test_result.json` |
| round 2 | `round2/val/rows_*.jsonl`, `round2/test/rows_6c49e7e.jsonl` | 7,440,800-839, 840-879 | `round2/val/validation.json`, `round2/test_result.json` |
| Plan B S2 | `planb_remote/s2/s2_runs.jsonl` | 7,480,010-049 (40) | `s2.json` (registered) and `s2_v486.json` |
| Plan B S6 | `planb_s56_remote/s6/s6_rows.jsonl` | 7,480,400-639 (240) | `planb_s6_read/read6.json` (the deciding reader) and `planb_s6_read_v23/read6_v23.json` |
| C1 | `c1_remote/c1_pilot/s6_rows.jsonl`, `c1_remote/c1_screen/s6_rows.jsonl` | 7,490,000-959 (960) | `c1_remote/c1_screen/screen.json` |
| CF | `cf_remote/cf_screen/s6_rows.jsonl` | the range in `cf_screen/jobs.json` (480) | `cf_remote/cf_screen/screen.json` |
| T1116 | `baseline_v6/eval_all/b_*.jsonl` | 7,526,000-499 (500 nominal) | `baseline_v6/reading/reading.json`, block `nominal` |

Tuning rows used only by D4: `conf3/tune.jsonl` (7,440,160-179), `round2/cma3e_x1/final_runs.jsonl` and `round2/cma3e_x2/final_runs.jsonl` (7,440,740-779).

Not in scope:
- round 2's band profile and round 1's band beyond its `shown` flag (report-only in their protocols);
- C1's ident, checks, gate and pilot stages, and CF's ident stage (they precede the screen; their sign-flip checks are classified in C1 below, not recomputed);
- C1's `jams` reading: the per-run jam count is not in the rows and needs the measurement code on 7,680 side files. It is reported as not reproduced and gets no sensitivity number. The stored decision did not reach it;
- T1116's regime and stress blocks (protocol §4.2-§4.3: beside the rule, deciding nothing).

## 2. Step 0: reproduction

For each study the registered statistic is recomputed by `infer.py`, which imports no registered reader. The same random generators, seeds and resample counts as the registered code are used, so equality is expected to floating-point precision, not only to the printed precision.

Pass rule per study: every compared verdict field is equal, and every compared number differs from the stored one by at most 1e-9 relative (or equals it at the stored rounding where the stored value is rounded: conf3 and conf3b print one decimal). A study that fails is reported as not reproduced and gets no sensitivity numbers. A reading inside a study that cannot be recomputed is named and gets none.

Compared fields:
- **conf3, conf3b:** `counts`, `excluded`, `tuned`, `tuned_won`, `replication`, `replication_met`, `delay_opponent`, `delay`, `delay_won`, `severe_ok`, `single_cleared`, `single_won`, `copy_counts`, `copy_cleared`, `worse_than_nc_on_ttc`, `nc_delay_more_pct`, `strongest`, `ttc_gain_on_strongest`, `blocked`, `adaptation`; conf3's harm list; conf3b's pooled count and counting set.
- **round 1:** validation `incumbent_chosen`, `chosen`, per candidate `advances`, `harm`, `floor_kill`, `rank_key` and the cell effects, `finalists`; test `pct`, T1 (`delay_vs_incumbent`, `ttc_vs_incumbent`, `better`), T2 and `T2_incumbent_chosen` (`counts`, `tuned`, `won`, `blocked`), band `shown` with its per-level effects.
- **round 2:** validation `chosen`, per candidate `better`, `harm`, `floor_kill`, `advances`, `count`, `score`, `finalists`; test `pct_T1`, `pct_T2`, per arm T2 and `T2_old_grid` (`counts`, `tuned`, `won`, `blocked`), T1 (`delay`, `ttc`, `a`, `b`, `better`, `harm`, `score`, `t1_better`), `e3_status` (`counts`, `delay_vs_p333`), `closing`, `follows`.
- **S2:** `null_broken`; per cell G1 (effects and passes), G2 (effects, pass), the collision medians' gate `collisions_pass`. The drain test of V486 and the trace gate are taken from the stored file, not recomputed.
- **S6:** per opponent every field of `comparisons`; `outcome`, `harm`, `learner_signs`, `n_learner_signs`, `drain_fail`, `brake_failed`, `brake_point_over`, `gate`, `no_control`, `t2_counting_filter` (v1: `counted`, `policies`), study `NULL`.
- **C1:** `readings` for edge, cost, delay, else and ev45 (pt, lo, hi, lo95, hi95, se); `nulls` for the same five measures (all five rates); `p0`; `else_readability`; `decision`. The per-arm drain part of the void check is taken from the stored file.
- **CF:** `readings` (D, E, away, brake, ev45 for every rule), `competitors`, `trade_points`, the 220 chords (pt, lo, hi, w, w_ci), all 248 null rates, `p0`, `decision` with its 234 reads, `smallest_lower_bound`, `braking_shown`. The drain part is taken from the stored file.
- **T1116:** the nominal block: for each of V0 and M5 against each of the five opponents, the six rule measures (e, lo, hi, totals flag), `verdict` and `failed`; MPC-F2 against the rules and no control likewise.

## 3. Estimators

Notation: P a policy or arm, O an opponent, per paired seed s. d_s = sign x (P_s - O_s) / max(median(O), 1e-9) x 100, positive = P better. "Registered point" = median_s(d_s). Registered interval = percentile bootstrap over seeds, denominator fixed.

**Changed verdict.** For a study and a variant, the registered deciding rule is evaluated again with only the named ingredient replaced. The verdict fields are the ones listed per study in §5. A verdict is "changed under variant V" when at least one verdict field differs from the registered value. For variants that are a set of draws (C5's seeds, resample counts), the verdict is "unchanged" only if it is equal under every draw; otherwise the draws that change it are listed with their numbers. Report-only fields are shown but do not count as a verdict change.

### C1. Sign-flip null: one sign per seed against one sign per learner and seed

- Registered (`read_c1.swap_rates`, `read_cf.null_rate`): each learner's paired differences get their own random signs.
- Variant: one sign vector per swap, shared by the five learners.
- Both use the registered generator seeds, swaps (2,000) and null resamples (1,000); the variant draws its one sign vector from the same generator.
- Computed for all 30 rates of C1's five reproduced measures and for all 248 CF checks (28 competitor checks, 220 chords). The chord null uses the fixed-weight mix, as registered.
- CF's registered rule "a rate above its bar is re-estimated once with 20,000 swaps" is applied to the variant in the same way.
- Monte Carlo standard error of each rate: sqrt(p(1 - p) / k), k = swaps (C1) or 2 x swaps (CF's mean of two tails; an approximation, the two tails share draws).
- Changed verdict: C1 becomes VOID if a gating rate exceeds its bar (0.019 for the 97.5 % readings, 0.0375 for the 95 % ones); a CF test whose null fails reads UNRESOLVED, which turns PASS into UNRESOLVED.
- Amendment 2, 2026-11-27 16:41 MST, written after the first CF run and before any of these nulls was computed. Under a variant, CF's test list can differ from the registered one: the chord pairs are chosen on the variant's delay intervals, and under C4 a chord's fixed weight comes from the variant's points, so its mix differs. The first run read a test with no stored null as passing (`tests_without_null`: 3 to 42 tests under C4, C3 and the Bonferroni level). `cf_nulls` (results `infer_cf_nulls.json`) gives every test of every CF variant the registered null: one sign per learner, 2,000 swaps, 1,000 resamples, the 97.5 % level, the bar 0.019 and the one re-estimate with 20,000 swaps. A test with a registered name and the same paired differences keeps its stored result. Any other test is computed on the variant's own paired differences, with the registered seed rule applied to the variant's test list (20261100 + 2i for the i-th competitor test, 20261200 + 2i for the i-th chord). The null's estimator stays the registered median, not the variant's. The variant's verdict is then read with these nulls; both verdicts are printed.
- Amendment 3, 2026-11-27 17:50 MST, repair round 1; no number is computed or changed by it. `read_cf` raises when a test has no null, unless it is called with `allow_missing`. Only the variant reads of `infer_cf.json` and the `verdict_without` reads of `infer_cf_nulls.json` use that flag. Each such reading in `infer_cf.json` carries `provisional` (the count and names of those tests) and is listed under `sensitivity.provisional_variants`; its verdict with every test's null is the one in `infer_cf_nulls.json`.
- Amendment 4, 2026-11-27 18:25 MST, repair round 2; no statistic is computed or changed by it, only which tests are named. A test has no null when its name has none, and also when it is a chord whose paired differences differ from those its null flipped: under C4 a chord keeps its registered name but its fixed weight comes from the variant's points. Amendments 2 and 3 used this rule for `infer_cf_nulls.json` but not for `read_cf`, so the counts `tests_without_null` of 3 (C4 mean) and 22 (C4 dom) given above were name-only counts. `read_cf` now compares each chord's paired differences with those of the registered chord, or with those its computed null flipped (`null_d`), raises on a mismatch, and with `allow_missing` names the chord under `provisional` (`chords_moved` counts them). `--part mark` re-reads the registered reading and every CF variant and requires the re-read block to equal the written one apart from these names and counts. The tests without a null of their own are then 116 under C4 mean (3 new names, 113 moved chords), 138 under C4 dom (22 and 116), 21 under C3 and 42 at the Bonferroni level (no moved chord in either): the tests `infer_cf_nulls.json` computed.
- Other studies: conf3, conf3b, rounds 1-2 and T1116 run no sign-flip null. S6's `null_check` runs only in a W cell and did not run (TRUCK = T); S6's resilience nulls and C1's `check_a` and `check_b` nulls flip one arm-level or single-arm series, so they are one sign per seed already. These are stated, not recomputed.

### C2. Mean-based side limits

"Events" limit (registered: median-based, passes if median(d) >= -5 % or median(P - O) <= 5 events per run, on `alks_full_moving`):
- C2a, the registered form with means: passes if -mean(P - O) / max(mean(O), 1e-9) x 100 >= -5 or mean(P - O) <= 5.
- C2b, Plan B's W-gate form: passes if the one-sided 95 % bootstrap upper bound of mean(P - O) is <= 0.10 events per run (`read6.TOL_FULL`; never registered for conf3 or rounds 1-2).
- Can the registered limit fail? It fails only if median(P - O) > 5. Since O >= 0, this needs median(P) > 5. An application (policy, opponent) is counted as "could fail" if median(P) > 5 on the stored counts, and "could not fail against any opponent" otherwise. Also printed: the share of seeds with a non-zero count per arm, and the largest count.
- Applied wherever the limit is applied: conf3 and conf3b (every policy against every counting opponent, p333 at 30 %, the single rule, copy), round 1 T2, round 2 T2, S6's report-only markers.

S2 collision gate (registered: median(cell) <= median(S) + 1 for `collisions` and for `contact_steps`, p333 arm):
- C2a: the same with means.
- C2b: the one-sided 95 % bootstrap upper bound of mean(cell - S) <= 0.02 collisions per run (`read6.TOL_COLL`; never registered for S2). For `contact_steps` only the mean difference and its bound are printed.
- Can it fail? It needs median(cell) >= median(S) + 2, so more than half of the cell's runs with at least 2 collisions when median(S) = 0. Printed: runs with any collision, the largest count, both medians.

Bootstrap for C2b: 20,000 resamples of seeds, the study's own index matrix.

### C3. Intervals that also resample the learners

- Two-way bootstrap: on each replicate, seeds are resampled as registered (the same index matrix) and the five learners are resampled with replacement (generator seeded with the study's bootstrap seed + 1,000,003).
  - Arm statistics (S6, round 1 T1, round 2 T1): the arm's per-seed value is the mean over the resampled learners. In rounds 1-2 the two arms' learners are resampled independently.
  - C1 and CF: the mean over the resampled learners of their medians.
- Verdict recomputed with the two-way interval for S6, C1, CF, round 1 T1 and round 2 T1.
- conf3, conf3b and the T2 readings are counts of single policies ("at least 4 of 5"); a single policy has no learner to resample. For them the arm-level effect (per-seed mean of the five) against each counting opponent is printed with a seed-only and a two-way interval, report-only, with no verdict.
- T1116's registered interval is already two-way. Its seed-only interval (learners fixed, the same scenario index matrix) is the variant.
- Printed per comparison: both intervals and the ratio of bootstrap standard errors.

### C4. Mean and difference of medians beside the median of paired differences

- Variant "mean": point = sign x mean(P - O) / max(median(O), 1e-9) x 100; bootstrap of the mean.
- Variant "dom": point = sign x (median(P) - median(O)) / max(median(O), 1e-9) x 100; on each replicate both medians are recomputed, the denominator stays fixed.
- C1, CF: the mean over learners of each learner's variant point.
- T1116: the same two forms on the pooled scenario x learner differences (mean), and median over scenarios and learners of P minus median of O (dom).
- Per-run floors follow the variant: median(O - P) >= 20 becomes mean(O - P) >= 20 or median(O) - median(P) >= 20.
- The events limit and the collision line stay as registered here (C2 varies them).
- Verdict recomputed with every median-of-paired-differences reading replaced (points, intervals, the counting filter), thresholds unchanged.
- Printed per deciding comparison: the three points, the gap to the registered point (variant minus registered), and whether the sign differs.

### C5. Monte Carlo and multiplicity

- Bootstrap seed: 10 other seeds, 20270101-20270110, each replacing the study's bootstrap seed everywhere it is used. Verdict recomputed per seed. Printed: the range of each deciding bound.
- Resample count: 5,000 and 80,000 beside the registered 20,000 (T1116: 2,500 and 40,000 beside 10,000), with the registered seed.
- Null resample count: the sign-flip nulls with 20,000 null resamples instead of 1,000 (2,000 swaps, the registered seeds), both flip modes, for C1's five measures and for a subset of CF's checks fixed by this rule: the 28 competitor checks, the 8 checks with the highest registered rate and the 16 with the highest one-sign-per-seed rate at 1,000 resamples (amended 2026-11-27 before any null variant was computed: the 28 competitor checks were added). The rest of CF's 248 is not recomputed at 20,000 (cost); this is stated in the results.
- Family-wise counts of uncorrected readings. For each family: the number of tests m, the per-test level, the union bound min(1, m x alpha) and the independence value 1 - (1 - alpha)^m for the interval condition alone, and the verdict with the level replaced by its Bonferroni value alpha / m.
  - CF KILL: any of 234 tests "MATCHED" (upper bound under 5 %), alpha = 1.25 % per tail.
  - S2 G2: any of 2 arms (and of 15 with the fallback rules), alpha = 2.5 % per tail.
  - S6 harm: 23 opponents x 2 measures, alpha = 2.5 % per tail.
  - S6 harm also gets an empirical family-wise rate of the interval condition: one sign per seed, shared by all 46 comparisons, 2,000 swaps, 2,000 null resamples (generator 20270201): the share of swaps in which at least one of the 46 upper 95 % bounds is under 0. The point condition (-2 %, -10 %) is not part of this rate.
- Not in scope (amendment 3, a statement only): the false rate of the registered seed bootstrap under a true null at n = 20 and 40 (register C5, first item; thread 3 measured 1.5-1.6 % at a nominal 1.25 % for n = 20, and about 1.3 % for n = 40). It is not computed here.

### D4. Counting filter

Registered (conf3, conf3b, round 1 T2, round 2 T2): an opponent counts if its median paired delay against p333 on the evaluation seeds is at most 2 % higher.
- D4a: no filter; every opponent of the cell's universe counts.
- D4b: the same filter decided on tuning seeds: conf3's `tune.jsonl` for the grid rules; the 3E-X pick against `ref` (p333) in `final_runs.jsonl` for 3ex1 and 3ex2. 3E-T (`3e`) has no tuning-seed rows in X1 or X2: D4b is computed twice, with `3e` counted and not counted.
- D4c (round 2 only): the filter decided on round 2's validation seeds (7,440,800-839), where every opponent has rows in both cells.
- Verdict recomputed with the counting set replaced; every other reading as registered. conf3's `delay_opponent`, `severe_ok` and `strongest` follow the new set, as in the registered code.
- S6's filter is report-only; its no-filter count is printed.

## 4. Tests

`tests/test_audit1_infer.py`:
- estimators on synthetic data with known answers (fast bootstrap median against the plain one; the three points on a skewed sample; the two-way interval equal to the seed-only one for identical learners and wider by a known amount for constant learner offsets; the flip modes on identical learners, where the null spread differs by sqrt(5); the events limit on rare counts; the counting-filter variants on planted rows; the family-wise bounds);
- the registered readers as oracles on synthetic input where they import;
- step-0 reproductions when the stored rows are present (skipped otherwise).

## 5. Verdict fields per study

| Study | Verdict fields |
|---|---|
| conf3 | X1 `tuned_won`, X2 `tuned_won` (with `tuned`), harm list empty or not |
| conf3b | X2 `tuned_won` (with `tuned`) |
| round 1 | T1 `better` and T2 `won` in X1 and X2 for v3w; band `shown` |
| round 2 | T2 `won` per arm and cell; T1 `t1_better` per finalist and cell; `closing` per cell; `follows.incumbent` |
| S2 | per cell `G1_pass`, `G2_pass`, `collisions_pass` |
| S6 | TRUCK `outcome`; study PASS or NULL |
| C1 | `decision.outcome` |
| CF | `decision.outcome`; `braking_shown` |
| T1116 | `verdict` of each training against each opponent (10) |

## 6. Wave 2 (batch infer2, 2026-11-27 22:21 MST), written before any wave-2 number was computed

Code: `analysis/audit1/infer2.py`. It imports this file's estimators from `infer.py` and no registered reader. Results: `analysis/audit1/results/infer2_<part>.json`. Status: report-only and post hoc, labelled "post hoc, audit 2026-11-26", as above. Before this section only stored readings were looked at: `vv_remote/vv_screen/v3.json`, `cf_remote/cf_screen/screen.json`, `baseline_v6/reading/reading.json`, `round2/val/validation.json`, the carry-over batch's `c4.json` and wave 1's result files. At most 2 worker processes (night limit); CPU is measured before every command longer than a minute.

### 6.1 Inputs (HANDOFFS.md 5)

`infer.py` reads `analysis/data/research/baseline_v3/opponents.json`, the tracked byte copy listed in `analysis/data/SHA256SUMS`, in place of the git-ignored copy under `docs/local`. No number can change: the two files are byte-equal.

### 6.2 `cell3` and the D9 fix (HANDOFFS.md 57)

- `cell3` stays the mirror of `decide3.read_cell` as registered at `07cb891`, the code that wrote `conf3/chain.log` and `conf3b/log.txt`, which step 0 compares. Its docstring says so.
- `cell3(..., rule="current")` follows today's `read_cell`: the copy rule counts whenever it meets the evaluation delay filter, form or not; the adaptation share is given when its interval excludes 0 on either side.
- Under a D4 variant the copy rule meets the variant's filter (none: it counts; tuning seeds: its tuning-seed row in `tune_copy.jsonl`), as the forms do. The field `copy_counts` stays the registered one (the evaluation filter).
- `infer2.py d9` reads conf3 (X1, X2) and conf3b (X2) under both rules, for the registered reading and for every wave-1 variant of these studies (C2a, C2b, C4 mean, C4 dom, D4 none, D4 tune, the ten C5 seeds and the two C5 resample counts). Printed per variant and cell: `tuned_won`, `counts`, `copy_counts`, `share_closed` under both rules, and the verdict fields of §5 that differ between the rules.

### 6.3 D4 at round 2's validation stage (HANDOFFS.md 52)

- Registered (`validate2`'s decide step, reproduced by `validation2` in wave 1): on 7,440,800-839 the count of learners that pass the tuned reading against the counting set is the finalists' first ranking key. The counting filter there is decided on these same seeds.
- Variants: D4a, no filter; D4b, the filter on the tuning seeds with 3E-T not counted, and with 3E-T counted (3E-T has no tuning-seed row), with the tuning-seed facts of wave 1 (`val_ctx`). Every other reading of the stage stays as registered.
- Printed per variant: each candidate's count, `advances`, score, and the finalists in their order. Verdict field: `finalists` (set and order).
- Then the test reading with the variant's finalists and the same filter at the test stage ("D4 both stages"), with the verdict fields of §5 for round 2. Where the finalists are unchanged this equals wave 1's test-stage D4 variant, and the stage changes nothing.

### 6.4 C1 for the lane-length study (HANDOFFS.md 29)

- Rows: `vv_remote/vv_screen/s6_rows.jsonl`, cells L300 and L600, seeds 7,492,000-479 from `jobs.json` less `drops.json` (empty), arms: the five learners, lr400_16_1, grid_lr400_13_1, p333, nc. Values as `read_vv.derive` (`ttc_net`, `vv_ttc3_main`, `vv_m_time`, `end_stop`, `end_stop2`); a None stops the reading.
- Step 0: the deciding readings of `v3.json` are recomputed: V3a replication (L300 `ttc_net`) and main lane (L300 `vv_ttc3_main`), V3b holds (L600 `ttc_net`, 97.5 %) and worse (L600 `ttc_net`, 98.75 %), V2 (`vv_m_time` edge minus `ttc_net` edge, 95 %), the change (L600 edge minus L300 edge, 95 %), the cut (VV-D12), the five stored null rates and every `reading`/`outcome`/`shown`/`worse`/`depends`/`removed` field. Pass rule: as §2 (1e-9 relative, verdict fields equal). The study gets no sensitivity number if it fails.
- Variant: one sign vector per swap, shared by the five learners. Everything else as registered: the seeds (20261300, 20261320, 20261340, 20261360, + 2 per rule), 2,000 swaps and 1,000 resamples at 97.5 % with the bar 1.9 % and the one re-estimate with 20,000 swaps (seed + 7,919) above it; the WORSE null with 20,000 swaps, 4,000 resamples, 98.75 % and the bar 0.94 %, no re-estimate. A null is computed where the registered rule computes one (a bound clears). The registered null is recomputed beside it (step 0).
- Monte Carlo SE of a rate: sqrt(p(1 - p) / (2 x swaps)), an approximation (the two tails share draws).
- Verdict fields: V3a replication `reading`, V3a main lane `reading`, V3b `reading`.
- The earlier confirmation (CF, all 248 checks) and C1's five gating rates were computed in wave 1 (`infer_cf.json` `C1_null`, `infer_cf_nulls.json`, `infer_c1.json`); they are cited, not recomputed.

### 6.5 C3 for the lane-length study (HANDOFFS.md 30)

- Two-way bootstrap as §3 C3: seeds as registered (the index matrix of rng 20261108, 20,000 draws) and the five learners drawn with replacement (generator 20261108 + 1,000,003). One learner draw serves every reading, so a difference (V2, the change) uses the same draw on both sides. For the cut, the policy's per-seed series is the mean of the drawn learners on each replicate.
- The verdict fields of 6.4 plus V2 `outcome`, the change's `depends` and the cut's `removed` are recomputed with the two-way intervals; nulls stay the registered ones. A bound that clears only under the two-way interval would need a null; it is printed as such and not read.
- Printed: both intervals and the SE ratio, beside the numbers printed in paper 2 (index.qmd:93-95) and thesis ch08 (lines 195-225).
- The earlier confirmation (CF): wave 1 (`infer_cf.json` `C3_intervals`, variant "C3 two-way"); cited.

### 6.6 C4 for the benchmark, with intervals (HANDOFFS.md 31)

- Rows and pairs: wave 1's `load_t1116` (nominal 7,526,000-499); LP-F (V0) and LP-R (M5) against LA (lr400_16_1), ZR1 (3ex1), ZR2 (3ex2), the PRS (MPC-F2) and no control; the six measures of §4.1.
- Forms, as `c4.py` of the carry-over batch, sign so that positive = the training better, in % of the opponent's median unless said: `read16` (median over the 2,500 scenario-learner pairs of the paired difference; registered); `mean_of_5` (median over scenarios of the learner mean minus the opponent); `learner_medians` (each learner's median paired difference, then the mean over the learners); `mean` (mean paired difference in % of the opponent's mean); `dom_pooled` (median of the 2,500 learner runs minus the opponent's median); `dom_mean_of_5` (median over scenarios of the learner mean, minus the opponent's median).
- Interval: read16's bootstrap. One generator (20261119), 10,000 draws of the 500 scenarios and of the 5 learners together, the same draws for every form, 99 % two-sided, denominator fixed at its full-sample value. On a draw the learner mean and `learner_medians` use the drawn learners.
- Count measures that read16 reads on totals (opponent median under 20 per run) stay on totals in every form, as registered.
- Report-only: seeds-only intervals (learners fixed) for close-following and delay in each form, the resampling of the earlier studies.
- Step 0: the `read16` form's point and interval equal `reading.json` at 1e-9 relative, and the six forms' points equal the carry-over batch's `c4.json` at 1e-9.
- Verdict per form: §4.1 (`decide16`) with the form's effects and intervals; collisions as registered. Verdict fields: each training against each opponent (10).

### 6.7 Tests

`tests/test_audit1_infer2.py`: the path of 6.1 (no non-docstring string naming `docs/local` in `infer.py`, `infer2.py` or `tests/test_audit1_infer.py`); `cell3` against `read_cell` at `07cb891` and today's, on planted rows where the two differ; `validation2` with a variant counting set on planted rows; the six forms and their draws against plain numpy on synthetic arrays; the two-way cut and edge draws for identical learners equal to the seed-only ones; the vv step 0 and the result files when the stored rows are present.
