# Z68 preregistration: valid tests for the Z67 US regime family (2026-12-15)

Lane Z68. Local server only (noroot@100.67.12.32). No AWS, no Codex, no paid data, no sign-ups, no live services. Written and committed before any Z68 result. Changes after this commit are a new family, not an amendment.

Purpose: replace the invalid Z67 FWER step (stationary bootstrap, which destroys trend and momentum persistence) with nulls that break timing but keep exposure level and signal autocorrelation, and judge cells against an exposure-matched benchmark instead of market hold.

## 0. Data, eras, timing (identical to Z67)
- Code: z67_run.py is imported, not copied. Its loaders, cell grid, targets(), cell_targets(), simulate(), perf(), BURN=524, month-end calendar and EPIS episodes are reused unchanged. Cells are identical to Z67 by construction (unit test checks equality of z67 and z68 cell targets).
- Market and RF: French F-F_Research_Data_Factors_daily, file trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv (passed as FF_FILE). Industries: trading_data/external/equities/factors/french/10_Industry_Portfolios_Daily.csv.zst (value-weighted block).
- Eras: E1 1926-07-01..1959-12-31; E2 1960-01-01..1992-12-31; E3 1993-02-01..2018-10-26. Each era standalone; first 524 trading days inside each era are burn-in (not evaluated), as in Z67.
- Reader stops at the first row after 2018-10-26 (z67 loader). Nothing later is loaded, hashed or compared. US holdout and sealed data (>= 2026-06-01) are not touched.
- Timing: signals at close of s use rows dated <= s only. Positions set at close of month-end s, held from the next trading day.

## 1. Cells (K = 144, frozen)
- Exactly the Z67 grid: regime-on 4 detectors x c in {0.5, 1.0} x 8 selections x VT in {10%, 15%} = 128; regime-free 8 x 2 = 16. No new cells, no dropped cells. Cap 150 not exceeded.

## 2. Costs (both legs)
- Cost = c x turnover, turnover = sum over assets including cash of |target - drifted weight|, charged on rebalance day. Primary c = 0.0006 (6bp). Sensitivity c = 0.0012 (12bp). This is the per-traded-dollar cost, applied to both buys and sells (the Z67 convention).
- No financing; exposure never exceeds 1.

## 3. Exposure-matched benchmarks (new primary comparator)
- For each cell c and era e: avg exposure ebar_{c,e} = mean over evaluation days of the cell realized risky exposure (sum of industry holdings divided by portfolio value, drift included).
- Matched benchmark M_{c,e}: constant mix of market (r_m) and cash (RF) with weight ebar_{c,e} in the market, rebalanced at the same month-end calendar and charged the same cost rule.
- Vol-matched benchmark V_{c,e} (secondary): market weight = min(1, sigma_cell,e / sigma_m,e) on evaluation days, same calendar and cost rule. Clipping at 1 is counted and reported.
- Market hold is reported for reference only; it is not the test comparator.

## 4. Statistics (per cell, era, evaluation days, net)
- dS_{c,e} = Sharpe(cell) - Sharpe(M_{c,e}); dC_{c,e} = Calmar(cell) - Calmar(M_{c,e}); dCAGR_{c,e}; dMDD (matched).
- dSv_{c,e} = Sharpe(cell) - Sharpe(V_{c,e}) (vol-matched sensitivity).
- Sharpe = mean(r - rf) / std(r - rf) x sqrt(252). Calmar = CAGR / |MDD|. UC and DC vs market, reported.
- Bear episodes B1 1929-09..1932-07 (E1), B2 1973-01..1974-12 (E2), B3 2000-03..2002-10 (E3), B4 2007-10..2009-03 (E3). DR^M_{c,b} = |MDD(M_{c,e}, b)| - |MDD(cell, b)| in pp, MDD measured inside the window from its first day.
- T_c = min over eras of dS_{c,e}. Family statistic M_obs = max over cells of T_c.
- Year concentration: share of the total excess log return (cell minus matched) from the best 3 calendar years, and fraction of calendar years with positive excess. Reported only.

