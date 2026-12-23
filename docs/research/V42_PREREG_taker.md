# V42_PREREG_taker: cross-sectional aggressive-buy share, daily USDT-M, market-neutral L/S (TRAIN only)

Status: frozen before any run. Written 2026-12-24 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). No AWS, no paid data, no Codex, no registry write. Any change after this commit is a new lane.
Runner (frozen before first run): scratchpad/strategy_bt/harness/V42_taker.py. Output: trading_data/cache/v42_train/results.json.

## 0. Registry check (2026-12-24, docs/research/registry.jsonl, grep taker/테이커/매수비율)
- #31, #32 (R3 taker imbalance, BTC/ETH/BNB/DOGE, 30m to 1D): single-coin breakout rules, REJECT.
- #61 (1m liquidity sweep + taker share filter): REJECT, not a cross-sectional rank.
- #159 (RB1000 taker order imbalance): REJECT.
- #107 / #264 (CR-SPOTFLOW-XS V1/V2, spot minus perp taker share, 4h cross-section): NOT_EVALUABLE, no performance computed.
- #330 (Z45 weekly premium and taker signals): TRAIN 0/12 pass, REJECT.
- Nothing tests the daily perp taker buy share as a PIT top-45 cross-sectional rank. This lane is not a near duplicate of #330 or #264 in signal or window, but #330 is the closest prior result and it was negative.

## 1. Data (read-only, TRAIN only)
- Universe and window: the V25 non-crypto exclusion (`why_excluded` as built in trading_data/cache/v25_train/panel.pkl) plus PIT top 45 by 30-day median quote volume (`FSR.pit_mask`, level f12, rolling and causal, needs 30 bars).
- Klines: trading_data/external/crypto/binance_um_klines_1d_all/zip/<SYM>-1d-YYYY-MM.zip. Columns used: open, close, quote volume (index 7), taker buy quote volume (index 10). Aggressive-buy share s = taker buy quote / quote volume.
- The loader opens only monthly files with YYYY-MM <= 2023-10. No file for 2023-11 or later is opened. Filtering is by file name, before any read.
- Funding: daily sum of 8h prints, from trading_data/cache/v25_train/panel.pkl key F (already keep-filtered). Rows after 2023-10-31 are dropped on load.
- Data end: 2023-10-31. The last evaluated return day is 2023-10-30, because it needs the open of 2023-10-31.
- Halves: H1 = 2020-03-01..2021-12-31; H2 = 2022-01-01..2023-10-30 (return days).
- Survivorship: the archive includes delisted symbols (the file-based universe, not the current listing).

## 2. Rules (fixed)
- Signal at close t: X_{i,t} = mean of s_{i,d} over the last W calendar days ending at t (all W days required).
- Universe at t: M_t = PIT top 45 at t (causal).
- Rebalance: every 7 days, on dates with (t - 2020-03-01) divisible by 7. Single offset, no thirds.
- Legs: sign +1 goes long the top K by X and short the bottom K. Sign -1 reverses. Equal weight, long +0.5 total, short -0.5 total (dollar neutral, gross 1). If fewer than 2K valid names, hold zero.
- Fill lag L: the target set at close t is effective at open t+L. L = 1 (next open) or L = 2 (one day later).
- Holding: weights are constant between rebalances (no drift). Daily return on day d for weights w_d: r_d = sum_i w_{i,d} x (O_{i,d+1} / O_{i,d} - 1). If an open is missing, that name contributes 0, and the count is recorded.
- Funding: funding_d = - sum_i w_{i,d} x F_{i,d} (longs pay positive funding).
- Cost: one-way fee c per unit traded at each effective rebalance day, c in {10bp, 20bp}. Cost = c x sum_i |w_new - w_prev|.
- Net daily return = r_d - funding_d - cost_d.

## 3. Grid (12 configs, both signs counted separately)
- W (signal window, days) in {3, 7, 28}.
- K (leg size) in {5, 10}.
- Sign in {+1, -1}.
- Rebalance period fixed at 7 days, so it is not a free dimension in this grid. Total 3 x 2 x 2 = 12 = the cap.
- Config name: C_W{W}_K{K}_s{sign}.

## 4. Pass rule (all four must hold, per config)
1. Net return > 0 in both halves, for each of {10bp, 20bp} x {fill L=1, fill L=2}: 8 cells.
2. Bonferroni: one-sided t-test on 7-day block net returns over the full period (2020-03-01..2023-10-30), at 10bp and fill L=1. Pass if p < 0.05 / 12 = 0.00417.
3. Neighbours: neighbours are the same sign with one step in W (3 to 7, 7 to 28) or in K (5 to 10). A neighbour holds if its net return is positive in both halves at 20bp, fill L=1. Pass if at least ceil(0.70 x n) of the n neighbours hold.
4. Truncation test: at 20bp, fill L=1, drop the first 90 calendar days of each half (H1 starts 2020-05-30, H2 starts 2022-04-01). Net return must stay positive in both truncated halves.

A PASS on TRAIN is a screen-level result, not a confirmation. There is no holdout in this lane. Any PASS needs a fresh pre-registered confirmation lane before it counts. Gate G stays 0 unless a separate lane opens it.

## 5. Reporting
- Report all 12 configs, each with the 8 cells, unadjusted and Bonferroni-adjusted p-values, the neighbour count, and the truncation result, plus gross (no-cost) return and funding total as diagnostics.
- Report the number of symbols loaded, the count of missing opens, and the max data date (must be <= 2023-10-31).
- Report the honest count of configs that pass. A zero-pass result is an expected outcome, not a failure.
