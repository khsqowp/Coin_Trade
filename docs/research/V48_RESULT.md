# V48_RESULT: reversed sign of UMD and LATE, spot 2018-02..2019-12 deciding test

Prereg: docs/research/V48_PREREG_reverse_intraday.md (written before computing). Runner: scratchpad/strategy_bt/harness/V48_reverse.py. Output: trading_data/cache/v48_train/results.json (log: trading_data/cache/v48_train/run.log). Registry: not written. Run once.

## Verdict
FAIL. 0 of 4 configs pass the spot 2018-2019 rule (8 cells all positive AND block p < 0.0125). Nothing carried forward.

## Spot deciding test (2018-02-01..2019-12-31, 85 USDT names, gate 18 of 23 months at median n >= 10)
| config | block p (primary 10bp, 10% borrow, next open) | 8 cells all positive | pass |
|---|---|---|---|
| UMD_R7 (sign +1) | 0.201 | no (20bp/30% borrow next open -5.4%) | fail |
| UMD_R3 (sign +1) | 0.405 | no | fail |
| LATE_R7 (sign +1) | 0.365 | no | fail |
| LATE_R3 (sign +1) | 0.719 | no | fail |

Primary cell net compounded return: UMD_R7 +20.7%, UMD_R3 +3.5%, LATE_R7 +4.8%, LATE_R3 -21.4%. Second-half (2019) returns are negative in most UMD cells.

## UM TRAIN, POSTHOC (sign +1 chosen after V47; costs paid again; not a test, not used for the verdict)
| config | block t | block p (10bp next open) | H1 2020-03..2021-12 | H2 2022-01..2023-10 |
|---|---|---|---|---|
| UMD_R7 | 1.69 | 0.047 | +116.8% | -4.1% |
| UMD_R3 | 1.15 | 0.126 | +154.2% | -38.1% |
| LATE_R7 | 1.08 | 0.140 | +32.6% | +15.0% |
| LATE_R3 | 2.31 | 0.011 | +117.3% | +21.4% |
These are the 10bp, next-open cells with fee paid on the reversed position. They are not the mirror of V47's sign -1 numbers. The post-hoc p-values are not Bonferroni-corrected and would not survive a multiple-testing correction.

## Deviations and notes
- Spot universe: 85 USDT-quoted names after stablecoin, fiat and leveraged-token exclusions; no top-N cap. Dates with fewer than 10 eligible names are flat, and K_t = max(2, n // 5). This is a change from V47's fixed K=9 and top-45 universe, forced by the thin 2018 coverage. Median eligible n = 17.
- The coverage gate passed with 18 months (manifest estimate was about 19). The first months of 2018 are flat by design.
- "One way" in the prereg was read as the per-unit-traded fee: fee x sum|delta w|.
- Only one code-level edit happened before the run (a cosmetic rewrite of the UM H1/H2 reference). The run was not repeated.
- Files opened: UM daily archive 5453 files and hourly zips 5453, all month <= 2023-10. Spot 1d and 1h, months 2017-12..2019-12 only. No file or row from 2023-11-06 or later.
- The UMD and LATE reversal does not hold on held-out spot data. The UM sign +1 numbers are post-hoc and are a candidate for a future prereg only, which would need its own forward holdout.
