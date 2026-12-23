# M1 prereg: spot cross-sectional momentum rotation with market gate, nested walk-forward (2026-12-23)

Ordered by the user on 2026-12-23 14:00 KST (launch an instance, pick the model most likely to make money, run it at scale, do not wait for approval). Written before any return of this panel was computed. Only file names, row counts and volume coverage were looked at.

## Why this model
Market-neutral carry earns 7 to 9 percent a year and cannot beat a coin bull (E3). Row 79 is the only coin family whose signal separated from its null (p 0.004 to 0.012), and its open doubt is survivorship (row 80). The Kraken archive was checked first and rejected as primary data: 3 of 220 USD symbols end before 2023-10, so delisted coins are missing.

## Data
Binance public spot archive, every USDT pair including delisted ones, daily bars 2017-08 to 2023-10-31, sha256 checked. Stable, fiat, metal, wrapped and leveraged tokens are excluded by name. A gap of 3 or more missing days, or an open/previous-close ratio above 3 or below 1/3, ends the asset: the position is closed at the last close and later bars are a new asset with no history. Nothing after 2023-10-31 is read in stage 1.

## Trading rule and grid (87,552 configurations)
Signal at the UTC close of day t, execution at the open of t+1. Spot, long or cash, no leverage. Eligible: 30 or more days of history, 30-day median quote volume at least 1M USDT, top U by that volume. Score: L-day return, plain or divided by 30-day volatility. Hold the top K, equal slots 1/K, unused slots in cash at 0 percent.
L 7,14,21,30,45,60,90,120; score 2 types; (U,K) pairs with K<=U from U 2,10,20,50 and K 1,2,3,5,10,20; rebalance 1,3,7,14 days; gate none, BTC>SMA50, SMA100, SMA200, BTC 30-day return>0, breadth (over half of top-50 coins above own SMA50); positive-momentum filter off/on; keep-buffer 1K or 2K; exposure scale none, 40%, 60% divided by BTC 30-day volatility, capped at 1.
Cost 20 bp per side (10 fee, 10 slippage). Stress: 40 bp; one extra day of delay; 10 percent extra loss on every asset end.

## Nested walk-forward: one track record, K = 1
At each quarter start from 2019-01-01, rank all configurations by net log growth from 2017-10-01 to the previous day, hold the top 50 in equal capital for the quarter, and charge a full exit and full entry at every quarter change. The out-of-sample record is 2019-01-01 to 2023-10-31. The grid never touches the test other than through past data, so the primary family size is 1. Grid cells still count as trials: +87,552.

## Criteria (all required, none will be relaxed)
1. Growth: OOS log growth above BTC buy and hold, stationary bootstrap (mean block 30 days, 20,000 draws), one-sided p <= 0.05.
2. Bear: 2022 loss at least 15 points smaller than BTC.
3. OOS maximum drawdown smaller than BTC.
4. Growth still above BTC under 40 bp cost, and under one-day extra delay, and under the 10 percent end-of-life loss (point estimates).
5. Growth above BTC after removing the best calendar year of excess.
6. Selection null: scores permuted among eligible coins in 28-day blocks, full pipeline rerun, 1,000 draws, p <= 0.05.
Reported, not gating: timing null (gate and scale series circularly shifted by 180 or more days, 1,000 draws), alpha against BTC, equal-weight top-20 basket, per-year table, sideways turnover.

## Validity gate, run before the real result is opened
Synthetic returns on the real eligibility mask. False-pass rate of criterion 1 with no planted signal must be <= 0.10, and recovery at the strongest planted signal must be >= 0.80. The power curve is reported. If either fails, the verdict is NOT_EVALUABLE.

## Power, stated in advance
With tracking volatility near 65 percent a year and 4.8 years, the 80 percent power threshold is about 74 log points a year above BTC. That is large. A failure therefore does not prove the edge is absent; a pass still has a 5 percent false-positive rate. The project rule would normally stop here as under-powered; it proceeds on the direct user order.

## Stage 2
Only if all six criteria pass: freeze the 50 configurations selected at 2023-10-31, independent review, then open 2023-11 onward once. That period is partly seen already for this family (rows 65, 79, 80 used 2022 to 2026-10 on 45 coins), so it is weaker than a clean holdout. If any criterion fails, stage 2 stays closed.

Known contamination: BTC and ETH paths in 2017 to 2023 were used by many earlier rows. G pass stays 0 and results are PROVISIONAL.

## Amendments before any result was opened (2026-12-23 14:15 KST, after independent review)

A1. The split rule could sell just before a crash. Checked on prices only: no real crash was split. The 14 remaining splits are redenominations or trading halts. Where trading resumed lower by less than two thirds, that loss is now charged on the exit bar. A2. One leveraged token that slipped past the name filter is removed. A3. Oracle repetitions use 2,000 bootstrap draws each; the real test keeps 20,000. A4. Eligibility needs 31 daily bars because 30 returns are used. A5. The worker retries the final upload before powering off, and NOT_EVALUABLE exits with code 4. No criterion changed.
