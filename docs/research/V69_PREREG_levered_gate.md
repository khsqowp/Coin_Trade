# V69 prereg: F4 gate core at 1.5x exposure plus F17 sleeve at 0.5x (TRAIN only)

Status: frozen before any V69 performance computation. Written 2026-12-28 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). Runner: scratchpad/strategy_bt/harness/V69_levered_gate.py. Output: trading_data/cache/v69_train/results.json. Result note: docs/research/V69_RESULT.md. No registry write, no AWS, no paid data, no docker, no holdout read.

## 0. Prior check (why this is new)
- Registry row 428 (V38, BTC exposure 0-2x): GATE_m2 is the same four-signal gate at 2x, on daily spot-BTC with a 10%/yr borrow assumption above 1x, on different windows (2017-19, P1, P2). It failed the drawdown rule in one window (P3) and its raw bootstrap p was 0.043 with adjusted 0.51. 1.5x was never tested. V38 also found exposure above 1x raised drawdown in P2 and P3.
- Row 447 (V54): leverage was on the sleeve only (g), not on the BTC core. Its P6 failure came from the cash-not-collateral convention. Crediting cash as collateral was listed as an untested next step. V69 does that.
- Row 452 (V63): core at 1.0x with sleeve g 0.5 or 1.0. No core leverage.
- Row 364 (L1 A2): 2x perp carry with a different core, rejected for a liquidation breach. Row 361 (L1): BTC leverage above 1 was blocked at the oracle gate and never evaluated.
- Row 445 (V57) and V17 are US equity leverage, not coin.
- No registry row tests 1.5x on the gate core. V69 is one change from V63: the F4 weight is multiplied by 1.5.

## 1. Economic choice (fixed before the run)
- The gate is on only when at least one of its four signals is on. In those states it holds BTC. Scaling that exposure to 1.5x is the smallest step above 1x that raises bull participation without a change in the gate rule.
- The sleeve weight 0.5 is the V63 config with the smaller drawdown among the two V63 sleeve weights. It is not re-chosen.
- Prior (stated before compute): leverage on the same signal raises gains and drawdowns together. Drawdown against BTC hold is the rule most likely to fail. The result is reported either way.

## 2. Reading of "gate on" (disambiguation, fixed now)
- V63 and F4 define the core weight as the share of signals on, w_t in {0, 0.25, 0.5, 0.75, 1}, so the core is fractional. V69 keeps that weight and multiplies it by L = 1.5. Position = 1.5 x w_t. Cash when w_t = 0. That is 1.5x at all four signals on and proportionally less with partial signals.
- A binary reading (1.5x only at all four on, cash otherwise) is a different core rule. It is not tested here. Changing the reading needs its own prereg.

## 3. Data guard
- END = 2023-10-31. Daily prices and funding: Binance UM daily klines and funding zips with YYYY-MM (file name) <= 2023-10, filtered by name before any read (V44/V49 loaders), as in V63.
- Intraday path: /mnt/hdd2tb/trading_data/external/crypto/binance_um_1h_train/data/futures/um/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-YYYY-MM.zip, read only for names with YYYY-MM from 2020-03 to 2023-10. No other 1h file, no panel pickle, no file dated after 2023-10-31.
- Account window: 2020-03-01 to 2023-10-30 (V63 window). The gate signal uses closes from the earliest UM history inside the TRAIN files.

## 4. Core (perp, funding paid)
- At each daily close t: four signals = close above SMA50, SMA100, SMA200, and close_t above close_{t-30}. w_t = signals on / 4. Before 200 closes exist, w_t = 0.
- Timing as F4 and V63: weight set at close t applies to the return from close t+1 to t+2. Position on day d is 1.5 x w_{d-2}. Core return on day d = 1.5 x w_{d-2} x (r_d - F_d), with r_d the close-to-close return and F_d the daily BTC funding sum (long pays; missing = 0).
- Cost: c x 1.5 x |w_{d-2} - w_{d-3}| per day, with c = 20bp (headline) or 10bp (reported). Entry cost is charged the same way from zero.
- Benchmark: BTC hold, weight 1 from 2020-03-01, same convention, same funding, same entry cost c x 1.

