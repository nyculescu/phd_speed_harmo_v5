# Braking classes of the T1116 benchmark

**post hoc, report-only.** No verdict of the benchmark is formed or changed here; the registered verdicts stand.

## R0: the stored reading reproduced

Not run: 1 scenarios are left out; R0 is a test on all 500.

## Scenarios

499 scenarios read, 7485 runs (n = 500 - 1; resampling indices are not the registered ones). Left out under all 15 arms, because a row differs, is missing or lacks its pack or trace: [7526361]. All scenarios: 499, with a slowdown: 341, no slowdown: 158.

V0 and M5 are pooled over their five learners as the ratio of sums; the bracket is the smallest and the largest learner's ratio. No control (nc) is in every table.

## R1: events peaking at -4.51 over events beyond 4.51

A share of events by their hardest step, not of the samples the registered count holds.

| scenario set | arm | car | alks | truck | all |
|---|---|---|---|---|---|
| All scenarios | nc | 1307 / 4321 = 30.2 % | 8972 / 32209 = 27.9 % | 0 / 5 = 0.0 % | 10279 / 36535 = 28.1 % |
| All scenarios | lr400_16_1 | 1520 / 4759 = 31.9 % | 9786 / 51598 = 19.0 % | 0 / 5 = 0.0 % | 11306 / 56362 = 20.1 % |
| All scenarios | 3ex1 | 1497 / 4692 = 31.9 % | 11408 / 57751 = 19.8 % | 0 / 7 = 0.0 % | 12905 / 62450 = 20.7 % |
| All scenarios | 3ex2 | 1483 / 4814 = 30.8 % | 11520 / 56224 = 20.5 % | 0 / 5 = 0.0 % | 13003 / 61043 = 21.3 % |
| All scenarios | MPC-F2 | 1539 / 4843 = 31.8 % | 10197 / 54378 = 18.8 % | 0 / 7 = 0.0 % | 11736 / 59228 = 19.8 % |
| All scenarios | V0 | 7565 / 23769 = 31.8 % (30.9 % to 32.2 %) | 55361 / 253568 = 21.8 % (21.2 % to 22.4 %) | 0 / 28 = 0.0 % (0.0 % to 0.0 %) | 62926 / 277365 = 22.7 % (22.0 % to 23.2 %) |
| All scenarios | M5 | 7587 / 23759 = 31.9 % (30.8 % to 32.8 %) | 55684 / 251439 = 22.1 % (21.9 % to 22.6 %) | 0 / 34 = 0.0 % (0.0 % to 0.0 %) | 63271 / 275232 = 23.0 % (22.7 % to 23.4 %) |
| with a slowdown | nc | 1307 / 3349 = 39.0 % | 8972 / 24956 = 36.0 % | 0 / 3 = 0.0 % | 10279 / 28308 = 36.3 % |
| with a slowdown | lr400_16_1 | 1520 / 3743 = 40.6 % | 9786 / 38244 = 25.6 % | 0 / 3 = 0.0 % | 11306 / 41990 = 26.9 % |
| with a slowdown | 3ex1 | 1497 / 3698 = 40.5 % | 11408 / 43452 = 26.3 % | 0 / 3 = 0.0 % | 12905 / 47153 = 27.4 % |
| with a slowdown | 3ex2 | 1483 / 3761 = 39.4 % | 11520 / 42323 = 27.2 % | 0 / 5 = 0.0 % | 13003 / 46089 = 28.2 % |
| with a slowdown | MPC-F2 | 1539 / 3790 = 40.6 % | 10197 / 40551 = 25.1 % | 0 / 4 = 0.0 % | 11736 / 44345 = 26.5 % |
| with a slowdown | V0 | 7565 / 18623 = 40.6 % (39.3 % to 41.3 %) | 55361 / 191699 = 28.9 % (28.2 % to 29.6 %) | 0 / 20 = 0.0 % (0.0 % to 0.0 %) | 62926 / 210342 = 29.9 % (29.1 % to 30.6 %) |
| with a slowdown | M5 | 7587 / 18633 = 40.7 % (39.8 % to 41.5 %) | 55684 / 190621 = 29.2 % (29.0 % to 29.6 %) | 0 / 20 = 0.0 % (0.0 % to 0.0 %) | 63271 / 209274 = 30.2 % (30.0 % to 30.7 %) |
| no slowdown | nc | 0 / 972 = 0.0 % | 0 / 7253 = 0.0 % | 0 / 2 = 0.0 % | 0 / 8227 = 0.0 % |
| no slowdown | lr400_16_1 | 0 / 1016 = 0.0 % | 0 / 13354 = 0.0 % | 0 / 2 = 0.0 % | 0 / 14372 = 0.0 % |
| no slowdown | 3ex1 | 0 / 994 = 0.0 % | 0 / 14299 = 0.0 % | 0 / 4 = 0.0 % | 0 / 15297 = 0.0 % |
| no slowdown | 3ex2 | 0 / 1053 = 0.0 % | 0 / 13901 = 0.0 % | 0 / 0 = - | 0 / 14954 = 0.0 % |
| no slowdown | MPC-F2 | 0 / 1053 = 0.0 % | 0 / 13827 = 0.0 % | 0 / 3 = 0.0 % | 0 / 14883 = 0.0 % |
| no slowdown | V0 | 0 / 5146 = 0.0 % (0.0 % to 0.0 %) | 0 / 61869 = 0.0 % (0.0 % to 0.0 %) | 0 / 8 = 0.0 % (0.0 % to 0.0 %) | 0 / 67023 = 0.0 % (0.0 % to 0.0 %) |
| no slowdown | M5 | 0 / 5126 = 0.0 % (0.0 % to 0.0 %) | 0 / 60818 = 0.0 % (0.0 % to 0.0 %) | 0 / 14 = 0.0 % (0.0 % to 0.0 %) | 0 / 65958 = 0.0 % (0.0 % to 0.0 %) |

Control of the rule (all vehicles): supported if the events at -4.51 per run without a slowdown are at most 1 % of those with one, and the latter is above 0.

