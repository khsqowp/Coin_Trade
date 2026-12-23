# V51 PREREG: spot taker-buy share as a replication of the V42 perp signal (TRAIN only)

Status: frozen before any V51 run. Parent: docs/research/V42_PREREG_taker.md, docs/research/V42_RESULT.md.
Runner: scratchpad/strategy_bt/harness/V51_spot_signal.py. Output: trading_data/cache/v51_train/results.json.

## Question
Is the V42 signal (28-day mean aggressive-buy share, long top 10, short bottom 10, weekly rebalance, C_W28_K10_s+) also visible when the same share is computed from Binance SPOT klines instead of USDT-M perp klines? If the signal is real buying pressure and not a perp-data quirk, the spot version should rank the same names usefully.

## Fixed rule (no tuning)
- Universe: perp point-in-time top 45 (forward_score_rot.pit_mask 'f12'), identical to V42.
- Signal: S = taker_buy_quote_volume / quote_volume per day (spot daily klines, columns 7 and 10), rolling 28-day mean, min_periods 28. Long top 10, short bottom 10, equal weight 0.5/K each side.
- Names with no spot market, or with no spot value on the date, are excluded from the ranking. Count and report them.
- Rebalance: every 7 days from 2020-03-01 (same offset as V42). Lags: next_open and plus1d. Fees 10bp and 20bp.
- Execution prices, funding, missing-open handling and PnL: identical to V42 (perp opens, perp funding from the v25 panel). Only the signal source changes.
- Halves: H1 = 2020-03-01..2021-12-31, H2 = 2022-01-01..2023-10-30. Full period = 2020-03-01..2023-10-30.
- Data: spot files with month <= 2023-10 only, chosen by file name before any read. Rows after 2023-10-31 are dropped on load. No later file is opened.

## Extra outputs (reported, not gates unless listed below)
- Rank correlation: at each rebalance date, Spearman between the perp signal and the spot signal over PIT top-45 names that have both values. Mean per half.
- Combined rank: on the names with both signals, score = mean of the two cross-sectional percentile ranks; same long/short rule and same cost grid. Reported only, not a gate.
- Coverage: mean number and share of PIT top-45 names with a spot value per half.
- Reproduction check: the perp run inside V51 must reproduce V42 C_W28_K10_s+ (10bp next_open H1 1.657959, H2 0.471005, block p 0.0025556) to 1e-6. If it does not, the harness is wrong and nothing is reported.

## What counts AGAINST the spot signal (any one is enough)
- A1. Spot config not positive in both halves at 10bp next_open (compounded return).
- A2. Spot block-t one-sided p >= 0.05 (full period, 7-day blocks, 10bp next_open). Single config, so no Bonferroni split; the threshold is 0.05, not 0.05/12.
- A3. Any of the four cost x lag cells (10bp/20bp x next_open/plus1d) <= 0 in either half.
- A4. Truncation (drop first 90 days of each half, 20bp next_open) <= 0 in either half.
- A5. Mean perp-vs-spot Spearman < 0.2 in either half, i.e. the two shares do not rank the same names.

## What would count FOR (replication, still weak)
- None of A1-A5 triggered. Even then this is not confirmation: the spot and perp tests use the same period, the same names, and the same fills. A pass only says the spot series behaves like the perp series in this window.

## Limits stated up front
- Not independent evidence. Same period (2020-03..2023-10), same names, same fills as V42. The V42 concerns (large H1 compounding, no liquidity cap, single rebalance offset) are not addressed here and apply to this result too.
- Spot coverage can differ from perp coverage. A smaller spot universe means a different test set; report it, do not fix it.
- No holdout read. No registry write. No AWS. No downloads.
