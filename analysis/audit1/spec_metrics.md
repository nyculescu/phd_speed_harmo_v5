# Audit 1, metrics: specification of the post hoc reanalysis (B1, B2, B4, thread 1 Moderate 3)

Post hoc, audit 2026-11-26, report-only. Written 2026-11-27 before any number below was computed. Code: `analysis/audit1/metrics.py`. Outputs: `analysis/audit1/results/metrics_*.json`. Reading: `docs/local/audits/v5b2_2026-11-26/resolution/audit1_metrics.md`.

No stored verdict is changed by anything here. Every original reading is recomputed from the stored field first and must equal the stored output; the new reading is then given beside it.

## 0. What was seen before this text was written

Only what was needed to know the data's format:
- the audit register and threads 1 and 3 (with thread 3's numbers for B1);
- the code of `measures.py`, `evaluate.py`, `read6.py`, `read_c1.py`, `read_cf.py`, `decide3.py`, `conf3/common.py`, and T1116's `read16.py` and `read8.py`;
- one side file of S6, C1 and CF (array names, shapes, dtype; in the S6 file 2,663 peaks equal to -4.5 and 160 below it), and the key list of one row of S6, confirmatory 3 and T1116;
- the stored headline outputs: C1 `screen.json` (decision and the six readings), CF `screen.json` (competitors, `braking`, `braking_shown` = false), T1116 `reading.md` and `BASELINE.md`, and the times of the 38 traced T1116 collisions (earliest 532 s).

No stand-in value, rate or class-reference delay had been computed.

## 1. Data

| Study | Rows | Side files | Seeds | Original reader |
|---|---|---|---|---|
| Plan B S6 | `planb_s56_remote/s6/s6_rows.jsonl` (13,920) | `planb_s56_remote/jobs/st_rebuilt` (the folder read6 v2.3 read) | 7,480,400-639, cells S and TRUCK | `read6.py` |
| C1 screen | `c1_remote/c1_pilot/s6_rows.jsonl` (480) + `c1_remote/c1_screen/s6_rows.jsonl` (7,200) | the two `st` folders | 7,490,000-959, cell E30 | `read_c1.py screen` |
| C1 checks | `c1_remote/c1_checks/s6_rows.jsonl` (600) | its `st` | as stored | `read_c1.py checks` (a) |
| CF screen | `cf_remote/cf_screen/s6_rows.jsonl` (14,880) | its `st` | 7,489,160-639, cell E30 | `read_cf.py screen` |
| Confirmatory 3 | `conf3/eval_primary.jsonl`, `eval_map.jsonl`, `eval_map_x.jsonl` | none | 7,440,200-219 | `decide3.py` |
| T1116 benchmark | `baseline_v6/eval_all/b_*.jsonl` (52,500) | none | 7,526,000-499 | `read16.py` at 92a3909 |
| Plant score | `plant_v1/sweep/stage_*.jsonl` | none | 7,419,610-639 | `evaluate.score` |

All paths are under `/home/catalin/work/phd/v5b1_runs/` and are read only. No simulation is run and no new seed is used. The bootstrap generators are the readers' own.

A side file stores, per braking event (a run of steps with a <= -3.0), the class, the peak, the duration, the time and the position, as float32.

**Binding, per row with a side file; a failure stops the run.**
- the number of events per class in the side file equals the row's `m_events_<class>`;
- per class, `beyond45 <= sum(m_peak_<class>[3:]) <= reach45` (definitions in §2);
- per class, the durations add up to `m_event_s_<class>` within 1e-3 relative.

**Coverage.** For every row file of the studies read at HEAD (confirmatory 3 and 3b, rounds 1 and 2, the round 2 measurement pack, Plan B S5 and S6, C1, CF, V505, merge V&V, T1116, the plant sweep): the number of rows, how many carry `b45_step`, how many carry the pack (`m_peak_car`), and how many have a side file with the `brk` array. Rows without it need a new simulation for an event recount.

## 2. B1: the 4.5 m/s² threshold on the service-braking cap

### 2.1 Reproduction of thread 3 (before any new class is used)

On the S6 TRUCK cell, arms `nc`, `p333`, `w0u250`, `3E-C_TRUCK`, for cars and ALKS:
- share at the cap = events with float32 peak equal to -4.5 over events with float32 peak <= -4.5;
- counted share = (`sum(m_peak[3:])` - events with float32 peak < -4.5) / events with float32 peak equal to -4.5.

Thread 3 does not name its 25 seeds. Reported: the first 25 seeds (7,480,400-424) and all 240. The finding counts as reproduced if, on either set, the no-control shares at the cap are within 1 point of 99.7 % (cars) and 92.7 % (ALKS) and the counted shares order the arms as thread 3's table does, with no control highest.

### 2.2 The two rounding-proof classes

CAP = 4.5 m/s² (cars and ALKS; trucks have 4.0, so for a truck the 4.5 level is already past its cap). TOL = 0.01 m/s².

- **reaches the cap (`reach45`)**: peak <= -(CAP - TOL) = -4.49;
- **beyond the cap (`beyond45`)**: peak < -(CAP + TOL) = -4.51;
- **at the cap**: `reach45` and not `beyond45`.

Peaks are compared as float64. Why 0.01:
- a cap-level step is -4.5 within about 1e-14 in SUMO's arithmetic, and float32 storage moves a value by at most 2.4e-7, so 0.01 contains every cap-level value with a wide margin;
- the T1116 benchmark's own fields use the same two limits (`b449`: a <= -4.49, `b451`: a < -4.51), so the two evidence bases share one definition.

The stored `events_ge45` must lie between the two classes (binding). Its position between them is the counted share of §2.1 with these classes.

**Tolerance check.** The classes are recomputed with TOL = 1e-6, 1e-3 and 0.05. Reported per study: the events that change class between tolerances. A reading is called tolerance-proof if its label is the same at all four.

**Truck cap.** The share of truck events whose float32 peak equals -4.0 is reported, as a check of the 4.0 cap.

### 2.3 Stand-ins for the stored fields

| Stored field | What it is | Rounding-proof stand-ins |
|---|---|---|
| `events_ge45` | events with float64 peak <= -4.5 | `ev_reach45`, `ev_beyond45`: event counts by class |
| `b45_step`, `alks_b45_step` | seconds of steps with a <= -4.5 | `s_reach45`, `s_beyond45`: seconds at a <= -3.0 inside events of each class; `t_lt40`: 0.1 s x steps with a < -4.0, cars and ALKS (acceleration histogram bins 0-11); `t_lt50`: 0.1 s x steps with a < -5.0, all classes (bins 0-9) |
| `b45_merge2` (C1 checks) | `b45_step` on roads 4a and ramp 2 | `ev_reach45` and `ev_beyond45` of events whose peak place is on 4a or ramp 2 |
| `b45_net`, `brake45` | 1-Hz counts of a <= -4.5 (network; merge area) | none in rows without `b449`/`b451`; in T1116 rows `b449` and `b451` |

No stand-in is the stored quantity: a step-level time at or beyond the cap cannot be rebuilt from events or from 0.5-wide histogram bins (the bin edge at -4.5 has the same rounding problem). `t_lt40` and `t_lt50` are rounding-proof bounds: no service cap of the classes they include lies on their edge (trucks are left out of `t_lt40` because their cap is 4.0). Binding: `t_lt50 <= b45_step <= 0.1 x steps with a < -4.0 over all classes`.

### 2.4 Readings recomputed

Each uses the original reader's functions, imported unchanged, with its seeds, resample count and generator. The stored field is read first and must reproduce the stored output within 1e-9.

| Reading | Stored field | Statistic and label rule |
|---|---|---|
| C1 `cost` | `b45_step` against 3E-C_TRUCK | `read_c1.reading`; `r_cost`: present, absent, undecided |
| C1 `ev45` | `events_ge45` against 3E-C_TRUCK | `read_c1.reading`; veto if `hi95 < 0` |
| C1 checks (a) | `b45_merge2` tests | `read_c1.check_a`, with the field replaced; label and each test's `sensitive` |
| CF `braking`, `braking_shown` | `b45_step` against each competitor | `read_cf.edge`; shown if every competitor has `lo > 0` and its null passes |
| CF `ev45` per rule | `events_ge45` | `read_cf.edge`; sign and whether the interval excludes 0 |
| S6 report map | `b45_step` and `events_ge45`, v3w against 23 opponents and no control, cell TRUCK | `read6.Stat.eff` with the 95 % and the m = 2 interval; label = sign if the 95 % interval excludes 0, else "unclear" |

CF's null (`read_cf.null_check`) is recomputed for a stand-in only if every competitor has `lo > 0` on it, because otherwise `braking_shown` is false whatever the null gives.

A stored reading **changes** if its label on `reach45` or on `beyond45` (or their time stand-ins) differs from its label on the stored field. The size of the move in points is given in any case.

### 2.5 Rows without side files

- **Confirmatory 3 (`decide3`'s table, medians of `b45_step` and `alks_b45_step`), rounds 1 and 2, the plant sweep:** the rows carry neither events nor `b449`/`b451`. The table cannot be recomputed; the run counts for a recount are given from the coverage.
- **Plant score:** it is recomputed from the stored sweep rows with and without its `hard` part (`b45_net`), with `evaluate.score`'s formula, to show whether the affected part decided any stage's ranking. This does not repair the count.

### 2.6 T1116 benchmark

From `read16.py` (reader commit 92a3909, unchanged up to the tag) and `read8.py`:
- **deciding (§4.1):** delay (`all_delay`), TTC < 3 s (`ttc_net`), served (`passed`), braking harder than the limit (`b451`, 1 Hz), squared acceleration (`a2/vs`), jerk (`jerk/vs`), and the collision totals;
- **reported beside, deciding nothing:** T1108's rule (adds delay worst 5 %, TTC < 2 s, braking >= 3, braking at the limit or harder `b449`, fuel per km), and the medians of `b45_net` ("as T1107 counted") and the ALKS step fields.

The rows have no pack and no side files. Checks, on the nominal 500 scenarios first:
1. `effect()` of `read16.py` is re-implemented and must reproduce every stored nominal `e`, `lo`, `hi` of `reading.json` within 1e-9 (same generator, same order of draws).
2. B1: the deciding braking measure is already `beyond45` at 1 Hz. Reported by arm: the counted share at 1 Hz, (`b45` - `b451`) / (`b449` - `b451`), and at step resolution for ALKS, (`alks_b45_step` - `alks_b451_step`) / (`alks_b449_step` - `alks_b451_step`); and the effect on `b449`, `b45_net` and `b451` side by side for every nominal pair.
3. B2 and B4 as in §3 and §4.

## 3. B2: rates beside counts

Exposure, from stored fields:
- vehicle-seconds in the network: `vs` (1-Hz samples after the warm-up);
- vehicle-kilometres: `dist` / 1000 (1-Hz metres); for 10-Hz braking quantities in rows with the pack, `sum(m_dist_m_<class>)` / 1000 and 0.1 x `sum(m_n_<class>)`;
- for C1's `ttc_away`, the exposure on the same roads (1, 2, 3, 4, 5) from `m_road_vs` and `m_road_dist`.

Rates: per 1,000 vehicle-km = count / (km / 1000); per 1,000 vehicle-seconds = 1000 x count / vehicle-seconds. A zero or missing exposure raises.

Also reported by arm: vehicle-seconds waiting to be inserted, `N - vs`, as a share of `N`. This is the exposure that cannot produce a sample.

Comparisons recomputed on both rates, with each reader's own statistic, beside the count-based one:
- S6 TRUCK: close-following of v3w against every opponent (W's `cf` line, `lo > 0`) and the events and time stand-ins of §2;
- C1: `edge` (`ttc_net`), `else` (`ttc_away`), `cost`, `ev45`;
- CF: `E` (`ttc_net`) and `brake` against every competitor;
- T1116 nominal: the TTC < 3 s line (effect >= 5 % and lower end > 0) and the braking line (lower end > -5 %) of every pair.

A reading **changes** if the label under its original rule differs on either rate. Nulls are not recomputed for rates; a label that needs a null is given on the interval alone and flagged.

## 4. B4: smaller measurement items

### 4.1 Class-specific delay reference

Stored: `all_delay = N - dist_step / 27.78`. Class-specific: `N - sum_c D_c x h_c`, with `D_c = m_dist_m_c` (binding: the three add up to `dist_step` within 1e-9 relative) and `h_c` the class mean of 1 / desired speed:
- ALKS: 1 / 27.78 (speed factor 1);
- human cars: mean of 1 / (sf x 27.78), sf normal (0.98, 0.12) truncated to [0.56, 1.40];
- trucks: mean of 1 / min(sf x 27.78, 25), sf normal (0.878, 0.055) truncated to [0.60, 1.20].

The means are computed by numerical integration of the truncated normal density. A second variant, "cap only", uses 25 m/s for trucks and 27.78 m/s for cars and ALKS.

Limits, stated with every number:
- the class mean stands for each vehicle's own value, which is exact only if distance and speed factor are independent within a class;
- a seed's vehicles differ from the class mean;
- the classes of queued vehicles are not stored, so no per-class delay is given;
- T1116 rows have no class distances. There the class shares of distance are set to the fleet shares (trucks 7.5 %, ALKS the row's `share`, human cars the rest). This assumption is checked on S6 rows by comparing the stored class shares of distance with the fleet shares.

Reported: the ratio of the class-specific to the stored delay by arm, and the delay reading of each study on both references: S6 `delay` against every opponent, C1 `delay` against p333 with `r_delay`'s label, CF `D` against every rule (competitor if `lo <= 1`), T1116 delay line.

### 4.2 1-Hz against 10-Hz braking, and sampling phase

Per arm, pooled over seeds and as the median per run:
- `brake_net` / `b3_step` (1-Hz count of a <= -3.0 over 10-Hz seconds); the miss share is 1 minus this;
- `b45_net` / `b45_step`;
- T1116: `alks_b451` / `alks_b451_step` and `alks_b449` / `alks_b449_step`, the deciding braking measure's class at both rates for ALKS;
- `ttc_half` / `ttc_net`.

The difference of each arm's ratio from no control's is the differential error.

### 4.3 Warm-up collisions

Rows store a count with no times, so the warm-up cannot be removed from S6, C1, CF or confirmatory 3 rows. Reported: collision totals by arm. For T1116 the stored trace of all 38 counted collisions has times; reported: how many are before 300 s.

### 4.4 Censoring of per-vehicle delay

Per arm: `finished_pct` (median and minimum), and the paired difference of `finished_pct` against the comparison's opponent. Beside it, the stored per-vehicle `delay` effect and the `all_delay` effect for the same pairs. The uncensored per-vehicle delay needs a new simulation.

### 4.5 Not quantified from stored fields

Merged braking events (the side files hold no vehicle id), 10-Hz close-following, the uncensored per-vehicle delay, jerk per second of exposure. Each is listed under "Needs a simulation" with a run count.

## 5. Thread 1 Moderate 3: ALKS braking as a model property

Descriptive, from the S6 TRUCK no-control rows (no command of any kind acts there):
- events reaching the cap per 1,000 vehicle-km, ALKS against human cars;
- the share of ALKS at-the-cap events whose duration is a multiple of 0.5 s (the ALKS action step), against the same share for human cars.

The finding itself cannot be removed from stored rows; the report names where it is disclosed or drafts the sentence.

## 6. Conventions

- Statistics, generators and resample counts are each original reader's. Nothing is corrected for multiplicity: every number here is report-only.
- Every JSON output carries `"label": "post hoc, audit 2026-11-26, report-only"`, the input paths and the tolerance.
- A departure from this text is listed in the report under "Deviations from the spec", with the reason.

## 7. Addendum after the first numbers (2026-11-27, post-data)

Written after §2.1's reproduction and §2.2's tolerance table had run, and before any reading of §2.4, §3 or §4. The text above is unchanged.

**What the tolerance table showed.** In rows with a lowered speed limit (C1 and CF, cell E30), `beyond45` loses more than half its ALKS events between TOL = 0.01 and 0.05. The events sit on one value, -4.51 m/s² (as float32, -4.5100002).

**Cause, from the SUMO 1.27.1 source.** A vehicle that must slow for a lower limit on a lane ahead is held to its comfortable minimum speed minus `NUMERICAL_EPS` (`MSVehicle.cpp:3078`; `NUMERICAL_EPS` = 0.001 m/s, `config.h.cmake:236`). At a 0.1-s step this is a deceleration of 4.5 + 0.01 = 4.51 m/s². It is service braking, not braking beyond the cap.

**Consequences.**
- §2.2's sentence "0.01 contains every cap-level value" is wrong for rows with a lowered limit. There a second mass point lies exactly on the upper limit -4.51.
- The T1116 benchmark's `b451` (`a < -4.51`) has its limit on that point, so rounding decides there as it does for `a <= -4.5` on the cap.
- From float32 side files every such event reads as `beyond45` at TOL = 0.01 (float32(-4.51) is below -4.51). The class is deterministic here but holds service braking.

**What is added.** Nothing above is dropped; TOL = 0.01 stays the first reading, as written.
1. TOL = 0.05 (already one of §2.2's four tolerances) is named the wide class. It clears both mass points. Every braking reading is given at 0.01 and at 0.05, and the two are compared.
2. Counted per study: events with float32 peak equal to -4.51.
3. The share of cap-level steps a threshold counts, by speed band, from the step arithmetic alone (`cap_step`): `a <= -4.5` on the cap step and `a < -4.51` on the limit step. This reproduces arithmetic, not SUMO's full braking path.
4. T1116 has no peaks. Three checks from its rows and its stored reading:
   - the braking line of every nominal pair in the stored regimes "no slowdown" (no lane limit changes there, so no step at -4.51 can occur) and "with a slowdown";
   - medians and means of `b451`, `b449`, `b45_net` by arm in the two regimes;
   - the effect on braking harder than 7 m/s² (`b7_step` at step resolution, `b7_net` once per second), a limit no cap lies on.
5. The same defect at the emergency cap: an event peaking at -9.0 falls in peak bin 7 or 8 by rounding, and `alks_past` (read6's report-only "ALKS past the limit", bins 4-7) counts it or not. Reported: events at -9.0 per class, and the S6 report-map entry with all of them left out and with all of them counted. Binding: the stored `alks_past` lies between the two.

## 8. Addendum for the repair round (2026-11-27, before its numbers)

Written after an independent check found two readings missing, and before any number of this section was computed. §0-§7 are unchanged.

### 8.0 What was seen before this text

- The code of `ev2.py`, `read_m2.py` and `read_vv.py` (HEAD and the work tree), `decide3.py`'s `TABLE` and `row_of`, and `conf3/common.py`'s `load` and `med`.
- `v505_remote/status.txt` (EV gate VOID, then DONE) and the list of `v505_remote` folders (no `ev_tune*`, `ev_eval*` or `ev_va*`).
- The stored M2 pick (`m2_pick/pick.json`): every level is not safe and the pick is VOID; `brake_fail` is empty at levels 2, 3, 5 and holds both keys at level 10; the stored `brake_null` (per level 0.069).
- The stored merge V&V `printed_300` and `printed_600` entries of `b45_step` against the four arms (`v3.json`).
- `decide3_table.csv`: its `jerk_step` and `N` columns for the 36 arms.
- One row each of `m2_pick` and `vv_screen` (key list, `pert_log`).

### 8.1 V505

- **EV part 2 (`ev2.py read`, line 236, `b45_step` in GAIN's side constraint):** it runs only after the EV gate passes. The gate is VOID, so if no EV part-2 rows exist, there is no stored reading to recompute. Checked by listing the folders and reading `gate.json`.
- **M2 pick (`read_m2.pick_one`, line 153):** rows `v505_remote/m2_pick/s6_rows.jsonl` (600), side files beside them, seeds 7,488,020-079 minus `drops.json`. First, `read_m2.pick` on the stored fields must reproduce `pick.json`: for every level and arm `brake_ratio`, `brake_fail`, `safe`, `cut`, `cut_lb95`, `full_ub`, `coll_excess`, `stuck_rows` and `drain_excess`, and the pick `a` and `kind`, within 1e-9. Then `b45_step` and `alks_b45_step` are replaced by each stand-in pair, all vehicles and ALKS: events reaching the cap, events beyond (0.01 and 0.05), seconds reaching, seconds beyond (0.01 and 0.05), `t_lt40` (cars and ALKS for all vehicles; ALKS alone), `t_lt50` (all classes; ALKS alone). Reported per level and arm: the ratio and its interval, `brake_fail` and `safe`, and the pick. A stored label changes if `brake_fail`, `safe` or the pick differs.
- **The braking null (`read_m2.brake_null`, lines 196-204):** on the S6 cell S rows of p333, 3E-D_TRUCK, lr1000_16_2 and os0_10_10 (my S6 extraction). First the stored fields must reproduce the stored `per_key` and `per_level` exactly; then the same stand-in pairs. The bound's false-fail rate is reported per key and per level.
- **Rates:** the M2 ratio is also read on `b45_step` per 1,000 vehicle-km and per 1,000 vehicle-seconds at step resolution (all vehicles: the pack's class sums; ALKS: the ALKS distance and steps). No null is recomputed for a rate.

### 8.2 Merge V&V

`read_vv.printed` prints `b45_step` against lr400_16_1, grid_lr400_13_1, p333 and no control at both lane lengths (95 % interval, `read_vv.edge`). Rows `vv_remote/vv_screen/s6_rows.jsonl` (8,640), side files beside them, seeds 7,492,000-479 minus `drops.json`, index matrix `default_rng(20261108)`, B = 20,000, as `read_vv.v3`. The stored field must reproduce each stored entry (`pt`, `lo`, `hi`, `lo95`, `hi95`, `se`) within 1e-9. Then the same entry on the stand-ins of §8.1 (all vehicles) and on the two rates. Label: the sign if the 95 % interval excludes 0, else unclear; a label changes if it differs from the stored field's. No V&V verdict reads `b45_step`.

### 8.3 Jerk per second of exposure

Which readings use jerk is found by a search of the readers at HEAD. For those found:
- **decide3's table** prints the median `jerk_step` per arm (cells X1 and X2 at 5,300 veh/h). The stored medians must be reproduced to the table's rounding (0.1). Beside them, per arm: the median of `jerk_step / vs` (mean absolute change of acceleration per step over vehicle-seconds; in m/s³ when the vehicle-steps are 10 x `vs`) and of `jerk / vs` (once per second). Reported per cell: the order of the arms on each, and the arm pairs whose order differs from the stored column.
- **T1116** reads `jerk / vs` already (§2.6); nothing to add.
- **S6, C1, CF** (no reader uses jerk there): per arm, the medians of `jerk_step / vs`, `jerk_step / (0.1 x sum m_n_c)` and `jerk / vs`, and the median of `vs / (0.1 x sum m_n_c)` as a check that the two exposures cover the same window.

A zero or missing exposure raises.

## 9. Addendum for the second repair round (2026-11-27, before its numbers)

Written after a second independent check, and before any number of §9.2 was computed. §0-§8 are unchanged.

### 9.0 What was seen before this text

- The check's result: CF's per-rule `ev45` and `brake` labels (§2.4) were computed in `metrics_cf.json` but not reported, and it gave their counts of changed labels; a list of printed outputs on rows with side files that the report did not name.
- `docs/local/research/results/cf/verification.md`, lines 20-45.
- The code of `read_cf.screen`, `printed`, `edge`; `read_c1.derive`, `printed`, `check_b`; `read6.report_map` and `report_only_map`, and how read6 builds cell S's map.
- Key lists of the stored outputs: CF `printed` and `arm_medians` (one entry each), C1 `printed` (`cost` and one `groups_mean` block), C1 checks (b) `printed` (two `b45_step` pairs), read6 v2.3's `S` block. For cell TRUCK, read6's `map` entry of `b45_step` equals `map_report_only`'s for all 23 opponents.

No class value of any entry in §9.2 had been computed.

### 9.1 Readings already computed, now reported

- CF `ev45` per rule (§2.4) and the `b45_step` reading per rule (`brake`): the labels of all 26 rules on the stored field and on every stand-in, and which change.
- `verification.md:32` also says "only 3ex1 stays shown after a Bonferroni correction over 26". It is recomputed with `read_cf.edge` at the percentiles (2.5 / 26, 100 - 2.5 / 26) on the reader's own resamples. On `events_ge45` it must give "worse" for 3ex1 alone; if it does not, the class reading is not given and the mismatch is reported.

### 9.2 Printed outputs on rows with side files

Each is first reproduced from the stored field with the reader's own code (within 1e-9), then read on the stand-ins of §2.3 and the wide class (§7). None decides anything. Label: the sign if the printed interval excludes 0, else unclear.

| Output | Reader | On the stand-ins |
|---|---|---|
| CF `printed`: pooled `b45_step` effect per rule (98.75 % interval) and the four-against-one effects (95 %) | `read_cf.printed`, with the `b45_step` array replaced | labels, and which rules and learners change |
| CF `arm_medians` of `b45_step` and `events_ge45` | as `read_cf.screen` computes them | the median per arm (v3w: per-seed mean of the five learners); v3w's rank among the 27 arms, 1 = least braking |
| C1 `printed` for `cost` (`b45_step`) and `ev45` (`events_ge45`): pooled effect, each learner's median, four against one | `read_c1.printed`, with `MEASURES` restricted to these two | labels, and which change |
| C1 `groups_mean` `g_b45` (`b45_step` by road group) and `g_ge45` (events at or beyond 4.5 by group) | `read_c1.printed` | per group, events reaching and beyond, and their seconds, by the event's peak road (the side file's `brk_road`, grouped as `read_c1.GROUP`). Binding, per row and group: `beyond45 <= g_ge45 <= reach45`. Reported per group: whether the learners' mean (over the five learners) is below that of 3E-C_TRUCK, p333 and no control; which change |
| C1 `side_means` `alks_b45_step` | `read_c1.printed` | the ALKS stand-ins; the same comparison |
| C1 checks (b) `printed` `b45_step`: medians at 50 % and at 30 % or 70 % ALKS, for nc and p333 | `read_c1.check_b`'s line, re-run on the medians only | the two medians, and whether the change from 50 % has the stored sign |
| read6 cell S: `map` and `map_report_only`, `b45_step` and `events_ge45` | as §2.4's S6 entry | as §2.4 |

Named, not recomputable from stored side files: `measure2.py:205` (round 2 measurement pack, no event array); `read_c1.py:89-93` and `c1.py:46` (row identity checks, no reading); `read6_regress.py:15` (compares two read6 outputs).

### 9.3 Absent and None values

A stored value read by this module must be present and not None. A counter that `evaluate.run_one` writes on its first hit only (`b3_step`, `b45_step`, `b7_step`, `alks_b3_step`, `alks_b45_step`, `alks_b7_step`, `alks_full_events`, and in T1116 rows `alks_b449_step`, `alks_b451_step`) reads 0 when absent. A key a study never carries is left out of its records, and any reading that needs it stops with the row named. Every result file is written again, and its values must equal those of the first repair round.

## 10. Wave-2 addendum (2026-11-27, before its numbers): HANDOFFS.md rows 32, 33 and 34

Written for batch `metrics2` of wave 2, before any number of this section was computed. §0-§9 are unchanged. Code: `analysis/audit1/metrics2.py`, which imports `metrics.py` unchanged. Outputs: `analysis/audit1/results/metrics2_*.json`. Compact records: `/home/catalin/work/phd/v5b1_runs/audit_v5b2_2026-11-26/scratch/metrics2/`.

### 10.0 What was seen before this text

- `carry_over.md` and the printed outputs of its scratch scripts: `where16.json`, `where16b.out` (points of the learned trainings by stored road group with the opponents' medians, and standing at the two lane ends), `b2.out` (points as rates per sampled vehicle-second), the B1 and C4 rows.
- `metrics_t1116.json`: the count and rate points and intervals of `ttc_net`, `ttc_net_km`, `ttc_net_vs`, `b451`, `b451_km`, `b451_vs` for the 14 pairs.
- `audit1_infer.md`'s C2 table (applications and fails per study), not its per-application rows.
- The text lines `app_a_plant_record.qmd:132`, `:145`, `:248`, `:305`, `:393`, `app_b_studies.qmd:117`, paper 2 `index.qmd:80`, `ch03_method.qmd:200`, `ch08_disturbed_plants.qmd:423`; V612 in `docs/local/decisions.md`; `t1107/explore_m3/typical.py` and `extract.py`; the docstring and statistic of `analysis/t1107/read.py` on `t1116/core`; the key list of one T1107 row (no `b449`, `b451` or event peaks).
- `evaluate.py` at the tag 6df3256, `conflicts()`: the road groups and follower speed bands of the close-following count; `network.py`'s r2m3 edges.
- The stored C1 checks (a) tests (`c1_remote/c1_checks/checks.json`) and `read_c1.check_a`.
- The key list of one T1116 row.

No interval by road group or speed band, no wide-class C1 check, no rate per vehicle-hour or of `ttc2`, `brake_net`, `b449`, `b45_net` or `b7_net`, and no form gap at 4.49 or 4.51 had been computed.

### 10.1 A1: close-following by stored road group and follower speed (HANDOFFS 32)

**Data.** T1116 nominal rows only, 7,500 (500 scenarios x 15 arms), from `baseline_v6/eval_all/b_*.jsonl`. Fields `ttc3_r_<g>` and `ttc3_s_<b>`, which `evaluate.py`'s per-run defaultdict writes on their first hit, so an absent one reads 0; `ttc3`; `ttc_net`.

**Groups** (`conflicts()` at 6df3256, by the follower's road):
- `4a`: the downstream acceleration section (merge 2), which holds the lane end of `4a_0`;
- `3`: the section between the merges, which holds no acceleration-lane end;
- `ramp2`: ramp 2 (`r2`, `rj2`);
- `rest`: roads 1, 2, 3a, 4 and 5 and ramp 1 (`r`, `rj`). It holds the upstream acceleration section 3a (merge 1) and the lane end of `3a_0`.
- Combined: `4a+ramp2` (merge 2), `3+rest` (everything else).
- **Speed bands** (follower speed): `lo` below 5 m/s, `mid` 5 to 10 m/s, `hi` 10 m/s or more; combined `mid+hi` (5 m/s or more). No road-by-speed cell is stored.

**Binding, per row; a failure stops the run:** `ttc3` = `ttc_net`; the four road groups add up to `ttc3`; the three bands add up to `ttc3`.

**Statistic.** `metrics.effect16` (read16's effect, reproduced in wave 1) with its generator: seed 20261119, the five-learner index matrices drawn first and the one-learner ones second, 10,000 resamples, 99 % interval, denominator fixed. As read16 does for its count measures, a group is read on totals when the opponent's median of that group is under 20 per run. Beside it, for every group, the median form whatever the opponent's median, so that carry_over's points can be compared.

**Reproduction first:** the effect on all roads must reproduce `reading.json`'s nominal "TTC < 3 s" `e`, `lo`, `hi` within 1e-9 for all 14 pairs.

**Reported** for the 14 pairs of read16 (V0 and M5 against lr400_16_1, 3ex1, 3ex2, MPC-F2 and no control; MPC-F2 against the other four):
- per group: effect, interval, mode, label (better if `lo > 0`, worse if `hi < 0`, else unclear), the opponent's median and mean per run, and the mean difference per run;
- per arm: the share of its samples in each group and band.
The output names, for each group, which acceleration-lane end it holds.

### 10.2 B1: the four statements that use the exact 4.5 threshold (HANDOFFS 33, B1)

1. **Plant record** (PR-09 at `app_a_plant_record.qmd:132`, PR-22 at `:145`, `:248`, L4 at `:393`): "the one-second and step counts over all vehicles agree within 7 % at 4.5 m/s²". On the T1116 nominal rows, per arm: `b45_net / b45_step`, pooled and as the median and range over runs. At 4.49 and 4.51 only the automated cars have both rates, so the same ratio is given for `alks_b449 / alks_b449_step` and `alks_b451 / alks_b451_step`. The rows hold no all-vehicle step count at 4.49 or 4.51, and that is stated. "Agree within 7 %" means |1 - ratio| <= 0.07.
2. **CF braking** (`app_b_studies.qmd:117`, paper 2 `index.qmd:80`: hard braking "not shown lower than every competitor"). Taken from wave 1's `metrics_cf.json` (`braking_shown`), not recomputed, at 4.49 (reaching), 4.51 (beyond, 0.01) and 4.55 (beyond, 0.05), on events and on seconds. Checked for consistency: `shown` is true if and only if every competitor's `lo` is above 0 and, where recomputed, every null passes.
3. **C1 checks (a)** (`app_a_plant_record.qmd:305`: "fell by about 35 to 98 % ... in 8 of 8 tests"). `read_c1.check_a` is run with `b45_merge2` replaced by the events whose peak lies on 4a or ramp 2, and by their seconds, reaching and beyond, at TOL and TOL_WIDE (eight stand-ins). The four `ttc_merge2` tests stay as stored. First, the stored field must reproduce the stored tests and label. Binding: per record, the 4a and ramp-2 counts of `side.road` at TOL equal `side.merge2`. Reported per stand-in: the label, its null rate, the number of sensitive tests out of those read, and the range of falls of the sensitive tests.
4. **The change of statistic** (`ch03_method.qmd:200`: "about 5 % on braking beyond 4.5 m/s² in the rows where it was found", V612 on T1107 rows). The T1107 rows carry no `b449`, `b451` or event peaks, so the statement cannot be re-read on its own rows; this is stated as NEEDS-SIM. On the T1116 nominal rows, points only as V612 gives them: the gap between the mean-of-five form (T1107's `read.py`: the per-scenario mean over the five learners, then sign x median(P - O) / median(O)) and the registered form (median over all scenario-learner pairs), on `b45_net`, `b449` and `b451`, and on `all_delay` for the 0.5 % part, for V0 and M5 against the four controllers. Gap = registered minus mean-of-five, in points.

### 10.3 B2: count measures as rates with intervals (HANDOFFS 33, B2)

**Measures** (T1116 nominal):
- `ttc_net` (TTC < 3 s) and `b451` (braking harder than the limit), which decide;
- reported beside: `ttc2` (TTC < 2 s), `brake_net` (braking at 3 m/s² or harder), `b449`, `b45_net`, `b7_net`.
`ttc2` is a first-hit counter and reads 0 when absent; any other absent or None value raises.

**Exposures:** vehicle-km = `dist` / 1000 (1-Hz metres); vehicle-hours = `vs` / 3600 (1-Hz vehicle samples in the network, after the warm-up). Rates are per 1,000 vehicle-km and per vehicle-hour. A zero or missing exposure raises.

**Statistic** as in §10.1, in the count's mode: on totals when the opponent's median count is under 20 per run.

**Lines:** TTC (`e >= 5` and `lo > 0`) for `ttc_net`; braking (`lo > -5`) for `b451`. The reported-beside measures get a label only.

**Checks:** the rate per vehicle-hour gives the same effect and interval as wave 1's rate per 1,000 vehicle-seconds within 1e-9 (the scale cancels); the count reproduces `reading.json` for `ttc_net` and `b451`.

### 10.4 C2: a mean-based events limit (HANDOFFS 33, C2)

Already computed in wave 1 by `infer.py` (`events_audit`; `C2_events` in `infer_conf3.json`, `infer_conf3b.json`, `infer_round1.json`, `infer_round2.json`, `infer_s6.json`):
- the registered median-based limit;
- the same limit on means (C2a);
- the upper bound of the mean excess (C2b).
Nothing is recomputed here. Read from those files only:
- per study: the applications and the fails per form;
- the share of runs with a non-zero count, over applications, for the policy and the opponent (minimum, median, maximum), and the share of applications whose policy median is 0.
Each file's totals must agree with its own per-application rows.

### 10.5 The "within 1 point" sentence (HANDOFFS 34)

`audit1_metrics.md` (B2) says "T1116, against the controllers: the rate effects are within 1 point of the counts". It is checked on `metrics_t1116.json`:
- per pair of a learned training against one of the four controllers, |rate - count| for `ttc_net` and `b451`, per vehicle-km and per vehicle-second;
- the same pairs in carry_over's `b2.json`, which uses the same form (median of the paired differences of per-run rates per sampled vehicle-second), must give the same points within 1e-9.
Stated: the largest move per exposure, its pair, and whether "within 1 point" holds.

### 10.6 Conventions

As §6. Each JSON output carries the label "post hoc, audit 2026-11-26, report-only", its inputs and the SHA-256 of the code it used. No simulation is run and no seed is used. A departure from this section is listed in the report under "Deviations from the spec".

### 10.7 Repair round 1 (2026-11-27, after the checker's reading; written before any number of this section)

**Seen before writing:**
- the checker's verdicts in full;
- the outputs of §10.1 to §10.5;
- in the rows of the five `infer_*.json` files: the largest `max_P` per study (2, 1, 2, 2, 2) and the number of applications with a positive `mean_diff` (28, 14, 36, 44, 16);
- `sensitivity.changed_under["C2b upper bound"]` of the five files, and the `tuned` and `T2_tuned` counts that differ between `sensitivity.registered.numbers` and the C2b variant's numbers in conf3, round 1 and round 2.
No split of the C2b fails by cell had been computed.

**1. Group descriptions (corrects §10.1).** netconvert at 6df3256 runs without `--no-internal-links` (`network.py:104-106`), so the network has junction-internal edges (`:<node>_<i>`). `conflicts()` sends every road it does not name to `rest`, including these edges. So:
- `rest` also holds the junction-internal edges of every node, both merges included. At merge 1 these are nodes `m` (road 2 and `rj` into 3a) and `ae` (3a into road 3). At merge 2 they are `d` (road 3 and `rj2` into 4a), `e2` (4a into road 4) and `rm2`.
- `4a+ramp2` is merge 2 without its junction-internal edges.
- `3+rest` is every road other than 4a, `r2` and `rj2`.
No number changes. The test reads `evaluate.py` and `network.py` at 6df3256 with `git show`, not from the working tree.

**2. C2: what the mean form can show (replaces §10.4 as the answer to C2).** C2a keeps the registered clause "or mean(P - O) <= 5 per run". With O >= 0, C2a can fail only if mean(P) > 5, and that needs a run with more than 5 events.

Read from each `infer_*.json` (nothing is recomputed):
- the largest count in a run (the maximum of `max_P`);
- the number of applications with `max_P > 5`, an upper bound on the applications in which C2a could fail. If it is 0, C2a could not fail anywhere.

Beside it, C2b as wave 1 computed it: the one-sided 95 % bootstrap upper bound of mean(P - O) at most 0.10 events per run. Its tolerance was borrowed from Plan B, where it was set for 240 seeds, and was never registered for conf3, conf3b or rounds 1 and 2. Read per study:
- C2b's fails, and those with a mean excess at or under 0 (`b_fail_with_mean_diff_at_or_under_0`);
- the verdict fields that change under C2a and under C2b (`sensitivity.changed_under`), each with its registered and changed value;
- every `tuned` or `T2_tuned` count (policies that clear the reading against every counting rule) that differs from the registered numbers, with its path;
- per cell (the first word of a row's `pair`): applications, C2b fails, and those of them with a mean excess at or under 0.

A mean form without the 5-per-run clause is not computed: the rows hold no mean of O, and the form belongs in `infer.py`, which another batch owns. The drafted text reports C2b beside the registered limit and labels its tolerance as unregistered.

**3. Reruns.** The repaired module rewrites all five outputs. Each new file must equal the previous one value by value, except for:
- `code_sha256`;
- the `holds` texts in `roads`;
- the fields that this section adds to `events_limit`.
Any other difference stops the repair and is reported.

### 10.8 Repair round 2 (2026-11-27, after the second checker's reading; written before any rerun of this section)

The night limit at `RULES_WAVE2.md:10`, as it has read since 23:38:34 MST, allows one worker process per batch, no process pool and 25 % CPU in total. The module drops its process pool and its `--workers` option, so every step runs in one process. No analysis changes.

The five steps are rerun one at a time. Each new output must equal its repair-1 output (`scratch/metrics2/repair2/prev/`) value by value, except for `code_sha256` of `metrics2.py`. Any other difference stops the repair and is reported.
