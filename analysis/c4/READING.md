# Plant c4, stage 1: the reading

This file specifies the reading of stage 1 of protocol `v5b5_s01.md` (§7, §8). Two readers implement it apart: `read01.py`, and the second reader of build item B5. On the same input, both must write the same `reading.json`; floats may differ by 1e-9 relative, and a missing value is `null`.

## Input

All files are in one folder `OUT`.

- `cells.json`: `{"high": h, "cells": [{"id", "road", "ramp": [p1, p2], "rate"}, ...]}`, with 22 cells.
  - Roads are `R295` and `R445`. `ramp` holds percentages, `rate` is 0.05 or 0.2.
  - A cell id is `{road}-{p1:02d}-{p2:02d}-t{round(rate*100):02d}`, for example `R445-23-05-t05`.
- `s1.jsonl`: one JSON row per line.
  - `name` is `{cell id}|{seed}|{arm}`. The seeds are 7,528,000 to 7,528,039.
  - The arms are `nc na f12 f11 f10 f09 f08 LA ZR1 ZR2 3E-L LP-F LP-R AP`.
  - The readings are numbers under the keys `all_delay`, `ttc3`, `ttc2`, `b451`, `ttc3_s_hi`, `alks_b451_step`, `end_stop` and `end_stop2`.
  - `lv` is a list of 12 counts (3 zones x 4 levels, zone-major). It is absent for `nc` and `na`.
  - A name may occur twice; the last line wins.
- `drops.json`: `{"dropped_scenarios": ["{cell id}|{seed}", ...]}`, among other keys.

## Scenarios kept

In each cell, a seed is kept if it is not dropped and all 14 arms have a row. Seeds are taken in ascending order.

A seed that is neither kept nor dropped is incomplete. If any cell has one, the reader stops with an error, unless it is run with `--partial`; then such seeds are left out like dropped ones. A cell is void if more than 4 of its 40 seeds are not kept.

## The statistic

The statistic for arm A against reference R on reading m compares the two over the kept seeds of the cell, in seed order:

- `D = A - R` (an array);
- `den = median(R)`;
- `e = 100 * median(D) / den`.

The interval uses one resample index for each sample size n:

- `idx = numpy.random.default_rng(20261209).integers(0, n, size=(10000, n))`. It is drawn anew from the seed each time, so every comparison of size n uses the same matrix.
- `boot = 100 * median(D[idx], axis=1) / den`. The denominator does not resample.
- The interval at level L is `numpy.percentile(boot, [(100 - L) / 2, 100 - (100 - L) / 2])`, with numpy's default linear method. This gives `lo, hi`.

If `den <= 0`, then `e`, `lo` and `hi` are `null`, and no condition that uses them holds.

The interval excludes 0 if `lo > 0 or hi < 0`. Medians are `numpy.median`. A negative `e` means that A is lower than R.

A comparison is written `{"e", "lo", "hi"}`.

## Room rule (§7.2), per cell that is not void

| Condition | Holds if |
|---|---|
| K0 | for f08 against nc on `all_delay`, `e <= -10` and the 95 % `hi < 0` |
| K1, reading m in (`ttc3`, `ttc2`, `b451`) | `median(f08[m]) >= 20`, and for nc against f08 or for f12 against f08 (reference f08), `abs(e) >= 10` with the 99 % interval excluding 0 |
| K1 | at least one reading holds; `readings` lists them in the order above |
| K2 | `median(LA[m]) >= 20` for at least one reading of K1's list |
| room | K0, K1 and K2 |

## The 0.9-s line (§7.3), per cell with room

- For each m in (`all_delay`, `ttc3`, `b451`), `d = f09 - (f08 + f10) / 2` per seed, and `den = median(f08)`. `e`, `lo` and `hi` are computed as above, at 95 %, with d in place of D.
- A reading qualifies in a cell if `abs(e) >= 5` and the interval excludes 0. Its sign is `+1` or `-1` from e.
- The line is off if, for some m, at least two cells with room qualify with the same sign.
- `line11`, which is report only, is the same with `d = f11 - (f10 + f12) / 2` and `den = median(f10)`. It is computed in every cell with room.

## Report only (§7.4)

All report-only comparisons use 95 % intervals. Void cells are left out.

- `rate`: for each road and arm, the arm in `{road}-15-15-t05` against the same arm in `{road}-15-15-t20`. The two are paired by seed over the seeds kept in both cells. Readings: `all_delay`, `ttc3`, `ttc2`, `b451` and `alks_b451_step`.
- `lane`: for each of the 11 ramp-pair and rate combinations and each arm, R445 against R295, paired the same way. Readings: `all_delay`, `ttc3`, `ttc2`, `b451` and `end_stop2`. The key is the cell id without its road, for example `23-05-t05`.
- `AP`: per cell, AP against f08 and AP against LA on `all_delay`, `ttc3`, `ttc2` and `b451`.
- `medians`: per cell, arm and reading, the median over the kept seeds, for all eight readings.
- `levels`: per cell, for each arm with `lv` in at least one kept row, the 12 counts summed over the kept seeds that have them. The zones are then pooled into 4 numbers and divided by their sum; with a sum of 0 the list is empty.

## Output `reading.json`

```
{"seed": 20261209, "B": 10000, "high": h, "partial": bool,
 "cells": {id: {"kept": n, "dropped": [seeds], "incomplete": [seeds], "void": bool,
                "K0": {"e", "lo", "hi", "holds"},
                "K1": {"ttc3": {"f08_median", "nc": cmp99, "f12": cmp99, "holds"}, "ttc2": {...}, "b451": {...},
                       "holds", "readings": [m]},
                "K2": {"LA_median": {m: x for m in ttc3, ttc2, b451}, "holds"},
                "room": bool,
                "line09": {m: {"e", "lo", "hi", "qualifies", "sign"}}, "line11": {...},
                "AP": {"f08": {m: cmp}, "LA": {m: cmp}},
                "medians": {arm: {m: x}}, "levels": {arm: [4 shares]}}},
 "line09": {"off": bool, "by_reading": {m: {"plus": [cell ids], "minus": [cell ids]}}},
 "rate": {road: {arm: {m: cmp}}},
 "lane": {key: {arm: {m: cmp}}}}
```

A void cell carries only `kept`, `dropped`, `incomplete`, `void` (true) and `room` (false). `line09`, `line11` and `sign` are present only in cells with room; `sign` is 0 when the reading does not qualify. Cell ids follow `cells.json`'s order. The cell lists in `by_reading` are in that order too.
