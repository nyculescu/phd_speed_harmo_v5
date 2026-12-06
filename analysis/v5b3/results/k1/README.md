# K1 results

Run of `analysis/v5b3/k1.py` at commit `53b7a91` on one rented machine (AMD EPYC 7B13, 29 workers), protocol `docs/local/research/protocols/v5b3_k1.md` (final, V803). Decision: KILL (V810).

- `k1.jsonl`: the 340 rows (20 seeds × θ0 and 16 candidates).
- `c0.json`, `c1.jsonl`: the calibration run and the check run on seed 7,526,000.
- `sigma.json`: flip fraction by σ and the chosen σ.
- `policies.json`: the candidates' paths on the machine and their SHA-256.
- `reading.json`: the reading; `drops.json`: failed and dropped runs (none).
- `SHA256SUMS`: sums taken on the machine for all 25 output files, including the policy files and `c0_obs.npy`, which are not tracked here (`/home/catalin/work/phd/v5b1_runs/v5b3_k1_remote`).
- `job_k1.sh`: the job as run; `job_k1_without_sumo_warnings.log`: its log without SUMO's per-vehicle warnings (the full log's SHA-256 is `331b251f...` in the data folder's `job/SHA256SUMS`).

The tracked copies equal the machine's files (checked against `SHA256SUMS`); the reading recomputed on the laptop equals `reading.json` byte for byte.
