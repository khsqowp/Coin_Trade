#!/usr/bin/env bash
set -euo pipefail
repo=/home/noroot/CODE/Coin_Trade
[[ "${TRADING_DATA_DIR:-}" == "$repo/trading_data" && $# == 3 ]]
[[ "$3" =~ ^[0-9]+/[1-9][0-9]*$ ]]
cd "$repo"
exec .venv/bin/python -B scratchpad/strategy_bt/aws_sprint/ba1_batch.py \
    run "$1" "$2" --shard "$3"
