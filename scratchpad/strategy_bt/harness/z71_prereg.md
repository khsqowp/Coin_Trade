# Z71 preregistration: KR price-only cross-sectional rules with delisting-bound sensitivity

Status: frozen before any Z71 result. Written 2026-12-15. No Z71 run has been executed when this file is committed.
Scope: KR equities, TRAIN only. Decisions and returns use data dated 2010-01-04 through 2018-09-28. October 2018 and everything after 2018-10-26 (KR holdout, sealed >= 2026-06-01) are not read. No AWS, no paid data, no Codex.

## 1. Data (all under trading_data/external/equities/kr/)
- daily_stocks_current.parquet and daily_stocks_delisted.parquet: code, date, open, close, volume. Adjusted prices (Naver fchart), no unadjusted series. Read with the pushdown filter date <= 2018-09-28, then sliced to 2010-01-04 or later.
- listing_krx_delisted.parquet: Symbol, DelistingDate, Reason, ToSymbol. Used only for delisting categories and the scenarios in section 6.
- daily_indices.parquet, code KS11 close: benchmark A (KOSPI price index, not total return, so it understates the total return by roughly the dividend yield).
- Benchmark B (exposure-matched): equal-weight of the same liquidity-filtered universe on the same dates. The strategy is long-only and fully invested, so B has the same exposure with no selection.

## 2. Data-quality gates (run first; a failure means STOP and a DQ report, with no results)
- DQ1: KS11 has no gap longer than 5 trading days between 2010-01-04 and 2018-09-28. Fail: STOP.
- DQ2: zero-volume or non-positive-close bars are at most 5% of rows for codes in the universe during 2010-01-04 to 2018-09-28. Fail: STOP.
- DQ3: at each decision month 2011-01 to 2018-08, at least 100 names pass the liquidity filter in section 3. Fail: STOP.
- DQ4 (coverage, label only): the share of KRX stock-type delisting records with effective date 2010-01-04 to 2018-09-28 that have a linked price history in the price files. This is not a STOP. It sets the verdict label (section 7).
- DQ5: a held name that misses its month-end close with no delisting event in the file accounts for at most 1% of holding-months. Fail: STOP.

## 3. Universe and liquidity filter (measured at decision date t, trailing data only)
- Universe: every code in the two price files (current and delisted). Delisted names are included for the months in which they trade.
- Eligible at t: valid open, close, and volume > 0 on t; close >= 1,000 KRW; volume > 0 on at least 40 of the trailing 60 trading days; mean daily traded value over the trailing 60 days (close times volume) >= 1,000,000,000 KRW.
- Only data dated <= t is used for the filter and the signals.

## 4. Rules (long-only, monthly, equal weight)
- Decision at the last trading day of each month t (decision months 2011-01 to 2018-08, 92 months). Each return is earned from the close at t to the close at the next month-end. The last return ends 2018-09-28.
- Signals at t, from data <= t, with 252-day windows requiring data from 2010-01-04 on:
  - MOM12_1: close(t-21)/close(t-252) - 1.
  - REV1: -(close(t)/close(t-21) - 1).
  - LOWVOL: -(standard deviation of the 60 daily log returns ending at t).
  - HI52: close(t) / max(close over the 252 trading days ending at t).
- Cells (K = 8): each of the four signals, with two sizes: top decile (ceil(0.10 N)) and top quintile (ceil(0.20 N)), where N is the eligible count at t. Ties broken by code. Equal weight within the selected names.
- If N < 10 in a month, the portfolio holds all N eligible names (the month is effectively benchmark B).
- Turnover is one-way: sum of |w(t) - w(t-)| / 2.

