# V17 prereg: F4 with 2x exposure on the US market, 1926-07..2018-10-26 (2026-12-24, before it was run)

Why: V16 showed F4 halves the drawdown (-43 vs -84%) but gives up return. Question: does spending that saved drawdown as leverage beat buy and hold?

- Weight = 2.0 x the F4 share of signals (0 to 2), one-day execution lag, daily total return from the French Mkt-RF + RF file. Unused cash earns RF; the part above 1.0 is borrowed at RF + 1.0% a year. Cost 10bp per unit of weight traded (20bp and 5bp reported).
- Rows after 2018-10-26 are dropped on load.
- PASS only if CAGR is above buy and hold AND MDD is not worse, over the whole span, and CAGR is above in at least 2 of 3 equal periods. Stationary-bootstrap p reported. No other leverage level.
