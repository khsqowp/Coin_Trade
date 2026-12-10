#!/usr/bin/env bash
# Executed by the user-data loader after all three bootstrap objects are verified.
set -euo pipefail
set +x
umask 077
repo=/home/noroot/CODE/Coin_Trade
cd "$Z12_JOB_ROOT"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export ARROW_NUM_THREADS=1
run() {
    python3.12 -B z12_cloud_io.py download || return $?
    python3.12 -B z12_cloud_io.py extract || return $?
    harness=$repo/scratchpad/strategy_bt/harness
    python3.12 -B -m venv "$repo/.venv" || return $?
    "$repo/.venv/bin/python" -B -m pip install --only-binary=:all: --no-deps \
        --requirement "$harness/z12_requirements.txt" || return $?
    "$repo/.venv/bin/python" -B -m pip check || return $?
    "$repo/.venv/bin/python" -B "$harness/z20_run.py" "$Z12_JOB_ROOT/inputs" "$Z12_JOB_ROOT/inputs/batch.json" "$Z12_JOB_ROOT/results" \
        --workers "$(getconf _NPROCESSORS_ONLN)"
}
# Guard each setup stage because invoking a function in an OR list suppresses errexit.
code=0
run >results/run.log 2>&1 || code=$?
python3.12 -B z12_cloud_io.py upload
exit "$code"
