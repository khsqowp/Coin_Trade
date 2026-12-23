# V21 PREREG: frozen market-neutral funding carry, out-of-sample 2023-11-01..2026-11-30

Status: WRITTEN, RUN ON HOLD. No data from 2023-11-01 or later has been computed. The run waits for a user decision, per docs/OPERATING_MANUAL.md section 3 (post-2023-11-06 window only for frozen candidates that passed G1-G7; 2026-06-01 onward sealed; the carry rows did not pass G).

## 1. Frozen rule (no change)
- Source rule: docs/research/registry.jsonl rows 370 and 375 (XS funding carry v4b, prereg scratchpad/strategy_bt/harness/PREREG_COIN_L1_XS_20261222_v4a.md, engine scratchpad/strategy_bt/harness/L1XS_carry.py).
- Best-supported cell on training span 2020-11..2023-10 (all 16 cells failed G1-G6): L90_K3_m1.0_notbear, annualised net -0.675% (stress -1.189%). Selected only on the training span.
- Rule: monthly decisions on the 1st. F_i = mean daily perp funding over the L=90 days ending d-1. Candidates: eligible names with F_i > 0. Top K=3 by F_i, equal weight, X_i = E/(K(1+m)) with m=1.0 (1x perp collateral). Gate "not-bear": BTC SMA200/slope regime label at d-1 must not be bear, else flat.
- Spot long and perp short per picked name; units fixed until next decision. Same P&L, funding (g = 2/3 entry day, 1 otherwise), force-close and spot write-off logic as the v4b engine. No parameter, grid or sizing change.

## 2. Point-in-time universe
- Candidates: every Binance USDT-M perpetual, including delisted contracts, that also has a spot daily series (spot hedge leg).
- Eligibility on decision date d: every day in [d-90, d-1] has finite perp close, spot close, funding and tradable flag. Only data at or before d-1 is used. A name listed or delisted inside the lookback is ineligible for that date.
- Held pair whose data ends (delisting or series end): force-closed at last valid close with trading cost and spot write-off, as in the v4b engine. Not a run abort.
- Non-crypto contracts, stablecoins and index contracts excluded as in V11 (docs/research/V11_PREREG_donchian70_pit.md).
- Lookback for the first decision (2023-11-01) uses 2023-08-03..2023-10-31 data already read in the training span.

## 3. Costs
- Base: 6 bp per unit traded per leg (spot and perp), plus actual UM funding on held perps.
- Double cost (stress): 12 bp per leg, entry-day funding g = 0, and spot write-off, as in v4b.

## 4. Parity gate (training span, before any OOS read)
- Re-run the frozen cell through the new loader on 2021-02-01..2023-10-31 with the v4 universe (17 names with spot in d1_daily_panels_20261206.npz).
- Pass: |net_new - net_v4b| <= 25% of |net_v4b| on annualised net, where net_v4b = -0.675%/yr (trading_data/cache/goal_20261223/results/w0/xs_006/L1XS_results.json).
- Fail: no OOS run. Report the failure.

## 5. Window and run
- Trading window 2023-11-01..2026-11-30, decisions 1st of each month 2023-11-01..2026-11-01. Run once, one cell only.

## 6. Criteria (all must hold)
- C1: annualised net return > 0 at base cost.
- C2: annualised net return > 0 at double cost.
- C3: annualised net return > 4% (cash rate).
- Diagnostics reported, not gates: max drawdown, liquidation-buffer breaches (perp short at m=1.0), sub-period returns, BTC buy and hold.
- Verdict: PASS only if C1, C2 and C3 hold. Otherwise NULL.

## 7. Prior coverage of the window (checked from the registry)
- The XS v4 round used only 2020-11..2023-10 (TRAIN reuse). Its scope says no holdout read.
- The A2/A3/A4 BTC-ETH carry rounds used 2020-01..2023-10 for trading. Rows 364 and 376 touched 2026-10-28..11-30 for timing DEV checks only, not for carry results.
- No registry row runs the XS carry rule on 2023-11-01 or later.

## 8. Outputs (when run is released)
- trading_data/cache/v21_20261224/ (runner scratchpad/strategy_bt/harness/V21_carry.py, not yet written).
- Registry row and summary report, only after the user releases the run.
