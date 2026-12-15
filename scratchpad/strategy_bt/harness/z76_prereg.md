# Z76 preregistration: KR price-only cross-sectional rules, amended window and bar-level data gates

Status: frozen before any Z76 strategy result. Written 2026-12-15. No Z76 run has been executed when this file is committed.
Amends: z71_prereg.md (commit c7b3d55). Z71 stopped at its data-quality gates (report commit 2a55e57, no strategy result). Z76 is the first strategy evaluation on this data. Z76 restates the Z71 rule set (section 4) unchanged except where listed in section 0.
Scope: KR equities, TRAIN only. Decision months 2014-07 to 2018-08 (50 months). Returns end 2018-09-28. Price and index files are read only with date <= 2018-09-28 (pushdown filter, then checked in code). The 2010-01-04 to 2014-06 history is read only as signal warm-up and for filters dated before t. The KR holdout (after 2018-10-26) and the sealed range (>= 2026-06-01) are not read. No AWS, no paid data, no Codex, no signups.

## 0. Amendments to Z71 (the only changes)
- A1 Window: decision months 2014-07 to 2018-08 only (50 months). Decisions before 2014-07 are not evaluated in Z76.
- A2 DQ2 becomes a bar-level name-month rule (section 2), not a dataset-level stop.
- A3 DQ1 is counted in trading days on a stated calendar (section 2), not in calendar days.
- A4 DQ3 threshold is 150 eligible names per decision month; a month below 150 is skipped and counted (section 2).
- A5 Survivorship coverage (DQ4) for the window is a pre-set verdict cap (section 8), not only a label.
- A6 Benchmark B is charged the same costs and delisting scenarios as the strategy (section 7).
- A7 Verdict classes are fixed as SUPPORTIVE, INCONCLUSIVE, CONTRADICTING, STOP (section 8). The label CONFIRMED is not used.
- A8 Minimum detectable monthly excess is reported (section 7, G9).
Everything else in Z71 (rules, signals, cells, scenario definitions, cost structure, unit and mutation test requirements) is unchanged.

## 1. Data (all under trading_data/external/equities/kr/)
- daily_stocks_current.parquet and daily_stocks_delisted.parquet: code, date, open, close, volume. Adjusted prices (Naver fchart). The adjustment basis (splits, rights, cash dividends) is NOT verified in this lane; the return series are treated as price returns.
- listing_krx_delisted.parquet: Symbol, DelistingDate, Reason, ToSymbol. Used for delisting categories, scenarios and coverage (section 2, DQ4).
- daily_indices.parquet, code KS11, close: benchmark A. KS11 is the KOSPI price index. It excludes dividends and understates total return.

## 2. Data-quality gates (bar level, run first; a STOP means a DQ report with no strategy result)
Definitions:
- Invalid bar: a row where volume <= 0, or close <= 0, or open <= 0, or any of these is missing. A trading day with no row for a code is also invalid for that code.
- Trading calendar C: dates in 2014-06-01 to 2018-09-28 on which at least 500 rows exist across the two stock files. C is the calendar used for all counts below. The June 2014 part is warm-up for the first trailing-60-row checks.
- DQ1 (trading-day KS11 check, replaces the Z71 calendar-day gate): the number of dates in C with no KS11 row is at most 1% of |C|, and no run of consecutive dates in C without a KS11 row is longer than 2 trading days. Fail: STOP. Dates outside C (for example market closures with no stock rows, such as the 2017 Chuseok closure) do not count.
- DQ2 (bar-level name-month rule, replaces the dataset-level 5% gate): at decision date t, a code is excluded from the universe if more than 10% of its invalid-or-missing bars over the trailing 60 rows of C (more than 6 of 60) are invalid. The number of excluded name-months is reported. DQ2 has no dataset-level stop. Safety check: among codes eligible at t (section 3), the invalid-bar count must be 0 by construction; a nonzero count is a code bug and STOPS the run.
- DQ3 (replaces the Z71 100-name gate): a decision month with fewer than 150 eligible names (section 3) is skipped. A skipped month is dropped from the strategy, benchmark A and benchmark B series alike. The strategy turnover for the next valid month is measured against the last held book. Dataset-level STOP only if fewer than 40 of the 50 decision months are valid.
- DQ4 (survivorship coverage, window only, verdict cap): the share of KRX delisting records (all Reason categories, as in Z71 section 6) with DelistingDate in 2014-07-01 to 2018-09-28 that have a price history in daily_stocks_delisted with at least 20 valid bars on dates <= 2018-09-28. Reported, not a STOP. Coverage below 70% caps the verdict at INCONCLUSIVE (section 8). Names delisted in the window appear in the price files only through the delisted file; the current-names file holds names alive at the data pull.
- DQ5 (holding gaps): a held name with no valid close at the month-end exit and no delisting event dated in (t, t1] accounts for at most 1% of holding-months. Fail: STOP.

