# D5 No-candidate decision (D5_NONE)

Decision: no candidate clears the power screen. No prereg, no job, no AWS launch. The full inventory and MDE table are reproduced below from D5_DATA_INVENTORY.md (same content). Results are DESCRIPTIVE and PROVISIONAL; G pass count 0; shared denominator 7,263,586 (2026-12-16) plus L1 cells since.

# D5 Data inventory and power screen (DESCRIPTIVE, PROVISIONAL)

Lane D5, 2026-12-23. Server repo `/home/noroot/CODE/Coin_Trade`. Scope: every dataset on the server usable for coin or US research.
Method: directory listings, file names and sizes, and `docs/research/registry.jsonl` rows (ids cited below). No file under the CONFIRM class (2026-12-01 onward, including the 12-16..21 extension) was opened or decoded. Tick-archive directories under `2026/12` were named, not read. Closed daily holdouts (2023-11+) were not read.
Usage labels: USED = at least one registry row tested it; PARTLY = only a gate, proxy, short sub-window, or partial file; NEVER = no registry row names it.
Multiplicity: shared denominator 7,263,586 as of 2026-12-16 (DENOMINATORS.md). L1 cells since then (rows 359-375) are not added here. Every result below is PROVISIONAL, DEV-only, screen-level. G pass count 0.

## 1. Inventory

Sizes from `du`. Ranges are from file names unless noted. "DEV" = the window the registry treats as usable: coin daily up to 2023-10-31; coin tick 2026-10-28..11-30 (26 full UTC days); US up to 2018-10-26 (post-cut US data is holdout).

