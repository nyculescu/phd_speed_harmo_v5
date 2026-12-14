# v5.B.2: coordinated control on a multi-bottleneck freeway

PhD thesis: "Adaptive driving algorithms for intelligent road traffic systems".
v5.B.2 is the primary PhD line. It continues v5.B.1, which was frozen at tag `v5b1-final` on 2026-11-16 (V548);
branch `v5b2` was created from that tag and the package `v5b` was renamed `v5b2`.

## Status
```
v5.B.1 ─► tag v5b1-final ─► v5b2 clean-up ─► baseline-v6 (T1116 benchmark) ─► writing: thesis + 2 papers
                                                                                  ▲ here
```
Algorithm work stopped on 2026-11-19 (V684). The evidence base for the writing is tag `baseline-v6` on branch
`t1116/core` (V685). Decisions are logged in `docs/local/decisions.md`.

## Layout
| Path | Content |
|---|---|
| `v5b2/` | the Python package: `freeway/` (plant, controllers, environments, evaluation, training), `bottleneck/`, `sim/` (runner, paths), `ops/` (CPU guard) |
| `tests/` | pytest suite; `test_toolchain.py` pins the toolchain |
| `analysis/` | study readers and their stored summaries |
| `toolchain/` | pinned requirements, the rented-machine kit (`remote/`), ops and writing helpers |
| `docs/local/` | decision log, protocols, audits and records; on disk only, gitignored (V547) |
| `docs/my_thesis/`, `docs/my_papers/` | thesis and paper drafts |

## Running
```bash
unset SUMO_HOME; export OMP_NUM_THREADS=1
/home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/venv/bin/python -m pytest
```
Simulations run on rented machines (V483); see `toolchain/remote/README.md`.

## History
Branch `v5b1` started with empty history on 2026-10-13; `v5b2` continues it from `v5b1-final`. Earlier work is
archived on `claude/v5b-core`, `claude/day-pattern-core`, `claude/vsl-lab-core` and `main`; see `CLAUDE.md`
(Repo state). Code ported from them is recorded in the commit that ports it.