## 3. Universe and liquidity filter (measured at decision date t, trailing data only)
- Universe: every code in the two stock files. Delisted names are included in the months in which they trade (no survivorship filter in the universe).
- Eligible at t: valid open, close and volume on t; close >= 1,000 KRW; not excluded by DQ2 at t; mean daily traded value over the trailing 60 valid rows (close times volume) >= 1,000,000,000 KRW.
- Only data dated <= t is used for the filter and signals.

## 4. Rules (long-only, monthly, equal weight; unchanged from Z71)
- Decisions at the last trading day of each month t in 2014-07 to 2018-08, with the return earned from the close at t to the close at the next month-end (the last return ends 2018-09-28).
- Signals at t from data <= t (252-day windows; history from 2010-01-04): MOM12_1 = close(t-21)/close(t-252) - 1; REV1 = -(close(t)/close(t-21) - 1); LOWVOL = -(std of the 60 daily log returns ending at t); HI52 = close(t)/max(close over the 252 days ending at t).
- Cells (K = 8): each signal with top decile (ceil(0.10 N)) and top quintile (ceil(0.20 N)), N = eligible count at t. Ties broken by code. Equal weight.
- Turnover one-way: sum of |w(t) - w(t-)| / 2.
- K = 8 is within the K <= 40 bound. No cell is added after results.

## 5. Costs (per side, on traded value)
- Base: brokerage 1.5 bp per side; slippage 10 bp per side; sell-side transaction tax 25 bp. Round trip 48 bp.
- Stress: brokerage 1.5 bp; slippage 20 bp per side; tax 30 bp. Round trip 73 bp.
- Sensitivity (reported, not a gate): base costs multiplied by 2.
- Assumed, NOT verified in this lane: all rates above, including the sell-side transaction tax rate in force for 2014-2018 and the brokerage and slippage levels. If the actual rate is above 30 bp, the stress result is the reference and the verdict must say so.
- Cash earns 0.

## 6. Delisting scenarios (held names at the delisting effective date; categories from the Z71 KR1b classification)
- D0: last traded adjusted close; no extra loss.
- D1: extra -50% on distressed_or_unknown delistings only. Mergers and successor-only get no extra loss.
- D2: extra -100% on distressed_or_unknown delistings, no recovery. Reported only.
- Unlinked delisting records (no price history) are outside the universe by construction and are covered by DQ4.

## 7. Benchmarks and statistics
- Benchmark A: KS11 price index, decision-to-decision return on the same calendar. Used for CAGR comparison only. It excludes dividends.
- Benchmark B (exposure-matched): equal weight of all eligible names at t, rebalanced monthly, charged the same base or stress costs and the same D0/D1/D2 scenarios as the strategy. It has the same exposure with no selection.
- Active return of a cell: its net monthly return minus benchmark B net monthly return, at base cost and D0 unless stated.
- Gates:
  - G1: net CAGR at base, D0, exceeds the CAGR of B and the CAGR of A over the same months.
  - G2 (sign by era): mean monthly active return > 0 in E1 = 2014-07 to 2016-06 (24 months) and E2 = 2016-07 to 2018-08 (26 months).
  - G3 (family): raw one-sided p from a t-test on active returns with Newey-West lag 3. Holm across K = 8. Family FWER from a date-block sign-flip max-T null: 10,000 draws, seed 20261215; each draw multiplies the 50-month active series by an independent +1 or -1 per contiguous 6-month block (the same draw for all cells); the statistic is the max over the 8 cells of the block-null t. Pass: FWER p < 0.05 and cell Holm p < 0.05. A plain reordering of months is NOT used, because it leaves the mean unchanged and cannot test it.
  - G4 (stress): net CAGR at stress cost, D0, exceeds the CAGR of B at stress cost.
  - G5 (delisting): G1, G2 and G4 hold under D1.
  - G6 (concentration): the largest positive calendar-year active sum (2014 and 2018 are partial years) is at most 50% of the sum of positive calendar-year active sums.
  - G7 (cumulative, descriptive only): raw p times 4,327,751 and times 5,205,418. These cannot be satisfied at any realistic p and are reported as descriptive.
  - G8 (coverage): DQ4 >= 70%. Below 70% the verdict cannot be SUPPORTIVE.
  - G9 (power, reported): minimum detectable mean monthly active return at one-sided alpha 0.05 and power 0.80 is (1.645 + 0.842) times the sample standard deviation of the cell active series divided by sqrt(50). Reported per cell, monthly and annualized.