## 5. Costs (applied per side to traded value)
- Base: brokerage 1.5 bp per side; slippage 10 bp per side; sell-side securities transaction tax 25 bp on the sale amount. Round trip = 3 + 20 + 25 = 48 bp. The tax rate is an assumption, not verified in this lane.
- Stress: brokerage 1.5 bp; slippage 20 bp per side; tax 30 bp. Round trip = 3 + 40 + 30 = 73 bp.
- Sensitivity: 2 times the base cost (reported, not a gate).
- Cash earns 0 in any month where the portfolio is not invested (this only happens in the explicitly stated edge cases above; none is expected).

## 6. Delisting scenarios (applied to held names at the delisting effective date)
Categories come from the existing KR1b_panel.py classification: merger, successor_only, voluntary, distressed_or_unknown.
- D0: the last traded adjusted close is used and no extra loss is applied.
- D1: an extra -50% on distressed_or_unknown delistings (delisting-for-cause). Mergers and successor-only delistings get no extra loss. The verdict must hold under D1 or the effect is labeled delisting-dependent.
- D2: an extra -100% on distressed_or_unknown delistings, with no recovery. Mergers and successor-only delistings get no extra loss. D2 is reported only.
- Unlinked delisting records (no price history in the files) are outside the universe by construction. They are handled by DQ4 and the label, not by a scenario.

## 7. Gates, statistics, and verdict
- Active return of each cell: monthly strategy return minus benchmark B return. Benchmark A (KS11) is compared on CAGR only.
- G1: net CAGR at base cost, D0, is above the CAGR of benchmark B and the CAGR of benchmark A over the same months.
- G2 (sign): the mean monthly active return vs B is > 0 in each sub-era: E1 decisions 2011-01 to 2013-12 (36 months), E2 2014-01 to 2016-06 (30), E3 2016-07 to 2018-08 (26).
- G3 (family): the raw one-sided p-value (t-test on active returns, Newey-West lag 3) is adjusted across K = 8 by Holm, and the FWER is estimated by a max-T null: random sign flips of the active return series in contiguous 6-month blocks, 10,000 draws, taking the max over the 8 cells. Pass: family FWER p < 0.05 and the cell Holm p < 0.05.
- G4 (stress cost): net CAGR at stress cost (73 bp, D0) is above benchmark B CAGR.
- G5 (delisting): G1, G2, and G4 all hold under D1.
- G6 (concentration): the largest positive calendar-year active return is at most 50% of the sum of positive calendar-year active returns.
- G7 (cumulative): raw p times 4,327,751 and times 5,205,418 are reported. Both are Bonferroni-style cumulative denominators from earlier lanes. These are reported as descriptive; they cannot be satisfied at any realistic p value and are stated as such in the report.
- Verdict labels:
  - PASS_BOUNDED: G1 through G6 hold under D0 and D1. Because DQ4 is below full coverage here, this label is capped as bias-limited (upper bound, not bias-free). G7 is reported separately.
  - FAIL: any of G1 through G6 fails.
  - No label may call a result bias-free while DQ4 < 100%.

## 8. Unit tests and mutation tests (required)
- Unit tests: the liquidity filter uses trailing data only; signal values match a hand-computed example; the cost function gives the known round-trip; the scenario function applies -50% and -100% only to distressed_or_unknown; the sign-flip max-T null is reproducible with a fixed seed.
- Mutants, each run on the same cells, each must show inflation of the net CAGR relative to the honest run:
  - M1: costs removed.
  - M2: same-bar fill (the decision-day return is earned).
  - M3: future-rank leak (signals use data through t+1).
  - M4: survivorship (all delisted names are dropped from the universe).
- If any mutant does not inflate CAGR, the harness is considered broken and the result is not reported.

## 9. Reporting
- Report file: scratchpad/strategy_bt/harness/REPORT_Z71_20261215.md. Output JSON in trading_data (not in git).
- Top line: one-line result. Then DQ results, the table of cells with gates, the mutant table, year concentration, turnover, traded-value participation (capacity), and a list of what cannot be tested without paid data (PIT constituents, market cap, flows, fundamentals, unlinked delistings).
- Run through /home/noroot/bin/safe_run with TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data, peak memory < 3 GB, 1 to 2 workers.
