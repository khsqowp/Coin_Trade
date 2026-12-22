#!/bin/bash
# Waits for the running chunk (pid $1), then runs the remaining D1 cell chunks sequentially.
cd /home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness
while kill -0 "$1" 2>/dev/null; do sleep 5; done
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data
OUT=/home/noroot/CODE/Coin_Trade/trading_data/cache/d1_diag
for range in "1220 2440" "2440 3660" "3660 4880"; do
  set -- $range
  /home/noroot/bin/safe_run /home/noroot/CODE/Coin_Trade/.venv/bin/python3 D1_diag_cells.py "$OUT" --start "$1" --stop "$2" --workers 4
done
echo ALLDONE
