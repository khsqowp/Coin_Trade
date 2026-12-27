# F17 forward prereg: 28-day aggressive-buy share, long 10 / short 10 (frozen 2026-12-24, window from 2026-12-25)

Observation only. No orders, no change to any running process.

Rule: exactly V42 config `C_W28_K10_s+` (`V42_PREREG_taker.md` sections 1 to 2): Binance USDT-M daily klines, share = taker buy quote volume / quote volume, mean of the last 28 days, point-in-time top 45 by 30-day median quote volume, contract type PERPETUAL only and the V25 exclusions, long the 10 highest and short the 10 lowest at 0.5 gross each, rebalance every 7 days counted from 2020-03-01, fill at the next open, funding charged, constant weights between rebalances. A held symbol that stops trading exits at its last price with cost.

Window 2026-12-25..2027-12-31, one review. Keep only if all hold:
1. Net total above zero at 10bp and at 20bp one way, next-open fill.
2. Net total above zero at 10bp with the fill one day later.
3. One-sided t-test on 7-day block net returns at 10bp has p below 0.05.

What is already known, so a pass is read with it:
- TRAIN (2020-03..2023-10) passes its own rule; 1 of 12 configurations, raw p about 0.0002, after several hundred configurations tried in this project.
- A backward test on Binance spot 2019 lost money (-5% to -14%), on a short and thin sample.
- About a year of weekly blocks has low power; a fail does not prove there is no edge.
- Data from 2023-11-06 to 2026-12-24 has not been looked at for this signal and is not part of this rule. Using it needs the user's approval.

## A1 (2026-12-24, before any window data): secondary figure to report

Next to the sleeve, report spot BTC hold plus 1.0 gross of this sleeve on margin (V49 mix M1) against spot BTC hold: total return and max drawdown. It is reported only; it changes no keep rule. On TRAIN, M1 had CAGR +108% against +46% with about equal drawdown, chosen after seeing the sleeve, so that figure is not evidence.

## A2 (2026-12-27): bug fixes to the scorer, no rule change, made before any F17 performance was computed

Scope: scratchpad/strategy_bt/harness/forward_score_taker.py only. The rule, grid, costs, fills, keep rule and window are unchanged.
- Fix 1 (backtest, prereg exit rule only): a target whose fill day has no open (or open <= 0) cannot fill. Its weight is set to 0 on that day, so no position is taken on a bar that does not exist. The v42 rule is unchanged.
- Fix 2 (fetch): fundingRate is requested by page (limit 1000, paged by fundingTime) instead of one call. A single call could silently truncate a long span. For the forward window (about 26 days, about 3 prints per day) one call was never near 1000 rows, so the existing fetch was not truncated.
Evidence: `forward_score_taker.py --selfcheck` after the fixes gives v42_rule_max_abs_diff 0.0 and v42_rule_reproduces true (TRAIN, results.json).
Status of F17 at this amendment: trading_data/cache/forward/F17.json is dated 2026-12-24 04:57, before the window opens on 2026-12-25, so it holds only the empty record written before the window. No F17 performance has been computed. The forward fetch ran on 2026-12-27 21:38 with the old single-call funding request; it is to be re-run with the paged version before any score.
