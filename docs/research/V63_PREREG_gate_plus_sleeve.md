# V63_PREREG_gate_plus_sleeve: F4 BTC/cash gate as core, plus F17 taker sleeve on top (TRAIN only, pre-registered)

Status: frozen before any V63 performance computation. Written 2026-12-28 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). Runner: scratchpad/strategy_bt/harness/V63_gate_sleeve.py (reuses helpers of V54_portfolio.py, V49_overlay.py, V44_taker_attack.py). Output: trading_data/cache/v63_train/results.json. Result note: docs/research/V63_RESULT.md. No registry write, no AWS, no paid data, no docker, no holdout read. Gate G stays 0.

## 0. Prior check (why this is new)
- F4 (docs/research/F4_PREREG_forward_btc_gate4.md) and F17 (docs/research/F17_PREREG_forward_taker.md, the V42 config C_W28_K10_s+) are both frozen. Neither has been combined with the other.
- Closest tested cousins, none identical: V49 (BTC hold plus sleeve A at x1.0, no gate; NO_PASS), V54 (volatility-targeted BTC core plus sleeve A; NO_PASS, 0.2 pt miss), F15/F16 (forward only, rotation sleeve, not the taker sleeve). Registry rows 437, 447 checked.
- No new parameter is introduced. Every number below is taken from F4, F17, V42, V54 or the rule text of V54.

## 1. Selection disclosure (read before the rules)
- F4 was chosen after seeing M5 on consumed 2018-2026 spot data. Sleeve A was chosen on the same TRAIN data (V42). Both were fixed before this test. The combination is a combination of two rules already seen on TRAIN, so any pass here is a TRAIN screen, not a confirmation. It can only justify a forward observation, not a claim of edge.
- Only two sleeve weights are tested: g = 1.0 and g = 0.5. g = 0 (core alone) is reported as the reference. It is not a candidate.

## 2. Data guard
- END = 2023-10-31. Prices and funding are read only from Binance UM daily klines and funding zips with YYYY-MM (file name) <= 2023-10, filtered by name before any read (V44/V49 loaders). No panel pickle, no 1h file, no file dated after 2023-10-31.
- Account window: 2020-03-01 (V44 ANCHOR) to 2023-10-30. The core signal uses closes from the earliest UM history (BTCUSDT from 2019-09), inside the TRAIN files only.

## 3. Core: F4 four-signal BTC/cash gate (exact F4 rule, perp with funding)
- At each daily close t: four signals on/off = close above SMA50, SMA100, SMA200 (simple average of the last N closes including t), and close_t > close_{t-30}. Core weight w_t = (number of signals on) / 4, rest cash at 0.
- Signals need the full lookback. Before 200 closes exist the weight is 0 (cash). This is disclosed and is the same for benchmark-relative comparisons.
- Timing (F4 text): the weight set at close t applies to the return from close t+1 to close t+2. Let r_d = close_d / close_{d-1} - 1. Then the core return on day d is w_{d-2} x (r_d - F_d), where F_d is the BTC funding of day d (long pays; daily sum of prints by UTC date, missing = 0).
- Cost: c x |w_{d-2} - w_{d-3}| on the day of the change, with c = 10bp or 20bp per unit of weight traded. Entry cost is charged the same way from w = 0.
- Benchmark: BTC hold, weight 1 from 2020-03-01, same close-to-close convention, same funding, same entry cost c x 1.

## 4. Sleeve: F17 / V42 C_W28_K10_s+ (exact V54 section 2 engine)
- Sleeve return s_d = net of costs and funding, open-to-open next-open fill, unit gross (long 10 at +0.5/10, short 10 at -0.5/10), as V54 computes it (V44 helpers, same universe and schedule).
- Sleeve weight g in {1.0, 0.5}: sleeve return added as g x s_d. Gross of the sleeve is g.

## 5. Combined account
- R_d = core_return_d + g x s_d. Cash earns 0. Equity E_0 = 1 at 2020-03-01, cumulative = product of (1 + R_d).
- Fixed configurations: (core only, g = 0), (core + sleeve, g = 0.5), (core + sleeve, g = 1.0). Each at 10bp and 20bp. Headline 20bp.

## 6. Regime labels (fixed now, descriptive, not a trading input)
- Labels are per calendar quarter on BTC close: quarter return R_q = close(last day of quarter) / close(last day of previous quarter) - 1. For 2020Q1 the previous close is 2019-12-31. For 2023Q4 the last day is 2023-10-30.
- Bull if R_q > +20%. Bear if R_q < -20%. Sideways otherwise.
- The labels use the quarter's own return, so they are ex post and not tradable. They are used only for the regime table and for rule P7. The trading rule never reads a label.

## 7. Metrics and windows
- Windows: FULL = 2020-03-01 to 2023-10-30; H1 = 2020-03-01 to 2021-12-31; H2 = 2022-01-01 to 2023-10-30; each regime label's days (bull, bear, sideways) on FULL.
- Per window: CAGR, max drawdown (close-to-close equity), excess CAGR over BTC hold (pp), daily Sharpe (sqrt 365), core turnover per year (sum of |Δw| / years), sleeve turnover per year (unit gross turnover), number of core rebalances, block bootstrap one-sided p for the mean daily excess over BTC (block 7 days, 5000 resamples, seed 54, centred, as V54).
- Regime table: for each label, compounded return of the account and of BTC over the label's days (chained), max drawdown inside the label's days, share of days with w > 0, core turnover per year inside the label.
- Basic checks printed in the run: sleeve A at 20bp reproduces V42 H1 and H2 (V54 check, must match); BTC hold equals V54 benchmark construction within 0.1 pp CAGR where the convention is the same.

## 8. Margin and liquidation check (daily bounds, V54 method)
- Collateral = 0.8 x w_t x E x (1 + worst daily low move of BTC, open-based) + g x E x (sleeve adverse excursion from daily low/high, V49 lo_p/hi_p). Maintenance 5% of g x E, initial 50% of g x E. Cash is not collateral.
- Liquidation days must be 0 for a pass. Minimum margin ratio reported. This is the daily bound, a stated gap versus a 1h path check.

## 9. Pass rule (fixed now, one candidate at a time, at 20bp, FULL unless stated)
A configuration PASSES iff all hold:
- P1: FULL CAGR > BTC hold FULL CAGR.
- P2: FULL MDD shallower than BTC hold FULL MDD by at least 10 percentage points.
- P3: H1 CAGR > BTC H1 CAGR and H2 CAGR > BTC H2 CAGR.
- P4: one-sided block bootstrap p < 0.05 for the mean daily excess over BTC (FULL).
- P5: core turnover <= 12 per year (FULL).
- P6: no liquidation day and gross (w + g) <= 2.0.
- P7 (bear objective): the account's compounded return over bear-labelled days is greater than BTC's over the same days.
Sideways and bull results are reported only. Turnover in sideways quarters is reported with no pass role. 10bp is reported, not a pass condition.

## 10. What is not claimed
- Gate G stays 0 whatever the result. A pass here allows at most a forward observation (F20 at 1.0x), not a claim of edge. A fail closes the combination on TRAIN.
- Not checked: 1h path, spot-only execution (the core uses perp funding), tax, and any data after 2023-10-31.
