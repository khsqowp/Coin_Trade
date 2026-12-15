# Z67 preregistration: US equity regime-adaptive allocation, three eras (2026-12-15)

Lane Z67. Local server only (noroot@100.67.12.32). No AWS, no Codex, no paid data, no sign-ups. Written and committed before any result. Changes after this commit are a new family, not an amendment.

## 0. Data, eras, timing
- Market and cash: Kenneth French US daily factors (F-F_Research_Data_Factors_daily: Mkt-RF, RF). Free public file. Its manifest (URL, SHA256) is recorded when it is added. r_m = Mkt-RF + RF. Cash return = RF.
- Industries: 10_Industry_Portfolios_Daily, value-weighted block only, from the local copy under trading_data/external/equities/factors/french/. EW10 is the arithmetic mean of the 10 industry returns computed here.
- Eras (nominal): E1 1926-07-01..1959-12-31; E2 1960-01-01..1992-12-31; E3 1993-02-01..2018-10-26.
- Evaluation of each era starts after a 504-trading-day burn-in inside that era. Burn-in days are not evaluated. Each era is a standalone sample.
- Reader stops at the first row after 2018-10-26. Nothing later is read. The US holdout and sealed data (>= 2026-06-01) are not touched.
- Timing: signals at close of day s use data dated <= s only. Positions are set at the close of the last trading day of each month (signal day s) and held from the next trading day.

## 1. Modules
Regime detectors (risk-off flag on signal day s):
- T200: risk-off if index P(s) < SMA200 of P, where P is the cumulative product of (1 + r_m) within the era.
- VOL: risk-off if the annualized 21-day realized std of r_m has percentile rank >= 0.80 within its trailing 504 values.
- DD: risk-off if P(s) / running max of P up to s - 1 <= -10%.
- T200DD: risk-off if T200 and DD are both on.

Asset selection (sleeve weights over the 10 industries):
- EW10: equal weight, all 10.
- MOM(k,L): top k by trailing L-month cumulative return (L months = 21L trading days), equal weight. k in {1,3}, L in {3,6,12}.
- LV3: the 3 industries with lowest trailing 252-day realized std, equal weight.

Sizing and cash:
- Vol target VT in {10%, 15%} annualized: sleeve exposure e = min(1, VT / sigma63), sigma63 = annualized std of the sleeve's own last 63 daily returns up to s. No leverage: e <= 1.
- Regime cash share c in {50%, 100%}, applied when risk-off: exposure multiplied by (1 - c). Regime-free cells have no c.
- Unused exposure (1 - e) is cash earning RF daily.
- Positions drift daily between rebalances. Each rebalance trades back to target.

## 2. Cells (K = 144, cap 150)
- Regime-on: detector (4) x c (2) x selection (8) x VT (2) = 128.
- Regime-free: selection (8) x VT (2) = 16.
- The cash-share 0 baseline is the regime-free family. No other cells are evaluated.
- Benchmark: market hold of r_m. No rebalancing, no costs, no financing.

## 3. Costs
- Cost on each rebalance = 0.0006 x turnover, where turnover = sum over assets including cash of |target weight - drifted weight|. Subtracted on the rebalance day.
- Financing: none. The line 1bp/day financing none is read as no financing charge. Exposure never exceeds 1, so no borrowing occurs.

## 4. Metrics (per cell, per era, net daily returns on evaluation days)
- CAGR; MDD on equity from era start; Calmar = CAGR / |MDD|.
- Sharpe = mean(r - rf) / std(r - rf) x sqrt(252).
- Upside capture UC = mean(r_s | r_m > 0) / mean(r_m | r_m > 0). Downside capture DC = mean(r_s | r_m < 0) / mean(r_m | r_m < 0).
- Turnover per year.
- Net excess vs market hold, per era: dCalmar = Calmar_cell - Calmar_mkt; dSharpe = Sharpe_cell - Sharpe_mkt.

Bear episodes, fixed now, each fully inside one era's evaluation window:
- B1 1929-09-01..1932-07-31 (E1)
- B2 1973-01-01..1974-12-31 (E2)
- B3 2000-03-01..2002-10-31 (E3)
- B4 2007-10-01..2009-03-31 (E3)
DR_b = |MDD_mkt,b| - |MDD_cell,b| in percentage points, MDD measured inside the episode window from its first day.

## 5. Candidate rule
A cell is a candidate only if all of the following hold:
(a) Same-sign net excess: in every era, dCalmar > 0 OR dSharpe > 0.
(b) Bear reduction: DR_b >= 15 pp in all four episodes.
(c) FWER: single-step Romano-Wolf p_c < 0.05 (section 6).
Upside and downside capture are reported, not part of the rule.

## 6. Multiple testing
- Statistic: T_c = min over eras of dSharpe_{c,e}. Family max M = max over cells of T_c.
- Bootstrap: within each era, B = 2000 stationary-bootstrap paths (mean block 20 trading days) of that era's evaluation dates. Dates are resampled jointly across market, RF and all 10 industries. Each path re-runs all 144 cells with the same rules, recomputing signals inside the path with its own 504-day burn-in (not evaluated). Paths are drawn independently across eras; path index b is paired across eras only for the min.
- Recentered: M*_b = max over cells of min over eras of (T*_{c,e,b} - T_{c,e}).
- Family p = fraction of b with M*_b >= M. Family passes at 5% if p < 0.05.
- Per-cell p_c = fraction of b with M*_b >= T_c (single-step Romano-Wolf).
- Holm across K = 144 is also reported.
- Holm at cumulative denominators: report p_c x 4,327,751 and p_c x 5,205,418, capped at 1. With B = 2000 the smallest reportable p is 1/2001, so these cumulative figures cannot fall below 1 at this resolution. This is reported, not hidden.

## 7. Verification before any real run
Unit tests (z67_test.py), all must pass:
- No look-ahead: changing returns on or after day s + 1 does not change signals or weights set at s.
- Cost mutation: with cost set to zero the output must change (asserts cost is applied).
- Same-bar fill mutation: applying weights to the signal-day return must change the output, and production code must not do it.
- Future-regime label mutation: shifting the regime flag forward by one month must change the output.
- Burn-in: no evaluation date before era start + 504 trading days.
- Date guard: no row after 2018-10-26 is loaded; loader asserts the max date.
Then one real-entrypoint run (z67_run.py) on the full eras.

## 8. Known limits (stated before results)
- E3 (1993-02..2018-10-26) overlaps Z65's sample. Z65 used SPY and a CRSP industry rule; Z67 uses French market and industry returns. The two are not independent.
- Era split and episode choice were made with knowledge of history. The split is not fully independent of that knowledge.
- French industry and market series are CRSP value-weighted, and the industry series carry no delisting gap as used. Costs are a 6bp proxy; ETF spreads are not modeled.
- Cash earns the French RF series (a T-bill proxy).
- B = 2000 limits p resolution to 1/2001.

## 9. Report
harness/REPORT_Z67_20261215.md. Top line = one-line result. Then per-era table, episode table (DR_b per cell), family p and per-cell p, failures by cause, and unverified items. Candidates count reported; a pass requires all of section 5.
