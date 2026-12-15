# Z70 preregistration: tradable sector-ETF test of the Z69 replicated industry-momentum cells (2026-12-15)

Lane Z70. Local server only (noroot@100.67.12.32, repo /home/noroot/CODE/Coin_Trade). No AWS, no Codex, no paid data, no sign-ups, no live services. This file is committed and pushed before any Z70 result is computed. Later changes are a new lane, not an amendment.

Purpose: Z68 and Z69 found industry-momentum cells on French industry portfolios, which are not tradable. Z70 applies the 11 Z69-replicated cells to the nine SPDR Select Sector ETFs, with ETF costs, a tradable regime signal, and the same statistics and nulls, to test implementability. Sample: 1998-12-22 (first common trading day of the nine ETFs) to 2018-10-26 (US holdout cut). Rows after the cut are not read.

Input lock: trading_data/z69_out/z69_result.json, SHA256 30d4aa0f171cf9d5dc4afcdeb65e6ebf50d7998a4dd429575e5a535464f0b27a (prop variant, stages.cells.replicated).

## 0. Status of any claim
Low power: about 20 years, two eras, nine instruments. The verdict is one of SUPPORTIVE, INCONCLUSIVE, CONTRADICTING (section 9). None is proof. G pass stays 0.

## 1. Cells (frozen, 11)
The 13 Z69 cells minus the two marked N in the Z69 report (T200DD|c1.0|MOM1_L6|VT0.15 and T200DD|c1.0|MOM3_L6|VT0.1). The 11 names, read from the Z69 result:
1. T200|c0.5|MOM1_L12|VT0.15
2. T200|c0.5|MOM3_L12|VT0.1
3. T200|c0.5|MOM3_L12|VT0.15
4. T200|c1.0|MOM1_L12|VT0.15
5. T200DD|c0.5|MOM1_L12|VT0.15
6. T200DD|c0.5|MOM3_L6|VT0.1
7. T200DD|c0.5|MOM3_L12|VT0.1
8. T200DD|c0.5|MOM3_L12|VT0.15
9. T200DD|c1.0|MOM1_L6|VT0.1
10. T200DD|c1.0|MOM3_L12|VT0.1
11. T200DD|c1.0|MOM3_L12|VT0.15

Cell grammar as Z67, with the deviations in section 3:
- T200: the regime detector is below its 200-day average. T200DD: T200 and drawdown from running max <= -10 percent.
- A risk-off flag scales the risky weight by (1 - c), c in {0.5, 1.0}. Cash takes the rest.
- VT: exposure = min(1, VT / sigma), VT in {0.10, 0.15} annualized, sigma = 63-day standard deviation of the sleeve return at the decision date (rows up to the decision date only).
- MOM k_L: equal-weight top-k sectors by trailing price return over L months (21 x L trading days) ending at the decision date. The 11 cells use L = 6 and L = 12.
- Decisions at month-end close s. Signals use rows <= s. Positions are set at close s and earn returns from s+1 (no same-bar fill).

## 2. Universe and k mapping
- Universe (fixed, known at the start): XLB, XLE, XLF, XLI, XLK, XLP, XLU, XLV, XLY. All nine have history from 1998-12-22 in the local Yahoo US ETF file. XLRE (from 2015-10-08) and XLC (from 2018-06-19) are excluded because they did not exist at the start. No addition or removal during the sample.
- The nine SPDR sectors are not a partition of the S&P 500 identical to the French 10 industries. Telecom services had no SPDR sector fund before XLC (2018). The test is about implementability of the momentum rule on sector ETFs, not a replication of the same portfolios.
- k mapping (proportional, rounded): MOM1 -> k = round(1 x 9/10) = 1; MOM3 -> k = round(3 x 9/10) = 3 (2.7 rounds to 3). Equal weight 1/k within the selection. This equals the identical-count mapping, so no separate sensitivity family.

## 3. Data and signal sources
- Prices: trading_data/external/equities/us/yahoo_daily_us_etf.parquet (Yahoo Finance via yfinance). Manifest entry: trading_data/external/equities/MANIFEST.csv (whole-file SHA256 already recorded there). This lane does not recompute that hash, because the file holds rows after the cut. Columns used: ticker, date, adj_close. Read with filters date <= 2018-10-26 and the ten tickers below. adj_close is used as the total-return price.
- Market and regime series: SPY adj_close from the same file (from 1993-01-29, so the 200-day average and drawdown have history at the start). Used as the market for the regime detector, the SPY hold benchmark, up/down capture and bear episodes. DEVIATION: Z67, Z68 and Z69 used the Ken French market (not tradable). Z70 uses SPY, decided now.
- RF: F-F daily RF from trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv, read up to the cut. Cash earns RF.
- Panel: dates where all nine ETFs, SPY and RF exist, 1998-12-22 to 2018-10-26.
- Derived panel: trading_data/external/us_sector_etf_z70/panel_to_20181026.csv with SHA256 and row count in trading_data/external/us_sector_etf_z70/MANIFEST_Z70.csv.
- Unverified: Yahoo adjustment accuracy for the nine sector ETFs. The 2026-12-02 inventory QA covered only the approved 11-ETF set.

## 4. Burn-in, eras and calendar
- Burn-in: the first decision is the first month-end at panel row index >= 253 (momentum L12 needs 252 rows back, selection vol 251, sigma 63). Signal history for the regime detector uses SPY rows from 1993.
- E1 = decisions and returns from the first decision through 2008-12-31. Effective evaluation starts January 2000 because 1999 is warm-up.
- E2 = decisions and returns from the 2008-12-31 close through 2018-10-26.
- Each era is simulated on its own array, cut at its end date, starting from its own first decision. No era statistic uses returns after its end date. Signals at each decision use the full panel history up to that decision date.

