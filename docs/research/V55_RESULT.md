# V55_RESULT: US House member purchase disclosures, event study vs SPY (TRAIN only)

Prereg: docs/research/V55_PREREG_house_ptr.md (committed 5b3d08f before any return; sha256 prefix 9b6999e79ab24f9c). Runner: scratchpad/strategy_bt/harness/V55_house_ptr.py. Output: trading_data/cache/v55_train/results.json (log: trading_data/cache/v55_run.log).
Run: 2026-12-27, server only. The runner ran twice: the first run left the missing-price bound unfilled (a reporting bug in the bound code, no return logic changed); the second run is the reported one. Both gave identical returns. Files: disclosures events 2015-2024 (filtered by disclose_date 2015-01-01 to 2018-08-31 before use), yahoo stock and SPY prices read with date <= 2018-10-26. No holdout, no registry write, no AWS.

## Verdict
NO_PASS. The primary result is flat after costs. Mean market-adjusted return per purchase is -0.20% at 20 trading days and +0.08% at 60 trading days (p 0.97 and 0.42). Neither horizon passes P2 (monthly-cluster p < 0.05). Gate G stays 0.

## Numbers (net of 20bp round trip, versus SPY over the same dates)
| | 20 trading days | 60 trading days |
|---|---|---|
| Purchase events with prices | 1,592 (45 months) | 1,542 (44 months) |
| Mean AR | -0.20% | +0.08% |
| Hit rate (AR > 0) | 48.1% | - |
| Monthly block-bootstrap p (one-sided) | 0.965 | 0.419 |
| H1 disclosures 2015-16 mean AR | -0.30% | -0.33% |
| H2 disclosures 2017-18 mean AR | -0.09% | +0.56% |
| Drop top 3 members | -0.28% | +0.14% |
| Missing events at 0 (bound) | -0.10% | +0.04% |
| Missing events at -50% (bound) | -24.3% | -24.3% |
| Sale control (sales, sign expected negative) | -0.04% (p 0.87) | +0.11% (p 0.80) |
| Rule P1 / P2 / P3 / P4 / P5 | no / no / no / no / yes | yes / no / no / yes / no |

## Coverage (why the missing bound dominates)
- 56,086 disclosure rows. 4,642 dropped for bad dates or trade after disclosure. 45,683 outside the window or without a ticker.
- In-window purchases: 3,075. About 1,459 (20-day horizon) had no stock price in the yahoo stock file (ETFs, bonds, funds, OTC, or delisted names). Only 1,592 purchase events have a price. Adding the missing events at -50% pushes the mean to -24%, so the result depends entirely on what the missing events are. The data cannot settle that.

## Reading
- Nothing here beats buy-and-hold after costs. The buy-side average excess is zero within noise, and the sale control is also zero, so there is no sign of an informed-purchase effect in this sample.
- The -50% bound is not a realistic scenario for most missing tickers (most are likely ETFs, bonds, or funds); it is shown to make clear that the price coverage limits the test.

## Not checked
- ETF and fund purchases (excluded; no ETF rows in the stock file).
- Whether the missing tickers are delisted or non-equity (not classified).
- A portfolio: this is an event average, not a constructed book with capacity or turnover.
- The Senate disclosures (not on the server).
- Any data after 2018-10-26 (not read).

## Next
- Only with a classification of the missing purchase tickers (equity vs non-equity, delisted vs live), and a new prereg. The current sample does not support a further test.
