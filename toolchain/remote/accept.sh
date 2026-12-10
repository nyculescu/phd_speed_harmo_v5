#!/bin/bash
# Acceptance checks of a deployed copy on this machine; bootstrap.sh runs them after the build. Safe to re-run.
# ACCEPT PASS is printed only when every check passed; a check that could not be made counts as failed.
# usage: accept.sh CODE_DIR [OUT_DIR]
# PY names the interpreter (default: the toolchain venv's).
set -euo pipefail
C=${1:?usage: accept.sh CODE_DIR [OUT_DIR]}
PY=${PY:-/home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/venv/bin/python}
OUT=${2:-/home/catalin/work/phd/v5b1_runs/accept_$(hostname)}
unset SUMO_HOME
export OMP_NUM_THREADS=1 PATH="$(dirname "$PY"):$PATH"
cd -P "$C"
export PYTHONPATH=$PWD

check() {
  local name=$1; shift
  "$@" || { echo "ACCEPT FAIL: $name (exit $?)"; exit 1; }
}
first_line() { local out; out=$("$@") && printf '%s\n' "${out%%$'\n'*}"; }

# Only a git checkout with neither COMMIT nor MANIFEST is exempt; any other copy must be a whole shipped snapshot.
if [ ! -e .git ] || [ -e COMMIT ] || [ -e MANIFEST ]; then check "shipped files equal MANIFEST" $PY toolchain/remote/manifest.py .; fi
check "imports" $PY -c "import os, sys, torch, numpy, libsumo; print('python', sys.version.split()[0], 'torch', torch.__version__, 'numpy', numpy.__version__, 'threads', os.cpu_count())"
check "netconvert" first_line "$(dirname "$PY")/netconvert" --version
check "pinned toolchain and round 1 tests" $PY -m pytest -q tests/test_toolchain.py tests/test_round1.py
# Rows stored on the laptop must reproduce on every key; a difference means this CPU or build gives other numbers.
check "stored rows reproduce" $PY analysis/round1/checks1.py rows "$OUT"
# The benchmark line's stored rows (T1107 §9.3), from the tracked copies in analysis/t1107/data.
check "benchmark stored rows reproduce" env PYTHONPATH="$PWD:$PWD/analysis/t1107" $PY analysis/t1107/checks.py t3 "$OUT"
# Three envs, so that the update takes a gradient step; without --envs it is the recorded run, which takes none.
check "training fingerprint" $PY toolchain/remote/fingerprint.py "$OUT" --envs 3 --check toolchain/remote/fingerprint.ref
# Containers often see every host thread but may use only their cgroup quota; worker counts must follow the quota.
# cgroup v2 keeps it in cpu.max; v1 in cpu/cpu.cfs_quota_us and cpu/cpu.cfs_period_us, with -1 for no quota.
CG=${CGROUP_ROOT:-/sys/fs/cgroup}
q=$(awk '$1 != "max" {printf "%.1f", $1 / $2}' "$CG/cpu.max" 2>/dev/null || true)
if [ -z "$q" ] && [ ! -e "$CG/cpu.max" ]; then
  q=$(paste "$CG/cpu/cpu.cfs_quota_us" "$CG/cpu/cpu.cfs_period_us" 2>/dev/null | awk '$1 > 0 && $2 > 0 {printf "%.1f", $1 / $2}' || true)
fi
echo "ACCEPT PASS: ${q:-all} CPUs allocated of $(getconf _NPROCESSORS_ONLN) visible, code $(basename "$PWD")"