## 5. Sleeve (unchanged from V63 section 4)
- Sleeve return s_d = V42 C_W28_K10_s+ net of costs and funding (V54 section 2 engine). Sleeve weight g = 0.5 (candidate) and g = 0 (reference, not a candidate). Sleeve return added as g x s_d.

## 6. Combined account
- R_d = core_d + g x s_d. Cash earns 0. E_0 = 1 at 2020-03-01. Cumulative equity = product of (1 + R_d).
- Fixed configurations: g = 0 (reference) and g = 0.5 (candidate), each at 10bp and 20bp. Headline: 20bp.
- Checks printed: sleeve A reproduces V42 H1 and H2 at 10 and 20bp (same check as V63).

## 7. Regime labels (fixed, descriptive, ex post; not a trading input)
- Per calendar quarter on BTC close: R_q = close(last day of quarter) / close(last day of previous quarter) - 1 (2020Q1 uses 2019-12-31; 2023Q4 ends 2023-10-30). Bull if R_q > +20%. Bear if R_q < -20%. Sideways otherwise. Labels are used only for the regime table and the bear descriptive. The trading rule never reads a label.

## 8. Metrics
- Windows: FULL = 2020-03-01 to 2023-10-30; H1 = to 2021-12-31; H2 = from 2022-01-01.
- Per window: CAGR, max drawdown (close-to-close equity), excess CAGR over BTC (pp), daily Sharpe (sqrt 365), core levered turnover per year (sum of |Δ(1.5w)| / years), sleeve turnover per year, and one-sided block bootstrap p for the mean daily excess over BTC (block 7 days, 5000 resamples, seed 54, centred; V54.boot_p).
- Regime table, for each label: compounded return of the account and BTC over the label's days, MDD inside those days, share of days long, core turnover per year.

## 9. Margin and liquidation (cash as collateral, 1h path)
- Account model: all equity E_d is USDT margin. Cash counts 1:1 as collateral, with no haircut. BTC is not used as collateral. The perp PnL settles into the same margin.
- Position at the start of day d: core long 1.5 x w_d x E_d, sleeve gross g x E_d.
- Maintenance rate MMR = 5% of notional (V54 constant, stricter than the exchange tier-1 rate, so a pass is conservative). Initial margin IMR = 50%. Max gross = 1.5 + 0.5 = 2.0, so IM holds by construction (0.5 x 2.0 = 1.0 of E).
- Path, primary check: for each 1h bar h in day d, with x_h = low_h / open_d - 1 (BTC long adverse move), and adv_d = the sleeve's daily adverse excursion per unit gross (V63 method: daily low/high with sleeve weights, daily bound because sleeve 1h data is not used):
  equity_h = E_d + 1.5 w_d E_d x_h + g E_d adv_d ; notional_h = 1.5 w_d E_d (1 + x_h) + g E_d.
  Liquidation at bar h if equity_h < MMR x notional_h.
- Cross-check, reported only: the same test with the daily low (x = low_d / open_d - 1, one bar per day).
- Pass needs 0 liquidation days on the 1h path, FULL, at 20bp. Min margin ratio (equity / notional) is reported.

## 10. Pass rule (fixed now; one candidate, g = 0.5, at 20bp, FULL)
PASS iff all hold:
- A1: FULL CAGR of the account > FULL CAGR of BTC hold. "Bull, bear and sideways taken together" is read as the full window, which contains all three regimes. Per-regime CAGR is reported, not a pass condition.
- A2: FULL max drawdown of the account is shallower than BTC hold (|MDD_account| < |MDD_BTC|).
- A3: no liquidation day on the 1h path (section 9).
- A4: one-sided block bootstrap p < 0.05 for the mean daily excess over BTC (FULL).
Reported only: H1 and H2 excess, bear-day return versus BTC, turnover, 10bp results, daily-bound cross-check.

## 11. Not claimed
- Gate G stays 0 whatever the result. A pass allows at most a forward observation at 1.5x with a new prereg and the user's approval. A fail closes this combination on TRAIN.
- Not checked: spot-only execution, sleeve 1h path (daily bound used), tax, any data after 2023-10-31, any funding-rate shock beyond the recorded prints.