| # | Dataset (path under `trading_data/external/` unless noted) | Fields | Range (file names) | Symbols / scope | Size | Registry use | Label |
|---|---|---|---|---|---|---|---|
| 1 | `crypto/binance/spot_klines_1m` | 1m OHLCV | 2020-10..2026-11 | spot majors | 4.3G | 106, 264, 271, 315, 359 and others | USED |
| 2 | `crypto/binance/um_klines_1m` | 1m OHLCV perp | 2023-05..2026-11 | USD-M | 4.1G | many (perp rows) | USED |
| 3 | `crypto/binance/um_markPriceKlines_1m` | mark price 1m | 2023-05..2026-11 | USD-M | 3.3G | 275, 364 | USED |
| 4 | `crypto/binance/um_premiumIndexKlines_1m` | premium index 1m | 2023-05..2026-11 | USD-M | 3.4G | 152, 304, 330, 364 | USED |
| 5 | `crypto/binance/um_fundingRate` | funding | 2023-05..2026-10 (files) | USD-M | 9.0M | about 37 rows (13..374) | USED |
| 6 | `crypto/binance/um_metrics` | OI, long-short ratio, taker ratio | 2023-05..2026-11 | USD-M, per symbol | 778M | OI 157, 160, 161, 275; LS 156; taker 31, 32, 61, 264 | USED |
| 7 | `crypto/binance/um_bookDepth` | depth at +/-% levels | 2023-01..2026-11 | USD-M | 980M | 234 BLOCKED, 260 gate only | PARTLY (gate only) |
| 8 | `crypto/binance/opt_BVOLIndex` | BVOL implied vol index | 2023-06..2026-11 | BTC, ETH | 848M | none (code refs only) | NEVER |
| 9 | `crypto/data1_um_early` (raw, raw_daily) | UM klines, funding, 2019-2020 | 2019-12..2020-10 | early UM | 241M | pre-sample use in 325, 326 | USED (pre-sample) |
| 10 | `crypto/binance_delisted` | delisted symbol data | varies | delisted | 1.6G | 355 (BLOCKED); 308 uses Kraken proxy | PARTLY |
| 11 | `crypto/kraken/ohlcvt_full_2026-09-30` | Kraken OHLCVT full zip | per manifest | Kraken | 8.9G | 308 (H10, proxy only) | PARTLY |
| 12 | `crypto/wonyotti_bitmex/raw` | BitMEX public trades (aoa wallet csv) | 2018-03..2021-12 | BitMEX | 574M (+683M .part, incomplete) | 228 REJECT | PARTLY (.part file incomplete) |
| 13 | `crypto/z6_um_intraday/raw_daily` | UM intraday daily | not listed | UM | 87M | 331, 344 (which files unclear) | PARTLY (unclear) |
| 14 | `crypto/misc` (hyperliquid funding etc.) | funding JSON | not read | HL, XRP | 46M | none | NEVER |
| 15 | `crypto/gate/spot_ada_btc_4h_2018_2022_qa` | 4h QA set | 2018-01..2022 | ADA/BTC | 1.7M | not cited by name | NEVER (QA artifact) |
| 16 | `binance_vision_2017_2019` (hourly, panel, z51-z62) | hourly klines zips, panel npz | 2017-08..2019 | coin | 52M (hourly 30M) | 344, 348 (A 2017-2019) | USED |
| 17 | `equities/us` yahoo daily | daily adj close | file names 2002..2026 | US stocks | within 427M set | 59, 100 | USED (DEV 2002-2018-10) |
| 18 | `equities/us` FINRA daily short-sale volume | daily short volume | 2018 onward (file name) | US stocks | within 427M set | none | NEVER |
| 19 | `equities/us` ETF daily (SPY, QQQ, IEF etc.) | daily | 2002-07..2018-10 DEV | US ETF | within 427M set | 360, 111, 294 | USED |
| 20 | `us_etf_z54`, `us_sector_etf_z70` | sector ETF panel | to 2018-10-26 | US sectors | 0.9M | 294 family (X01-X09) | USED |
| 21 | `equities/macro` FRED, treasury par curve | rates | file names only | US macro | 2.7M | 268, 302 | USED |
| 22 | `equities/vix` CBOE VIX, VX futures by expiry | VIX index, futures curve | file names only | US vol | 1.4M | 135 (NOT_EVALUABLE), 302 (402 cells) | USED |
| 23 | `equities/cot` CFTC COT (disagg, fin, deacot) | weekly positioning | 1986..2026 | futures | 161M | 303 (596 cells), 134, 258 BLOCKED | USED |
| 24 | `equities/sec` companyfacts, entities | XBRL facts | file names only | US filers | 130M | none (no row names companyfacts) | NEVER |
| 25 | `equities/kr` daily ETF, listings, delisted | KR daily, listing | file names only | KR | 157M | 57, 59, 96, 97, 99, 319, 355 | USED |
| 26 | `kr_pit/snapshots` (634 monthly files) and current/delist lists | KOSPI/KOSDAQ membership | 2000-01..2026-05 | KR | 3.5M | 78, 80, 242, 274, 296, 319 | USED |
| 27 | `equities/factors/french`, `french/*` | Fama-French, industry, momentum | file names | US factors | 115M + 32M | 325, 356 | USED (356) |
| 28 | `equities/us_vendor_samples/historicaldata_2022` | vendor sample zip | 2022-07-12 sample | US | 8.0M | none | NEVER (sample only) |
| 29 | `disclosures/house` (PTR zips 2014FD..., events parquet 2015+) | congressional PTR filings, events | 2014..2026 (file names) | US members | 668M + 1.1M | none (0 rows) | NEVER |
| 30 | `cache/disclosures/sample`, `cache/kr_pit` | samples | n/a | n/a | 2.8M | n/a | NEVER |
| 31 | `/mnt/hdd2tb/tick_archive/2026` (dirs 12/10 onward are CONFIRM class for the 12-01+ part) | trades: crypto spot, perp, funding; KR files | 2026-10-28 onward; DEV 2026-10-28..11-30 | BNB, BTC, DOGE, ETH, SOL, XRP (crypto); KR files | 194G | 359 (T2 DEV), 363, 364 | PARTLY (26 DEV days; no book, no liquidations) |
| 32 | `/home/noroot/CODE/Coin_Trade/data_tick` (converted parquet, INVENTORY.md) | parquet of tick, index | as #31 | as #31 | 1.9M (index only) | 359 | PARTLY |
| 33 | `/mnt/hdd2tb/chart_predictor_data/candles.sqlite` | candles 1/5/30/60m | dev windows (rows 1-12) | 70 stock, coin | 1.8G | 1-12 (LLM chart rounds) | USED |
| 34 | `chart_predictor_data/pred_*.sqlite`; `/mnt/hdd2tb/shadow_archive` | LLM predictions; shadow fills | forward-run | coin | n/a | 1-2 (predictions) | USED (predictions); shadow archive NEVER |
| 35 | `/mnt/hdd2tb/trading_data/live_records` | backups of live state | n/a | n/a | n/a | not research data | NEVER (ops) |
| 36 | `state/.kis-cache`, `app/kis_ohlcv_cache.py` | KIS OHLCV cache | not listed | KR/US | n/a | no row names a KIS cache file | NEVER |
| 37 | On-chain (any source) | none on server | n/a | n/a | 0 | none | ABSENT |
| 38 | Liquidation feed (forceOrder / snapshots) | none on server (proxy only, row 197) | n/a | n/a | 0 | 57-197 proxy, 274, 281 | ABSENT (proxy only) |

