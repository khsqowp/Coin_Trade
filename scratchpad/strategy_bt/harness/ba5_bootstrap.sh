#!/usr/bin/env bash
# EC2 user data. The launcher prepends arguments from its validated plan.
set -euo pipefail
trap '/sbin/shutdown -P now' EXIT
[[ $# == 6 && "$4" =~ ^ba5-[a-z0-9-]{1,48}$ && "$5" =~ ^[0-9]+$ && "${BA5_WORKER_APPROVAL_SHA256:-}" =~ ^[0-9a-f]{64}$ ]]
repo=/home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR="$repo/trading_data"
[[ $(readlink "$TRADING_DATA_DIR") == /mnt/hdd2tb/trading_data ]]
[[ $(realpath "$TRADING_DATA_DIR") == /mnt/hdd2tb/trading_data ]]
[[ -d "$TRADING_DATA_DIR" && -x "$repo/.venv/bin/python" ]]
remaining=$(( $5 - $(date +%s) ))
[[ $remaining -gt 0 ]]
# Independent watchdog, even if the Python worker or cloud-init hangs.
systemd-run --quiet --unit="ba5-poweroff-$4" --on-active="${remaining}s" /sbin/shutdown -P now
cd "$repo"
runtime="$TRADING_DATA_DIR/cache/ba5_worker/$4"
[[ ! -L "$TRADING_DATA_DIR/cache" && ! -L "$TRADING_DATA_DIR/cache/ba5_worker" ]]
mkdir -p "$TRADING_DATA_DIR/cache/ba5_worker"
mkdir -m 700 "$runtime"
export TMPDIR="$runtime" XDG_CACHE_HOME="$runtime" NUMBA_CACHE_DIR="$runtime"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
# The trusted AMI contains the BA5 verifier and exact planned source tree.
.venv/bin/python -B scratchpad/strategy_bt/harness/ba5_worker.py "$@" "$BA5_WORKER_APPROVAL_SHA256"
