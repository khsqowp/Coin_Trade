#!/bin/bash
# L4 monitor: one foreground window. usage: goal_watch.sh SECONDS
# - new QUEUE.txt entries -> preflight (verdict in preflight/)
# - new QUEUE_DONE.txt entries -> print STATUS, run.log tail, out sizes, NaN check
set -u
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data
S=/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/goal_runner
G=/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223
ST=$G/monitor_state; mkdir -p "$ST"; touch "$ST/queue_seen" "$ST/done_seen"
END=$(( $(date +%s) + ${1:-540} ))
while [ "$(date +%s)" -lt "$END" ]; do
  date '+%F %T %Z'
  if [ -f "$G/QUEUE.txt" ]; then
    while read -r w j rest; do
      [ -n "${w:-}" ] || continue; k="$w $j"
      grep -qxF "$k" "$ST/queue_seen" && continue
      echo "NEW QUEUE: $k"
      "$S/preflight.sh" "$w" "$j" | head -1 | sed 's/^/  preflight: /'
      echo "$k" >> "$ST/queue_seen"
    done < "$G/QUEUE.txt"
  fi
  if [ -f "$G/QUEUE_DONE.txt" ]; then
    while read -r w j rest; do
      [ -n "${w:-}" ] || continue; k="$w $j"
      grep -qxF "$k" "$ST/done_seen" 2>/dev/null && continue
      R=$G/results/$w/$j; [ -f "$R/STATUS" ] || continue
      echo "NEW DONE: $w $j $rest"
      echo "  STATUS: $(cat "$R/STATUS" 2>/dev/null || echo missing)"
      echo "  run.log tail:"; tail -n 5 "$R/run.log" 2>/dev/null | sed 's/^/    /'
      echo "  out:"; find "$R" -type f -printf '    %s %p\n' 2>/dev/null | head -30
      echo "  NaN-only check:"; find "$R" -type f \( -name '*.csv' -o -name '*.json' -o -name '*.txt' \) -exec sh -c 'grep -lq "nan\|NaN" "$1" && n=$(grep -ci "nan" "$1") && t=$(wc -l < "$1") && echo "    $1 nan_lines=$n of $t"' _ {} \; 2>/dev/null | head -10
      echo "$k" >> "$ST/done_seen"
    done < "$G/QUEUE_DONE.txt"
  fi
  sleep "${POLL:-30}"
done
echo "window-end $(date '+%F %T %Z')"
