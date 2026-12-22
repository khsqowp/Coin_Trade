# PREREG COIN L1 (2026-12-22): four narrow BTC/EW7 hypotheses, DEV-reuse only

Status: FROZEN before any run. Any later change to rules, grid, windows, costs, or criteria = new prereg.
Label: any result is PROVISIONAL. A PASS here is a DEV-reuse candidate, NOT G. Nothing in this round can reach G.

## 0. Why DEV-reuse only (data accounting, from registry.jsonl and scripts)
- No fresh coin DEV window exists. Ranges and status:
  - 2017-08-17..2019-12-31 (pre-2020 spot panel): read by Z50, Z51, Z52, Z55, Z61, Z63 (window A). CONSUMED (reuse).
  - 2018-07-01..2020-10-31 (d1 spot, Z34/Z40 pre-sample): read by Z40, Z41, Z46, Z55 (window B). CONSUMED (reuse).
  - 2020-11-01..2023-10-31 (d1 spot and perp, TRAIN C): read by Z41, Z46, Z55, Z62, Z64 and the 2020-2023 families. CONSUMED (reuse).
  - 2023-11-01..2026-05-31 (coin holdout/TEST): registry rows 98, 104, 105 mark 2023-03..2026-05 as "previously exposed". Never read by this lane.
  - 2026-06-01 onward: SEALED (OPERATING_MANUAL section 3.4). Never read by this lane.
  - 2026-10-28..2026-11-30 (T2 DEV): consumed by T2 analysis 2026-12-22 (registry 359). CONSUMED.
  - 2026-12-01 onward (CONFIRM): LOCKED, not read.
- Consequence: all four hypotheses are evaluated on TRAIN-reused windows. Passing them could only justify a future prereg for fresh data. It cannot confirm an edge.

## 1. Data (fixed)
- Source: `trading_data/d1_daily_panels_20261206.npz`, keys `spot_index_ms`, `spot_opens`, `spot_closes`; `um_index_ms`, `um_funding` (daily sum of settlement rates; BTC median 0.000252 checked by QA).
- Symbols (USDT spot, fixed list): BTCUSDT (primary), ETHUSDT, BNBUSDT, XRPUSDT, ADAUSDT, LTCUSDT, ETCUSDT (EW7 benchmark). Survivorship caveat: this list was chosen ex post from present-day liquid majors (no delisted names) and is biased upward for EW7.
- Price horizon: rows with UTC date <= 2023-10-31 only. The row dated 2023-11-01 is a settlement row and is excluded. Loader asserts max date <= 2023-10-31.
- Windows:
  - W0 warm-up: 2018-07-01..2019-01-16 (signals only, no P&L).
  - E1: 2019-01-17..2020-10-31.
  - E2: 2020-11-01..2023-10-31. Perp funding exists only here.
  - E = E1 + E2 (primary sample).
- Opens and closes are used as recorded. No interpolation. Missing value = run abort.

## 2. Regime rule (fixed, benchmark BTC, uses only data <= t)
- SMA200_t = mean(close_{t-199..t}). Slope_t = SMA200_t - SMA200_{t-20}.
- bull_t: close_t > SMA200_t and slope_t > 0.
- bear_t: close_t < SMA200_t and slope_t < 0.
- sideways_t: otherwise.
- For composition, the label at day t is attached to the return from close t to close t+1.
- Reported per window: day counts, share, BTC mean daily return by regime, number of regime switches.

## 3. Execution and costs (fixed)
- A decision uses only closes up to day t and produces target weight w_t (fraction of equity in BTC spot, >= 0).
- Fill at open of day t+1. Holding day t+1 then gives return = w_{t-1} * (open_{t+1}/close_t - 1) + w_t * (close_{t+1}/open_{t+1} - 1), with w_{-1} = 0.
- Cost on day t+1 = c * |w_t - w_{t-1}|, with c = 6 bp per unit traded (base). Cash earns 0.
- Leverage financing: day cost = max(w_t - 1, 0) * f_day, with f = 10%/yr base (f/365 per day), 20%/yr stress. This is an assumption; there is no historical perp financing series in E1.
- Stress set: c = 12 bp, plus one extra day of delay (use w_{t-1} as the fill weight), plus 20%/yr financing.
- H3 only (perp leg): notional traded on both spot and perp legs at 6 bp each. Funding paid/received = -(short perp exposure) * um_funding_t (positive funding means the short receives).
- Benchmarks:
  - B1: BTC buy-and-hold, 6 bp at entry and exit (primary).
  - B2: EW7 daily-rebalanced spot, 6 bp per unit traded (secondary).
