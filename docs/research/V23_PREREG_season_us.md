# V23 prereg: Korean Nov-to-May seasonality rule on the US market, 1926-07 to 2018-10-26 (2026-12-24, before it was run)

Why: registry row 123 (KR-R5-E3-J, VALIDATION_REQUIRED) is a calendar rule that was only run on Korean survivor-only data. This tests the same rule on the US market total-return index, which has no survivorship problem at index level. It is a test of this exact rule, not a discovery claim.

- Rule, unchanged from `scratchpad/strategy_bt/orderblock_loop/PREREG.md` E3-J (line 166): each year, at the close of the first trading day of November, go 100% long. At the close of the first trading day of May of the next year, go to cash. The original is an equal-weight stock panel; here the single asset is the US market total-return index.
- Data: French `F-F_Research_Data_Factors_daily.csv` (`trading_data/external/french/ff_z67_20261215/`). Daily total return = Mkt-RF + RF. Cash earns RF.
- Execution: a signal at close t sets the weight for the return of day t+2 (the one-day lag used in V16). Signal dates come from the file's own trading-day dates. No open prices exist in this data, so the rule's next-open fill becomes this one-day close lag.
- Holdout: rows after 2018-10-26 are dropped on load, before any computation. The loader asserts the maximum loaded date is 2018-10-26. No post-holdout row is printed.
- Costs: 20bp per unit of weight traded (entry and exit each pay 20bp of the weight changed). Buy and hold pays one 20bp entry. 5bp is reported only.
- Claim A (decides PASS or FAIL): rule CAGR above buy and hold CAGR at 20bp over the full span 1926-07-01 to 2018-10-26, AND above in at least 2 of 3 equal periods (trading-day split, `np.array_split` into 3, as V16).
- Reported with no claim: MDD, CAGR at 5bp, and Claim A repeated on two subspans: pre-1990 (1926-07-01 to 1989-12-31) and post-1990 (1990-01-01 to 2018-10-26). Results are shown with and without the post-1990 period.
- Bootstrap p: stationary bootstrap of the daily (rule minus buy and hold) log-return difference, B=2000, mean block length 20, seed 61, one-sided p for mean difference > 0. Same `boot_p` as V16.
- Decision: PASS only if Claim A passes. A FAIL closes this rule on the US market. No other cost, month, period, or threshold will be tried.
