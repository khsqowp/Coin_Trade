# Z74 preregistration: volatility-scaled industry-momentum cells (momentum crash protection), 2026-12-15

Lane Z74. Local server only (noroot@100.67.12.32, repo /home/noroot/CODE/Coin_Trade). No AWS, no Codex, no paid data, no sign-ups, no live services. This file is committed and pushed before any Z74 result is computed. Later changes are a new lane, not an amendment.

Question: does volatility scaling of each Z69-replicated industry-momentum cell repair the 2009-2018 failure seen on tradable sector ETFs (Z70) while keeping the 1926-2008 effect seen on the French portfolios (Z68, Z69)?

## 0. Status of any claim
Low power in U2 (about 20 years, two eras, nine instruments). The scaling idea was motivated after Z70 showed the era split, so this is post hoc. U0, U1 and U2 stock data are not independent (U1 is a finer partition of the same CRSP stocks as U0, and U0 and U1 cover the same 1969-2018 period). The verdict is one of REPAIRED, NOT REPAIRED, CONTRADICTED (section 8). None is proof. G pass stays 0.

## 1. Data (each cut at 2018-10-26; rows after the cut are never loaded, parsed or hashed)
- U0: French 10 value-weighted industries, daily, 1926-07-01 to 2018-10-26 (z67 loader). Market and RF from the F-F daily factors file (FF_FILE). Eras as in Z68: E1 1926-07-01..1959-12-31, E2 1960-01-01..1992-12-31, E3 1993-02-01..2018-10-26. Costs: 6bp base, 12bp stress (as Z68).
- U1: French 49 value-weighted industries, daily, window 1969-07-01..2018-10-26 (Z69 loader, complete-case on missing sentinels, as in Z69). Eras as in Z69: EA 1969-07-01..1992-12-31, EB 1993-02-01..2018-10-26. Costs: 6bp base, 12bp stress.
- U2: nine SPDR sector ETFs XLB XLE XLF XLI XLK XLP XLU XLV XLY, adjusted close from trading_data/external/equities/us/yahoo_daily_us_etf.parquet, filtered at read time to date <= 2018-10-26, start 1998-12-22 (Z70 loader and panel). Regime signal SPY adj_close (Z70). Eras as in Z70: E1 2000-01-03..2008-12-31 (1999 warm-up), E2 2008-12-31 close to 2018-10-26. Costs: 3bp base, 10bp stress (as Z70). Yahoo adjusted close is not QA-checked for these nine (Z70 disclosure, carried over).
- Cash earns the F-F daily RF in all universes.

## 2. Cells (frozen, 11, the Z70 list)
T200|c0.5|MOM1_L12|VT0.15, T200|c0.5|MOM3_L12|VT0.1, T200|c0.5|MOM3_L12|VT0.15, T200|c1.0|MOM1_L12|VT0.15, T200DD|c0.5|MOM1_L12|VT0.15, T200DD|c0.5|MOM3_L6|VT0.1, T200DD|c0.5|MOM3_L12|VT0.1, T200DD|c0.5|MOM3_L12|VT0.15, T200DD|c1.0|MOM1_L6|VT0.1, T200DD|c1.0|MOM3_L12|VT0.1, T200DD|c1.0|MOM3_L12|VT0.15.
Grammar, selection k mapping and decision calendars are exactly those of the source runner for each universe: U0 z67 and z68 (MOM1 top-1, MOM3 top-3 of 10, month-end decisions after BURN 524 rows); U1 z69 proportional k (MOM1 top-5, MOM3 top-15 of 49); U2 z70 (MOM1 top-1, MOM3 top-3 of 9, BURN 253). Cell targets are the unscaled cell targets of those runners.

## 3. Vol-scaling variants (frozen)
For cell c, let r_c[t] be the cell daily net return (unscaled, at the base cost of the era, including its own costs) and ex_c[t] its realized risky exposure (sum of sleeve weights from the simulator). Evaluation rows are the days the source runner evaluates (from sig[0]+1).
- Variant V0 none: control, no scaling. Reported with its own p-value; not in the candidate family and not in Holm.
- Variants V1 to V4 (candidates): target vol tau = 0.10 annualized, trailing window L in {63, 126} eval rows, cap in {1.0, 1.5}.
  - Multiplier: m[t] = min(cap, tau / (sqrt(252) * sd(r_c[t-L..t-1]))), sd with ddof 1. Uses rows strictly before t only. m[t] = 1 while fewer than L prior eval rows exist (warm-up, disclosed). sd = 0 gives m = cap.
  - Scaled sleeve exposure E[t] = m[t] * ex_c[t]. The momentum sleeve weights are multiplied by m[t]; cash takes the rest.
  - Scaled daily return: r_v[t] = rf[t] + m[t] * (r_c[t] - rf[t]) - max(E[t] - 1, 0) * (0.01 / 252) - cost * ex_c[t] * |m[t] - m[t-1]|, with m[-1] = 1. The last term charges the overlay turnover (sum of absolute weight change = |change in m| * ex_c). The spread term is RF financing plus 1 percent per year on exposure above 1; it is zero at cap 1.0.
  - The multiplier for row t is known at the close of row t-1 and applied to row t. Using row t return for row t multiplier is forbidden (mutation tests in section 9).
