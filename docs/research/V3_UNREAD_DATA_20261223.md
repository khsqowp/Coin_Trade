# V3 unread data survey (DESCRIPTIVE, PROVISIONAL)

Date: 2026-12-23. Server repo `/home/noroot/CODE/Coin_Trade`. Scope: free, no-key public sources not yet used for a trading mechanism.
Method: read `D5_DATA_INVENTORY.md` and `CLOSED_DIRECTIONS.md`; listed `trading_data/external` names and sizes; one to three small test requests per source from the server with the generic User-Agent `research-probe/1.0`. No bulk download, no returns computed, no price reaction examined, no AWS, no paid service, no commit. The "independent events" figures are rough estimates from date ranges, not measured.

## 0. Server inventory check (names and sizes, from `trading_data/external`)

| Top dir | Size | Note |
|---|---|---|
| `crypto` | 31G | includes `binance` 18G, `kraken` 8.9G, `binance_delisted` 1.6G, `wonyotti_bitmex` 683M, `z6_um_intraday` 87M, `misc` 46M |
| `equities` | 1001M | `us`, `kr`, `cot`, `vix`, `macro`, `sec`, `factors` |
| `disclosures` | 668M | congressional PTR, never used |
| `french` | 32M | |
| `binance_vision_2017_2019` | 52M | |
| `kr_pit` | 3.5M | |
| `us_etf_z54`, `us_sector_etf_z70` | 248K, 640K | |

Observed in this pass:
- `crypto/binance/um_metrics`: 35 symbol dirs. BTCUSDT monthly files 2020-09..2026-11 (75 files); ETHUSDT and SOLUSDT 2021-12..2026-11 (60 each). D5 lists the range as 2023-05, which does not match these file names. Flag for D5 owner.
- No `cm` (coin-margined) directory exists under `crypto/binance`. No Upbit, Coinbase, DefiLlama, Deribit, Coin Metrics or ETF-flow data was found under `trading_data/external`.
- `equities/cot/com_fin_txt_{2024,2026}__FinComYY.txt.zst` contain CME Bitcoin (code 133741) rows (318 and 414 "BITCOIN" matches). The TFF (financial futures) files already hold BTC positioning. `com_disagg` has 0 BTC rows.
- A cache inventory CSV (`docs/research/inventory/market_artifacts_20261120T*.csv`) lists `Ochestration/trading/.rs_cache/online/misc/dvol_BTC.json`, `dvol_ETH.json` and `defillama/protocols.json`. The path `/home/noroot/CODE/Ochestration/trading/.rs_cache/online/defillama/` does not exist on the server now, so treat those caches as absent until found.

## 1. Source survey

Abbreviations: "DEV" as in D5. "Present" = on the server under `trading_data/external` as of this pass.

### 1a. Coin Metrics community API (on-chain flows, activity)
- URL pattern: `https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc&metrics=FlowInExNtv,AdrActCnt&frequency=1d&start_time=YYYY-MM-DD&end_time=YYYY-MM-DD&page_size=N`
- Test: 200 OK. BTC `FlowInExNtv` (exchange inflow, native units) and `AdrActCnt` returned for 2019-01-01 and 2019-01-02. Catalog endpoint `/v4/catalog/assets` and `/v4/catalog/metrics` also return 200. Catalog for metric-level frequency and min_time: `/v4/catalog/metrics` (large response, not parsed fully); `PriceUSD` and `CapMrktCurUSD` 1d for BTC returned 2019-01-02..03.
- History start: at least 2019-01-01 for BTC on-chain flows (verified). Earlier not tested. Per-metric depth varies; the catalog lists `min_time` per metric/frequency, check it before fixing a window.
- Granularity: 1d (verified). 1s and 1m exist for some price metrics per catalog.
- Survivorship / revision: each row carries `FlowInExNtv-status` ("flash" for recent rows, with `-status-time`). Flash values are revised later, so point-in-time use needs the status and fetch time recorded. Asset universe is the community list; delisted assets are not a concern for BTC.
- Mechanism: exchange-inflow shock (supply to exchanges) and activity as a flow signal. D5 row 37 (on-chain) is ABSENT on the server and marked NOT TESTABLE. This directly fills that gap.
- Effective sample: about 2,550 daily rows per asset since 2019. Independent events are fewer, since flows are autocorrelated; rough guess 150-300 non-overlapping weeks for BTC, label as estimate.
- Terms: community tier. Check the license and rate limit before any repeated pull; this pass made 6 requests.
- Present: no.