## 5. Costs
- Base: c = 0.0003 per unit of sum |delta w| (2bp half-spread plus 1bp commission-equivalent each way, i.e. 3bp per side). Charged on the decision day as in Z67.
- Stress: c = 0.0010 per unit (10bp per side). Observed only, no null re-run.
- No financing. Exposure <= 1. Cash earns RF.

## 6. Benchmarks
- Primary comparator: exposure-matched constant mix of SPY and cash at the cells mean realized risky exposure in that era, same costs, rebalanced on the eras decision days (Z68 run_block).
- Secondary (S1b): vol-matched constant mix (Z68 vol_matched).
- SPY hold: reported for reference only.

## 7. Metrics (per cell, per era, net of base cost)
CAGR, MDD, Calmar = CAGR / |MDD|, Sharpe = mean(r - rf) / std(r - rf) x sqrt(252), Sortino = mean(r - rf) / downside deviation (sqrt(mean(min(r - rf, 0)^2))) x sqrt(252), upside and downside capture vs SPY hold, turnover (two-way, sum |delta w| per year), year concentration (share of total excess log return from the best 3 calendar years; fraction of positive years). dS and dC = cell minus exposure-matched benchmark. dSv = cell minus vol-matched benchmark.
Bear episodes: B2 = 2000-03-01 to 2002-10-31 (in E1). B3 = 2007-10-01 to 2009-03-31 (in E2). DR = (MDD of cell in window minus MDD of benchmark in window), in pp, measured from the first day of the window.

## 8. Statistics and nulls
- T_c = min over eras of dS_c,e (base cost). M_obs = max over the 11 cells.
- Null (circular shift within era): per era, one common integer shift j uniform in [3, K-4] for K decisions in that era. Every cell target sequence TW[k] is replaced by TW[(k+j) mod K] (weights, regime flags and selection rotated together) on the same schedule and returns. Benchmarks recomputed on each draw. B = 2000 draws per era. Seeds 20261220 + era index (E1 = 0, E2 = 1).
- T* = min over eras of dS* on each draw. p_fam = fraction of draws with max over cells of T* >= M_obs. p_c = fraction of draws with max over cells of T* >= T_c (single-step maxT). Holm across the 11 cells.
- Cumulative denominators: p_c x 4,327,751 and x 5,205,418, capped at 1.0. With B = 2000 the smallest p is 1/2001, so these cannot fall below 1; reported, not hidden.
- Null B (regime permutation) is NOT run.

## 9. Stages and verdict (fixed now)
- S1 matched excess: dS > 0 and dC > 0 in both eras (base cost).
- S1b vol-matched: dSv > 0 in both eras.
- S2 bear: DR >= 15 pp in B2 and in B3.
- S3 FWER: p_c < 0.05 under the null (11-cell family).
- S4 cost: dS > 0 and dC > 0 in both eras at stress cost (observed only).
- Replicated cell = S1 AND S1b AND S2 AND S3 AND S4.
- VERDICT (fixed):
  - SUPPORTIVE: p_fam < 0.05 AND at least one cell replicated.
  - CONTRADICTING: p_fam >= 0.5 OR no cell passes S1 AND S1b together in both eras at base cost.
  - INCONCLUSIVE: otherwise.
- The verdict covers the 11 frozen cells only. SUPPORTIVE is a candidate for a further lane, not an edge claim. G pass stays 0.

## 10. Tests before the real run (z70_test.py, all must pass)
- Universe: exactly the nine tickers; XLRE and XLC absent; first common date 1998-12-22.
- Date guard: no row after 2018-10-26 loaded from the ETF file, SPY or the RF file.
- Mapping: round(1 x 9/10) = 1 and round(3 x 9/10) = 3.
- Cell names parse and round-trip to the 11 frozen names.
- No look-ahead: changing returns after s does not change targets set at s.
- Cost mutation: cost = 0 changes output and raises equity of every cell that trades.
- Same-bar fill mutation: applying weights to the signal-day return changes output.
- Future-ranking leak mutation: ranking computed with returns through s+1 changes output.
- Null preserves the multiset of target weight vectors exactly.
- Era truncation: E1 statistics unchanged when rows after 2008-12-31 are altered.

## 11. Known limits (stated before results)
- Low power: about 20 years, 2 eras, 9 instruments, 2 bear episodes.
- Survivor set: the nine sector funds are current survivors (no delisted sector funds in the sample). Not the Fama-French industry set.
- The SPDR sector funds do not cover telecom services before 2018. Cap-weight rules differ from GICS cap-weights.
- Yahoo adj_close used as total return; not QA-checked for the nine sector ETFs.
- Costs (3bp and 10bp per side) are assumptions. No ADV, bid-ask, tax or capacity model.
- Regime signal is SPY, not the CRSP market used in Z68 and Z69.
- Null (circular shift) destroys selection as well as timing. A pass is consistent with selection, not timing.
- B = 2000 limits p to 1/2001.
- Era boundaries and bear episodes were chosen with knowledge of history.

## 12. Report
scratchpad/strategy_bt/harness/REPORT_Z70_20261215.md. Top line: one-line result (verdict and counts). Then stage counts, per-era tables, bear episodes, null p, Holm, cumulative denominators, costs, turnover, unverified items. Final line LANE_DONE Z70.
