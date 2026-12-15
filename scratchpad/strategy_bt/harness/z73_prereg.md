# Z73 preregistration: volatility-expansion regime test (vol-managed market and factors), 2026-12-15

Lane Z73. Local server only (noroot@100.67.12.32), TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data. No AWS, no Codex, no paid data, no sign-ups, no live services, no approval tokens. Written and committed before any Z73 result. Changes after this commit are a new family, not an amendment.

Purpose: test whether volatility-managed exposure (Moreira-Muir style), drawdown and vol-state de-risking, and vol-managed factor overlays earn compounded excess return over an exposure-matched constant mix after costs. The volatility-managed market effect is a published result (Moreira and Muir 2017). This lane is a replication on the Ken French free data with an era split chosen with knowledge of history. E3 overlaps the Z65, Z67 and Z68 samples and is not independent.

## 0. Data, eras, timing
- Market and RF: trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv (Mkt-RF, SMB, HML, RF; percent, divided by 100). Momentum: raw_zip_z73_20261215/F-F_Momentum_Factor_daily.csv (Mom column), from the archive whose SHA256 is in trading_data/external/french/MANIFEST_Z73.csv. MOM rows start 1926-11-03, so MOM cells in E1 cover 1926-11-03..1959-12-31. Stated, not hidden.
- Date guard: each loader reads rows in order and stops at the first row dated after 20181026. Missing sentinels (-99.99, -999) are dropped as complete cases per series. No whole file is hashed or compared beyond the cutoff.
- Eras (standalone): E1 1926-07-01..1959-12-31; E2 1960-01-01..1992-12-31; E3 1993-02-01..2018-10-26.
- Burn-in: the first 524 trading days inside each era are not evaluated (same as Z68 BURN=524). Each era is evaluated on its own days after burn-in.
- Timing: a decision at close of day s uses only data dated <= s. It is held from the next trading day: held exposure on day t equals the decision of the last decision day before t. Calendars: daily = every trading day; weekly = last trading day of each ISO week; monthly = last trading day of each calendar month.
- Market return r_m = Mkt-RF + RF. Factor long-short returns SMB, HML, MOM are zero-investment and carry no RF leg.

## 1. Exposure engine (one formula for all cells)
- Market cell with exposure h_t in [0, cap]: r_t = h_t r_m,t + (1 - h_t) RF_t - max(h_t - 1, 0) x 0.01/252 (borrowing at RF+1%). Excess return = r_t - RF_t.
- Factor cell with exposure vector h_t: r_t = sum over f of h_f,t f_t. No RF.
- Cost: cost_t = c x sum over k of |h_k,t - h_k,t-1|, buys and sells both, charged on the day the held exposure changes. Primary c = 0.0006 (6bp); sensitivity c = 0.0012 (12bp). The market leg |dh| includes the cash side.
- Sharpe = mean(excess)/std(excess) x sqrt(252). CAGR from the equity over evaluation days (years = n/252). MDD from the evaluation start. Calmar = CAGR / |MDD|.

## 2. Exposure-matched benchmarks (primary comparator; verdict is against this)
- M_{c,e}: constant exposure equal to the average held exposure of the cell over the era evaluation days, same formula, zero cost. A constant has no rebalancing and is charged no turnover. This asymmetry is deliberate: the trading cell pays for its own trades, the no-timing benchmark does not.
- Market hold (h = 1) is reported for reference only.
- V_{c,e} (vol-matched sensitivity, used only for S1b): market cells use constant weight w = min(1, sigma_cell,e / sigma_m,e), with clipping counted and reported; factor cells use constant overlay x = sigma_cell,e / sigma_f,e with no clip.

## 3. Cells (K = 38, frozen; cap 60 not exceeded)
(a) Vol-managed market, 18 cells: h_t = min(cap, 0.15 / rv_w,t), rv_w,t = std of r_m over the trailing w days x sqrt(252), w in {21, 63, 126}, cap in {1, 2}, calendar in {D, W, M}. Target vol 0.15 is fixed and not tuned. The variance form c/var is not run.
(b) Drawdown and vol-state de-risking, 8 cells, monthly calendar only: state on if the detector is true at the decision; h = L when on, else h = 1 (cap 1). Detectors: V80 (rv21 above its 80th percentile over the trailing 504 days), V90 (same at 90th), DD10 (market index at least 10 percent below its trailing 252-day maximum), DD20 (20 percent). L in {0, 0.5}. These 8 cells are the regime-on cells used by Null B.
(c) Vol-managed factors, 12 cells, monthly calendar: for each f in {SMB, HML, MOM} and w in {21, 63, 126}, h_f = min(2, 0.10 / sigma_f,w). Plus 3 combined inverse-vol cells, one per w: h_f = min(2, 0.10 / sigma_f,w) x omega_f, omega_f = (1/sigma_f,252) / sum over g in {SMB, HML, MOM} of (1/sigma_g,252). Factor vol target 0.10 is fixed.

Cell count: 18 + 8 + 12 = 38. Frozen.

