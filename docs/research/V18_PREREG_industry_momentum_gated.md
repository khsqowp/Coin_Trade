# V18 prereg: industry momentum behind the F4 gate, US, to 2018-10-26 (2026-12-24, before it was run)

- Universe: French 30 industry portfolios (value-weighted, with dividends). At each month end rank by return over months t-12..t-1 (skip the last month), hold the top 5 equally for the next month, entering one trading day later.
- Exposure = F4 share computed on the market total-return index, daily, one-day lag; the rest earns RF. Cost 20bp per unit traded (5bp reported).
- Rows after 2018-10-26 are dropped on load. The 1927-1992 part of this data was used before (industry momentum), so only the gated combination is new.
- PASS only if CAGR is above market buy and hold and MDD is at least 15 points smaller, over the whole span, and CAGR is above in at least 2 of 3 equal periods. The ungated version is reported, not deciding. No other N, lookback or industry count.
