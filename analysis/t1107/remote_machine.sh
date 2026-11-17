#!/bin/bash
# T1107 one training machine (protocol §5, §6). Runs on the rented machine (V483), from the deployed run commit.
# Deploy with stage R's references: DATA_EXTRA="$P/v5b1_runs/t1107/stage_r/refs.json $P/v5b1_runs/planb_s56_remote/jobs/mpcf_da8e9f8e5b59.pt"
# usage: remote_machine.sh train M WORKERS      T3 here (for the cross-machine compare), M's 5 learners, its checks, then its slice of the
#                                               rule and no-control runs (slice = M's index - 1)
#        remote_machine.sh policies M WORKERS   the policy runs of the same slice, once all 30 final policies are mirrored here
# Progress in v5b1_runs/t1107/M/status.txt. A second crash of a learner, or a training-check fault, stops with STOPPED.
set -u
MODE=${1:?MODE}; M=${2:?M}; W=${3:?WORKERS}
P=/home/catalin/work/phd
T=$P/v5b1_runs/t1107
R=$T/$M
PY=$P/phd_speed_harmo_v5b1_toolchain/venv/bin/python
D=analysis/t1107
K=$(( ${M#M} - 1 ))
mkdir -p "$R"
unset SUMO_HOME
export OMP_NUM_THREADS=1 PYTHONPATH=$PWD:$PWD/$D WORKERS=$W
say() { echo "$(date -u '+%F %T') $1" >> "$R/status.txt"; }
step() { say "start $1"; shift; "$@" >> "$R/run.log" 2>&1; rc=$?; say "end rc=$rc"; return $rc; }
must() { step "$@" || { say "STOPPED"; exit 1; }; }
sums() { (cd "$T" && find "$M" "train_$M" "eval" -type f ! -path '*/rd/*' -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 sha256sum > "$M/SHA256SUMS"); }
trap sums EXIT
CPU=$(lscpu | sed -n 's/^Model name: *//p' | head -1)
if [ -f "$R/cpu" ] && [ "$(cat "$R/cpu")" != "$CPU" ]; then say "STOPPED: CPU model changed ($(cat "$R/cpu") -> $CPU)"; exit 1; fi
echo "$CPU" > "$R/cpu"
say "code $(cat COMMIT) cpu $CPU mode $MODE"
REFS=$T/stage_r/refs.json

train() {     # learner; event files of an earlier start are moved aside, never mixed in (round 1, V424)
  local d=$T/train_$M
  [ -d "$d/tb/C$1" ] && mv "$d/tb/C$1" "$d/tb/C$1.old_$(date +%s)"
  $PY -m v5b2.freeway.train_per_cav train --out "$d" --learner "$1" --updates 500 --n-envs 3 --gamma 0.933 --lam 0.967 \
    --levels "$($PY -c 'import json, study; print(json.dumps(list(study.LEVELS)))')" --net-seed 20261205 --env "$ENVJ" 2>&1 | grep -av '^Warning' >> "$R/train_$1.log"
  return ${PIPESTATUS[0]}
}

if [ "$MODE" = train ]; then
  [ -f "$REFS" ] || { say "STOPPED: no stage R references at $REFS"; exit 1; }
  must "T3 on this machine" $PY $D/checks.py t3 "$R"
  ENVJ=$($PY -c "import json, sys, study; print(json.dumps(study.env_for('$M', json.load(open(sys.argv[1]))['refs'])))" "$REFS")
  if [ ! -f "$T/train_$M/done" ]; then
    say "start training $M"
    declare -A who=() tried=()
    for L in 0 1 2 3 4; do train $L & who[$!]=$L; done
    while [ ${#who[@]} -gt 0 ]; do
      wait -n -p pid; rc=$?
      L=${who[$pid]}; unset "who[$pid]"
      [ $rc -eq 0 ] && { say "$M learner $L done"; continue; }
      if [ -n "${tried[$L]:-}" ]; then say "$M learner $L failed twice, STOPPED"; exit 3; fi
      tried[$L]=1
      say "$M learner $L crashed, rc=$rc, restarting with the same seeds"
      train $L & who[$!]=$L
    done
    must "training checks $M" $PY $D/tbcheck.py "$T/train_$M" "$M" "$REFS"
    touch "$T/train_$M/done"
  fi
  must "rules and no control, slice $K" $PY $D/evaluate_slice.py rules "$K" "$T/eval" "$W"
elif [ "$MODE" = policies ]; then
  must "policies, slice $K" $PY $D/evaluate_slice.py policies "$K" "$T/eval" "$W"
else
  say "unknown mode $MODE"; exit 2
fi
say "DONE $MODE"
