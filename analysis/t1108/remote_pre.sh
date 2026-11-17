#!/bin/bash
# T1108 machine 1, before any training (protocol §9). Runs on the rented machine (V483).
# Deploy first: REF=t1108/core DATA_EXTRA=<the MPC-F model> remote.sh deploy TARGET, then remote.sh code TARGET cce67f5 (T1107's
# code, for the identity check), and mirror T1107's stage_r/refs.json to v5b1_runs/t1108/stage_r/.
# usage: remote_pre.sh WORKERS PRICE_USD_H
# Progress in v5b1_runs/t1108/pre/status.txt. A failed check stops with STOPPED; a projected cost above the cap with ASK AUTHOR.
set -u
W=${1:?WORKERS}; PRICE=${2:?PRICE_USD_H}
P=/home/catalin/work/phd
T=$P/v5b1_runs/t1108
R=$T/pre
PY=$P/phd_speed_harmo_v5b1_toolchain/venv/bin/python
D=analysis/t1107
E=analysis/t1108
mkdir -p "$R"
unset SUMO_HOME
# PYTHONSAFEPATH: without it checks.py, started from $D, finds T1107's study.py before PYTHONPATH's
export OMP_NUM_THREADS=1 PYTHONSAFEPATH=1 PYTHONPATH=$PWD:$PWD/$E:$PWD/$D WORKERS=$W
say() { echo "$(date -u '+%F %T') $1" >> "$R/status.txt"; }
step() { say "start $1"; shift; "$@" >> "$R/run.log" 2>&1; rc=$?; say "end rc=$rc"; return $rc; }
must() { step "$@" || { say "STOPPED"; exit 1; }; }
sums() { (cd "$T" && find pre stage_r -type f ! -name SHA256SUMS ! -path '*/rd/*' -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 sha256sum > pre/SHA256SUMS); }
trap sums EXIT
lscpu | sed -n 's/^Model name: *//p' | head -1 > "$R/cpu"
say "code $(cat COMMIT) cpu $(cat "$R/cpu")"
[ "$($PY -c 'import study; print(study.RUNS.name)')" = t1108 ] || { say "STOPPED: the study module on the path is not t1108's"; exit 1; }
must "unit tests" $PY -m pytest tests/test_t1108.py tests/test_t1108_study.py tests/test_freeway_environments.py -q -p no:cacheprovider
must "shipped data: MPC-F model and scenario table" $PY $D/checks.py data "$R"
must "T3 stored rows and new paths" $PY $D/checks.py t3 "$R"
must "identity with T1107's code" $PY $D/checks.py identity "$R" "$P/code/cce67f5"
must "hybrid at offset 0 is 3ex2, at offset -1 is not" $PY $E/checks8.py hzero "$R"
must "smoke in training mode" $PY $E/checks8.py smoke "$R"
if ! step "timing" $PY $E/checks8.py timing "$R" "$PRICE"; then
  say "ASK AUTHOR: timing failed or the projected cost passes the cap (timing.json)"; exit 3
fi
say "DONE"
