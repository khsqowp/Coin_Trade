# V16 prereg: the frozen F4 rule on the US market, 1927..2018-10-26 (2026-12-24, before it was run)

Why: crypto has too little history to tell whether the four-signal cash switch adds return or only cuts drawdown. The US market has 90 years. Trend-following on US equities is widely known, so this is a test of this exact rule, not a discovery claim.

- Signals, weights and one-day execution lag exactly as F4 (share of: above 50, 100, 200 day average, above 30 days earlier), on the daily total-return index from the French Mkt-RF + RF file. Lengths are in trading days.
- Cash earns RF. Cost 20bp per unit of weight traded (as F4); 5bp reported.
- Data ends 2018-10-26. Later rows are dropped on load; the holdout stays closed.
- Claim A (return): CAGR above buy and hold at 20bp over the whole span and in at least 2 of 3 equal periods. Claim B (drawdown): MDD at least 15 points smaller. Each reported PASS or FAIL separately, with a stationary-bootstrap p for A.
