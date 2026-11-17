#!/bin/bash
# T1107 machine 1, before any training (protocol §9 items 1-8, then stage R §4). Runs on the rented machine (V483).
# Deploy first: REF=t1107/core DATA_EXTRA="$P/v5b1_runs/planb_s56_remote/jobs/mpcf_da8e9f8e5b59.pt" remote.sh deploy TARGET,
# then remote.sh code TARGET 07cb891 (the old code for the identity check).
# usage: remote_pre.sh WORKERS PRICE_USD_H
# Progress in v5b1_runs/t1107/pre/status.txt. Any failed check stops with STOPPED; a projected cost above the cap stops with ASK AUTHOR.
set -u
W=${1:?WORKERS}; PRICE=${2:?PRICE_USD_H}
P=/home/catalin/work/phd
R=$P/v5b1_runs/t1107/pre
PY=$P/phd_speed_harmo_v5b1_toolchain/venv/bin/python
D=analysis/t1107
mkdir -p "$R"
unset SUMO_HOME
export OMP_NUM_THREADS=1 PYTHONPATH=$PWD:$PWD/$D WORKERS=$W
say() { echo "$(date -u '+%F %T') $1" >> "$R/status.txt"; }
step() { say "start $1"; shift; "$@" >> "$R/run.log" 2>&1; rc=$?; say "end rc=$rc"; return $rc; }
must() { step "$@" || { say "STOPPED"; exit 1; }; }
sums() { (cd "$P/v5b1_runs/t1107" && find pre stage_r -type f ! -name SHA256SUMS ! -path '*/rd/*' -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 sha256sum > pre/SHA256SUMS); }
trap sums EXIT
lscpu | sed -n 's/^Model name: *//p' | head -1 > "$R/cpu"
say "code $(cat COMMIT) cpu $(cat "$R/cpu")"
must "unit tests" $PY -m pytest tests/test_t1107.py tests/test_freeway_vehicles.py tests/test_freeway_environments.py -q -p no:cacheprovider
must "shipped data: MPC-F model and scenario table" $PY $D/checks.py data "$R"
must "T3 stored rows and new paths" $PY $D/checks.py t3 "$R"
must "identity with the old code" $PY $D/checks.py identity "$R" "$P/code/07cb891"
must "T0 truck-ALKS" $PY $D/checks.py t0 "$R"
must "gate T-D8, ramp and slowdown" $PY $D/checks.py gate "$R"
must "smoke in training mode" $PY $D/checks.py smoke "$R"
if ! step "timing" $PY $D/checks.py timing "$R" "$PRICE"; then
  say "ASK AUTHOR: timing failed or the projected cost passes the cap (timing.json)"; exit 3
fi
must "stage R" $PY $D/stage_r.py run "$P/v5b1_runs/t1107/stage_r" "$W"
say "DONE"
