# PREREG COIN L1 XS (2026-12-22): market-neutral cross-sectional funding carry, 16 cells, TRAIN-reused window

Status: FROZEN before any strategy code touches real panel values. Any later change to rules, grid, windows, costs, eligibility or criteria = new prereg.
Label: SCREEN-LEVEL on TRAIN-reused data (2020-11..2023-10 already read by earlier rounds). A PASS is a candidate for a future fresh-data prereg. It is NOT G and is NOT evidence of beating buy&hold.
Data QA before freeze (recorded): index dates, NaN counts per symbol, delist/tradable fields and spot-overlap only. No return, funding level or strategy statistic was computed.

## 0. Why this design
- A2 (BTC only, K=1, 2x perp leverage) failed on leverage (liquidation buffer breached 41 days) and on 6.6%/yr net. This tests whether a many-name, lower-leverage, market-neutral book keeps carry while cutting liquidation risk.
- Carry does not beat a bull buy&hold. It is judged on its own absolute net return, sub-period sign and drawdown. The buy&hold comparison is REPORTED only.

## 1. Data (fixed)
- File: trading_data/cache/goal_20261223/input/d1_daily_panels_20261206.npz (copy of the d1 panel).
- Perp arrays: um_symbols, um_index_ms, um_closes, um_highs, um_funding (daily sum of three settlements), um_tradable. Spot arrays: spot_symbols, spot_index_ms, spot_closes. Align by UTC date, never by index position across the two panels.
- Rows dated 2023-11-01 are excluded. Loader asserts max date <= 2023-10-31.
- Data window 2020-11-01..2023-10-31 (lookback starts 2020-11-01). Trading sample 2021-02-01..2023-10-31.
- Sub-windows: S1 = 2021-02-01..2021-12-31, S2 = 2022-01-01..2022-12-31, S3 = 2023-01-01..2023-10-31.
- Not read: CONFIRM (2026-12-01+), extension (2026-12-16..21), tick data of any kind, 2023-11+ holdout, sealed (2026-06-01+).

## 2. Universe and eligibility (fixed)
- Candidate names: the 34 um_symbols. Only names with a spot series in spot_symbols (the spot hedge leg) are eligible. The eligible set is fixed in code from the spot-overlap QA (17 names).
- On decision date d (1st of month), name i is eligible iff for every day in its lookback window [d-L, d-1] and day d: um_tradable true, perp close finite, spot close finite, funding finite. A name with any NaN in its window is excluded, not filled.
- Missing-value rule: a held pair with a non-finite perp or spot close, or funding, on any day = run abort for that cell (fail closed). No interpolation anywhere.

## 3. Rule (16 cells)
- Decision dates: 1st of each month from 2021-02-01 to 2023-10-01 (33 dates). Between decisions nothing changes. Rolls <= 12/yr.
- F_i(d) = mean of um_funding_i over the L days ending d-1. Positive funding means the short perp receives.
- Candidate set: eligible names with F_i > 0. Pick the top K by F_i (if fewer than K candidates, take all). Equal weight across picked names.
- Gate (binary, decided at d using data <= d-1): gate ON if the BTC regime label at d-1 is not bear. If gate OFF, the book is flat (all pairs closed) until the next decision.
- Grid (16 cells = 2 x 2 x 2 x 2):
  - L in {30, 90} days (trailing funding window)
  - K in {3, 10} names
  - m in {0.5, 1.0}: perp collateral as a fraction of perp notional (perp leverage 1/m; m=0.5 is 2x, m=1.0 is 1x)
  - gate in {always-on, not-bear gate}
- Pair construction: for each picked name i, spot long notional X_i and perp short notional X_i, with X_i = E_d / (K (1 + m)). Units u_i = X_i / S_i(d) on spot, and the same u_i on the perp short. Units fixed until the next decision.
- Regime label (fixed, BTC spot): SMA200 = mean of last 200 closes; slope = SMA200_t - SMA200_{t-20}. bull: close > SMA200 and slope > 0. bear: close < SMA200 and slope < 0. sideways otherwise. The label for day t uses data <= t.

