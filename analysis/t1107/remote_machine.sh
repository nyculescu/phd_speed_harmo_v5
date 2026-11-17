#!/bin/bash
# T1107 work on one rented machine (protocol §5, §6; V576: machines of any CPU model that prove identical numbers). Runs from the
# deployed run commit. Machine 1's outputs must be mirrored first: stage_r/refs.json (for train), pre/t3_newpath.jsonl;
# for policies also policies.sha256 and the 30 final policies (policy_manifest.py).
# usage: remote_machine.sh check W               data, T3 and T3 new paths against machine 1; required once per code commit
#        remote_machine.sh train M W REFS_SHA256 M's 5 learners and their checks (ONLY="2" starts only those learners; the checks
#                                                run once all 5 have finished)
#        remote_machine.sh rules K W             the rule and no-control runs of scenario slice K (0-5)
#        remote_machine.sh policies K W          the policy runs of slice K, once the 30 policies match policies.sha256
# Progress in v5b1_runs/t1107/machine/status.txt. A failed check, a second crash of a learner or a training-check fault stops with STOPPED.
set -u
MODE=${1:?MODE}; ID=${2:?ID}; W=${3:-}
[ "$MODE" = check ] && W=$ID
: "${W:?WORKERS}"
P=/home/catalin/work/phd
STUDY=${STUDY:-t1107}     # another study brings its own study.py; the scripts here run on it unchanged
T=$P/v5b1_runs/$STUDY
R=$T/machine
PY=$P/phd_speed_harmo_v5b1_toolchain/venv/bin/python
D=analysis/t1107
mkdir -p "$R"
unset SUMO_HOME
# PYTHONSAFEPATH: without it a script started from $D finds that folder's study.py before PYTHONPATH's
export OMP_NUM_THREADS=1 PYTHONSAFEPATH=1 PYTHONPATH=$PWD:$PWD/analysis/$STUDY:$PWD/$D WORKERS=$W
say() { echo "$(date -u '+%F %T') $1" >> "$R/status.txt"; }
step() { say "start $1"; shift; "$@" >> "$R/run.log" 2>&1; rc=$?; say "end rc=$rc"; return $rc; }
stop() { say "STOPPED: $1"; exit 1; }
must() { step "$@" || stop "$1"; }
sums() { (cd "$T" && find machine train_* eval stage_r/refs.json pre/t3_newpath.jsonl policies.sha256 -type f ! -name SHA256SUMS ! -path '*/rd/*' \
  -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 sha256sum > machine/SHA256SUMS); }
trap sums EXIT
(( BASH_VERSINFO[0] > 5 || (BASH_VERSINFO[0] == 5 && BASH_VERSINFO[1] >= 1) )) || stop "bash $BASH_VERSION, wait -n -p needs 5.1"
CPU=$(lscpu | sed -n 's/^Model name: *//p' | head -1)
[ -n "$CPU" ] || stop "no CPU model from lscpu"
if [ -f "$R/cpu" ] && [ "$(cat "$R/cpu")" != "$CPU" ]; then stop "CPU model changed on this machine ($(cat "$R/cpu") -> $CPU)"; fi
echo "$CPU" > "$R/cpu"
CODE=$(cat COMMIT)
[ "$($PY -c 'import study; print(study.RUNS.name)')" = "$STUDY" ] || stop "the study module on the path is not $STUDY's"
say "code $CODE cpu $CPU mode $MODE $ID"
OK=$R/checked_$CODE
REFS=$T/stage_r/refs.json
drops() { say "dropped scenarios, $1 slice $ID: $($PY -c 'import json, sys; print(len(json.load(open(sys.argv[1]))["dropped_scenarios"]))' "$T/eval/drops_$1_$ID.json")"; }
need_check() { [ -f "$OK" ] || stop "no identity checks for code $CODE on this machine (run: check W)"; }

train() {     # learner; event files of an earlier start are moved aside, never mixed in (round 1, V424)
  local d=$T/train_$M
  [ -d "$d/tb/C$1" ] && mv "$d/tb/C$1" "$d/tb/C$1.old_$(date +%s)"
  $PY -m v5b2.freeway.train_per_cav train --out "$d" --learner "$1" --updates 500 --n-envs 3 --gamma 0.933 --lam 0.967 \
    --levels "$($PY -c 'import json, study; print(json.dumps(list(study.LEVELS)))')" --net-seed 20261205 --env "$ENVJ" 2>&1 | grep -av '^Warning' >> "$R/train_${M}_$1.log"
  return ${PIPESTATUS[0]}
}

case $MODE in
  check)
    [ -f "$T/pre/t3_newpath.jsonl" ] || stop "no machine-1 new-path rows at $T/pre/t3_newpath.jsonl"
    must "shipped data" $PY $D/checks.py data "$R"
    must "T3 on this machine" $PY $D/checks.py t3 "$R"
    must "T3 new paths against machine 1" $PY $D/checks.py compare "$R" "$T/pre/t3_newpath.jsonl"
    touch "$OK" ;;
  train)
    M=$ID; WANT=${4:?REFS_SHA256}
    need_check
    [ -f "$REFS" ] || stop "no stage R references at $REFS"
    [ "$(sha256sum < "$REFS" | cut -d' ' -f1)" = "$WANT" ] || stop "refs.json SHA-256 differs from $WANT"
    ENVJ=$($PY -c "import json, sys, study; print(json.dumps(study.env_for('$M', json.load(open(sys.argv[1]))['refs'])))" "$REFS")
    [ -n "$ENVJ" ] || stop "no training settings from env_for"
    if [ ! -f "$T/train_$M/done" ]; then
      say "start training $M"
      declare -A who=()
      for L in ${ONLY:-0 1 2 3 4}; do     # a learner whose config is written finished before a restart of this script
        if [ -f "$T/train_$M/C${L}_config.json" ]; then say "$M learner $L already done"; else train $L & who[$!]=$L; fi
      done
      while [ ${#who[@]} -gt 0 ]; do
        wait -n -p pid; rc=$?
        L=${who[$pid]}; unset "who[$pid]"
        [ $rc -eq 0 ] && { say "$M learner $L done"; continue; }
        if [ -f "$R/crashed_${M}_$L" ]; then     # the count survives a restart of this script
          say "$M learner $L failed twice, stopping the others"
          pkill -TERM -f "train_per_cav train --out $T/train_$M "; wait
          stop "$M learner $L failed twice"
        fi
        touch "$R/crashed_${M}_$L"
        say "$M learner $L crashed, rc=$rc, restarting with the same seeds"
        train $L & who[$!]=$L
      done
      if ls "$T/train_$M"/C{0,1,2,3,4}_config.json > /dev/null 2>&1; then
        must "training checks $M" $PY $D/tbcheck.py "$T/train_$M" "$M" "$REFS"
        touch "$T/train_$M/done"
      else
        say "$M: learners ${ONLY:-all} finished; checks wait for the other learners"
      fi
    fi ;;
  rules)
    need_check
    must "rules and no control, slice $ID" $PY $D/evaluate_slice.py rules "$ID" "$T/eval" "$W"
    drops rules ;;
  policies)
    need_check
    must "policies against policies.sha256" bash -c "cd '$T' && sha256sum -c --quiet policies.sha256"
    must "policies, slice $ID" $PY $D/evaluate_slice.py policies "$ID" "$T/eval" "$W"
    drops policies ;;
  *) say "unknown mode $MODE"; exit 2 ;;
esac
say "DONE $MODE $ID"
