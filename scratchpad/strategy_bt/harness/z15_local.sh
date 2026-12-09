#!/bin/bash
# Run one local test session at a time with an immediate host-memory guard.
set -euo pipefail
repo=/home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=$repo/trading_data
cd "$repo"
cache=$TRADING_DATA_DIR/cache/z15_20261208
data_root=$(realpath -e -- "$TRADING_DATA_DIR")
[[ $(realpath -m -- "$cache/tmp") == "$data_root/cache/z15_20261208/tmp" ]]
mkdir -p -- "$cache/tmp"
exec 9>"$cache/tmp/test.lock"
flock -n 9
export TMPDIR=$cache/tmp XDG_CACHE_HOME=$cache PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 ARROW_NUM_THREADS=1
free -m
available() { awk '/^MemAvailable:/ {print $2}' /proc/meminfo; }
[[ $(available) -ge 3145728 ]]
setsid nice -n 19 ionice -c3 taskset -c 8-11 "$repo/.venv/bin/python" -B "$@" &
pid=$!
trap 'kill -TERM -- "-$pid" 2>/dev/null || true' EXIT
while kill -0 "$pid" 2>/dev/null; do
    if [[ $(available) -lt 3145728 ]]; then
        kill -KILL -- "-$pid" 2>/dev/null || true
        wait "$pid" || true
        free -m
        exit 125
    fi
    sleep 1
done
status=0
wait "$pid" || status=$?
trap - EXIT
free -m
exit "$status"
