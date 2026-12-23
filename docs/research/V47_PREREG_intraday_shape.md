# V47 PREREG: intraday-shape daily cross-sectional signals (USDT-M 1h bars, TRAIN only)

Status: frozen before any V47 run. Runner: scratchpad/strategy_bt/harness/V47_intraday.py. Output: trading_data/cache/v47_train/results.json.

## Data and limits
- 1h bars: trading_data/external/crypto/binance_um_1h_train (MANIFEST.csv, months 2020-01..2023-10, rows with status OK only). Kline columns used: 0 open_time, 1 open, 4 close, 7 quote_volume, 10 taker_buy_quote_volume.
- Daily bars for prices, quote volume and the point-in-time universe: binance_um_klines_1d_all, same loader as V42 (archive month <= 2023-10 only).
- Funding: trading_data/cache/v25_train/panel.pkl column F, rows after 2023-10-31 dropped (V42 convention).
- Data stops at 2023-10-31. No file dated 2023-11-06 or later is opened. Any 1h row after 2023-10-31 23:59 UTC is dropped.
- Universe: point-in-time top 45 by 30-day median quote volume, causal, delisted coins kept while data exists (forward_score_rot.pit_mask level f12, as in V42_taker.py). A coin with no usable 1h data cannot be ranked and is excluded on that day.

## Features (one value per UTC day t, from the 24 hourly bars of day t)
A day counts only if all 24 hourly bars exist with positive volume. r_h = ln(close_h / open_h) for each hourly bar h = 0..23.
- RV: sqrt(sum_h r_h^2), realized volatility from hourly returns.
- UMD: (sum over r_h>0 of r_h^2 minus sum over r_h<0 of r_h^2) / sum_h r_h^2, up-minus-down semivariance share.
- LATE: sum_{h=18..23} r_h / sum_h |r_h|, signed share of the day's intraday path made in the last six hours.
- MAX: max_h r_h, largest hourly return (lottery).
- TBDISP: standard deviation over h of b_h = 2 * taker_buy_quote_h / quote_volume_h - 1, within-day dispersion of taker-buy imbalance. The day-level taker share is not used because V42 already tested it on the same bars (V42_RESULT: 1 of 12 pass, C_W28_K10_s+).

## Signal, portfolio, timing
- Rank window fixed: trailing 7-day mean of each daily feature, at least 7 valid days.
- Each rebalance day, rank the point-in-time universe on the feature (at least 18 valid names). Long the K=9 names with the most extreme signed rank, short the K=9 at the other end, equal weight +/-0.5/K, dollar-neutral.
- Sign and economic reason, fixed in advance (positions = sign x rank-extreme; sign -1 means long the LOW end of the feature):
  - RV, sign -1: long low realized volatility. Idiosyncratic-volatility anomaly; high-volatility coins are costly to arbitrage and overpriced.
  - UMD, sign -1: long the names whose hourly variance is downside-heavy. Investors are paid for downside risk; up-heavy variance attracts lottery-like demand.
  - LATE, sign -1: long names whose move came earlier in the day, short those with a late surge. Late-session pressure reverses as liquidity returns.
  - MAX, sign -1: long low maximum hourly return. Lottery preference (Bali, Cakici, Whitelaw) makes high-MAX coins overpriced.
  - TBDISP, sign -1: long low dispersion of taker flow. Bursty aggressive flow within a day marks retail frenzy that mean-reverts.
- Rebalance cadence: 7 days (weekly) or 3 days, decision days from anchor 2020-03-01 with t + 2 days <= 2023-10-31.
- Configs: 5 features x 2 cadences = 10 (at most 12 allowed). Neighbours of a config = the other cadence of the same feature (1 neighbour).
- Fills: next open (weights set at open of t+1) or one day later (open of t+2). Return is held to the next day's open.
- Costs: one-way fee 10bp or 20bp per unit of traded turnover (sum of |weight change|). Funding each day is -sum(w * F) as in V42.

## Halves
- H1 = 2020-03-01..2021-12-31. H2 = 2022-01-01..2023-10-31. Net return is the compounded product of daily net returns inside the window.

## Pass rule (all must hold)
1. All 8 cells positive: H1 and H2 x 10bp and 20bp x next-open and plus1d fills.
2. Block t-test on the full window (2020-03-01..2023-10-31, 10bp, next open). Blocks are rebalance periods. One-sided p < 0.05/10 = 0.005 (Bonferroni over 10 configs).
3. Neighbours: at least ceil(0.7 x number of neighbours) neighbours have positive 20bp next-open net return in both halves.
4. Truncation test: positive 20bp next-open net return over H1T = 2020-05-30..2021-12-31 and H2T = 2022-04-01..2023-10-31.

Only results on TRAIN are reported. A pass is a screen, not a confirmation. Registry: not written (no registry write in this run).
