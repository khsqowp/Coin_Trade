# V27 PREREG: cost diagnosis on the TRAIN span (diagnosis, not a strategy search)

Question: on TRAIN data only, are the crypto cross-sectional rules killed by trading cost rather than by signal?

Data: trading_data/cache/v25_train/panel.pkl (O, C, Q, F, FO; daily; 2020-01-01..2023-11-05). Nothing after 2023-11-05 is read. TEST is not touched.

Halves (same as V26): select 2020-03-01..2021-12-31, check 2022-01-01..2023-11-05.

Strategies (no new signals, no config selection, no pass/fail gate):
1. The 24 carry configs of V26 family B, unchanged (grid.json), using V26_B.positions and pnl_parts.
2. Plain rotation "F12": 14-day close return rank, long 8 / short 8, equal weight 1/(2*8) per leg per sleeve, rebalanced every 3 days, three offset sleeves (day offset mod 3 from 2020-03-01) each at 1/3 capital, universe = top 45 by 30-day median Q among names with a valid open. Approximation: the universe is built from the panel columns (no V12 exclusion list), and sleeve weights are fixed notional between rebalances (the V12 harness drifts units). This is stated as a deviation.

Cost and timing: fills and funding follow V26 conventions (lag 1 = base, lag 2 = one-day delay). Costs tested: 0, 5, 10 bp one-way on traded notional (V26 used 10 and 20 bp; 5 bp is added here).

Metrics per strategy, per half:
- gross_ret: compounded return with 0 cost (funding included), lag 1.
- turnover_ann: mean daily sum of |delta position| x 365 (multiples of capital per year).
- breakeven_bp: sum(daily return before cost) / sum(turnover) x 1e4, arithmetic, for lag 1 and lag 2. Negative means the gross itself is negative.
- net_5bp, net_10bp: compounded return at 5 and 10 bp, for lag 1 and lag 2.

Validation: the stored V26 results.json (lag 1 and lag 2, 10 bp) must reproduce from the same positions. Any mismatch is reported.

Fee assumption (not fetched, not verified in this run): Binance USDT-M base tier taker about 5 bp, maker about 2 bp per side; the 5 and 10 bp cases cover fee plus slippage.

Outputs: docs/research/V27_RESULT.md, trading_data/cache/v27_train/results.json, scratchpad/strategy_bt/harness/V27_cost.py.
