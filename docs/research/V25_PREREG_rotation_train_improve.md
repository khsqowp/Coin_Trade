# V25 prereg: improving the rotation on the TRAIN span only (2026-12-24, before it was run)

Follows OPERATING_MANUAL section 3: search on TRAIN only (data strictly before 2023-11-06), every trial recorded, at most 3 candidates frozen at the end. TEST is not opened; a frozen candidate is observed forward from 2026-12-24.

- Data: one panel cut before 2023-11-06, point-in-time Binance USDT-M universe with delisted coins, non-crypto excluded (the F12 rules). No agent loads other market data.
- Base: F12 rule (14-day rank, long 8 short 8, every 3 days, drifting weights, next-open fill, three offsets a third each, actual funding, 10bp; 20bp also).
- Four families, each at most 24 configurations fixed before its run: A turnover (rank buffer, holding period), B sizing (volatility scaling, gross exposure), C signal (horizons, skip, BTC-residual), D structure (BTC as the short leg, BTC core plus sleeve, BTC trend gate).
- Select on 2020-03-01..2021-12-31, check on 2022-01-01..2023-11-05. A configuration survives only if it beats the base in both halves at 10bp and at 20bp, its neighbours in the grid do too (at least 70%), and it still beats the base with a one-day delay.
- Multiple testing: the total number of configurations across the four families is reported with each survivor, with a stationary-bootstrap p of its excess over the base, Bonferroni-adjusted by that total.
- At most 3 survivors are frozen for forward observation. None can PASS from this study.