### 1b. Upbit KRW candles (Korea premium, KRW listings)
- URL pattern: `https://api.upbit.com/v1/candles/days?market=KRW-BTC&count=200&to=YYYY-MM-DDT00:00:00Z` (also `/candles/minutes/{unit}`); market list `https://api.upbit.com/v1/market/all?is_details=false`.
- Test: 200 OK. Daily candles returned for 2026-12-22 and for 2019-05-30 (using `to`). Minute candle (60 min) returned 200.
- History start: at least 2019-05-30 for KRW-BTC (verified). Earlier not tested. Max 200 candles per call, so paging by `to` is needed.
- Granularity: day, minute (1/3/5/10/15/30/60/240 min), per the Upbit candle API (minute 60 verified).
- Survivorship / revision: `market/all` lists current markets only, so delisted KRW markets are absent; listing dates must come from first candle. Candles are not restated, to my knowledge (not verified).
- Mechanism: Korea premium = KRW price vs. USD price (Binance USDT or Coinbase USD) times FX. Retail capital-control flow proxy; a different mechanism from the closed perp/OI/funding families.
- Needs FX: USD/KRW daily. `equities/macro/fred_series.parquet` is present; a KRW series was not confirmed (the grep matched the filename only). Check for DEXKOUS in that file before use.
- Effective sample: about 2,400 days (2019-05 to 2026-12) per coin; the premium is persistent, so N_eff in independent 2-4 week blocks is probably 80-150 (estimate).
- Present: no.

### 1c. DefiLlama (stablecoin supply, protocol TVL, protocol fees)
- URL patterns (free, 200 OK):
  - `https://stablecoins.llama.fi/stablecoincharts/all` (total stablecoin supply, daily)
  - `https://api.llama.fi/protocols` (current protocol list with TVL)
  - `https://api.llama.fi/protocol/{slug}` (e.g. `aave`: TVL history)
  - `https://api.llama.fi/v2/chains`
  - `https://api.llama.fi/overview/fees?...` and `https://api.llama.fi/summary/fees/{slug}?dataType=dailyFees` (fees per protocol, 200 OK)
- Paid (refused, not evaded): `https://api.llama.fi/emissions` returns HTTP 402 with a `pro-api.llama.fi` plan at "$300/month" and an `x-api-key` header. Token unlock/emissions data is therefore not free. Not requested.
- History start: stablecoin supply 2017-11-29 to 2026-12-23 (3,312 daily points, verified). Aave TVL 2020-05-20 to 2026-12-23 (2,410 points, verified). Fees per protocol: 200 OK, start not checked.
- Granularity: daily.
- Survivorship / revision: `protocols` is a current list, so dead protocols are missing (survivorship). TVL series are backfilled and restated by DefiLlama; no vintage kept. A point-in-time study needs local snapshots with fetch dates from now on.
- Mechanism: stablecoin supply growth as a liquidity-entry proxy; protocol fees/TVL as fundamental value (fees-to-market-cap). Neither depends on price history, so it is not a price-derived signal.
- Effective sample: stablecoin supply has about 3,300 daily points but a slow trend, so N_eff for return tests is small (order 30-60 independent months, estimate). Cross-section across protocols is larger but survivorship-biased.
- Present: no (the `defillama/protocols.json` cache listed in the inventory CSV does not exist at the stated path).

### 1d. Deribit DVOL (BTC/ETH implied vol index)
- URL pattern: `https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC&start_timestamp=MS&end_timestamp=MS&resolution=86400` (resolution 3600 also works).
- Test: 200 OK. 2021-04-01 and 2021-04-02 daily rows returned. 2024-01-01 hourly rows returned.
- History start: first non-empty day lies between 2021-03-23 and 2021-04-01 in the probes (2021-03-01 to 03-22 returned empty). Not narrowed further.
- Granularity: 1h and 1d (verified).
- Survivorship / revision: no survivorship (index, not constituents). Methodology changes not checked.
- Mechanism: variance risk premium (DVOL vs realized vol). D5 row 8 uses BVOL (2023-06 onward, 4 months in DEV) and was NOT_EVALUABLE on sample size. DVOL extends the same mechanism to about 5 years. It is the same family, so count it as a sample extension, not a new mechanism.
- Effective sample: about 1,700 daily rows; non-overlapping weekly VRP samples about 240 (before overlap discount).
- Present: no (cache file path in the inventory CSV is absent).