| arm | per run, with a slowdown | per run, no slowdown | the rule | R1 reads |
|---|---|---|---|---|
| nc | 30.144 | 0.000 | supported | the share that is the -4.51 step |
| lr400_16_1 | 33.155 | 0.000 | supported | the share that is the -4.51 step |
| 3ex1 | 37.845 | 0.000 | supported | the share that is the -4.51 step |
| 3ex2 | 38.132 | 0.000 | supported | the share that is the -4.51 step |
| MPC-F2 | 34.416 | 0.000 | supported | the share that is the -4.51 step |
| V0 | 36.907 | 0.000 | supported | the share that is the -4.51 step |
| M5 | 37.109 | 0.000 | supported | the share that is the -4.51 step |

What the count holds, scenarios with a slowdown: events at -4.51 whose peak lies inside the slowdown's time, and their class and road group.

| arm | events at -4.51 | inside the slowdown | by class and road group |
|---|---|---|---|
| nc | 10279 | 10272 = 99.9 % | alks on 3 41, alks on 3a 3538, alks on 4 3862, alks on 4a 1188, alks on 5 33, alks on junction 310, car on 3 14, car on 3a 274, car on 4 436, car on 4a 121, car on 5 7, car on junction 455 |
| lr400_16_1 | 11306 | 11301 = 100.0 % | alks on 3 60, alks on 3a 3827, alks on 4 4034, alks on 4a 1436, alks on 5 48, alks on junction 381, car on 3 4, car on 3a 343, car on 4 536, car on 4a 153, car on 5 5, car on junction 479 |
| 3ex1 | 12905 | 12895 = 99.9 % | alks on 3 64, alks on 3a 4199, alks on 4 4872, alks on 4a 1733, alks on 5 69, alks on junction 471, car on 3 6, car on 3a 322, car on 4 516, car on 4a 150, car on 5 7, car on junction 496 |
| 3ex2 | 13003 | 13001 = 100.0 % | alks on 3 67, alks on 3a 4239, alks on 4 4952, alks on 4a 1716, alks on 5 75, alks on junction 471, car on 3 3, car on 3a 350, car on 4 538, car on 4a 120, car on 5 4, car on junction 468 |
| MPC-F2 | 11736 | 11725 = 99.9 % | alks on 3 67, alks on 3a 3974, alks on 4 4271, alks on 4a 1459, alks on 5 39, alks on junction 387, car on 3 5, car on 3a 340, car on 4 545, car on 4a 140, car on 5 15, car on junction 494 |
| V0 | 62926 | 62888 = 99.9 % | alks on 3 295, alks on 3a 20541, alks on 4 23965, alks on 4a 8125, alks on 5 293, alks on junction 2142, car on 3 29, car on 3a 1640, car on 4 2727, car on 4a 718, car on 5 47, car on junction 2404 |
| M5 | 63271 | 63236 = 99.9 % | alks on 3 331, alks on 3a 20665, alks on 4 24268, alks on 4a 7767, alks on 5 306, alks on junction 2347, car on 3 37, car on 3a 1637, car on 4 2755, car on 4a 746, car on 5 51, car on junction 2361 |

## R1b: traced steps at -4.510 over all traced steps, automated cars

| scenario set | arm | steps at -4.510 / traced steps | of them by period | within 1 s after a drop of the vehicle's cap |
|---|---|---|---|---|
| All scenarios | nc | 8300 / 88976 = 9.3 % | after 7, before 40, hold 4079, rest 120, taper 4054 | 1377 |
| All scenarios | lr400_16_1 | 10790 / 200644 = 5.4 % | after 18, before 95, hold 4973, rest 165, taper 5539 | 2049 |
| All scenarios | 3ex1 | 11721 / 246930 = 4.7 % | after 46, before 56, hold 6014, rest 185, taper 5420 | 2171 |
| All scenarios | 3ex2 | 11875 / 240174 = 4.9 % | after 21, before 50, hold 6035, rest 195, taper 5574 | 2320 |
| All scenarios | MPC-F2 | 10930 / 230602 = 4.7 % | after 36, before 60, hold 5519, rest 120, taper 5195 | 1973 |
| All scenarios | V0 | 56070 / 944430 = 5.9 % (5.6 % to 6.1 %) | after 139, before 231, hold 29209, rest 644, taper 25847 | 10494 |
| All scenarios | M5 | 56169 / 930503 = 6.0 % (5.9 % to 6.2 %) | after 141, before 250, hold 28957, rest 744, taper 26077 | 10364 |
| with a slowdown | nc | 8245 / 63862 = 12.9 % | after 7, before 40, hold 4079, rest 65, taper 4054 | 1349 |
| with a slowdown | lr400_16_1 | 10720 / 139469 = 7.7 % | after 18, before 95, hold 4973, rest 95, taper 5539 | 2024 |
| with a slowdown | 3ex1 | 11636 / 173707 = 6.7 % | after 46, before 56, hold 6014, rest 100, taper 5420 | 2152 |
| with a slowdown | 3ex2 | 11765 / 168406 = 7.0 % | after 21, before 50, hold 6035, rest 85, taper 5574 | 2301 |
| with a slowdown | MPC-F2 | 10855 / 160049 = 6.8 % | after 36, before 60, hold 5519, rest 45, taper 5195 | 1948 |
| with a slowdown | V0 | 55735 / 663422 = 8.4 % (8.0 % to 8.7 %) | after 139, before 231, hold 29209, rest 309, taper 25847 | 10357 |
| with a slowdown | M5 | 55805 / 653071 = 8.5 % (8.3 % to 8.8 %) | after 141, before 250, hold 28957, rest 380, taper 26077 | 10228 |
| no slowdown | nc | 55 / 25114 = 0.2 % | rest 55 | 28 |
| no slowdown | lr400_16_1 | 70 / 61175 = 0.1 % | rest 70 | 25 |
| no slowdown | 3ex1 | 85 / 73223 = 0.1 % | rest 85 | 19 |
| no slowdown | 3ex2 | 110 / 71768 = 0.2 % | rest 110 | 19 |
| no slowdown | MPC-F2 | 75 / 70553 = 0.1 % | rest 75 | 25 |
| no slowdown | V0 | 335 / 281008 = 0.1 % (0.1 % to 0.2 %) | rest 335 | 137 |
| no slowdown | M5 | 364 / 277432 = 0.1 % (0.1 % to 0.2 %) | rest 364 | 136 |

