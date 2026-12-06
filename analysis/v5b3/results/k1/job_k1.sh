cd -P /home/catalin/work/phd/code/53b7a91 || exit 1
. /home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/env.sh
export PYTHONPATH=$PWD
if [ -f toolchain/remote/manifest.py ]; then python toolchain/remote/manifest.py . || exit 1; else sha256sum -c --quiet MANIFEST || { echo "STOPPED: the code differs from its MANIFEST"; exit 1; }; fi
OUT=/home/catalin/work/phd/v5b1_runs/v5b3_k1; W=29; cat COMMIT; date -u; python analysis/v5b3/k1.py pinned && python analysis/v5b3/k1.py calib $OUT && python analysis/v5b3/k1.py check $OUT $W && python analysis/v5b3/k1.py run $OUT $W && python analysis/v5b3/k1.py read $OUT; rc=$?; echo "K1 EXIT $rc"; date -u; (cd $OUT && find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS); echo "SUMS DONE $(wc -l < $OUT/SHA256SUMS) files"