### 1e. Binance coin-margined (CM) quarterly delivery futures (basis and term structure)
- URL pattern: `https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?prefix=data/futures/cm/monthly/klines/BTCUSD_251226/1d/` (also `premiumIndexKlines`); files `BTCUSD_YYMMDD-{interval}-{YYYY-MM}.zip`.
- Test: listing 200 OK. Delivery contracts found: `BTCUSD_200925` (2020-08 file) and `BTCUSD_251226` (listing exists). `BTCUSD_PERP` 12h files from 2020-09.
- History start: 2020-08/09 for delivery contracts (listing).
- Granularity: 12h, 1d, and smaller intervals per the listing.
- Survivorship / revision: delivered contracts stay in the archive; delisted symbols sit under `binance_delisted` (1.6G, not CM-specific). Not checked.
- Mechanism: quarterly basis (futures vs. spot, annualized) as leverage demand and term-structure carry. Overlaps with registry row 106 (spot-perp log-basis, USD-M perp), so it is a partial variant on a different contract type.
- Effective sample: about 4 expiries per year, about 25 per coin since 2020. Very small. Treat as a screen, not a test.
- Present: no `cm` directory on the server.

### 1f. CFTC COT, CME Bitcoin (already local)
- URL pattern: `https://publicreporting.cftc.gov/resource/6dca-aqww.json?$where=cftc_contract_market_code='133741'` (legacy FutOnly), `gpe5-46if` (TFF, 200 OK).
- Test: legacy 455 rows for 133741, report dates 2018-04-10 to 2026-12-16 (verified via Socrata min/max). TFF endpoint 200 OK.
- Granularity: weekly, Tuesday as-of date, published Friday (lag about 3 business days).
- Survivorship / revision: CFTC restates rarely; point-in-time use is fine with the Friday release lag.
- Mechanism: leveraged-money positioning in CME BTC.
- Present: YES, in `equities/cot/com_fin_txt_*` (TFF). Whether registry row 303 used BTC rows is unverified, so mark as possibly used.

### 1g. Coinbase Exchange candles (US demand, Coinbase premium)
- URL pattern: `https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400&start=ISO&end=ISO` (max 300 candles per call).
- Test: 200 OK. 2019-01-01..05 daily rows returned.
- History start: at least 2019-01-01 (verified).
- Granularity: 60, 300, 900, 3600, 21600, 86400 s.
- Survivorship / revision: exchange data, no restatement known. Coinbase premium against Binance spot USDT needs the same-day clock alignment.
- Mechanism: US-dollar demand premium. Overlaps with the Korea premium mechanism (1b) in spirit (two retail-flow premiums); Binance spot 1h/1d already present.
- Effective sample: same order as 1b, about 2,500 days.
- Present: no.

### 1h. Deribit, Bybit, OKX open interest (other venues)
- Bybit: `https://api.bybit.com/v5/market/open-interest?category=linear&symbol=BTCUSDT&intervalTime=1d&startTime=MS&endTime=MS&limit=N` returned 200 with 2021-01-01 rows (verified). Mechanism is OI, already used on Binance (registry 157, 160, 161, 275). Low novelty.
- OKX: `/api/v5/rubik/stat/contracts/open-interest-history` returned the latest row only in the test; history depth not tested. Low novelty.
- Binance `fapi/futures/data/openInterestHist` gives about 30 days only; `startTime` returns -1130 (verified). History must come from the vision archive, which is already present.

### 1i. Spot Bitcoin ETF flows (Farside and others)
- Farside `https://farside.co.uk/bitcoin-etf-flow-all-data/`: HTTP 403, Cloudflare challenge page. Refused; not evaded.
- SEC EDGAR `https://data.sec.gov/submissions/CIK{10 digits}.json` returns 200 with a generic User-Agent (verified on one CIK). Use for filings (N-PORT holdings, 13F), not daily flows. SEC asks for a contact in the User-Agent; a contact address must not be sent without approval, so this needs a decision.
- Spot BTC ETFs started January 2024: at most about 36 monthly independent observations. Effective N is too small for a test.
- Present: no.