## 5. Nulls (timing destroyed, exposure and autocorrelation kept)
- Null A, circular shift (primary FWER): per era and per path b, draw one common integer shift j uniform in [3, K-4] decision steps (3 decisions is about 63 trading days). Every cell target sequence TW[k] is replaced by TW[(k+j) mod K] (exposure, regime state and selection weights rotated together), applied on the same month-end schedule and the same returns. Matched benchmarks are recomputed on each draw from its realized exposure. B = 2000 paths per era. Paths are independent across eras; index b pairs eras only for the min.
- Null B, block permutation of regime state (regime-on cells only): per era and path, the four detector flag sequences are permuted jointly in circular blocks of 6 decisions (about 126 trading days). Remainder K mod 6 kept at the end, so the number of risk-off decisions is preserved exactly. Vol-target sizes and selection weights are unchanged. B = 2000 per era. Regime-free cells have no regime state and are not in Null B (reported n/a).
- Under each null, T*_{c,b} = min over eras of dS*_{c,e,b}. No recentering: each null is a no-timing null, so the maxT p-values are read directly.
- p_fam = fraction of b with max_c T*_{c,b} >= M_obs (over 144 cells for Null A; over 128 regime-on cells for Null B).
- p_c = fraction of b with max_c' T*_{c',b} >= T_c (single-step maxT). Holm across 144 reported from p_c (Null A). Holm across 128 for Null B.
- Cumulative denominators: p_c x 4,327,751 and p_c x 5,205,418, capped at 1. With B = 2000 the smallest reportable p is 1/2001, so these cannot fall below 1; reported, not hidden.

## 6. Candidate and survival rule (all must hold; decided now)
- S1 matched excess: in every era dS_{c,e} > 0 AND dC_{c,e} > 0 (stricter than Z67 OR).
- S1b vol-matched sensitivity: in every era dSv_{c,e} > 0.
- S2 bear: DR^M_{c,b} >= 15 pp in all four episodes.
- S3 FWER: p_c < 0.05 under Null A (all cells). For regime-on cells also p_c < 0.05 under Null B.
- S4 cost: S1 holds at 12bp in every era (observed only, no null re-run).
- Survive = S1 and S1b and S2 and S3 and S4. A survivor is confirmed only if it passes all of them. Passing counts are reported per stage, with the cumulative count.
- G pass stays 0 regardless of outcome. Any survivor is a candidate for an independent Z69, not a claim.

## 7. Verification before the real run
Unit and mutation tests (z68_test.py), all must pass, on synthetic data:
- z68 cell targets equal z67 cell targets; cell count 144; 128 regime-on.
- Exposure matching: the matched benchmark average exposure equals the cell average exposure to 1e-9.
- No look-ahead: changing returns on or after s+1 does not change targets set at s.
- Cost mutation: cost = 0 changes output and raises the equity of every cell that trades.
- Same-bar fill mutation: applying weights to the signal-day return changes output.
- Future-regime mutation: shifting the regime flags forward one decision changes output.
- Null B preserves the number of risk-off decisions exactly. Null A preserves the multiset of target weight vectors exactly.
- Planted skill: a synthetic series where the risk-off state truly predicts lower returns must give p_c < 0.05 for the timing cell under Null A.
- No skill: a synthetic series independent of the signals must not give p_c < 0.05 for the timing cell, checked at a fixed seed and reduced B.
- Date guard: no row after 2018-10-26 is loaded.

## 8. Known limits (stated before results)
- E3 (1993-02..2018-10-26) overlaps Z65 and Z67 samples; not independent.
- Era split and episodes were chosen with knowledge of history.
- French CRSP-based series, free data only: no single stock, no KR, no delisting gap, no ETF spread or tax model. Market file vintage 202610 and industry file 202609 not reconciled.
- Cash earns RF (T-bill proxy). 6bp and 12bp are proxies.
- Null A rotates at monthly granularity; a shift cannot be finer than one decision. Circular wrap creates one discontinuity per path.
- B = 2000 limits p to 1/2001.

## 9. Report
harness/REPORT_Z68_20261215.md in scratchpad/strategy_bt/harness/. Top line is the one-line result. Then stage counts (how many of 144 survive each stage), per-era tables, episode table, Null A and Null B p, Holm, cumulative denominators, cost sensitivity, year concentration, failures by cause, unverified items. Final line LANE_DONE Z68.
