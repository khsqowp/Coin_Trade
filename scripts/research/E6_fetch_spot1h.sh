#!/usr/bin/env bash
# E6: fetch Binance spot 1h monthly klines 2017-08..2019-12 (BTC, ETH) from data.binance.vision.
# Public no-auth files, <=1 req/s, verifies each zip against the published .CHECKSUM (sha256).
set -u
DL=/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/E6_dl/spot1h
LOG=$DL/fetch.log
: > "$LOG"
BASE=https://data.binance.vision/data/spot/monthly/klines
for sym in BTCUSDT ETHUSDT; do
  for ym in $(python3 -c "
import datetime
y,m=2017,8
while (y,m)<=(2019,12):
    print(f'{y}-{m:02d}'); m+=1
    if m==13: y,m=y+1,1
"); do
    f="$sym-1h-$ym.zip"
    for part in "$f" "$f.CHECKSUM"; do
      if [ ! -s "$DL/$part" ]; then
        curl -fsS --max-time 120 -o "$DL/$part" "$BASE/$sym/1h/$part" || echo "FAIL $part" >> "$LOG"
        sleep 1.1
      fi
    done
    if [ -s "$DL/$f" ] && [ -s "$DL/$f.CHECKSUM" ]; then
      exp=$(awk '{print $1}' "$DL/$f.CHECKSUM")
      got=$(sha256sum "$DL/$f" | awk '{print $1}')
      [ "$exp" = "$got" ] && echo "OK $f" >> "$LOG" || echo "SHA_MISMATCH $f" >> "$LOG"
    fi
  done
done
echo DONE >> "$LOG"