Control of the rule, scenarios without a slowdown: N0 = steps at -4.510, B0 = half the mean count of the ten rounded values -4.511 to -4.520; supported if N0 <= 2 B0 + 10. With a slowdown the share is raw and net of the same background.

| arm | N0 | B0 | the rule | R1b reads | with a slowdown: N1 | B1 | raw share | net share |
|---|---|---|---|---|---|---|---|---|
| nc | 55 | 63.00 | supported | the share that is the -4.51 step | 8245 | 128.35 | 12.9 % | 12.7 % |
| lr400_16_1 | 70 | 70.10 | supported | the share that is the -4.51 step | 10720 | 148.95 | 7.7 % | 7.6 % |
| 3ex1 | 85 | 91.10 | supported | the share that is the -4.51 step | 11636 | 193.05 | 6.7 % | 6.6 % |
| 3ex2 | 110 | 72.25 | supported | the share that is the -4.51 step | 11765 | 166.85 | 7.0 % | 6.9 % |
| MPC-F2 | 75 | 85.20 | supported | the share that is the -4.51 step | 10855 | 185.15 | 6.8 % | 6.7 % |
| V0 | 335 | 345.30 | supported | the share that is the -4.51 step | 55735 | 709.55 | 8.4 % | 8.3 % |
| M5 | 364 | 355.90 | supported | the share that is the -4.51 step | 55805 | 691.35 | 8.5 % | 8.4 % |

## R2: per run, median (mean)

Events reaching 4.49 and 4.45, beyond 4.51 and 4.55, and step seconds below -5.0; all vehicles and automated cars (alks). The stored medians of the samples are beside.

| scenario set | arm | runs | reaching 4.49, all | reaching 4.49, alks | reaching 4.45, all | reaching 4.45, alks | beyond 4.51, all | beyond 4.51, alks | beyond 4.55, all | beyond 4.55, alks | step s below -5.0, all | step s below -5.0, alks | stored median b449 | stored median b451 | stored median alks_b451_step |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| All scenarios | nc | 499 | 3362.0 (3487.39) | 727.0 (723.54) | 3418.0 (3546.16) | 733.0 (731.59) | 71.0 (73.22) | 63.0 (64.55) | 45.0 (46.96) | 40.0 (41.07) | 3.7 (3.97) | 2.6 (2.89) | 1242.0 | 19.0 | 17.5 |
| All scenarios | lr400_16_1 | 499 | 3272.0 (3416.37) | 629.0 (693.83) | 3328.0 (3470.22) | 636.0 (702.06) | 113.0 (112.95) | 102.0 (103.40) | 80.0 (84.00) | 73.0 (77.73) | 19.0 (19.35) | 17.9 (18.13) | 1208.0 | 26.0 | 39.4 |
| All scenarios | 3ex1 | 499 | 3206.0 (3382.17) | 627.0 (664.23) | 3256.0 (3436.82) | 635.0 (673.33) | 122.0 (125.15) | 112.0 (115.73) | 86.0 (92.20) | 80.0 (86.02) | 20.4 (21.51) | 19.3 (20.37) | 1189.0 | 34.0 | 44.6 |
| All scenarios | 3ex2 | 499 | 3198.0 (3372.46) | 629.0 (659.17) | 3254.0 (3426.48) | 637.0 (667.51) | 119.0 (122.33) | 108.0 (112.67) | 82.0 (89.45) | 77.0 (83.00) | 20.0 (21.12) | 18.6 (19.91) | 1165.0 | 32.0 | 43.5 |
| All scenarios | MPC-F2 | 499 | 3268.0 (3413.65) | 619.0 (670.11) | 3322.0 (3467.30) | 627.0 (678.61) | 113.0 (118.69) | 102.0 (108.97) | 80.0 (88.37) | 73.0 (81.96) | 19.2 (20.37) | 17.8 (19.15) | 1204.0 | 29.0 | 41.4 |
| All scenarios | V0 | 2495 | 3293.0 (3474.36) | 641.0 (686.54) | 3341.0 (3528.16) | 649.0 (694.46) | 109.0 (111.17) | 99.0 (101.63) | 76.0 (79.83) | 70.0 (73.54) | 17.8 (18.07) | 16.6 (16.89) | 1196.0 | 24.0 | 37.2 |
| All scenarios | M5 | 2495 | 3281.0 (3471.95) | 635.0 (686.95) | 3331.0 (3526.00) | 643.0 (694.88) | 109.0 (110.31) | 98.0 (100.78) | 75.0 (78.85) | 69.0 (72.57) | 17.5 (17.84) | 16.3 (16.67) | 1195.0 | 24.0 | 36.5 |
| with a slowdown | nc | 341 | 3501.0 (3589.67) | 715.0 (725.39) | 3569.0 (3648.94) | 720.0 (733.49) | 81.0 (83.01) | 71.0 (73.18) | 45.0 (47.12) | 39.0 (41.29) | 3.6 (3.96) | 2.5 (2.89) | 1274.0 | 21.0 | 18.3 |
| with a slowdown | lr400_16_1 | 341 | 3326.0 (3498.40) | 631.0 (698.23) | 3381.0 (3552.37) | 640.0 (706.55) | 121.0 (123.14) | 108.0 (112.15) | 81.0 (83.76) | 73.0 (77.43) | 18.5 (19.05) | 17.2 (17.86) | 1225.0 | 28.0 | 40.0 |
| with a slowdown | 3ex1 | 341 | 3361.0 (3511.45) | 652.0 (676.58) | 3406.0 (3567.11) | 658.0 (685.63) | 134.0 (138.28) | 123.0 (127.43) | 89.0 (93.34) | 82.0 (87.13) | 20.7 (21.67) | 19.6 (20.47) | 1212.0 | 37.0 | 47.5 |
| with a slowdown | 3ex2 | 341 | 3310.0 (3476.11) | 640.0 (670.68) | 3358.0 (3530.59) | 647.0 (679.21) | 130.0 (135.16) | 120.0 (124.11) | 84.0 (90.23) | 77.0 (83.77) | 20.2 (21.22) | 18.9 (20.00) | 1194.0 | 34.0 | 44.7 |
| with a slowdown | MPC-F2 | 341 | 3388.0 (3526.33) | 637.0 (678.84) | 3441.0 (3580.67) | 645.0 (687.23) | 124.0 (130.04) | 112.0 (118.92) | 81.0 (88.75) | 75.0 (82.36) | 19.2 (20.22) | 18.1 (19.01) | 1220.0 | 31.0 | 42.4 |
| with a slowdown | V0 | 1705 | 3413.0 (3590.93) | 646.0 (695.26) | 3468.0 (3645.58) | 652.0 (703.24) | 120.0 (123.37) | 109.0 (112.43) | 76.0 (80.35) | 70.0 (74.07) | 17.7 (18.02) | 16.6 (16.84) | 1227.0 | 26.0 | 38.1 |
| with a slowdown | M5 | 1705 | 3448.0 (3597.92) | 653.0 (697.92) | 3499.0 (3652.81) | 660.0 (705.91) | 120.0 (122.74) | 108.0 (111.80) | 76.0 (79.58) | 70.0 (73.31) | 17.6 (17.84) | 16.3 (16.66) | 1236.0 | 26.0 | 37.5 |
| no slowdown | nc | 158 | 3173.0 (3266.65) | 742.5 (719.55) | 3228.0 (3324.32) | 752.0 (727.47) | 51.0 (52.07) | 45.5 (45.91) | 46.0 (46.62) | 40.0 (40.59) | 3.9 (3.98) | 2.8 (2.88) | 1199.0 | 16.0 | 15.8 |
| no slowdown | lr400_16_1 | 158 | 3089.5 (3239.32) | 614.5 (684.32) | 3132.0 (3292.94) | 621.0 (692.37) | 84.0 (90.96) | 79.0 (84.52) | 77.5 (84.53) | 72.0 (78.35) | 20.2 (20.00) | 18.8 (18.73) | 1140.5 | 24.0 | 38.6 |
| no slowdown | 3ex1 | 158 | 2832.5 (3103.15) | 577.0 (637.57) | 2887.5 (3155.64) | 586.0 (646.79) | 86.5 (96.82) | 79.0 (90.50) | 79.0 (89.75) | 73.0 (83.64) | 19.6 (21.16) | 18.7 (20.15) | 1082.0 | 25.0 | 39.4 |
| no slowdown | 3ex2 | 158 | 2957.5 (3148.77) | 580.5 (634.33) | 3006.0 (3201.80) | 590.0 (642.27) | 84.0 (94.65) | 80.5 (87.98) | 78.0 (87.77) | 74.0 (81.34) | 19.4 (20.92) | 18.1 (19.71) | 1095.0 | 26.0 | 39.1 |
| no slowdown | MPC-F2 | 158 | 3117.0 (3170.45) | 589.5 (651.27) | 3163.5 (3222.63) | 598.0 (660.01) | 81.5 (94.20) | 75.0 (87.51) | 76.0 (87.54) | 70.0 (81.09) | 19.2 (20.69) | 17.8 (19.44) | 1145.5 | 25.0 | 37.9 |
| no slowdown | V0 | 790 | 3028.0 (3222.79) | 621.5 (667.72) | 3070.0 (3274.73) | 629.0 (675.49) | 81.0 (84.84) | 75.0 (78.32) | 76.0 (78.68) | 69.0 (72.37) | 17.9 (18.18) | 16.6 (17.00) | 1139.0 | 20.0 | 35.0 |
| no slowdown | M5 | 790 | 3003.0 (3200.07) | 607.0 (663.28) | 3053.5 (3252.31) | 615.0 (671.08) | 79.0 (83.49) | 72.0 (76.98) | 72.0 (77.28) | 67.0 (70.99) | 17.3 (17.86) | 16.3 (16.70) | 1131.0 | 20.0 | 33.9 |