## 4. Book, P&L and costs (fixed)
- Daily equity: E_k = E_{k-1} + sum_i u_i (S_k - S_{k-1}) - sum_i u_i (P_k - P_{k-1}) + sum_i g_k u_i P_k f_{i,k} - cost_k. Cash earns 0. r_k = E_k/E_{k-1} - 1 on the whole book.
- f_{i,k} = um_funding of day k. g = 2/3 on the entry day of a pair (00:00 UTC settlement at fill time), else 1. This timing assumption is carried from A2 and is NOT re-verified here (stated caveat).
- Costs: 6 bp per unit traded per leg. A pair opened, closed or resized costs 6bp x u_i x (S_i + P_i) for the change. Stress: 12 bp per leg and g = 0 on entry days.
- Trades at decision date d are priced at the close of day d-1 (decision uses data <= d-1). Simplification applied identically to all cells.

## 5. Liquidation buffer (perp short, explicit)
- Each day k, a pair's perp is checked with the intraday high: breach if P_high_k / P_ref - 1 >= m - 0.055, where P_ref = perp close at the pair's last trade (m - 0.05 safety margin, - 0.005 maintenance). m = 0.5 gives +0.445; m = 1.0 gives +0.945.
- Any breach in a cell = that cell FAILS G4 (no re-selection). Breach count is reported.

## 6. Metrics and gates (fixed; absolute criteria only)
- Annualized net return per sub-window: (E_end/E_start)^(365.25/days) - 1, and for the whole sample.
- Max drawdown of E over the whole sample.
- Regime profile by BTC label: mean daily book return and sum of returns on bull, bear and sideways days; days in each label; rebalances per year.
- Gates (ALL must hold for PASS):
  - G1: Holm-adjusted one-sided p <= 0.05 for mean daily net return > 0. Stationary bootstrap over days (Politis-Romano, mean block 20 days, B = 2000, seed 20261222). Symbols are pooled inside each day's book, so resampling days keeps cross-symbol dependence. Holm over the 16 cells.
  - G2: annualized net return > 0 in each of S1, S2, S3.
  - G3: max drawdown >= -10%.
  - G4: no liquidation breach.
  - G5: stress annualized net return > 0.
  - G6: whole-sample annualized net return >= 7.0%/yr (same threshold as A2 G1, for comparability).
- REPORTED, not gates: BTC spot buy&hold net (6 bp entry/exit) over 2021-02-01..2023-10-31; CAGR gap to it; bull-day and bear-day sums versus BTC; sideways-day rebalance counts.
- Round PASS = at least one cell passes G1..G6. Otherwise NULL, logged as failed research.

## 7. Self-tests (must pass on synthetic data BEFORE any real-data read)
- Synthetic oracle (planted edge): 34 synthetic names with spot and perp prices from a common GBM (daily vol 3%), basis noise 0.1%/day, BTC regime path as in section 3. Planted funding mean 0.0005/day for all names. Planted cell: L=90, K=10, m=1.0, always-on. Requirement: planted cell passes G1..G6 on >= 80% of 50 seeds. Oracle covers the full pipeline including the liquidation check.
- Synthetic null: zero-mean funding noise with sd 0.0003 (no persistence), same prices. Requirement: false PASS rate of any cell <= 0.10 over 50 seeds.
- Causality: weights and equity up to day t do not change when all data after t is replaced by random garbage (every cell, random cut).
- Closed form: a single fixed pair with no rebalance and zero funding must match E_end = E_0 + u(S_end - S_0) - u(P_end - P_0) - entry/exit cost to 1e-9.
- Any self-test failure = job exits nonzero, no real-data result is produced.

## 8. Failure criteria
- A cell fails if any of G1..G6 fails. Thresholds are fixed here and are not relaxed after results.

## 9. Reporting
- JSON out/L1XS_results.json inside the job; registry row; failed-research log entry; summary REPORT_COIN_L1_XS_20261222.md. No CONFIRM, holdout or sealed data read.

## 10. Amendment v2 (written before ANY real-data strategy read; v1 sha256 bb9459e805fedf18233086127e16ced25f944b1e2cf1d07493cdddb16b1a0506 kept as PREREG_COIN_L1_XS_20261222_v1.md)
- Section 2 eligibility window is [d-L, d-1] only. The v1 phrase "and day d" is removed: the decision is made at the close of d-1, so day d's flags are not known then.
- Section 6 G1 p-value: recentered stationary bootstrap. Demean the daily series, resample days (block mean 20, B = 2000, seed 20261222), one-sided p = share of bootstrap means >= the observed mean. The v1 wording "share of bootstrap means <= 0" on uncentered data is not a valid test of mean > 0 and is replaced.
- Section 3 sizing: X_i = E/(K(1+m)) with K the configured maximum. If fewer than K names pass, the remainder stays in cash (earns 0).
- Data QA done before v2 (index dates, NaN counts, tradable flags, spot overlap): no returns, funding levels or strategy statistics computed.

