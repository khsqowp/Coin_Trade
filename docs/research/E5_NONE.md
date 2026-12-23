# E5 US long-history pre-sample: NONE (range already USED)

Lane E5, 2026-12-23. Server `/home/noroot/CODE/Coin_Trade`. PROVISIONAL, descriptive. G pass 0. No job queued, no AWS, no prereg written, no real read for a new test.

## 1. Usage check for 1926-07..2002-07-29 (question 1)
Verdict: USED. The range is not pre-sample.
- registry row 349 (Z65): US CRSP industry rotation; the Z65 run parsed the 1926-1992 VW rows (see REPORT_Z66 sec. 5).
- registry row 350 (Z66): frozen Z65 cells on 1927-07..1992-12 (786 months), French F-F daily Mkt-RF and RF, rows 1926-07..1992-12. Result VALIDATION_REQUIRED, G 0.
- registry row 351 (Z67): three eras, E1 1926-07..1959-12, bear episodes 1929-09..1932-07, 1973-74, 2000-02, 2007-09. Result REJECT.
- registry row 352 (Z68): regime timing, nulls. Result REJECT.
- registry row 356 (Z73): vol-managed market and drawdown/vol de-risking (the same mechanism E5 proposes), three eras including pre-2002, four bear episodes. 0/38 survive. Result REJECT.
- Evidence files: scratchpad/strategy_bt/harness/REPORT_Z66_20261215.md, REPORT_Z67_20261215.md, REPORT_Z73_20261215.md; manifest trading_data/external/french/MANIFEST_Z66.csv.

Consequence: a fresh test of vol-target or drawdown-scaled exposure on this range would be a re-run on used data, not a pre-sample. The lane premise (pre-sample) does not hold, so no prereg is opened.

## 2. Descriptive power number (question 2, reduced)
Script: scratchpad/strategy_bt/harness/E5_power_quick.py (reads the French csv under $INPUT, window 1926-07-01..2002-07-29).
- Rows in window: 20,256 days, first 1926-07-01, last 2002-07-29.
- Full calendar years: 75. Annual Mkt-RF+RF: mean 12.20%, sd 20.44%.
- iid MDE for a mean annual gap (80% power, two-sided 0.05), N=75: 6.6%/yr, using the market level sd as a ceiling.
- Not computed: GARCH-clustered block bootstrap, gap sd for a vol-target or drawdown-scaled series, costs (10 bp pre-1975, 5 bp after, 2x stress), and binary trend. The gap sd is smaller than the market sd, so the true MDE would be lower, but it is unmeasured. Z73 already reports drawdown effects in these eras (for example DD10 +33 pp in 1929-32 with full cash).

## 3. Decision
NONE. Range already USED. Any further test of this mechanism on 1926-2002 is a replication or re-analysis of Z65-Z73, and should be labelled as such, not as an independent pre-sample.
Holdout 2018-10-26 and the CONFIRM set (2026-12+) were not used in this lane.