### 1j. Not tested or inconclusive
- Blockchain.com market price (`api.blockchain.info/charts/market-price?timespan=1days`): 200 OK but `values` empty. Inconclusive; not pursued.
- Binance UM premium index monthly (`um/monthly/premiumIndexKlines/BTCUSDT/1d`): listing 200 OK, but the file dates start 2020-01 and the series is already present (`um_premiumIndexKlines_1m`).

## 2. Summary table

| # | Source | History start (verified) | Granularity | Survivorship / revision | Mechanism | Effective N (estimate) | Present on server |
|---|---|---|---|---|---|---|---|
| 1a | Coin Metrics community flows | 2019-01-01 (BTC) | 1d | flash values, revised later | exchange inflow / on-chain supply shock (fills D5 row 37 gap) | ~150-300 weeks (BTC) | no |
| 1b | Upbit KRW candles + FX | 2019-05-30 (KRW-BTC) | 1d, 1m-240m | current market list only | Korea premium, retail capital flow | ~80-150 blocks | no |
| 1c | DefiLlama stablecoins, TVL, fees | 2017-11-29 (supply), 2020-05-20 (Aave TVL) | 1d | current protocol list; restated TVL | liquidity entry, fees-to-value | ~30-60 months (supply) | no |
| 1d | Deribit DVOL | ~2021-03-23..04-01 | 1h, 1d | no constituent survivorship | VRP (same family as D5 row 8 BVOL) | ~240 weeks | no |
| 1e | Binance CM quarterly basis | 2020-08/09 | 12h, 1d | delivered contracts kept | quarterly basis / term structure (partly overlaps registry 106) | ~25 expiries per coin | no |
| 1f | CFTC COT, CME BTC (TFF, legacy) | 2018-04-10 (legacy) | weekly, Friday release | rare restatement | leveraged positioning | ~100 months | yes (TFF) |
| 1g | Coinbase candles | 2019-01-01 | 1m to 1d | none known | US demand premium | ~2,500 days | no |
| 1h | Bybit / OKX OI | Bybit 2021-01-01 | 1d | n/a | OI (already used on Binance) | low novelty | no |
| 1i | ETF flows | Jan 2024 | daily (where available) | Farside refused (403) | ETF demand | ~36 months | no |

## 3. Ranking (best three for a new, genuinely different mechanism)

1. **Coin Metrics community on-chain flows (1a).** Only unread family that fills a D5 gap (row 37, marked ABSENT). Long daily history from 2019 for BTC. Risks: flash revisions (record `-status` and fetch time), community license terms, and unknown per-metric depth for altcoins.
2. **Upbit KRW premium (1b) with the FRED FX series.** Retail capital-flow mechanism not in any closed family. History from 2019 is enough for a screen. Risks: current-only market list and the need to confirm the KRW FX series. The Coinbase candles (1g) are a cheap second leg for a US-premium control.
3. **DefiLlama stablecoin supply and protocol fees (1c).** Fundamental (non-price) inputs with the longest free history (2017). Risks: no point-in-time vintages, survivorship in the protocol list. Start a local snapshot from today to build point-in-time history. Do not use `emissions` (paid, 402).

Not ranked: DVOL (1d) is the same VRP mechanism as closed D5 row 8, so it is a sample extension. CM basis (1e) has about 25 expiries per coin, too few for a test. COT BTC (1f) is already local.

## 4. Gaps and next steps (no action taken in this pass)
- Check the license for Coin Metrics community and record the rate limit.
- Confirm whether a KRW series exists in `equities/macro/fred_series.parquet` (read column names only).
- Confirm whether registry row 303 used BTC COT rows.
- Resolve the D5 mismatch for `um_metrics` (file names start 2020-09 for BTC, D5 says 2023-05).
- The `.rs_cache` DVOL and DefiLlama caches named in the inventory CSV are absent at the stated path. Locate them or treat them as absent.
- Any point-in-time DefiLlama or Upbit study needs a snapshot policy from today. Any paid source needs user approval.
