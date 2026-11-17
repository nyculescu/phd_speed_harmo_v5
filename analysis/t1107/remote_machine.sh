#!/bin/bash
# T1107 one training machine (protocol §5, §6). Runs on the rented machine (V483), from the deployed run commit.
# Deploy with machine 1's outputs: DATA_EXTRA="$P/v5b1_runs/t1107/stage_r/refs.json $P/v5b1_runs/t1107/pre/t3_newpath.jsonl
#   $P/v5b1_runs/t1107/pre/cpu $P/v5b1_runs/planb_s56_remote/jobs/mpcf_da8e9f8e5b59.pt"; for the policy slice also
#   policies.sha256 (policy_manifest.py) and the 30 final policies.
# usage: remote_machine.sh train M WORKERS REFS_SHA256   data and T3 checks, M's 5 learners, its checks, then its slice of the rule and
#                                                       no-control runs (slice = M's index - 1)
#        remote_machine.sh policies M WORKERS           the policy runs of the same slice, once the 30 policies match policies.sha256
# Progress in v5b1_runs/t1107/M/status.txt. A failed check, a second crash of a learner or a training-check fault stops with STOPPED.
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
stop() { say "STOPPED: $1"; exit 1; }
must() { step "$@" || stop "$1"; }
sums() { (cd "$T" && find "$M" "train_$M" eval stage_r/refs.json pre/t3_newpath.jsonl pre/cpu policies.sha256 -type f ! -name SHA256SUMS ! -path '*/rd/*' \
  -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 sha256sum > "$M/SHA256SUMS"); }
trap sums EXIT
(( BASH_VERSINFO[0] > 5 || (BASH_VERSINFO[0] == 5 && BASH_VERSINFO[1] >= 1) )) || stop "bash $BASH_VERSION, wait -n -p needs 5.1"
CPU=$(lscpu | sed -n 's/^Model name: *//p' | head -1)
[ -n "$CPU" ] || stop "no CPU model from lscpu"
[ -f "$T/pre/cpu" ] || stop "no machine-1 CPU model at $T/pre/cpu"
[ "$CPU" = "$(cat "$T/pre/cpu")" ] || stop "CPU model $CPU differs from machine 1's $(cat "$T/pre/cpu") (one CPU model per comparison)"
say "code $(cat COMMIT) cpu $CPU mode $MODE"
REFS=$T/stage_r/refs.json
drops() { say "dropped scenarios, slice $K $1: $($PY -c 'import json, sys; print(len(json.load(open(sys.argv[1]))["dropped_scenarios"]))' "$T/eval/drops_$1_$K.json")"; }

train() {     # learner; event files of an earlier start are moved aside, never mixed in (round 1, V424)
  local d=$T/train_$M
  [ -d "$d/tb/C$1" ] && mv "$d/tb/C$1" "$d/tb/C$1.old_$(date +%s)"
  $PY -m v5b2.freeway.train_per_cav train --out "$d" --learner "$1" --updates 500 --n-envs 3 --gamma 0.933 --lam 0.967 \
    --levels "$($PY -c 'import json, study; print(json.dumps(list(study.LEVELS)))')" --net-seed 20261205 --env "$ENVJ" 2>&1 | grep -av '^Warning' >> "$R/train_$1.log"
  return ${PIPESTATUS[0]}
}

if [ "$MODE" = train ]; then
  WANT=${4:?REFS_SHA256}
  [ -f "$REFS" ] || stop "no stage R references at $REFS"
  [ "$(sha256sum < "$REFS" | cut -d' ' -f1)" = "$WANT" ] || stop "refs.json SHA-256 differs from $WANT"
  must "shipped data" $PY $D/checks.py data "$R"
  must "T3 on this machine" $PY $D/checks.py t3 "$R"
  must "T3 new paths against machine 1" $PY $D/checks.py compare "$R" "$T/pre/t3_newpath.jsonl"
  ENVJ=$($PY -c "import json, sys, study; print(json.dumps(study.env_for('$M', json.load(open(sys.argv[1]))['refs'])))" "$REFS")
  [ -n "$ENVJ" ] || stop "no training settings from env_for"
  if [ ! -f "$T/train_$M/done" ]; then
    say "start training $M"
    declare -A who=()
    for L in 0 1 2 3 4; do     # a learner whose config is written finished before a restart of this script
      if [ -f "$T/train_$M/C${L}_config.json" ]; then say "$M learner $L already done"; else train $L & who[$!]=$L; fi
    done
    while [ ${#who[@]} -gt 0 ]; do
      wait -n -p pid; rc=$?
      L=${who[$pid]}; unset "who[$pid]"
      [ $rc -eq 0 ] && { say "$M learner $L done"; continue; }
      if [ -f "$R/crashed_$L" ]; then     # the count survives a restart of this script
        say "$M learner $L failed twice, stopping the others"
        pkill -TERM -f "train_per_cav train --out $T/train_$M "; wait
        stop "learner $L failed twice"
      fi
      touch "$R/crashed_$L"
      say "$M learner $L crashed, rc=$rc, restarting with the same seeds"
      train $L & who[$!]=$L
    done
    must "training checks $M" $PY $D/tbcheck.py "$T/train_$M" "$M" "$REFS"
    touch "$T/train_$M/done"
  fi
  must "rules and no control, slice $K" $PY $D/evaluate_slice.py rules "$K" "$T/eval" "$W"
  drops rules
elif [ "$MODE" = policies ]; then
  must "policies against policies.sha256" bash -c "cd '$T' && sha256sum -c --quiet policies.sha256"
  must "policies, slice $K" $PY $D/evaluate_slice.py policies "$K" "$T/eval" "$W"
  drops policies
else
  say "unknown mode $MODE"; exit 2
fi
say "DONE $MODE"
