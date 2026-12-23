# V4 prereg: short after a delisting or monitoring-tag notice, hedged with BTC (2026-12-23, before any price was looked at)

Question. After Binance publishes a spot delisting or monitoring-tag notice, does the named coin's perpetual keep underperforming BTC over the next week, after costs and funding?

Events. From binance_announcements/events.csv (collected 2026-12-23, no price was read): spot delisting notices and monitoring-tag additions, names parsed from the title only (V4_announce.py). Only names with a USDT perpetual that has a bar on the entry day. Entry: close of the UTC publish day, or of the next day if published at or after 23:00. The move inside the publish day is deliberately missed.

Trade. Short the perp, long BTC perp of equal notional, 7 days, exit at the close or at the last bar. Stop at twice the entry price as in U1. Costs 15 bp per side on the coin and 5 bp on BTC. Funding from records on both legs, on position value.

Unit of observation: one notice (mean of its coins), because coins in a notice move together.

One cell decides: 7 days. 1, 3 and 14 days are reported only.

Criteria, all on the single full sample 2020-01..2026-11 (nothing is chosen from data, so no split):
E1 mean notice spread above zero, one-sided bootstrap over notices p below 0.05 (20,000 draws).
E2 median notice spread above zero.
E3 mean above zero at 40 bp per coin side, and above zero without the five best notices.
E4 mean above 95 percent of 500 placebo draws: same entry days, random perps older than 180 days that are not named in any such notice.
All four pass: VALIDATION_REQUIRED (forward data still needed). Otherwise REJECT.

Power. About 40 to 90 notices expected; with a notice-level standard deviation of 15 percent the standard error is about 2 percent, so only effects near 5 percent per week are detectable.

Known before writing: coins usually fall hard when a notice appears. Whether anything is left after the first day is not known to the author.

## Amendments 2026-12-23, after code review, before any result
A1 Only notices from 2020-01-01 (start of the futures data).
A2 The placebo excludes a coin only if a notice had already named it by the entry day; excluding future names would have used hindsight.
A3 E1 resamples calendar months of notices, not single notices, because holding weeks overlap.
