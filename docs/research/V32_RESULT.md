# V32: Korean momentum on a point-in-time panel: BLOCKED

No prereg or backtest was written. Sanity check only (`V32_kr.py`, `trading_data/cache/v32_train/sanity.json`), data up to 2018-10-26.

- 283 suspected unadjusted split drops in 201 names; no adjustment table, and the `change` column matches the raw close.
- 1,940 moves beyond the daily price limit and 766 moves of 40% or more that do not look like splits. A 60-day momentum top list would select exactly these.
- Of 2,853 delisted names, 697 trade inside TRAIN; recovery values are mostly unknown.
- 4 names in 1996, 186 in 2000, 578 in 2007.

Registry rows 73, 74, 99, 101 and 123 stay VALIDATION_REQUIRED. Unblocking needs a verified adjusted-price source (a paid one needs the user's approval).
