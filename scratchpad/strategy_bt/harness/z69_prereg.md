# Z69 preregistration: independent-universe confirmation of the Z68 industry-momentum survivors (2026-12-15)

Lane Z69. Local server only (noroot@100.67.12.32, repo /home/noroot/CODE/Coin_Trade). No AWS, no Codex, no paid data, no sign-ups, no live services. This file is committed and pushed before any Z69 result is computed. Changes after that commit are a new lane, not an amendment.

Purpose: Z68 found 13 cells (all momentum-selection cells on the 10-industry set) that pass the circular-shift FWER null. Z69 applies those 13 cells, unchanged, to a different industry partition (49 industries) and tests them with the same statistics and the same null.

## 0. What is and is not independent
- Not independent: 49-industry portfolios and the 10-industry portfolios are built from the same CRSP stock universe (49 is a finer partition of the same stocks). The market and RF series are the same F-F daily file used in Z67 and Z68. The 1993-02..2018-10-26 era overlaps Z68 E3, and the 1969-07..1992-12 era overlaps Z68 E1 and E2.
- Independent in part: the portfolio partition, the industry count and the momentum k mapping differ (k is rescaled). The statistics, nulls and verdict are fixed here, not reused from Z68.
- So Z69 is a replication on a different partition of the same stock data, not an out-of-sample test on new data.

## 1. Cells (frozen, 13)
Taken from Z68 section 6 (S1, S1b, S2, S3a, S4 at 6bp and 12bp, computed from trading_data/z68_out/z68_result.json). No new cells, no re-tuning, no dropped cells:
1. T200|c0.5|MOM1_L12|VT0.15
2. T200|c0.5|MOM3_L12|VT0.1
3. T200|c0.5|MOM3_L12|VT0.15
4. T200|c1.0|MOM1_L12|VT0.15
5. T200DD|c0.5|MOM1_L12|VT0.15
6. T200DD|c0.5|MOM3_L6|VT0.1
7. T200DD|c0.5|MOM3_L12|VT0.1
8. T200DD|c0.5|MOM3_L12|VT0.15
9. T200DD|c1.0|MOM1_L6|VT0.1
10. T200DD|c1.0|MOM1_L6|VT0.15
11. T200DD|c1.0|MOM3_L6|VT0.1
12. T200DD|c1.0|MOM3_L12|VT0.1
13. T200DD|c1.0|MOM3_L12|VT0.15
Cell grammar as Z67: detector T200 = market price below its 200-day average; T200DD = T200 and market drawdown <= -10%. A risk-off flag scales risky weight by (1 - c). VT = volatility target on the 63-day portfolio return. Selection MOM k_L = equal-weight top-k industries by trailing return over L months (21 x L trading days), signal at month end.

## 2. Universe mapping (pre-registered)
- Primary (verdict-bearing): proportional k on 49 industries. MOM1 becomes top-5 (1/5 each); MOM3 becomes top-15 (1/15 each). Rationale: 1 of 10 is 10 percent, mapped to 5 of 49 (about 10 percent); 3 of 10 is 30 percent, mapped to 15 of 49 (about 31 percent).
- Sensitivity (reported, not verdict-bearing): identical count, MOM1 = top-1 and MOM3 = top-3 on 49 industries. It has its own family of 13 and its own Null A.

## 3. Data
- U1 (primary): Ken French 49 Industry Portfolios [Daily] (free public file), value-weighted average returns block (Average Value Weighted Returns -- Daily). Download URL: https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/49_Industry_Portfolios_Daily_CSV.zip. Raw archive kept under trading_data/external/french/raw_zip_20261215/. Manifest trading_data/external/french/MANIFEST_Z69.csv records URL, bytes, SHA256 of the downloaded archive, and download time. If the download fails, the lane stops and reports; no fabricated file. The parsed series is read only up to the 2018-10-26 cut.
- Market and RF: the same F-F daily file as Z67 and Z68 (trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv). Parsed up to the cut only.
- Data guard: the reader stops at the first row after 2018-10-26. Rows after that are not parsed. The whole-archive SHA256 is recorded as provenance (the manifest asks for it), and no post-cut content is compared or hashed separately.
- U2 (sector ETFs): SKIPPED, decided now. The only US ETF panel on the server (trading_data/external/us_etf_z54, Z54) holds 11 current tickers (not sector ETFs), covers 2004-11-18..2018-10-26 (about 14 years, so it misses the 1973-74 and 2000-02 episodes), and is a current-list panel with survivorship bias. U2 is reported as not run. No other sector ETF history was found on the server.

## 4. Eras, timing and calendar (identical to Z67/Z68 except era bounds)
- E_A 1969-07-01..1992-12-31; E_B 1993-02-01..2018-10-26. Each era standalone. First 524 trading days of each era are burn-in (not evaluated).
- Signals at close of month-end s use rows dated <= s only. Positions set at close of s, held from the next trading day. Same-bar fill is not allowed.
- Decision calendar: month-end, from index 524 (Z67 month_end_idx).

## 5. Costs (both legs)
- Cost = c x turnover, turnover = sum over assets including cash of |target - drifted weight|, charged on rebalance day. Primary c = 0.0006 (6bp). Sensitivity c = 0.0012 (12bp). No financing, exposure never exceeds 1. Cash earns RF.

## 6. Benchmarks
- Primary comparator: exposure-matched constant mix of market and cash with weight equal to the average realized risky exposure of the cell in that era, same calendar, same cost rule.
- Secondary: vol-matched constant mix (market weight = min(1, cell sigma / market sigma) on evaluation days).
- Market hold: reported for reference only; not the test comparator.