- Candidate family: 11 cells x 4 variants = K = 44 (declared bound 66).

## 4. Exposure-matched benchmarks and statistics (frozen)
For each candidate and the control, the benchmark is the constant market/cash mix at the variant mean exposure ebar_v = mean_t(E[t]). It is computed with the Z68 engine (z68.simulate_x: monthly rebalance to the constant mix, entry cost as in the engine), minus max(ebar_v - 1, 0) * (0.01 / 252) per day. The vol-matched benchmark (sensitivity for S1b) is the constant mix at min(1, std(r_v) / std(market)), as z68.vol_matched. All candidates and the control are stacked into one simulator call per cost level.
Statistics per candidate and era unit: Sharpe and Calmar of r_v minus the same of the benchmark (z67.perf on the eval rows with RF). dS and dC are at base cost. dS_stress and dC_stress repeat the whole chain at stress cost (base path, overlay, benchmark).

## 5. Reported only (not in the verdict)
- Bear episodes: U0 and U1 use the z67 EPIS windows (1929-09..1932-07, 1973-01..1974-12, 2000-03..2002-10, 2007-10..2009-03). U2 uses 2000-03-01..2002-10-31 and 2007-10-01..2009-03-31. Max-drawdown difference of cell versus benchmark, in percentage points, per window.
- Upside and downside capture versus market (z67.perf uc and dc). Turnover (two-way per year, including overlay turnover).
- U1 consistency: dS and dC in EA and EB for each candidate (reported, not gating).
- Control V0: all statistics and its own circular-shift p-value.

## 6. Null, FWER and cumulative denominators (frozen)
- Required era units (gating): U0-E1, U0-E2, U0-E3, U2-E1, U2-E2 (five units). Statistic per candidate c: T_obs(c) = min over the five units of dS(c, unit), base cost.
- Null (circular shift of the base target sequence within each unit, as z68.null_shift): per unit, B = 2000 draws, shift j uniform on decision indices [3, K-3] (three monthly decisions; tested to be at least 63 trading days). For each draw the base path, overlays and benchmarks are recomputed on the rotated targets. Null statistic per draw and candidate is dS at base cost. Draw-wise min over the five units, then max over candidates (family maximum). p_family = fraction of draws with family maximum >= max_c T_obs(c). p_c = fraction of draws with family maximum >= T_obs(c) (Z68 pvals convention). Holm across K = 44 is applied to p_c.
- Cumulative denominators 4,327,751 and 5,205,418 are reported as min(1, p_min * denominator). B = 2000 caps p at 1/2001.
- The circular-shift null destroys selection as well as timing. A pass is consistent with a selection effect plus overlay and does not isolate the overlay. Stated, not fixed.

## 7. Stages per candidate (frozen)
- S1: dS > 0 and dC > 0 in each of the five required units, base cost.
- S1b: vol-matched dS > 0 in each of the five required units.
- S3: Holm-adjusted p_c < 0.05 (Holm across K = 44).
- S4: dS > 0 and dC > 0 in each of the five required units at stress cost.
- Replicated candidate: S1 and S1b and S3 and S4.
- Reconciliation (checked, not a stage): control V0 dS at base cost must equal the stored Z68 (U0), Z69 prop (U1) and Z70 (U2) values within 1e-9, using the same engine. A mismatch stops the lane and is reported.

## 8. Verdict (fixed rule)
- REPAIRED: p_family < 0.05 and at least one replicated candidate.
- CONTRADICTED: p_family >= 0.5, or no candidate passes both S1 and S1b in all five required units.
- NOT REPAIRED: otherwise.
REPAIRED requires one candidate to remove the U2-E2 (2009-2018) failure while keeping U0-E1, U0-E2, U0-E3 and U2-E1 positive. The verdict is about these instruments and samples only.

## 9. Tests (frozen, required before the real run)
Unit tests: control V0 equals r_c and matches the Z68 benchmark convention; m[t] uses rows before t only (changing r[t] changes m[t+1] and not m[t]); financing spread charged only above exposure 1; overlay turnover charged (cost-removed mutant changes output); same-bar mutant (window ending at t) changes output; future-vol mutant (window t+1..t+L) changes output; future-ranking mutant (selection uses row s+1) changes the target at s; null preserves the multiset of targets; shift gap >= 63 trading days; benchmark mean exposure equals ebar_v; U2 loader has no row after 2018-10-26.

## 10. Run
Real entrypoint: python z74_run.py 2000 under /home/noroot/bin/safe_run with --mem 3G and --cpu 200, TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data, FF_FILE as in z67 and z70, at most 2 workers. Output: trading_data/z74_out/z74_result.json (not in git). Report: harness/REPORT_Z74_20261215.md, top line first.

## 11. Sealed and holdout
No data after 2018-10-26 is read. The sealed range from 2026-06-01 stays closed. Nothing here is a tradable claim.

LANE_DONE pending
