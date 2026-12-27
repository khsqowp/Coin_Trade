# V57 prereg: US ETF volatility-managed exposure and cross-asset risk budget vs SPY buy-and-hold (TRAIN only, 2026-12-27)

Status: written and committed before any return of this study was computed. Only file names, tickers and row counts (scratchpad/strategy_bt/harness/V57_inventory.py, V57_inventory2.py) were looked at. Holdout (after 2018-10-26) is closed and is never opened here.

## 0. Question and bar
Can a preregistered, low-turnover rule beat SPY buy-and-hold on compounded net return, with a smaller bear-market drawdown and little trading in sideways years, on TRAIN data only?
Any PASS is a screen-level result on consumed data (2002-2018 was read by earlier US families, see registry ids 163-167, 267-300, 327-360). It cannot confirm a strategy and cannot open a holdout. G pass stays 0.

## 1. Data and window
- Prices: trading_data/external/equities/us/yahoo_daily_us_etf.parquet, adj_close (total return). Read with a pyarrow filter date <= 2018-10-26; later rows are never loaded.
- Cash and financing rate: F-F daily RF (trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv), percent per day, divided by 100. Rows after 2018-10-26 are dropped on load.
- Window: 2002-07-30 to 2018-10-26. Burn-in 252 sessions. Evaluation from the first session after burn-in (about 2003-08) to 2018-10-26.
- Halves (fixed): H1 = 2003-08 to 2010-12-31, H2 = 2011-01-01 to 2018-10-26.
- Sessions = SPY dates inner-joined with RF dates.
- Real-instrument check window: SSO from 2006-06-21 (section 8 only).

## 2. Execution and costs (fixed)
- Decision at close t. Fill at close t+1 (1-day fill delay). The exposure e_t applied to return r_t equals the decision made at close t-2. Trade cost is charged on the day the fill happens.
- Trade cost c per unit of |change in exposure|: base 10 bp, stress 20 bp.
- Expense ratio, charged daily on the risky leg: SPY 0.0945%/yr, TLT 0.15%/yr. Synthetic leverage has no ETF expense.
- Cash (1-e) earns RF. Exposure above 1 (e-1) is financed at RF + s: base s = 0.50%/yr, stress s = 1.00%/yr.
- Buy-and-hold SPY: fully invested, expense 0.0945%/yr, one entry at base cost c.
- Stress run = c 20 bp and s 1.00%.
- Metrics: CAGR (compound, net), MDD on the daily equity curve, Sharpe (excess over RF, annualized), annual one-way turnover (sum |Δe| / years), average exposure.

## 3. Family A (primary, volatility-managed exposure on SPY): 20 cells, K_A = 20
- sigma_t = annualized std of daily simple SPY returns over the last N sessions up to and including t, N in {20, 63}.
- Raw target w_t = min(Lmax, tv / sigma_t), with Lmax in {1.0, 1.5} and tv in {0.10, 0.12, 0.15, 0.18, 0.22}.
- No-trade band: h_t = w_t if |w_t - h_{t-1}| >= 0.10, else h_{t-1}. The decision series is h_t (band applied before the fill delay).
- Cell name: A(N, tv, Lmax).

## 4. Walk-forward parameter choice (family A only, past data only)
- At the first session of each calendar year Y from 2005 to 2018 (for example 2005-01-03), choose one cell from the 20 using only sessions from 2003-08 to the last session before Y.
- Objective: maximize the past base-cost compound log growth.
- Feasibility: past MDD of the cell <= past MDD of SPY over the same sessions. If no cell is feasible, use SPY buy-and-hold (e = 1) for that year.
- Ties go to the earlier cell in the grid order above.
- The chosen cell is held until the next selection. This gives the walk-forward path (WF), evaluated out-of-sample from 2005-01-03 to 2018-10-26.

## 5. Family B (secondary, cross-asset risk budget, fixed): 4 cells, K_B = 4
- Assets: SPY and TLT (both available from 2002-07-30). Gold is excluded because GLD starts in 2004-11.
- Monthly decision at the last session of each month. An asset is eligible if its close is above its 210-session simple moving average. Eligible assets get inverse-vol weights (63-day std). If no asset is eligible, the portfolio is in cash.
- Portfolio vol target: scale = min(1, tv / ex-ante portfolio vol from the 63-day covariance). Cells: B(tv) with tv in {0.08, 0.10, 0.12, 0.15}.
- Same execution and cost rules as section 2 (TLT expense 0.15%/yr).

## 6. Metrics for the bear and sideways questions
- Bear DD: max drawdown of the cell's own equity curve inside 2007-10-01 to 2009-06-30.
- Sideways years: calendar years with SPY total return in [-5%, +5%]. Average annual one-way turnover in those years.

## 7. Pass gates (all required; base costs unless stated)
- P1 Return: CAGR(cell) - CAGR(SPY) > 0 on the full window AND in both H1 and H2.
- P2 Bear DD: MDD(cell) < MDD(SPY) on the full window AND bear DD(cell) - bear DD(SPY) >= +0.05.
- P3 Block bootstrap: stationary block bootstrap (mean block 20 sessions, B = 2000, seed 20261227) on d_t = log(1+cell net r_t) - log(1+SPY net r_t). One-sided p = share of bootstrap means <= 0. Holm-adjusted p over K_A (family A) or K_B (family B) must be <= 0.05 on the full window. H1 and H2 each must have raw p <= 0.05.
- P4 Stress: CAGR(cell, stress) - CAGR(SPY, base) > 0.
- P5 Trading: average one-way turnover in sideways years <= 1.0 per year, and full-window turnover <= 4.0 per year.
- P6 WF path: P1 and P2 hold for the WF path (section 4), in both halves.
- Family verdict:
  - PASS_TRAIN_SCREEN if at least one cell passes P1 to P5 (family A or B), and the WF path passes P6.
  - Otherwise NONE for the family, with the best cell reported.

## 8. Real-instrument robustness (descriptive, no gate)
- Replace synthetic leverage in the WF path by real SSO (2x SPY), from 2006-06-21 to 2018-10-26. Target: SSO weight = (e_t - 1)/2 when e_t > 1, cash otherwise. Costs as section 2 (no financing charge, SSO expense is already in its price).
- Compare with SPY on the same window.

## 9. Duplicate check (rejected or consumed families, read before writing this prereg)
- Registry 26, 48, 49 (SMA200 gate; vol-target overlay on US momentum): cash-switch and vol-target overlays reduced MDD but lowered CAGR.
- Registry 267, 268, 272, 273, 278, 279, 282, 283, 284, 287, 289: NEWI-35/36/09/23/24/28/42/43 and NEWG-US-01/03/04/07, all on TRAIN. Risk parity and bucket caps lost to SPY on return. Volatility percentile and credit tilts failed the 2018 gate.
- Registry 327, 338, 349, 354, 360, 365, 366: Z42/Z54/Z65/Z70/US-L2 timing and rotation, all rejected.
- Registry 377 (E2, vol-target and drawdown-scaled SPY): the oracle gate failed and no real data was read. This prereg is the first real-data read of a volatility-managed SPY with financing cost. Its grid (N, tv, Lmax) differs from E2's cells, so it is not a rerun of E2.
- Family B is close to registry 278 and 283. It is kept only as a fixed secondary check with its own K.

## 10. Not checked
- No holdout. No intraday execution. No borrow availability or margin-call modeling. No taxes. No tracking error versus a futures-based implementation. No deeper history before 2002 (SSO and UPRO are not used for the primary family).
