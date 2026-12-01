#!/bin/bash
# vast.ai template on-start script: installs the system packages and the pinned Python in the background while the machine boots.
# Paste the whole file into the template's On-start Script field. It installs no Python package and makes no venv: bootstrap.sh builds the venv
# from the shipped hashed lock, so that pip checks every package file. The Python version is a copy of python_version.txt;
# tests/test_toolchain.py fails when it differs.
P=/home/catalin/work/phd
T=$P/phd_speed_harmo_v5b1_toolchain
build() {
  export DEBIAN_FRONTEND=noninteractive PATH=$HOME/.local/bin:$PATH
  apt-get update -qq && apt-get install -y -qq --no-install-recommends ca-certificates curl tmux rsync procps libx11-6 libxext6 libxrender1 libgl1 libexpat1 libatomic1
  command -v uv || curl -LsSf https://astral.sh/uv/install.sh | sh
  uv python install 3.14.4 && touch $T/ready
}
if [ ! -e $T/ready ]; then
  mkdir -p $T $P/v5b1_runs/jobs
  (trap '' HUP; build > $P/onstart.log 2>&1; rm -f $P/.onstart_running) &
  echo $! > $P/.onstart_running
fi
# The base image's own start-up, as in the stock template.
entrypoint.sh
