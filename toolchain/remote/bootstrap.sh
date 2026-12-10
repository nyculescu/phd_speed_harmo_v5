#!/bin/bash
# Runs on the rented machine: system packages, the pinned Python, a venv installed from the hashed lock, the trainer's unit tests, then the acceptance checks (accept.sh). Safe to re-run.
# usage: bootstrap.sh CODE_DIR
set -euo pipefail
C=${1:?usage: bootstrap.sh CODE_DIR}
P=/home/catalin/work/phd
T=$P/phd_speed_harmo_v5b1_toolchain
PYV=$(cat "$C/toolchain/remote/python_version.txt")
H=$C/toolchain/requirements_hashed.txt
HS=$(sha256sum "$H" | cut -d" " -f1)
export DEBIAN_FRONTEND=noninteractive
SUDO=; [ "$(id -u)" = 0 ] || SUDO=sudo
export PATH=$HOME/.local/bin:$PATH
# A template's on-start build (onstart.sh) may still be running; the system packages and the Python it installed are reused below.
for i in $(seq 120); do [ -e $P/.onstart_running ] && kill -0 "$(cat $P/.onstart_running)" 2>/dev/null || break; [ "$i" = 1 ] && echo "waiting for the on-start build"; sleep 10; done

$SUDO apt-get update -qq
$SUDO apt-get install -y -qq --no-install-recommends ca-certificates curl tmux rsync procps libx11-6 libxext6 libxrender1 libgl1 libexpat1 libatomic1 >/dev/null
# The code hard-codes the laptop's paths (venv, runs), so the same layout is made here.
$SUDO mkdir -p $T $P/v5b1_runs/jobs
[ "$(id -u)" = 0 ] || $SUDO chown -R "$(id -un)" /home/catalin

pyv() { "$1" -c 'import platform; print(platform.python_version())' 2>/dev/null || true; }
# Only a venv that this script installed from this hashed lock carries the seal. Any other venv (an on-start build, another kit's) was installed
# without hash checks, and installing over it would check nothing, so it is neither used nor touched.
if [ -e $T/venv ] && [ "$(cat $T/venv/hashed_lock.sha256 2>/dev/null || true)" != "$HS" ]; then
  echo "the venv at $T/venv was not built from this snapshot's hashed lock: move it away when no job runs from it (mv $T/venv $T/venv.old) and re-run" >&2; exit 1
fi
fresh=
if [ -x $T/venv/bin/python ]; then
  # A venv on another patch version is not rebuilt here, so that nothing is deleted without a look.
  [ "$(pyv $T/venv/bin/python)" = "$PYV" ] || { echo "the venv at $T/venv runs Python $(pyv $T/venv/bin/python), the pin is $PYV: remove the venv and re-run" >&2; exit 1; }
else
  # The distribution's python3.14 is used only at the pinned patch version; otherwise uv fetches that exact standalone build.
  if $SUDO apt-get install -y -qq python3.14 python3.14-venv >/dev/null 2>&1 && [ "$(pyv /usr/bin/python3.14)" = "$PYV" ]; then
    PYB=/usr/bin/python3.14
  else
    command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
    uv python install "$PYV"
    PYB=$(uv python find "$PYV")
  fi
  "$PYB" -m venv $T/venv
  fresh=1
fi
# pip refuses any file whose SHA-256 is not listed for its pin, and any package the hashed lock does not list.
if ! $T/venv/bin/python -m pip install -q --require-hashes -r "$H" --extra-index-url https://download.pytorch.org/whl/cpu; then
  # A venv made in this run holds no finished install; under another name a re-run starts again from nothing.
  [ -z "$fresh" ] || { aside=$T/venv.failed.$(date +%s); mv $T/venv "$aside"; echo "the partial venv was moved to $aside" >&2; }
  echo "the hash-checked install failed" >&2; exit 1
fi
echo "$HS" > $T/venv/hashed_lock.sha256

cat > $T/env.sh <<'EOF'
unset SUMO_HOME
export OMP_NUM_THREADS=1
export PATH=/home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/venv/bin:$PATH
EOF

# The trainer's unit tests need no simulation; without cache or byte-code they leave the snapshot as shipped for the MANIFEST check.
(cd "$C" && unset SUMO_HOME && OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 $T/venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/test_train_per_cav.py tests/test_train_merge_coordinator.py tests/test_input_norm.py) || { echo "ACCEPT FAIL: trainer tests (exit $?)"; exit 1; }

# Last, so that the script's exit status is the checks'.
exec bash "$C/toolchain/remote/accept.sh" "$C"
