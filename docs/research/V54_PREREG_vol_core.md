# V54_PREREG_vol_core: BTC core with volatility-targeted weight plus taker sleeve A, weights chosen walk-forward (TRAIN only, pre-registered)

Status: frozen before any V54 performance computation. Written 2026-12-27 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). Runner: scratchpad/strategy_bt/harness/V54_portfolio.py. Output: trading_data/cache/v54_train/results.json. Result note: docs/research/V54_RESULT.md. No registry write, no AWS, no paid data, no docker, no holdout read. Gate G stays 0.

## 0. Data guard and stop date
- END = 2023-10-31. Price and funding are read only from Binance UM daily klines and funding zips whose YYYY-MM (file name) is <= 2023-10, filtered by name before any read (loader of V49_overlay.py / V44_taker_attack.py).
- Not opened: any panel pickle (v25_train/panel.pkl, v26_train/C/panel.pkl). No 1h data (see section 7). No file dated after 2023-10-31 is read. Returns end on 2023-10-30, as in V49.
- Python only through safe_run --mem 2G with TRADING_DATA_DIR and PYTHONIOENCODING=utf-8.

## 1. Question and selection disclosure (read before the rules)
- Question: can a BTC core with a volatility-managed weight and a market-neutral sleeve raise return or cut bear drawdown relative to BTC hold, and how much of any gain survives weight choice made only from past data?
- Sleeve A (V42 C_W28_K10_s+) was chosen on this same TRAIN data (docs/research/V42_RESULT.md; V44, V49, V50 reused it). It is not out of sample. Every number from V54 is a TRAIN screen, not a confirmation.
- The volatility target is a new rule. It is motivated by the repeated finding that the BTC leg drives drawdowns (V49, V38: exposure timing did not raise return). Its level grid below is fixed here, before any result.
- Excluded on purpose: sleeve F (funding-2d). V49 showed its H2 return is negative at 20bp next open (-1.2%), and its selection premise is fragile. Funding carry as a standalone sleeve: V27 says it needs a one-way cost of 5bp or less, which the 10 and 20bp grid does not meet. Both are left out to keep the grid small and avoid choosing sleeves after seeing results.
- Not run here: the US equities TRAIN lead (see the V54 result note for a short reason, no test).

## 2. Assets and returns
- BTC leg: UM BTCUSDT perpetual. Price return is open to open: rB_d = open_{d+1}/open_d - 1 (same convention as V49). Funding: daily sum of the BTC funding prints by UTC date, missing = 0. Long pays funding: BTC funding return = -F_BTC,d.
- Sleeve A: rebuilt with V44_taker_attack helpers exactly as V49 section 2 (universe ROT_orderlevel.why_excluded; PIT top 45 by 30-day median quote volume; signal = 28-day mean of taker-buy quote share; decisions every 7 days on the grid (t - 2020-03-01) mod 7 == 0; long top 10 +0.5/10, short bottom 10 -0.5/10; fewer than 20 valid names holds zero). Sleeve return s_d = V44.net_of(backtest, fee) at unit gross, fee in {10bp, 20bp} one way, fill at next open (L=1). The sleeve's own turnover is charged inside s_d. Reproduction check: sleeve A at 20bp next open H1 cumulative must equal V42 (155.2%) and H2 must equal 40.2%. A failed check is BROKEN and is reported as such, not fixed by changing rules.

## 3. The account (fixed grid of 12 configurations)
- Account equity E. BTC notional = b_t x E; cash = (1 - b_t) x E earns 0. Sleeve A gross = g x E, sleeve return scaled by g (linear).
- Volatility target: sigma_hat_t = sqrt(365) x std of the last 60 daily log close returns of BTC, using closes up to and including the decision day t only. b_t = min(1, S / sigma_hat_t) for S in {0.50, 0.75, 1.00}. S = none means b_t = 1. Leverage is not allowed (b <= 1).
- g in {0, 0.5, 1.0}.
- Grid = {S in 0.50, 0.75, 1.00, none} x {g in 0, 0.5, 1.0} = 12 configurations. The BTC-only benchmark is (S = none, g = 0).

## 4. Execution, costs and daily return
- Decisions on the weekly grid (t - 2020-03-01) mod 7 == 0 with t + 2 days <= END. Sleeve A decisions use the V44 schedule (L=1). BTC notional b_t is set at the decision and effective from the open of t+1 (L=1).
- Costs: c in {10bp, 20bp} one way on |delta b| for the BTC leg, plus the sleeve's own turnover inside s_d. Entry cost c x b_start on the first day of the account (charged for every configuration, including the benchmark).
- Daily account return: R_d = b_d x (rB_d - F_BTC,d) + g x s_d - c x |delta b_d| (on the day of the change). Cash earns 0.
- Equity E_0 = 1 at 2020-03-01. Cumulative = product of (1 + R_d).

