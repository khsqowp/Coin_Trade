# M2 prereg: 4-hour cross-sectional momentum with market gate, nested walk-forward (2026-12-23)

Post-hoc by construction. M1 (daily version) was opened first and rejected: 28.3x against 9.3x for BTC, but p 0.27, all of the excess in 2021, and a one-day delay turned the excess from +1.11 to -1.56 log. M2 tests the one mechanism that result points to: the value sits in the first hours after the signal. The same 2019-01 to 2023-10 window is reused, so criterion 1 is tightened from 0.05 to 0.01. M1 criteria are otherwise kept. Written before any M2 return was computed.

Data: same Binance spot archive and exclusions as M1 (delisted pairs included), 1-hour bars to 2023-10-31, grouped into 4-hour bars in UTC. Asset splits and halt losses follow the M1 panel.

Execution: signal at a 4-hour close, trade at the open one hour later. Stress lag: four hours. Cost 20 bp per side, stress 40 bp.

Grid, 50,688 configurations: lookback 12h, 24h, 48h, 72h, 5d, 7d, 14d, 30d; plain or volatility-scaled score; universe 10, 20, 50 by 30-day median daily volume (at least 1M USDT); hold 3, 5, 10, 20 names (never fewer than 3, because M1 kept choosing one coin); rebalance every 4h, 12h, 24h, 72h; the six M1 gates in days; positive filter off/on; keep-buffer 1K or 2K; three exposure scales.

Selection: as M1. Each quarter from 2019-01-01, the top 50 by past net log growth since 2017-10-01, equal capital, full exit and entry charged at each quarter change. One track record, primary family size 1.

Criteria, all required: (1) growth above BTC, stationary bootstrap, 30-day mean block, 20,000 draws, one-sided p <= 0.01; (2) 2022 loss at least 15 points smaller than BTC; (3) smaller maximum drawdown, measured on 4-hour marks; (4) above BTC at 40 bp, at four-hour lag, and with 10 percent extra loss at asset end; (5) above BTC after dropping the best calendar year; (6) selection null p <= 0.05, 300 draws, scores permuted among eligible coins in 28-day blocks.

Validity gate before the real result: planted-signal recovery at the strongest level >= 0.80 and false-pass rate <= 0.10, 100 draws per level, judged at p <= 0.01.

Data after 2023-10-31 opens only if all six pass. Trials added: 50,688. G pass stays 0 and results are PROVISIONAL.

## Implementation notes fixed before any result (2026-12-23 14:48 KST)

Planted drift levels are 0, 0.5, 1 and 2 percent a day with a mean life of 10 days, 100 draws each, 5,000 bootstrap draws per rep. The bootstrap works on daily sums. The volume filter uses data through the previous UTC day. Also reported, not gating: total excess at lags of 0, 2, 12 and 24 hours and at 0 and 10 bp cost, which measures how fast the signal decays. Two assets that lived for less than one 4-hour bar are dropped.
After the independent review, before any result: the last day of every quarter is excluded from configuration selection, because its exit price is the first fill of the new quarter. A self-check now changes all data from a quarter boundary onward and requires the picks for that quarter to stay identical.