## R3: the registered braking line's statistic on four classes of all vehicles

Effect in % of the opponent's median (or total), + = the training is better, with the 99 % interval. 10 pairs x 4 classes x 3 scenario sets = 120 intervals, without multiplicity control beyond that level. A class is read in its own mode: the threshold of 20 is on the opponent's median in the class's own unit, events per run or seconds per run.

Lower end above -5 %: yes or no (report-only; not the registered line; the registered verdicts stand).

| scenario set | class | pair | effect | reads | lower end above -5 % | registered b451 line | b451 line, same scenarios | b451 line in the class's mode |
|---|---|---|---|---|---|---|---|---|
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | V0 vs lr400_16_1 | +3.8 [-0.0, +7.5] (medians) | includes 0 | yes | +7.7 [+3.8, +11.5] (medians) | +7.7 [+3.8, +11.5] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | V0 vs 3ex1 | +10.5 [+8.1, +15.1] (medians) | above 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | V0 vs 3ex2 | +8.5 [+4.9, +13.4] (medians) | above 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | V0 vs MPC-F2 | +6.2 [+2.5, +11.2] (medians) | above 0 | yes | +20.7 [+13.8, +24.1] (medians) | +20.7 [+13.8, +27.6] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | V0 vs nc | -68.9 [-75.6, -62.2] (medians) | below 0 | no | -24.7 [-30.0, -19.6] (totals) | -24.8 [-30.1, -19.7] (totals) | -26.3 [-31.6, -21.1] (medians) |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | M5 vs lr400_16_1 | +5.0 [+1.2, +7.5] (medians) | above 0 | yes | +7.7 [+3.8, +15.4] (medians) | +7.7 [+3.8, +15.4] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | M5 vs 3ex1 | +12.8 [+9.3, +16.3] (medians) | above 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | M5 vs 3ex2 | +9.8 [+6.1, +13.4] (medians) | above 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | M5 vs MPC-F2 | +8.8 [+5.0, +12.5] (medians) | above 0 | yes | +20.7 [+13.8, +27.6] (medians) | +20.7 [+13.8, +27.6] (medians) | - |
| All scenarios (n = 499) | events beyond 4.55 (the wide class) | M5 vs nc | -64.4 [-71.1, -60.0] (medians) | below 0 | no | -24.1 [-28.9, -19.5] (totals) | -24.3 [-29.1, -19.5] (totals) | -26.3 [-31.6, -21.1] (medians) |
| All scenarios (n = 499) | events beyond 4.51 | V0 vs lr400_16_1 | -0.0 [-2.7, +3.5] (medians) | includes 0 | yes | +7.7 [+3.8, +11.5] (medians) | +7.7 [+3.8, +11.5] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | V0 vs 3ex1 | +9.0 [+5.7, +11.5] (medians) | above 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | V0 vs 3ex2 | +7.6 [+4.2, +10.9] (medians) | above 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | V0 vs MPC-F2 | +3.5 [+0.9, +7.1] (medians) | above 0 | yes | +20.7 [+13.8, +24.1] (medians) | +20.7 [+13.8, +27.6] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | V0 vs nc | -49.3 [-53.5, -45.1] (medians) | below 0 | no | -24.7 [-30.0, -19.6] (totals) | -24.8 [-30.1, -19.7] (totals) | -26.3 [-31.6, -21.1] (medians) |
| All scenarios (n = 499) | events beyond 4.51 | M5 vs lr400_16_1 | +1.8 [-1.8, +3.5] (medians) | includes 0 | yes | +7.7 [+3.8, +15.4] (medians) | +7.7 [+3.8, +15.4] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | M5 vs 3ex1 | +9.8 [+7.4, +12.3] (medians) | above 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | M5 vs 3ex2 | +7.6 [+5.0, +10.9] (medians) | above 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | M5 vs MPC-F2 | +4.4 [+1.8, +7.1] (medians) | above 0 | yes | +20.7 [+13.8, +27.6] (medians) | +20.7 [+13.8, +27.6] (medians) | - |
| All scenarios (n = 499) | events beyond 4.51 | M5 vs nc | -47.9 [-53.5, -43.7] (medians) | below 0 | no | -24.1 [-28.9, -19.5] (totals) | -24.3 [-29.1, -19.5] (totals) | -26.3 [-31.6, -21.1] (medians) |
| All scenarios (n = 499) | events reaching 4.49 | V0 vs lr400_16_1 | -1.4 [-3.0, +0.2] (medians) | includes 0 | yes | +7.7 [+3.8, +11.5] (medians) | +7.7 [+3.8, +11.5] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | V0 vs 3ex1 | -2.5 [-4.1, -1.2] (medians) | below 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | V0 vs 3ex2 | -2.2 [-3.9, -0.8] (medians) | below 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | V0 vs MPC-F2 | -1.7 [-3.1, -0.1] (medians) | below 0 | yes | +20.7 [+13.8, +24.1] (medians) | +20.7 [+13.8, +27.6] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | V0 vs nc | +1.5 [-0.0, +3.2] (medians) | includes 0 | yes | -24.7 [-30.0, -19.6] (totals) | -24.8 [-30.1, -19.7] (totals) | -26.3 [-31.6, -21.1] (medians) |
| All scenarios (n = 499) | events reaching 4.49 | M5 vs lr400_16_1 | -1.4 [-2.9, +0.2] (medians) | includes 0 | yes | +7.7 [+3.8, +15.4] (medians) | +7.7 [+3.8, +15.4] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | M5 vs 3ex1 | -2.5 [-4.0, -0.8] (medians) | below 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | M5 vs 3ex2 | -2.8 [-4.4, -1.6] (medians) | below 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | M5 vs MPC-F2 | -1.3 [-3.1, +0.2] (medians) | includes 0 | yes | +20.7 [+13.8, +27.6] (medians) | +20.7 [+13.8, +27.6] (medians) | - |
| All scenarios (n = 499) | events reaching 4.49 | M5 vs nc | +1.3 [-0.4, +2.7] (medians) | includes 0 | yes | -24.1 [-28.9, -19.5] (totals) | -24.3 [-29.1, -19.5] (totals) | -26.3 [-31.6, -21.1] (medians) |
| All scenarios (n = 499) | step seconds below -5.0 | V0 vs lr400_16_1 | +6.6 [+2.9, +10.2] (totals) | above 0 | yes | +7.7 [+3.8, +11.5] (medians) | +7.7 [+3.8, +11.5] (medians) | +8.9 [+4.8, +13.2] (totals) |
| All scenarios (n = 499) | step seconds below -5.0 | V0 vs 3ex1 | +14.2 [+10.3, +18.6] (medians) | above 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | step seconds below -5.0 | V0 vs 3ex2 | +13.0 [+9.0, +16.5] (medians) | above 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | step seconds below -5.0 | V0 vs MPC-F2 | +11.3 [+7.3, +15.2] (totals) | above 0 | yes | +20.7 [+13.8, +24.1] (medians) | +20.7 [+13.8, +27.6] (medians) | +27.0 [+21.4, +32.9] (totals) |
| All scenarios (n = 499) | step seconds below -5.0 | V0 vs nc | -355.4 [-373.6, -337.6] (totals) | below 0 | no | -24.7 [-30.0, -19.6] (totals) | -24.8 [-30.1, -19.7] (totals) | - |
| All scenarios (n = 499) | step seconds below -5.0 | M5 vs lr400_16_1 | +7.8 [+4.3, +11.5] (totals) | above 0 | yes | +7.7 [+3.8, +15.4] (medians) | +7.7 [+3.8, +15.4] (medians) | +9.3 [+5.4, +13.2] (totals) |
| All scenarios (n = 499) | step seconds below -5.0 | M5 vs 3ex1 | +16.7 [+12.3, +21.1] (medians) | above 0 | yes | +26.5 [+20.6, +32.4] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| All scenarios (n = 499) | step seconds below -5.0 | M5 vs 3ex2 | +13.5 [+9.5, +17.0] (medians) | above 0 | yes | +25.0 [+21.9, +31.2] (medians) | +25.0 [+21.9, +31.2] (medians) | - |
| All scenarios (n = 499) | step seconds below -5.0 | M5 vs MPC-F2 | +12.4 [+8.7, +16.2] (totals) | above 0 | yes | +20.7 [+13.8, +27.6] (medians) | +20.7 [+13.8, +27.6] (medians) | +27.3 [+21.9, +33.0] (totals) |
| All scenarios (n = 499) | step seconds below -5.0 | M5 vs nc | -349.6 [-367.9, -330.5] (totals) | below 0 | no | -24.1 [-28.9, -19.5] (totals) | -24.3 [-29.1, -19.5] (totals) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | V0 vs lr400_16_1 | +2.5 [-1.2, +6.2] (medians) | includes 0 | yes | +7.1 [+3.6, +10.7] (medians) | +7.1 [+3.6, +10.7] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | V0 vs 3ex1 | +11.2 [+7.9, +15.7] (medians) | above 0 | yes | +27.0 [+21.6, +35.1] (medians) | +27.0 [+21.6, +35.1] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | V0 vs 3ex2 | +9.5 [+4.8, +13.1] (medians) | above 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | V0 vs MPC-F2 | +6.2 [+2.5, +12.3] (medians) | above 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | V0 vs nc | -68.9 [-77.8, -62.2] (medians) | below 0 | no | -23.8 [-28.6, -19.0] (medians) | -23.8 [-28.6, -19.0] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | M5 vs lr400_16_1 | +3.7 [-0.0, +7.4] (medians) | includes 0 | yes | +7.1 [+3.6, +14.3] (medians) | +7.1 [+3.6, +14.3] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | M5 vs 3ex1 | +12.4 [+10.1, +16.9] (medians) | above 0 | yes | +27.0 [+21.6, +32.4] (medians) | +27.0 [+21.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | M5 vs 3ex2 | +10.7 [+6.0, +14.3] (medians) | above 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | M5 vs MPC-F2 | +8.6 [+4.9, +13.6] (medians) | above 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.55 (the wide class) | M5 vs nc | -66.7 [-73.3, -60.0] (medians) | below 0 | no | -23.8 [-28.6, -14.3] (medians) | -23.8 [-28.6, -14.3] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | V0 vs lr400_16_1 | -0.8 [-3.3, +2.5] (medians) | includes 0 | yes | +7.1 [+3.6, +10.7] (medians) | +7.1 [+3.6, +10.7] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | V0 vs 3ex1 | +9.0 [+6.0, +11.9] (medians) | above 0 | yes | +27.0 [+21.6, +35.1] (medians) | +27.0 [+21.6, +35.1] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | V0 vs 3ex2 | +7.7 [+4.6, +10.0] (medians) | above 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | V0 vs MPC-F2 | +3.2 [-0.0, +6.5] (medians) | includes 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | V0 vs nc | -46.9 [-50.6, -42.0] (medians) | below 0 | no | -23.8 [-28.6, -19.0] (medians) | -23.8 [-28.6, -19.0] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | M5 vs lr400_16_1 | -0.0 [-3.3, +2.5] (medians) | includes 0 | yes | +7.1 [+3.6, +14.3] (medians) | +7.1 [+3.6, +14.3] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | M5 vs 3ex1 | +9.7 [+7.5, +12.7] (medians) | above 0 | yes | +27.0 [+21.6, +32.4] (medians) | +27.0 [+21.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | M5 vs 3ex2 | +7.7 [+5.4, +10.8] (medians) | above 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | M5 vs MPC-F2 | +4.0 [+0.8, +7.3] (medians) | above 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | - |
| with a slowdown (n = 341) | events beyond 4.51 | M5 vs nc | -45.7 [-50.6, -40.7] (medians) | below 0 | no | -23.8 [-28.6, -14.3] (medians) | -23.8 [-28.6, -14.3] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | V0 vs lr400_16_1 | -2.2 [-4.2, -0.6] (medians) | below 0 | yes | +7.1 [+3.6, +10.7] (medians) | +7.1 [+3.6, +10.7] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | V0 vs 3ex1 | -2.0 [-4.0, -0.3] (medians) | below 0 | yes | +27.0 [+21.6, +35.1] (medians) | +27.0 [+21.6, +35.1] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | V0 vs 3ex2 | -2.3 [-3.9, -0.6] (medians) | below 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | V0 vs MPC-F2 | -1.7 [-3.2, +0.1] (medians) | includes 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | V0 vs nc | +1.4 [-0.7, +3.4] (medians) | includes 0 | yes | -23.8 [-28.6, -19.0] (medians) | -23.8 [-28.6, -19.0] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | M5 vs lr400_16_1 | -2.6 [-4.4, -0.3] (medians) | below 0 | yes | +7.1 [+3.6, +14.3] (medians) | +7.1 [+3.6, +14.3] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | M5 vs 3ex1 | -2.0 [-4.0, +0.1] (medians) | includes 0 | yes | +27.0 [+21.6, +32.4] (medians) | +27.0 [+21.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | M5 vs 3ex2 | -3.0 [-4.9, -1.5] (medians) | below 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | M5 vs MPC-F2 | -1.7 [-3.9, +0.1] (medians) | includes 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | - |
| with a slowdown (n = 341) | events reaching 4.49 | M5 vs nc | +1.0 [-1.1, +2.8] (medians) | includes 0 | yes | -23.8 [-28.6, -14.3] (medians) | -23.8 [-28.6, -14.3] (medians) | - |
| with a slowdown (n = 341) | step seconds below -5.0 | V0 vs lr400_16_1 | +5.4 [+1.4, +9.3] (totals) | above 0 | yes | +7.1 [+3.6, +10.7] (medians) | +7.1 [+3.6, +10.7] (medians) | +7.5 [+3.1, +12.2] (totals) |
| with a slowdown (n = 341) | step seconds below -5.0 | V0 vs 3ex1 | +15.5 [+11.1, +20.3] (medians) | above 0 | yes | +27.0 [+21.6, +35.1] (medians) | +27.0 [+21.6, +35.1] (medians) | - |
| with a slowdown (n = 341) | step seconds below -5.0 | V0 vs 3ex2 | +13.4 [+9.4, +17.8] (medians) | above 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | step seconds below -5.0 | V0 vs MPC-F2 | +10.9 [+6.8, +15.0] (totals) | above 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | +25.2 [+19.4, +31.4] (totals) |
| with a slowdown (n = 341) | step seconds below -5.0 | V0 vs nc | -354.6 [-374.6, -335.7] (totals) | below 0 | no | -23.8 [-28.6, -19.0] (medians) | -23.8 [-28.6, -19.0] (medians) | -22.6 [-28.1, -17.1] (totals) |
| with a slowdown (n = 341) | step seconds below -5.0 | M5 vs lr400_16_1 | +6.4 [+2.5, +10.5] (totals) | above 0 | yes | +7.1 [+3.6, +14.3] (medians) | +7.1 [+3.6, +14.3] (medians) | +8.1 [+3.7, +12.5] (totals) |
| with a slowdown (n = 341) | step seconds below -5.0 | M5 vs 3ex1 | +17.4 [+12.6, +21.7] (medians) | above 0 | yes | +27.0 [+21.6, +32.4] (medians) | +27.0 [+21.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | step seconds below -5.0 | M5 vs 3ex2 | +13.4 [+9.4, +18.8] (medians) | above 0 | yes | +26.1 [+20.3, +31.9] (medians) | +26.5 [+20.6, +32.4] (medians) | - |
| with a slowdown (n = 341) | step seconds below -5.0 | M5 vs MPC-F2 | +11.8 [+7.6, +16.1] (totals) | above 0 | yes | +19.7 [+13.1, +26.2] (medians) | +19.4 [+12.9, +25.8] (medians) | +25.6 [+19.9, +31.8] (totals) |
| with a slowdown (n = 341) | step seconds below -5.0 | M5 vs nc | -349.9 [-370.0, -330.0] (totals) | below 0 | no | -23.8 [-28.6, -14.3] (medians) | -23.8 [-28.6, -14.3] (medians) | -21.9 [-27.1, -16.7] (totals) |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | V0 vs lr400_16_1 | +6.5 [-1.3, +12.9] (medians) | includes 0 | yes | +12.5 [+4.2, +16.7] (medians) | +12.5 [+4.2, +18.8] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | V0 vs 3ex1 | +10.1 [+3.8, +16.5] (medians) | above 0 | yes | +24.0 [+12.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | V0 vs 3ex2 | +9.0 [+2.6, +16.7] (medians) | above 0 | yes | +26.9 [+19.2, +40.4] (medians) | +26.9 [+19.2, +38.5] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | V0 vs MPC-F2 | +6.6 [+1.3, +13.2] (medians) | above 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | V0 vs nc | -66.3 [-76.1, -56.5] (medians) | below 0 | no | -31.1 [-41.0, -22.1] (totals) | -31.1 [-40.6, -21.8] (totals) | -31.2 [-37.5, -18.8] (medians) |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | M5 vs lr400_16_1 | +5.2 [-0.0, +12.9] (medians) | includes 0 | yes | +8.3 [-0.0, +20.8] (medians) | +8.3 [-0.0, +20.8] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | M5 vs 3ex1 | +10.1 [+3.8, +17.7] (medians) | above 0 | yes | +24.0 [+16.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | M5 vs 3ex2 | +7.7 [+1.3, +14.7] (medians) | above 0 | yes | +23.1 [+15.4, +38.5] (medians) | +23.1 [+15.4, +38.5] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | M5 vs MPC-F2 | +7.9 [+1.3, +14.5] (medians) | above 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.55 (the wide class) | M5 vs nc | -60.9 [-71.7, -54.3] (medians) | below 0 | no | -31.2 [-40.7, -22.5] (totals) | -31.2 [-40.7, -22.7] (totals) | -31.2 [-43.8, -18.8] (medians) |
| no slowdown (n = 158) | events beyond 4.51 | V0 vs lr400_16_1 | +5.4 [-1.2, +11.9] (medians) | includes 0 | yes | +12.5 [+4.2, +16.7] (medians) | +12.5 [+4.2, +18.8] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | V0 vs 3ex1 | +9.2 [+4.6, +15.0] (medians) | above 0 | yes | +24.0 [+12.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | V0 vs 3ex2 | +8.9 [+2.4, +16.7] (medians) | above 0 | yes | +26.9 [+19.2, +40.4] (medians) | +26.9 [+19.2, +38.5] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | V0 vs MPC-F2 | +6.1 [+1.2, +13.5] (medians) | above 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | V0 vs nc | -60.8 [-68.6, -51.0] (medians) | below 0 | no | -31.1 [-41.0, -22.1] (totals) | -31.1 [-40.6, -21.8] (totals) | -31.2 [-37.5, -18.8] (medians) |
| no slowdown (n = 158) | events beyond 4.51 | M5 vs lr400_16_1 | +6.0 [-0.0, +11.9] (medians) | includes 0 | yes | +8.3 [-0.0, +20.8] (medians) | +8.3 [-0.0, +20.8] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | M5 vs 3ex1 | +9.8 [+4.6, +17.3] (medians) | above 0 | yes | +24.0 [+16.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | M5 vs 3ex2 | +8.3 [+1.8, +14.3] (medians) | above 0 | yes | +23.1 [+15.4, +38.5] (medians) | +23.1 [+15.4, +38.5] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | M5 vs MPC-F2 | +7.4 [+1.2, +14.7] (medians) | above 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | - |
| no slowdown (n = 158) | events beyond 4.51 | M5 vs nc | -56.9 [-68.6, -49.0] (medians) | below 0 | no | -31.2 [-40.7, -22.5] (totals) | -31.2 [-40.7, -22.7] (totals) | -31.2 [-43.8, -18.8] (medians) |
| no slowdown (n = 158) | events reaching 4.49 | V0 vs lr400_16_1 | +0.8 [-1.8, +3.6] (medians) | includes 0 | yes | +12.5 [+4.2, +16.7] (medians) | +12.5 [+4.2, +18.8] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | V0 vs 3ex1 | -3.5 [-6.0, -1.0] (medians) | below 0 | no | +24.0 [+12.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | V0 vs 3ex2 | -2.0 [-5.6, +0.9] (medians) | includes 0 | no | +26.9 [+19.2, +40.4] (medians) | +26.9 [+19.2, +38.5] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | V0 vs MPC-F2 | -1.8 [-4.2, +1.1] (medians) | includes 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | V0 vs nc | +1.6 [-0.7, +4.3] (medians) | includes 0 | yes | -31.1 [-41.0, -22.1] (totals) | -31.1 [-40.6, -21.8] (totals) | -31.2 [-37.5, -18.8] (medians) |
| no slowdown (n = 158) | events reaching 4.49 | M5 vs lr400_16_1 | +1.0 [-1.5, +3.6] (medians) | includes 0 | yes | +8.3 [-0.0, +20.8] (medians) | +8.3 [-0.0, +20.8] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | M5 vs 3ex1 | -3.4 [-6.1, -1.1] (medians) | below 0 | no | +24.0 [+16.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | M5 vs 3ex2 | -2.5 [-4.8, +0.5] (medians) | includes 0 | yes | +23.1 [+15.4, +38.5] (medians) | +23.1 [+15.4, +38.5] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | M5 vs MPC-F2 | -0.7 [-3.0, +1.8] (medians) | includes 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | - |
| no slowdown (n = 158) | events reaching 4.49 | M5 vs nc | +2.0 [-0.5, +4.4] (medians) | includes 0 | yes | -31.2 [-40.7, -22.5] (totals) | -31.2 [-40.7, -22.7] (totals) | -31.2 [-43.8, -18.8] (medians) |
| no slowdown (n = 158) | step seconds below -5.0 | V0 vs lr400_16_1 | +8.4 [+3.0, +16.4] (medians) | above 0 | yes | +12.5 [+4.2, +16.7] (medians) | +12.5 [+4.2, +18.8] (medians) | - |
| no slowdown (n = 158) | step seconds below -5.0 | V0 vs 3ex1 | +14.1 [+8.3, +20.4] (totals) | above 0 | yes | +24.0 [+12.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | +34.4 [+23.8, +45.9] (totals) |
| no slowdown (n = 158) | step seconds below -5.0 | V0 vs 3ex2 | +13.1 [+6.3, +20.1] (totals) | above 0 | yes | +26.9 [+19.2, +40.4] (medians) | +26.9 [+19.2, +38.5] (medians) | +34.3 [+24.4, +44.8] (totals) |
| no slowdown (n = 158) | step seconds below -5.0 | V0 vs MPC-F2 | +12.1 [+5.8, +18.8] (totals) | above 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | +31.5 [+20.4, +43.6] (totals) |
| no slowdown (n = 158) | step seconds below -5.0 | V0 vs nc | -357.1 [-387.1, -329.5] (totals) | below 0 | no | -31.1 [-41.0, -22.1] (totals) | -31.1 [-40.6, -21.8] (totals) | - |
| no slowdown (n = 158) | step seconds below -5.0 | M5 vs lr400_16_1 | +8.2 [+3.0, +15.4] (medians) | above 0 | yes | +8.3 [-0.0, +20.8] (medians) | +8.3 [-0.0, +20.8] (medians) | - |
| no slowdown (n = 158) | step seconds below -5.0 | M5 vs 3ex1 | +15.6 [+9.6, +21.8] (totals) | above 0 | yes | +24.0 [+16.0, +40.0] (medians) | +24.0 [+12.0, +40.0] (medians) | +34.3 [+23.8, +45.6] (totals) |
| no slowdown (n = 158) | step seconds below -5.0 | M5 vs 3ex2 | +14.6 [+8.2, +21.3] (totals) | above 0 | yes | +23.1 [+15.4, +38.5] (medians) | +23.1 [+15.4, +38.5] (medians) | +34.2 [+24.3, +44.8] (totals) |
| no slowdown (n = 158) | step seconds below -5.0 | M5 vs MPC-F2 | +13.7 [+7.5, +20.0] (totals) | above 0 | yes | +20.0 [+12.0, +32.0] (medians) | +20.0 [+12.0, +32.0] (medians) | +31.4 [+20.2, +43.6] (totals) |
| no slowdown (n = 158) | step seconds below -5.0 | M5 vs nc | -349.0 [-377.4, -322.1] (totals) | below 0 | no | -31.2 [-40.7, -22.5] (totals) | -31.2 [-40.7, -22.7] (totals) | - |

## Code and inputs

| item | SHA-256 or value |
|---|---|
| code brake_classes.py | 60ff023220a19ee298ddc6fea117655ee1cfe91d8f21cf16f62f182596b39eeb |
| code read16.py | 825417dd1bb8c5ad343adf18f6b84f33c42276e856597843f7b8530dd62242c7 |
| code read8.py | 86b7d5c6f33da68ac65fc2b16f6ae00d205d2c80cb04ab70c8bac06d0118530b |
| stored | /home/catalin/work/phd/v5b1_runs/baseline_v6/eval_all |
| stored_sha256 | 28 files, b79d1c73267c88ea767af724b51b1da2ec860ecfcd12c2d7677c9f268e8ff842 |
| reading | /home/catalin/work/phd/v5b1_runs/baseline_v6/reading/reading.json |
| reading_sha256 | 08751e2cd79abb4c0700d9092883b47d679b49f8c197782b7feb597bbb3bf895 |
| run | /home/catalin/work/phd/v5b1_runs/audit_v5b2_2026-11-26/replay_t1116_pack_remote |
| fresh_sha256 | de212164208ebbf7972acbb5ac768bf79d50e7a450a8c96b5c93c9192497801a |
| replay_health_sha256 | dfdf90404c046f5684a1b7c95a17d6d9c2920fe0c06be64a4bb724c79109afd6 |
| pack_sha256 | a7f313044248e9c72ad951ab18051e3e9b52703bb11fe677c0d6a4cf0b27bc39 |
| side_files_sha256 | 7485 files, dd82f1dc5528491b201c6b4f8922848ddbae6190862d6379671c3562f217117b |
| cpu | AMD EPYC 7B13 64-Core Processor |
