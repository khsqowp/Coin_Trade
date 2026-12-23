#!/usr/bin/env bash
# E6: BitMEX public REST funding history (no key, no login), window 2016-05-01 .. 2019-12-31 inclusive.
# <=1 req/s; stops on 401/403/429 or any non-200. Raw JSON pages kept per symbol.
set -u
D=/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/E6_dl/bitmex_funding
LOG=$D/fetch.log; : > "$LOG"
for sym in XBTUSD ETHUSD; do
  start=0
  while :; do
    url="https://www.bitmex.com/api/v1/funding?symbol=$sym&count=500&start=$start&reverse=false&startTime=2016-05-01T00:00:00.000Z&endTime=2020-01-01T00:00:00.000Z"
    out=$D/${sym}_start$start.json
    code=$(curl -sS -o "$out" -w "%{http_code}" --max-time 60 -A "research-client" "$url")
    echo "$sym start=$start http=$code bytes=$(stat -c %s "$out")" >> "$LOG"
    case "$code" in 200) ;; *) echo "STOP $sym http=$code" >> "$LOG"; break ;; esac
    n=$(python3 -I -c "import json,sys;print(len(json.load(open(sys.argv[1]))))" "$out")
    [ "$n" -lt 500 ] && break
    start=$((start+500)); sleep 1.1
  done
  sleep 1.1
done
echo DONE >> "$LOG"