## 7. Metrics (per cell, per era, net)
CAGR, MDD, Calmar = CAGR / |MDD|, Sharpe = mean(r - rf) / std(r - rf) x sqrt(252), Sortino = mean(r - rf) / downside deviation (sqrt(mean(min(r - rf, 0)^2))) x sqrt(252), Upside and Downside Capture vs market hold. dS and dC are cell minus exposure-matched benchmark. dSv is cell minus vol-matched benchmark. Turnover: two-way, sum of abs(delta w) per year at 6bp. Capacity: qualitative only (no ADV or impact data on the server); no capacity number is estimated.
Bear episodes (in-window): B2 1973-01..1974-12, B3 2000-03..2002-10, B4 2007-10..2009-03. B1 (1929-09..1932-07) is outside U1 and is reported as n/a. DR = abs(MDD(benchmark, window)) - abs(MDD(cell, window)) in pp, measured from the first day of the window.
Year concentration: share of total excess log return (cell minus exposure-matched) from the best 3 calendar years, and fraction of calendar years with positive excess. Reported only.

## 8. Statistics and null (primary: circular shift, Null A)
- T_c = min over eras of dS_{c,e}. M_obs = max over the 13 cells of T_c.
- Null A: per era and path b, one common integer shift j uniform in the integers from 3 to K-4 decisions (3 decisions about 63 trading days). Every cell target sequence TW[k] is replaced by TW[(k+j) mod K] (exposure, regime state and selection weights rotated together) on the same schedule and the same returns. Matched benchmarks are recomputed on each draw from realized exposure. B = 2000 paths per era. Seeds: 20261219 + era index (E_A index 0, E_B index 1).
- T*_b = min over eras of dS*. p_fam = fraction of b with max over cells of T*_{b} >= M_obs. p_c = fraction of b with max over the 13 cells of T*_{b} >= T_c (single-step maxT). Holm across the 13 cells from p_c.
- Cumulative denominators: p_c times 4,327,751 and times 5,205,418, capped at 1. With B = 2000 the smallest reportable p is 1/2001, so these cannot fall below 1; reported, not hidden.
- Null B (block permutation of regime flags) is NOT run in Z69 (not requested). The question of selection versus timing is therefore not re-tested on U1; Z68 Null B (min p 0.064 on regime cells) is the only timing evidence and is carried over as is.

## 9. Survival rule and verdict (decided now)
- S1 matched excess: dS > 0 AND dC > 0 in both eras (6bp).
- S1b vol-matched sensitivity: dSv > 0 in both eras.
- S2 bear: DR >= 15 pp in every in-window bear episode (B2, B3, B4). B1 is n/a for U1 and is not required.
- S3 FWER: p_c < 0.05 under Null A (13-cell family).
- S4 cost: S1 holds at 12bp in both eras (observed only, no null re-run).
- Replicated cell = S1 AND S1b AND S2 AND S3 AND S4.
- VERDICT: CONFIRMED if p_fam < 0.05 AND at least one cell is replicated. Otherwise NOT CONFIRMED. The verdict is fixed here. A CONFIRMED verdict is a candidate for a further lane, not a claim. G pass stays 0 regardless.
- Stage counts (cumulative) are reported. The identical-count sensitivity family is reported with its own counts and does not change the verdict.

## 10. Tests before the real run (z69_test.py, all must pass)
- The 13 cell names equal the list in section 1 and each exists in the Z67 cell grid.
- Mapping check: with a 10-industry universe and identical-count k (1 and 3), the Z69 target construction equals Z67 targets exactly (reuses the z67 code path).
- Proportional mapping for 49 industries gives k = 5 and 15 (unit check).
- No look-ahead: changing returns on or after s+1 does not change targets set at s.
- Cost mutation: cost = 0 changes output and raises equity of every cell that trades.
- Same-bar fill mutation: applying weights to the signal-day return changes output.
- Future-ranking leak mutation: ranking computed with the return through s+1 changes output (detects leakage).
- Null A preserves the multiset of target weight vectors exactly.
- Date guard: no row after 2018-10-26 is parsed from U1 or the F-F file.

## 11. Known limits (stated before results)
- Not independent data (section 0). The result is a replication on a finer partition of the same stock data.
- Era split and bear episodes were chosen with knowledge of history.
- Ken French industry portfolios are built from the stocks in each industry at the time; composition survivorship is inherent to the industry construction, and no delisting-return adjustment is applied.
- Market file vintage (202610) and 49-industry archive vintage are not reconciled.
- Costs (6bp, 12bp) are proxies. Cash earns RF. No ADV, no capacity model, no tax.
- Null A rotates at monthly granularity and one circular wrap creates one discontinuity per path. Null A also destroys industry selection, so its null mean is below zero (Z68 diagnostic). This makes the test conservative for selection and lenient for timing; that is why Z68 Null B is carried over for timing.
- B = 2000 limits p to 1/2001.

## 12. Report
harness/REPORT_Z69_20261215.md in scratchpad/strategy_bt/harness/. Top line is the one-line result (verdict and counts). Then stage counts, per-era tables for U1 (E_A and E_B), bear episodes, Null A p, Holm, cumulative denominators, cost sensitivity, turnover, year concentration, identical-count sensitivity, what is and is not independent, unverified items. Final line LANE_DONE Z69.