## 8. Verdict classes (fixed before results; one label per run)
- STOP: DQ1 fails, or fewer than 40 of 50 decision months are valid (section 2). A DQ report only, no strategy result.
- CONTRADICTING: DQ1 and the valid-month rule pass, and at least 6 of the 8 cells have net CAGR at base D0 at or below the CAGR of benchmark B at base D0.
- SUPPORTIVE: DQ1, the valid-month rule and G8 pass, and at least one cell passes G1 through G6 together (including G3 family FWER). This is still not confirmation: with about 50 months the test has low power (G9), and a SUPPORTIVE label is reported with its minimum detectable effect.
- INCONCLUSIVE: any other outcome with DQ1 and the valid-month rule passing. Includes every case where G8 fails, because coverage below 70% caps the verdict.
- Words not allowed in the report: confirmed, bias-free, proven. Survivorship is not removed by any step in Z76; the result is at most bounded by DQ4.

## 9. Unit tests and mutation tests (required before the real run)
- Unit tests: trailing-only eligibility (altering data after t leaves filters and signals at or before t unchanged); signal hand examples; trade cost round trip 48 bp base and 73 bp stress; scenario function applies -50% and -100% only to distressed_or_unknown; DQ2 excludes a name with 7 invalid bars of the trailing 60 and keeps one with 6; DQ1 accepts a 2-day run and fails a 3-day run; DQ3 skip removes the month from all three series; max-T null reproducible with the seed.
- Mutants (each on the same 8 cells; each must inflate net CAGR at base D0 relative to the honest run in at least 6 of 8 cells): M1 costs removed; M2 same-bar fill (decision-day close earned); M3 future-rank leak (signals shifted to use data through t+21); M4 survivorship mutant (all delisted names dropped from the universe).
- If any mutant does not inflate CAGR in at least 6 of 8 cells, the harness is broken and no result is reported.

## 10. Reporting and run
- Report: harness/REPORT_Z76_20261215.md (path: scratchpad/strategy_bt/harness/). Top line is one line with the verdict label. Then DQ table, cell table with G1 to G9, mutant table, year concentration, turnover, traded-value capacity, skipped months, and the list of what cannot be tested without paid data (PIT constituents, market capitalization, investor flows, fundamentals, unlinked delistings).
- Output JSON in trading_data (not in git): Z76_run_20261215.json and Z76_dq_20261215.json.
- Run through /home/noroot/bin/safe_run --mem 3G with TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data; peak memory under 3 GB; 1 to 2 workers.

## 11. Pre-result clarification C1 (supersedes the 500-row threshold in section 2)
Written after a descriptive calendar check (no strategy output) and before any Z76 strategy computation, and committed before the run.
- The 500-row threshold that defines trading calendar C is replaced by: C = dates in 2014-06-01 to 2018-09-28 on which at least 300 rows exist across the two stock files.
- Reason: the descriptive check found that every date in the window has 361 or more rows, so the 500-row threshold would drop about 60 real KRX trading days in June and July 2014 (stock coverage was ramping up). The KS11 dates in the window and the stock-file dates are identical (1,062 dates each), so C under the 300-row rule equals the KS11 calendar in the window.
- Consequence: DQ1 is then a check that KS11 has every stock-file date. It passes by construction on the current data; this is stated, not a hidden pass.
- The decision calendar is the stock-file date calendar (as in Z71), and month-end decisions use the last date in each month.
- No other rule changes.
