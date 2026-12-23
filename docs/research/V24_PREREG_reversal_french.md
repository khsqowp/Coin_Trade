# V24 prereg: short-term reversal on Ken French daily portfolios (US, to 2018-10-26)

Date: 2026-12-24. Frozen before any return is computed.

## 1. Selected rule and why
Registry scan (docs/research/registry.jsonl, rows 187, 210-212, 214, 217, 218, 231, 247, 255). Best supported: **row 218, RB500-US-F11 cross-sectional short-term reversal** (Jegadeesh 1990 style: rank by prior 1-4 week return, buy the losers). It is the only listed reversal family with a passing TRAIN selection (12 of 24 configs), and its spec is in scratchpad/strategy_bt/orderblock_loop/PREREG_RB500_US.md section F11. Others: REJECT (187, 210, 217), NOT_EVALUABLE (231, 255), BLOCKED (247), or 2/36 and 7/36 selections (211, 212, 214). All of these used survivor-only stock samples (194 or 243 names), which is why this test uses survivorship-free data.

Prior French-data check: no registry row runs short-term reversal on Ken French data. Rows 408-410 use French US data but test a cash rule and industry momentum.

## 2. Rule under test (one configuration, no search)
Data: French library "10 Portfolios Formed on Prior (1-0) Return, daily" (PRIOR_RET from -20 to -1 trading days, rebuilt daily, value-weighted, CRSP). This is the French analogue of the F11 losers basket: score = 20-day prior return, bottom decile = Lo PRIOR.

- **Long-only:** R_LO,t = return of Lo PRIOR (value-weighted) on day t, net of costs (section 4).
- **Long-short:** R_LS,t = 0.5 x Lo PRIOR,t - 0.5 x Hi PRIOR,t (100% gross, 50% long, 50% short, no leverage, no short rebate or interest).

## 3. Data and holdout
- Files (sha256 recorded before the run):
  - 10_Portfolios_Prior_1_0_Daily_CSV.zip  ff39eb0593f4a2e2b56a209f205733b66c5a7659030ae24aa72f0c3f07123639
  - F-F_Research_Data_Factors_daily_CSV.zip  22ddbe90cb8a14084074524f6c5c2b7d64f79ae31c7575143cefc0e68e0199fa
  - Folder: trading_data/external/french/raw_zip_v24_20261224/
- Units: percent, converted to decimal. Rows with -99.99 or -999 in any used column are dropped.
- Market benchmark: R_M = Mkt-RF + RF (value-weighted US market, buy and hold, no costs).
- Span: dates common to both files, from the first valid common date to 2018-10-26.
- **Holdout:** rows after 2018-10-26 are dropped inside the loader. The loader asserts max date <= 2018-10-26. Post-cutoff rows are never printed.

## 4. Costs (turnover assumption)
- The French files have no constituents, so turnover is assumed, not measured. Assumption: the 20-day formation window reconstitutes about 10% of the long book per trading day (one-way).
- Long-only: traded notional 0.10 of NAV per day.
- Long-short: traded notional 0.10 of NAV per day (0.05 long leg + 0.05 short leg).
- Cost: 10 bp per one-way traded notional, so net = gross - 0.0010 x 0.10 = 1 bp per day in both variants.
- Sensitivity only, not a criterion: 20 bp cost and 20% daily turnover.
- Benchmark buy and hold pays no cost (this favors the benchmark).

## 5. Metrics
Geometric CAGR from compounded daily returns (calendar-day years, 365.25), maximum drawdown, annualized volatility. Span split into three equal-length periods by common trading-day count.

## 6. Criteria (frozen)
**Long-only PASS requires both:**
- (a) full-span net CAGR > market buy-and-hold CAGR over the same span.
- (b) net CAGR > market CAGR in at least 2 of the 3 equal periods.

Otherwise REJECT. PASS maps to VALIDATION_REQUIRED, not adoption.

**Long-short:** report net CAGR, drawdown, and the count of periods with net CAGR > 0. No gate. It is reported only.

## 7. Run rules
- One run, one configuration. No grid, no parameter change after seeing results.
- Any deviation is recorded as an append-only note in the result doc and the registry.