## 5. Walk-forward weight choice (the main test)
- Candidate set = the 12 configurations of section 3. Each configuration's daily return R_cfg,d is computed on its own; no future data is used in any of them (the vol target and sleeve signal use data up to the decision day).
- Reselection at the first decision day of each calendar quarter from 2020-07-01 onward, using only returns dated before that day. Score = CAGR / |MDD| of the configuration's account return over the trailing 365 days (or since 2020-03-01 if shorter). Require at least 180 days of history, otherwise no reselection that quarter. Ties go to the earlier configuration in the grid order of section 3.
- Until the first reselection (about 2020-09-01) the walk-forward account holds the BTC benchmark (S = none, g = 0).
- Stitched daily return: R_WF,d = R_chosen(d),d. At each switch on day k, deduct c x (|delta b| + |delta g|) with the path values of the old and new configurations on day k (approximation, stated).
- Walk-forward OOS window: 2020-09-01 to 2023-10-30 (the period after the first reselection). Subwindow H2 = 2022-01-01 to 2023-10-30.
- Oracle (information only, uses future data, not eligible for the pass rule): the configuration with the best full-window CAGR / |MDD|.

## 6. Metrics and comparisons
- CAGR, max drawdown (close-to-close daily equity), annualised daily Sharpe (sqrt(365)), annual turnover (BTC leg sum |delta b| per year and sleeve turnover per year, both reported), number of rebalance events.
- Excess CAGR over BTC on the same window (percentage points), at 20bp (headline) and 10bp.
- Block bootstrap one-sided p for the mean daily excess return over BTC: block 7 days, 5000 resamples, seed 54, centred resampling (same as V49).
- Windows: FULL = 2020-03-01 to 2023-10-30 (fixed configurations only, in-sample for the menu); OOS = 2020-09-01 to 2023-10-30 (walk-forward); H1 = 2020-03-01 to 2021-12-31; H2 = 2022-01-01 to 2023-10-30.

## 7. Margin check and what is not checked at 1h
- Daily check with the V49 method: haircut 20% on BTC collateral (collateral = 0.8 x b x E x (1 + worst daily low move of BTC)); sleeve adverse excursion from the daily low and high (V49 lo_p, hi_p); initial margin 50% and maintenance 5% of overlay gross g x E; cash is not credited as collateral. Liquidation days must be 0 for a pass. Minimum margin ratio reported.
- The daily low bound is at least as strict as a 1h path check: each day's low is at or below the lowest 1h low inside that day, and the check uses the start-of-day equity. So the daily check is the conservative bound for liquidation. An exact 1h path is not run here. This is a stated gap, not a pass for the 1h check.

## 8. Pass rule (fixed now)
The walk-forward account PASSES iff all of the following hold at 20bp:
- P1: OOS CAGR > BTC OOS CAGR.
- P2: OOS MDD is shallower than BTC OOS MDD by at least 10 percentage points.
- P3: H2 CAGR > BTC H2 CAGR.
- P4: one-sided block bootstrap p < 0.05 for the mean daily excess over BTC (OOS window).
- P5: BTC-leg turnover <= 12 per year (OOS window).
- P6: no liquidation day in the daily margin check, and gross <= 2.0.
A fixed configuration is screened by the same rule on the FULL window (P1 to P6 on FULL). Passing it is reported as a menu result, not a selection. Gate G stays 0 whatever the result.

## 9. Reporting (required)
- A table of the 12 fixed configurations (CAGR, MDD, excess, H2 CAGR, turnover, p, margin) at 20bp and 10bp, plus the BTC benchmark.
- The walk-forward path: its OOS CAGR, MDD, H2, turnover, and the ratio of WF CAGR to the oracle CAGR.
- The verdict per rule P1 to P6, and the reasons for any failure.
- Any deviation from this document is stated in V54_RESULT.md with its reason. Deviations do not change the pass rule.

## 10. Not done in V54
- No sleeve F, no funding-carry standalone sleeve, no US equities test, no 2023-11 onward data, no 1h path margin, no cash interest, no slippage beyond the 10 and 20bp fees (section 4), no tax, no liquidity cap beyond V44's PIT top 45.
