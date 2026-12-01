# Replay of the 7,500 nominal benchmark runs with the measurement pack and the step trace

Post hoc and report-only (audit decisions V765, V774, V785, V786). Run with `analysis/t1116/replay_health.py` at `f773abc` on one rented AMD EPYC 7B13; read with `analysis/t1116/brake_classes.py`. The fresh rows, the side files and the full logs (1.9 GB) are in `v5b1_runs/audit_v5b2_2026-11-26/replay_t1116_pack_remote/`, outside the repository.

| File | What it holds |
|---|---|
| `first_look.json`, `look_without_sumo_warnings.log` | the first look on the 300 runs of the 20 lowest seeds |
| `replay_health.json`, `replay_without_sumo_warnings.log` | the identity verdict of the full run, written on the machine |
| `compare_laptop.log` | the same comparison made again on the laptop against `baseline_v6/eval_all` |
| `pack.json`, `wall.jsonl`, `perf.log` | the instruments switched on, the run's timing, the machine's load every five minutes |
| `brake_classes.json`, `brake_classes.md`, `brake_classes_read.log` | the readings R1, R1b, R2 and R3 on 499 scenarios |
| `diag_7526361/` | the one differing row run again on the machine: without and with the instruments, and with the code at tag `baseline-v6` |

The logs keep every line except SUMO's per-vehicle warnings.
