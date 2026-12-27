# V56: KR survivorship-aware daily panel check: BLOCKED (no prereg, no strategy run)

Scope: data audit only, TRAIN window (loaders filter `date <= 2018-10-26`). No strategy, no benchmark return, no TEST access. Scripts: `scratchpad/strategy_bt/v56_kr/`.

## Idea tested: the exchange `change` column is an adjusted return
Rejected. `change` equals the raw close-to-close return in both files (max abs difference 0.0 over all rows with a previous close).

- Current file, 2014-12-17, code 149980: 77,100 -> 19,529, `change` -74.7% (k=4 split-like).
- Current file, 2018-01-31, code 136660: 78,000 -> 11,000, `change` -85.9% (k=7 split-like).
- Delisted file, 2000-01-06, code 014590: 26,500 -> 1,736, `change` -93.4% (k=15 split-like).
- Delisted file, 2004-01-15, code 008080: 2 -> 1, `change` -50.0%.

These moves are beyond the KRX daily limit (15% before 2015-06-15, 30% after), so they cannot be market moves. They are unadjusted corporate actions. The MANIFEST label "adjusted prices" (Naver fchart) is contradicted by this.

No corporate-action table (splits, bonus or rights issues, mergers) exists on the server. Searched `trading_data/external/` and `disclosures/`. OpenDART needs a key, which is not available.

## Counts (TRAIN)
- Current file: 1,810,135 rows, 1,969 codes. Over-limit moves: 31 (3 split-like down, 2 up, 26 unexplained).
- Delisted file: 1,896,348 rows, 1,009 codes. Over-limit moves: 2,262 (367 split-like down, 68 up, 1,827 unexplained, mostly 2008-2013).
- Unexplained example, current file: 041920 2014-10-06 +19.5% then 2014-10-07 -63.7%.

## Coverage
- Current listing: 2,878 names, 2,815 with price rows. 63 without any rows, including 005930 (Samsung Electronics), 000660 (SK Hynix), 005380 (Hyundai Motor), 207940, 373220, 035720 (not checked by name, see below). These 63 hold 69.1% of listed market cap; 33 of the top 50 by market cap are missing.
- Delisting in window (1996-01-30 to 2018-10-26): 2,853 names. Only 697 have any price rows (last row within 7 days of delisting). 2,156 (76%) have no prices, so their delisting returns cannot be computed.
- Benchmark: `kr/daily_indices.parquet` (KS11, KQ11, KS200) exists. Price index only, so dividends are excluded.

## Verdict
Not usable as a survivorship-aware panel. The V32 blockers stand, and the proposed fix does not work:
1. Splits and other corporate actions are unadjusted. The `change` column cannot be chained into adjusted returns.
2. Rights and bonus issues cannot be identified without an action table, so small fake moves remain even after limit-based quarantine.
3. The current panel lacks most large caps (63 names, 69% of cap), so it cannot represent the KOSPI benchmark.
4. 76% of TRAIN-window delistings have no price history, so recovery values cannot be applied to them.

Missing to unblock, in order: a verified adjusted-price source or a corporate-action table with ex-dates and factors (splits, bonus, rights), a re-fetch of the 63 missing listed names, and price history for the 2,156 delisted names. The first two need a source-terms check and the user's decision. Re-fetching from Naver or KRX needs the same terms check (manual rule 11). A paid source needs approval.

## Not checked
- Named rights-issue examples (no verified ex-date table).
- Whether the 63 missing names can be re-fetched from a permitted source.
- Benchmark return series and any strategy result. Nothing was preregistered or run against TRAIN or TEST.
