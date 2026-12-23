# V48 PREREG: reversed sign of UMD and LATE, tested on Binance SPOT 2018-02..2019-12

Written before any V48 signal, return or statistic was computed. Follows V47 (docs/research/V47_RESULT.md).

## 0. Disclosure (post-hoc)
- The sign +1 for UMD and LATE is NOT the pre-registered sign. It was chosen after V47 showed both features negative in H1 and H2 (block t about -2 to -4). Reversing the sign on the same data is post-hoc and is labelled as such everywhere.
- The UM TRAIN numbers below (2020-03..2023-10) are POSTHOC_UM_TRAIN. They are not a test. They are recomputed with costs paid again on the reversed position, not computed by negating V47 numbers.
- The deciding test is the spot 2018-2019 period, which none of UMD, LATE, RV, MAX or TBDISP has touched.

## 1. Features (unchanged from V47 hourly_features)
- Daily from 24 full UM-style hourly bars: UMD = (sum of r^2 over up-hours minus sum over down-hours) / sum r^2; LATE = sum of hourly log returns in hours >= 18 / sum |hourly log return|; r = log(close/open) per hour.
- Feature for rebalance = 7-day rolling mean (min_periods=7), as in V47.
- Sign +1: long top K by feature, short bottom K.

## 2. Configs (4, Bonferroni family 0.05/4 = 0.0125)
UMD_R7, UMD_R3, LATE_R7, LATE_R3. Sign +1. Rebalance every R days (R = 7 or 3) on the anchor grid.

## 3. Spot universe and data
- Source: trading_data/external/crypto/binance_spot_1h_all/zip (1h) and binance_spot_1d_all/zip (1d), files listed OK in each MANIFEST.csv. Only months 2017-12..2019-12 are opened. 2017-12 is warm-up only (30-bar eligibility and 7-day rolling). Rows after 2019-12-31 are dropped on load.
- USDT-quoted pairs only (quote volumes comparable). Excluded: stablecoin bases (USDC, TUSD, PAX, BUSD, USDS, DAI, USDSB, USDP, GUSD, USDN, SUSD), fiat bases, leveraged tokens (names ending UP, DOWN, BULL, BEAR).
- Eligible at t: at least 30 daily bars up to t (as FSR pit_mask), with a valid feature. No top-N cap (the eligible set is under 90 names).
- Positions: long top K_t, short bottom K_t, weights +-0.5/K_t, with K_t = floor(n_t/5) (at least 2), where n_t = eligible names with valid feature on date t.
- Dates with n_t < 10 are flat (no position).
- Coverage gate (BLOCKED rule): the spot test is BLOCKED unless at least 12 calendar months in 2018-02..2019-12 have median n_t >= 10. Manifest-based estimate before any return data: n >= 10 from about 2018-06, n >= 18 from about 2018-12, so about 19 of 22 months are expected to pass. If the gate fails, the verdict is BLOCKED and no spot numbers are reported.
- Test window: 2018-02-01..2019-12-31. Block analysis uses R-day blocks from 2018-02-01.

## 4. Execution and costs
- Timing as V42/V47: weight set at the open of the lag day (next_open = decision day + 1; plus1d = decision day + 2); return = open-to-open.
- Fee: one-way, applied to turnover sum |delta w|. Levels 10bp and 20bp ("one way" = per traded unit).
- Borrow (spot shorts): daily charge = (sum of max(-w, 0)) x annual_rate / 365. Annual rates 10% and 30%.
- Net daily = gross - fee x turnover - borrow. Net compounded return over the window.
- UM POSTHOC section keeps the V47 cost model (funding + fee x turnover), 10bp and 20bp, next_open and plus1d.

## 5. Deciding rule (spot 2018-2019), per config
A config PASSES iff all hold:
(a) net compounded return > 0 in all 8 cells: fee {10bp, 20bp} x borrow {10%, 30%} x fill {next_open, plus1d}, over 2018-02-01..2019-12-31;
(b) block one-sided t-test p < 0.0125 on the primary cell (10bp, 10% borrow, next_open).
V48 PASSES iff at least one config passes. Otherwise V48 FAILS. Nothing is carried forward on a fail.

Informational only (not deciding): neighbour cadence holds, truncation (first 1h period), per-half returns, UM POSTHOC numbers.

## 6. Run rules
- Run once. Code errors may be fixed and rerun. Spec changes are not allowed. Any rerun is disclosed in V48_RESULT.md.
- Registry is not written. No downloads, no AWS, no containers. Server only.
- Output: trading_data/cache/v48_train/results.json. Runner: scratchpad/strategy_bt/harness/V48_reverse.py.