## 11. Amendment v3 (after L3 review FIX of v2, before any real-data strategy read; v2 kept as PREREG_COIN_L1_XS_20261222_v2.md, sha b76a867c50e1d6589b1966fa37478ee6a7da45e910ab5b87e96e15e3b5996cea)
- Scope of the result: a PASS or NULL here is SCREEN-LEVEL. Holm is over the 16 cells of this round only. It is NOT corrected against the cumulative trial ledger (docs/research/DENOMINATORS.md), and every cell is logged there as a trial.
- Buy&hold is reported at both 6 bp and 12 bp per leg (over the same window). The 6 bp base is below the usual 10 bp spot taker rate; the 12 bp stress is the cover for that. Carry is compared to buy&hold only as a reported number, never as a gate.
- Causality self-test: 5 seeds, a random cut per seed, garbage after the cut, all 16 cells (replaces the single fixed cut in v2).
- Data: spot closes and spot dates are sliced to dates up to and including 2023-10-31 at load time, so no spot row from the 2023-11-01 boundary is ever read.
- Caveat kept: the entry-day funding weight g = 2/3 is an unverified timing assumption (stress uses g = 0).

## 12. Amendment v4 (after job xs_004 ABORTED all 16 cells; before any performance output)
- Evidence: xs_004 (code sha a73e7ebf..., prereg v3) aborted every cell at 2022-02-16 with "missing data on held pair". Diagnosis: held names BZRXUSDT (spot last valid 2021-12-20), BTTUSDT (spot last valid 2022-01-17) and others lost both legs' data (delisted or series ended). Not an alignment error. v3 had no rule for a held pair whose data ends. No performance number was produced.
- Rule change (missing-data rule only; grid, costs, gates, eligibility, data and self-tests unchanged): if a held pair has any non-finite close, high or funding on day d, it is FORCE-CLOSED at the last valid close (day d-1). Its P&L stops; exit cost = 6 bp x u x (S + P) on the last valid close. The name is then ineligible until its lookback window is complete again.
- Stress set (G5) additionally writes off the spot leg of a force-closed pair (loss = u x S at the last valid close). Base set does not write it off. The 12 bp stress and the write-off are the only cover for delisting losses.
- Reported: count of force-closed pairs per cell (forced_exits), and the book return contribution of those exits.
- Caveat: a force-close at the last valid close in the base set is optimistic for names that collapse. The G5 write-off is the conservative bound and is reported next to base.
- Decision basis: the v4 change is chosen for data accounting (the rule had no case for series ending). It was not chosen by any performance number. All gates are unchanged.
- v3 sha256 90490aa27852d64f24ba1afc31506a362cfbd856f1d50c6fd26d12400e002fbc kept as PREREG_COIN_L1_XS_20261222_v3.md. xs_004 is a counted, ABORTED trial.

## 13. Amendment v4b (after L3 v4 review FIX; supersedes the write-off wording in section 12)
- Base set now writes off the spot leg of every force-closed pair (loss = u x S at the last valid close), the same as the stress set. Reason: L3 showed that a base without write-off exits at the day-t close on information that exists only on day d, which is optimistic and is not the fail-closed set.
- Options considered: (a) base without write-off, (b) base with write-off. Option (a) was REJECTED because it is the favourable convention. Option (b) is adopted as the base. This is a choice by conservatism, not by any performance figure.
- The no-write-off figure is reported as a DIAGNOSTIC only (field diagnostic_no_writeoff_ann). It is never an input to G1 to G6.
- Stress set (G5) = base with 12 bp per leg and g = 0 on entry days (write-off is already in the base).
- Caveat: a single NaN day in one funding or high value force-closes a healthy pair (a temporary gap is treated as a delisting). This is causal and conservative on cost, and it adds an exit and a write-off. The count forced_exits is reported per cell so this effect is visible.
- Self-test addition: closed-form check of a forced close (cost and write-off on day d, no P&L after the last valid day), tolerance 1e-9.
- Sections 1 to 11 and the gates are unchanged. Prereg v4a (before this amendment) kept as PREREG_COIN_L1_XS_20261222_v4a.md.
