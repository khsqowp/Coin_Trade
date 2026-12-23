# V31 prereg: diagnosis of V24 row 412 (short-term reversal, French deciles)

Status: written before any V31 computation. Scope: pre-2018-10-26 rows only.

## Question
V24 reported long-only CAGR 103.4% (market 9.8%) on the French Prior (1,0) daily decile file. Find the cause. Registry row 412 is VALIDATION_REQUIRED.

## Data and access rules
- Inputs: `trading_data/external/french/raw_zip_v24_20261224/extracted_*/` (Lo/Hi PRIOR columns, Mkt-RF, RF). Same files as V24.
- V31 reader stops at the first date > 20181026 and never parses later rows. No later row is loaded or printed.
- Raw zip directory holds no equal-weighted or size-sorted file, no monthly file, and no stock-level data. Anything needing those is marked NOT TESTABLE.

## Candidates and tests (each quantified)
- C0 Reproduction: rebuild the V24 LO_net series; must match V24 summary (CAGR 103.4% within 0.1pp). Gate for everything else.
- C1 Same-day information / look-ahead: the long-only figure uses no signal, so test the timing version: position on day d set by the same-day Lo-Hi spread vs by the day d-1 spread. Report CAGR of each. Look-ahead is the cause only if same-day beats lagged by a large margin.
- C2 Column or file mix-up / alignment: (a) Lo PRIOR not identical to any other column; (b) Lo-Mkt-RF correlation at lags -1, 0, +1 days, with alignment failure if a nonzero lag beats lag 0; (c) units: median |daily return| in percent scale; (d) count of dates dropped by the Lo/factor merge.
- C3 Stale or nonsynchronous prices and bounce: lag-1 autocorrelation of Lo daily returns; mean next-day return after days with Lo > +10% versus < -10%; variance ratio VR(5).
- C4 Outliers: share of log-return sum from top 10 and top 1% of |daily| days; CAGR after removing days with |r| > 20% (count of removed days reported, not winsorized).
- C5 Big versus small deciles: CAGR of all available decile columns long-only; does Lo stand alone?
- C6 Cost: V24 used a flat 0.01%/day drag. Test monthly rebalancing with one-way cost 10 bp and 20 bp at turnover 50%, 100%, 200% per month. Also the break-even monthly one-way cost that takes Lo CAGR to the market CAGR.
- C7 Value-weighted versus equal-weighted: NOT TESTABLE from these files. Recorded as open.
- C8 One-day skip: applied to the daily spread strategy (signal day d-1 for return day d), not to the monthly-held decile. Reported with C1.
- C9 Monthly data: daily returns compounded to calendar months (buy-and-hold CAGR is unchanged by construction; used for C6 cost and monthly lag tests).

## Decision rules (fixed now)
- Cause assigned to a candidate only if it explains at least half of the gap between 103.4% and the market CAGR under that candidate's test, or if it reproduces the anomaly on its own.
- Row 412 reads REJECT (data artifact, not a tradable finding) if any of: C2 flags a mix-up or alignment failure; C3 lag-1 autocorrelation < -0.10 with the bounce asymmetry above; C4 removes more than half of the excess CAGR; C6 at 20 bp and 200% turnover per month drops Lo CAGR below the market CAGR.
- If none of these fires, row 412 stays VALIDATION_REQUIRED and the reason is recorded.
- No threshold is changed after results are seen.

## Outputs
- `scratchpad/strategy_bt/harness/V31_rev_diag.py` (new; V24_rev.py is read, not edited)
- `docs/research/V31_RESULT.md`
- Registry (`docs/research/INDEX.md`) not written. No git commit.