Notes: `equities/us` (427M) holds yahoo daily and FINRA short-volume parquet. Coin daily DEV is up to 2023-10-31; the 2023-11+ daily rows are closed holdout and were not opened.

## 2. Hypotheses for NEVER / PARTLY datasets (analytic screen, no data read)

Power rule: 80% power, two-sided alpha 0.05, MDE = 2.80 * sigma / sqrt(N_eff). The sigma values are ASSUMED typical magnitudes (BTC 1h 0.5%, 4h 1.0%, 1 month 3% for an equal-weight disclosure basket, long-short daily spread 1%, week 3.5%). They must be replaced by DEV-measured values in any prereg. Costs: round trip 10 bp for perp (taker plus slippage), 20 bp for US ETF stress. N_eff discounts cross-symbol correlation (about 0.5).

| # | Dataset | Hypothesis | DEV window | N_eff | MDE gross | MDE net of cost | Plausible effect | Passes power? |
|---|---|---|---|---|---|---|---|---|
| 7 | um_bookDepth | Depth imbalance (top 5 levels) predicts 4h perp return, 6 symbols | 2023-01..2023-10 (about 300 d) | ~5,400 (4h blocks x 6 x 0.5) | 3.8 bp/trade | ~13.8 bp per flip | 1-3 bp per 4h | NO |
| 11 | Kraken OHLCVT | Binance-led cross-venue lead-lag, 1h price discovery | 2020-2023 | not binding | <1 bp | >=8 bp cost | <1 bp | NO (arbitrage-limited; cost dominates) |
| 31 | Tick 1m (DEV 26 d) | Signed trade-flow imbalance predicts 5-min return | 2026-10-28..11-30 | ~156 day-symbol clusters | ~0.65 bp per 5 min | 4-10 bp cost | 0.1-0.3 bp | NO |
| 29 | House PTR | Public-disclosure drift: members' buys outperform after filing | 2014-01..2018-10 (about 58 months) | ~58 months | ~1.1%/mo (~13%/yr) | same, before cost | 0-6%/yr | NO |
| 18 | FINRA short volume | Short-volume ratio predicts next-day cross-sectional return | 2018-01..2018-10 (about 200 d; no earlier file) | ~200 | ~19 bp/day | >=20 bp turnover | 5-20 bp/day | NO |
| 8 | BVOL index | Variance risk premium (BVOL minus RV) predicts weekly BTC return | 2023-06..2023-10 (about 4 months) | ~17 weeks | ~2.4%/wk | cost small; MDE dominates | 2-4 vol pts/yr | NO |
| 24 | SEC companyfacts | Accruals / quality premium, annual rebalance | 2002-2018 DEV | 16 annual cohorts | ~7%/yr | cost small | 3-4%/yr | NO |
| 38 | Liquidations | Cascade reversal | none on server | 0 | n/a | n/a | n/a | NOT TESTABLE (no feed) |
| 37 | On-chain | Flow or exchange-balance signals | none on server | 0 | n/a | n/a | n/a | NOT TESTABLE (no feed) |
| 14 | Hyperliquid funding | Cross-venue funding basis | not assessed (range not read) | n/a | n/a | n/a | n/a | NOT ASSESSED |
| 36 | KIS OHLCV cache | KR intraday patterns | not assessed | n/a | n/a | n/a | n/a | NOT ASSESSED |

Reading: every row with a plausible effect fails. Most miss by a factor of 3 to 10 or more. The closest, depth imbalance, misses by about a factor of 4 even before the cost assumption's uncertainty.

## 3. Candidates

No candidate passes the power screen. Therefore no prereg is written and no job is queued. Output: `docs/research/D5_NONE.md`.

## 4. Caveats

- sigma values and plausible effects are assumed magnitudes, not DEV measurements. A DEV-measured sigma changes MDE by the ratio of measured to assumed sigma (square-root scaling with N_eff). No plausible DEV-measured sigma reverses these verdicts by a factor of 4 or more.
- NEVER means no registry row names the dataset. Code may have touched it.
- No dataset was decoded; this is a metadata and registry read only.
