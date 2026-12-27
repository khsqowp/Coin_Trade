# V55_PREREG_house_ptr: US House member purchase disclosures, event study vs SPY (TRAIN only, pre-registered)

Status: frozen before any V55 return is computed. Written 2026-12-27 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). Runner: scratchpad/strategy_bt/harness/V55_house_ptr.py. Output: trading_data/cache/v55_train/results.json. Result note: docs/research/V55_RESULT.md. No registry write, no AWS, no paid data, no docker, no holdout read. Gate G stays 0.

## 0. Why this family (novelty check)
- Registry search (keywords: pelosi, congress, PTR, insider, 13F, disclosure, 공시) finds no test of congressional trade disclosures. The data (trading_data/external/disclosures/house/events/*.parquet, 2015 to 2024, House Financial Disclosure PTRs) has never been used (V3_UNREAD_DATA_20261223.md lists disclosures as never used).
- Rejected as duplicates before choosing this: SEC companyfacts accrual/quality (only 460 of 1,099 PIT S&P members through 2018 have price data, a survivorship bound the registry has rejected before); MAX/lottery and idiosyncratic-vol (CR2 factors max_day, idio_vol, skew, low_vol already tested, id 321/431); BTC dominance / alt rotation (ids 193, 166, 379); Coin Metrics flows (id 386, exchange net flow); Upbit/Korea premium (ids 152, 158, 304, 330); Binance listing and delisting shorts (ids 342, 385, 2 rows on new listings).

## 1. Data and date guard
- Events: trading_data/external/disclosures/house/events/YYYY.parquet, columns ticker, transaction_type, trade_date, disclose_date, amount_low, amount_high, member_name, confidence. Read only events with disclose_date between 2015-01-01 and 2018-08-31 (filter before any price read). Parsing: a row with unparseable or pre-2012 date is dropped and counted (1900-dated rows exist).
- Prices: trading_data/external/equities/us/yahoo_daily_us_stocks.parquet (open, close, adj_close) and the SPY series in yahoo_daily_us_etf.parquet. Price rows dated after 2018-10-26 are not read (the parquet filter is applied at read).
- Hard stop: TRAIN end = 2018-10-26. An event is kept for a horizon h only if its exit day (entry day + h trading days) is on or before 2018-10-26.
- Survivorship: yahoo has prices for 53% of purchase tickers (QC count, 892 purchase tickers, 2018-09 cutoff). Events with no price are excluded from the primary result and reported. Their count is reported before any return is computed.

## 2. Universe, signal and timing
- Signal: transaction_type == 'P' (purchase) only. Primary set excludes sales ('S', 'S(partial)') and exchanges ('E'). Sales are a negative control (section 6).
- Ticker mapping: upper case, '.' replaced by '-' (BRK.B -> BRK-B). Stocks file only; ETF tickers (e.g. QQQ) are not in the primary set (they are not in yahoo_daily_us_stocks).
- Entry: open of the first trading day strictly after disclose_date. Public information is assumed at the disclosure date close.
- Price adjustment: adjusted open = open x adj_close / close on the same day (dividend and split adjustment). Entry price = adjusted open at entry; exit price = adjusted open on entry day + h trading days.
- Horizons: h in {20, 60} trading days.

## 3. Return and benchmark
- Stock return r_i = exit price / entry price - 1. Benchmark r_SPY over the same two dates using the same adjusted-open convention.
- Market-adjusted return AR_i = r_i - r_SPY - c, with c = 0.20% round-trip cost (10bp each side). Cost applied to every event.
- Primary statistic: mean AR over events at each horizon.

## 4. Inference
- Clustering by entry month (events in the same month share market conditions). Monthly mean AR is the unit. One-sided t-statistic on monthly means; one-sided block bootstrap p (block 3 months, 5000 resamples, seed 55, centred) for the mean of monthly means > 0.
- Splits: H1 = disclosures 2015-01 to 2016-12; H2 = 2017-01 to 2018-08. Both reported.

## 5. Sensitivities (reported, not pass criteria)
- Missing-price events counted at AR = -50% (a delisting-type bound) and at AR = 0 (neutral). Their share of events is reported.
- Confidence >= 0.6 subset (the field is an extraction score; the median is 0.62).
- Amount band: amount_low >= 15001 subset (the smallest reported band is 1,001 to 15,000).
- Member-level concentration: share of events from the top 3 members; result with them dropped.

## 6. Pass rule (fixed now)
PASS (for a horizon) iff:
- P1: mean net AR > 0 at that horizon.
- P2: the monthly-cluster one-sided p < 0.05.
- P3: mean net AR > 0 in both halves H1 and H2.
- P4: mean net AR > 0 after dropping the top 3 members by event count.
- P5: the sale control (sales, same horizons, same method, sign reversed) has mean AR < 0 (positive informativeness check).
The verdict is PASS only if P1 to P5 hold at h = 20 and at h = 60. Otherwise NO_PASS. The -50% missing bound and the subsets in section 5 are reported and are not required for PASS, but any sign flip there is stated in the result.

## 7. Limits (stated before running)
- The primary set covers only the 53% of purchase tickers with prices (a survivor-weighted subset). A PASS is a screen, not a confirmation.
- Event-level returns are not a portfolio. The result is the average excess per disclosure, not a return above buy-and-hold for a constructed book (no book was simulated).
- TRAIN only: no disclosure after 2018-08-31 and no price after 2018-10-26 is used.

## 8. Not done
- Portfolio construction and capacity; ETF purchases; ownership (Senate) data; any 2018-10-26 onward data.