## 4. Statistics (per cell and era, net of costs)
- dS_{c,e} = Sharpe(cell) - Sharpe(M_{c,e}); dC_{c,e} = Calmar(cell) - Calmar(M_{c,e}); dCAGR_{c,e}; dMDD_{c,e}. Reported per era.
- dSv_{c,e} = Sharpe(cell) - Sharpe(V_{c,e}).
- UC and DC vs market (market cells only), reported.
- Bear episodes (all cells): B1 1929-09..1932-07 (E1), B2 1973-01..1974-12 (E2), B3 2000-03..2002-10 (E3), B4 2007-10..2009-03 (E3). DR_{c,b} = |MDD(matched, b)| - |MDD(cell, b)| in percentage points, MDD measured inside the window from its first day. Market cells compare against the matched market mix; factor cells against the matched factor constant.
- T_c = min over eras of dS_{c,e}. Family statistic M_obs = max over cells of T_c.
- Year concentration: share of total excess log return from the best 3 calendar years, and fraction of positive years. Reported only.

## 5. Nulls (timing destroyed, exposure level and autocorrelation kept)
- Null A, circular shift (primary FWER, all 38 cells): per era and per path b, draw one common integer j uniform in [63, n_e - 63] trading days. Every cell held exposure path is rotated by j (np.roll over trading days, so the path and its wrap move together). Costs are recomputed on the rotated path. The matched benchmark does not change (constant, zero cost). B = 2000 per era, independent across eras. T*_{c,b} = min over eras of dS*_{c,e,b}. No recentering.
- Null B, block permutation of regime state (8 regime-on cells only): per era and path, the four detector flag sequences are permuted jointly in circular blocks of 6 monthly decisions (about 6 months). Implementation: a random offset o in [0, 6) rotates the first 6 x floor(K/6) flags, blocks are permuted, the rotation is undone, and the remainder K mod 6 is kept at the end. The count of risk-off decisions is preserved exactly. Sizing L and the cell definitions are unchanged. B = 2000 per era.
- p_fam = fraction of b with max_c T*_{c,b} >= M_obs. p_c = fraction of b with max over cell d of T*_{d,b} >= T_c (single-step maxT). Holm across the family from p_c (Null A: 38 cells; Null B: 8 cells).
- Cumulative denominators reported as p_c x 4,327,751 and p_c x 5,205,418, capped at 1 (as in Z68; cannot fall below 1 at B = 2000; reported, not hidden).

## 6. Candidate and survival rule (all must hold; decided now)
- S1 matched excess: in every era dS_{c,e} > 0 AND dC_{c,e} > 0.
- S1b vol-matched sensitivity: in every era dSv_{c,e} > 0.
- S2 bear: DR_{c,b} >= 15 pp in all four episodes.
- S3 FWER: p_c < 0.05 under Null A (all 38 cells). For regime-on cells also p_c < 0.05 under Null B.
- S4 cost: S1 holds at 12bp in every era (observed only, no null re-run).
- Survive = S1 and S1b and S2 and S3 and S4. A survivor is confirmed only if it passes all of them. Passing counts per stage and cumulative counts reported.
- G pass stays 0 regardless of outcome. Any survivor is a candidate for an independent later lane, not a claim.

## 7. Verification before the real run (z73_test.py, all must pass, synthetic data)
- Engine: constant benchmark average exposure equals the cell average exposure (1e-9). Cell count 38.
- No look-ahead: changing market returns on or after s+1 does not change decisions set at s (weekly and monthly calendars).
- Cost mutation: cost = 0 changes output and raises the equity of cells that trade.
- Same-bar fill mutation: applying a decision to the decision-day return changes output.
- Future-vol mutation: rv_w at s computed with returns from s+1 changes output (leak detection).
- Null A preserves the multiset of held exposure values exactly; Null B preserves the count of risk-off decisions exactly.
- Planted skill: synthetic series where the risk-off state truly predicts lower returns gives p_c < 0.05 for a timing cell under Null A.
- No skill: synthetic series independent of signals gives no p_c < 0.05 at a fixed seed and reduced B.
- Date guard: no row dated after 20181026 is loaded (asserted by the loader on a fixture).

## 8. Known limits (stated before results)
- Era split and bear episodes chosen with knowledge of history. E3 overlaps Z65, Z67 and Z68.
- Constant benchmark carries no turnover (asymmetry with the trading cell, deliberate). Exposure is held constant between decisions (no daily drift); decision-to-held timing is exact, drift is approximated. Known simplification versus Z68.
- Market RF is the T-bill proxy; borrowing at RF+1% is a proxy. 6bp and 12bp are proxies; no spread, tax or ETF model.
- MOM starts 1926-11-03, so MOM cells in E1 cover a shorter window.
- Null A rotates the path by trading days, creating one discontinuity per path at the wrap.
- B = 2000 limits p to 1/2001.
- CRSP-based free data. Not a tradeable implementation claim.

## 9. Report
scratchpad/strategy_bt/harness/REPORT_Z73_20261215.md. Top line is the one-line result, then stage counts (of 38 cells), per-era tables, episode table, Null A and Null B p and Holm, cumulative denominators, cost sensitivity, year concentration, failures by cause, and unverified items. Final line LANE_DONE Z73.