- Trade count = number of days with |w_t - w_{t-1}| >= 0.05.

## 4. Hypotheses and grid (16 cells total; each is one cell)
Notation: SMA_n uses closes. H1 to H2 are E-window; H3 is E2-window only.

- H1 hysteresis trend (few trades; stay long in bull, leave cash in bear): w in {0,1}.
  - Enter 1 when close > SMA_n*(1+b). Exit to 0 when close < SMA_n*(1-b). Otherwise keep the prior state. Initial state 0.
  - Grid: n in {100, 200}, b in {0%, 5%}. 4 cells.

- H2 bear de-risk to partial exposure (not cash; keeps upside): w = 1 if close >= SMA_n, else h.
  - Grid: n in {100, 200}, h in {0.25, 0.5}. 4 cells.

- H3 funding-carry sleeve in sideways markets (E2 only): spot long + perp short, weight 1 when active, else 0.
  - Active_t = (|close_t/SMA200_t - 1| < band) AND mean(um_funding over days t-29..t) > f.
  - Grid: band in {5%, 10%}, f in {0.0001, 0.0002} per day. 4 cells.

- H4 regime-conditional leverage (perp financing for leverage): w = L_bull if bull_t; 1.0 if sideways_t; L_bear if bear_t.
  - Grid: L_bull in {1.5, 2.0}, L_bear in {0.0, 0.5}. 4 cells.

Cell total = 16. Any parameter sweep beyond this grid is a new prereg.

## 5. Statistics
- Per cell: d_t = r_strategy,t - r_B1,t (simple daily returns), net of costs, over E (or E2 for H3).
- Primary test: stationary bootstrap (Politis-Romano), mean block 20 days, B = 2000, seed 20261222. One-sided p = share of bootstrap means of d_t <= 0.
- Multiplicity: Holm over the 16 primary tests.
- Conditional statistics (point estimates only, no further p-values): bull-day mean d_t, bear-day mean return vs BTC, sideways trade count per year, average weight on bull days.

## 6. Pass rule (per cell; all must hold)
- C1 Holm-adjusted p <= 0.05 on mean d_t over the cell's sample (E, or E2 for H3).
- C2 Mean d_t > 0 in E1 and in E2 (H3: E2 only).
- C3 Bull days: mean d_t > 0 AND average w on bull days >= 0.5.
- C4 Bear days: sum of strategy returns on bear days >= sum of BTC returns on bear days (losses not larger), AND average w on bear days <= 0.5.
- C5 Sideways days: median trades per year <= 12.
- C6 Stress set: mean d_t > 0 on the cell's sample.
- C7 Secondary, not required: E-sample CAGR of the cell > EW7 B2 CAGR.

Outcome:
- Round PASS only if at least one cell satisfies C1 to C6. A PASS is a DEV-reuse candidate, not G, and needs a fresh prereg on fresh data.
- Otherwise: NULL. Log as a failed-research entry.
- Failure criterion (explicit): a cell fails if any of C1 to C6 fails. No re-selection after results; no changes to thresholds.

## 7. Required self-tests (before any real-data result is read)
- Synthetic oracle (planted edge): bull regime drift +0.15%/day, bear -0.15%/day, sideways 0, daily vol 3%, 1,400 days. Pipeline must give the planted cell C1 p <= 0.05 on at least 80% of 50 seeds.
- Synthetic null: zero drift random walk, same vol. False pass rate of any cell at C1 must be <= 10% across 50 seeds (Holm family).
- Causality: recomputing w_t with all closes after t replaced by garbage must give identical w_t up to t, for every cell.
- Cost closed form: a constant w=1 strategy with no rebalancing must match closed-form buy-and-hold net of entry/exit cost to 1e-9.

## 8. Reporting
- Results file: `trading_data/L1_<date>.json` (not in git). Summary report: `REPORT_COIN_L1_20261222.md`.
- Include regime composition table (section 2) for E1, E2, E.
- Log every cell in the registry and in TRAIN_TRIALS (each cell counts toward the denominator, including failures).
- No CONFIRM, holdout, or sealed data is read. The loader asserts date bounds.
