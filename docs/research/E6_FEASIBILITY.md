# E6 feasibility: free public data to extend perp/funding history before 2020

Lane E6, 2026-12-23. DESCRIPTIVE. No strategy, no returns analysis, no pass claims. Server only.
Scope: BTC/ETH perp funding and spot klines for 2016-01..2019-12, plus the power effect on the carry family.
Not read: any file after 2023-10 (closed holdout) or CONFIRM class (2026-12+). Only quality checks on the downloaded range, plus the 2020-01 boundary file for unit sanity.

## 1. Reachability (server, HEAD or GET, max 2 sample URLs per source, sleep 1.1 s)

| Source | Probe | Result | Verdict for 2016-2019 perp funding |
|---|---|---|---|
| BitMEX trade files `public.bitmex.com/data/trade/YYYYMMDD.csv.gz` | 20200101, 20160601 | HTTP 302 to `www.bitmex.com` for both (no file served) | NOT reachable as files |
| BitMEX funding file | no funding-file URL exists in the probed set | not established | open; REST `/api/v1/funding` (public, no auth) not probed, and it is not a file |
| Server `crypto/wonyotti_bitmex/raw` (local, existing) | `aoa-execution-*.csv`, wallet csv | Account execution log (`account=aoa`), not public market data. Rows 2018-03-05..2021-12-31; `Funding` exectype rows exist only for the account's own positions | Not usable as a market funding series. D5 label "public trades" is wrong |
| Binance vision UM funding monthly | `BTCUSDT-fundingRate-2019-09.zip` 404; S3 listing for BTCUSDT and ETHUSDT | Earliest monthly file is 2020-01; latest 2026-11 (83 months each) | NOT reachable pre-2020. The 2019-09 start assumed in the task does not exist here |
| Binance vision UM klines 1h monthly | S3 listing BTCUSDT 1h | Earliest 2020-01 | NOT reachable pre-2020 |
| Binance vision spot klines 1h monthly | `BTCUSDT-1h-2019-12.zip` 200 (43 KB); S3 listing | Earliest 2017-08 | Reachable. Downloaded 2017-08..2019-12 |
| Deribit `public/get_funding_rate_history` | GET BTC-PERPETUAL 2019-01-01..02 returned HTTP 200 with `result: []`; HEAD returns 405 for both probes | JSON API, not a file dump. Empty for the sample window | Reachable, no bulk file. Not usable without an API crawl (see section 5) |
| OKX `static.okx.com/cdn/okex/traderecords/...` | 2 guessed paths (swaprate, trades) for 2020-01-01 | 404 both. No verified path found | Not established. Paths guessed, not confirmed to exist |
| Bybit `public.bybit.com/trading/` | directory listing 200; `trading/BTCUSDT/BTCUSDT2020-01-01.csv.gz` 404 | Listing reachable. USDT perp file for 2020-01-01 not served (BTCUSDT perp not yet live at that date is the likely reason, not verified). Inverse BTCUSD folder not probed | Trade files only, no funding files seen. Not a funding source |

Size per year (spot 1h, BTC+ETH): 2.33 MB for 58 zips plus 58 CHECKSUM files over 2017-08..2019-12, about 0.8 MB per year. Funding files (Binance) would be tiny, but none exist pre-2020.
Fields (Binance kline zip): open_time (ms), open, high, low, close, volume, close_time, quote volume, trade count, taker buy base, taker buy quote, ignore. No header in these files.
License and terms: Binance public data is distributed under Binance's terms. Use here is internal research only, no redistribution. BitMEX and other venue terms were not reviewed in this pass.
Gaps: no pre-2020 perp funding on any reachable free file. BitMEX is the only venue with XBTUSD funding back to 2016, and its file route is not served.

## 2. Downloaded data (only spot 1h, BTC and ETH, 2017-08..2019-12)

- Location: `trading_data/cache/goal_20261223/E6_dl/spot1h/` (server). Manifest: `trading_data/cache/goal_20261223/E6_dl/MANIFEST.sha256` (116 lines, sha256 of manifest `d915c2bc29fe1714ad34120b1dbabfa51a494884bc2290eb352c2d55f257ba06`).
- Fetch script `scripts/research/E6_fetch_spot1h.sh` (sleep 1.1 s, verifies each zip against Binance's published .CHECKSUM). Result: 58/58 OK, 0 mismatch, 0 FAIL.
- No funding file downloaded: none exists pre-2020 on reachable sources.
- Integrity: all 58 zips are byte-identical (sha256) to the server's existing copies in `trading_data/external/binance_vision_2017_2019/hourly/`. The download adds provenance, not new data.

## 3. Quality checks (script `scripts/research/E6_qc_spot1h.py`, output `E6_dl/spot1h/E6_qc.json`)

| Check | BTCUSDT | ETHUSDT |
|---|---|---|
| Months | 29 (2017-08..2019-12) | 29 |
| Rows | 20,708 | 20,708 |
| Naive expected (months x 24 x days) | 21,192 | 21,192 |
| Difference | 484 = 388 (2017-08 starts mid-month, 356 rows, consistent with listing date, not verified against the exchange notice) + 96 missing hours | same |
| Missing-hour gap events (within months) | 14 | 14 |
| Timestamps strictly increasing, no duplicates | yes, all 29 months | yes |
| Timestamp unit | ms (13 digits), all months | ms |
| Median close per month (level sanity only) | 3,588 to 14,700 | 107.7 to 1,072.8 |
| Boundary 2019-12 to 2020-01 | last 2019-12-31 23:00 UTC, first 2020-01-01 00:00 UTC, step 1 h; close 7195.23 then open 7195.24 | not checked (BTC only) |

Reading: the 96 missing hours are real gaps in the source and are not filled. They do not change the verdict. The unit check passes against the 2020-01 boundary file on the server.

## 4. Power effect (descriptive, using stored D2/A4 numbers)

- Rule: MDE = 2.80 * sigma_ann / sqrt(Y), 80% power, two-sided alpha 0.05, Y = years of effectively independent observations (same form as D5 with N_eff = Y).
- Y(2020-01..2023-10) = 3.83; Y(2016-01..2023-10) = 7.83; ratio sqrt(Y_new/Y_old) = 0.70.
- sigma: no return volatility is stored for the carry family. `L1A4_results.json` has ann, stress, mdd, cost, hg, robustness and regime day counts, but no sigma. So the table sweeps sigma. It does not assume one.

| sigma_ann (net carry) | MDE 2020-01..2023-10 | MDE 2016-01..2023-10 | Change |
|---|---|---|---|
| 2% | 2.86 %/yr | 2.00 %/yr | -0.86 pt |
| 5% | 7.15 %/yr | 5.00 %/yr | -2.15 pt |
| 10% | 14.30 %/yr | 10.00 %/yr | -4.30 pt |
| 20% | 28.60 %/yr | 20.01 %/yr | -8.59 pt |

For reference, the A4 G1 hurdle is 8.34 %/yr, and the A4 C1 result was 7.42 %/yr.

Regimes added by 2016-2019, as the data stands:
- 2018 bear: spot 1h price only. No carry is computable without funding, so no carry regime is added.
- 2019 low funding: no funding data reachable. Not added.
- Hypothetical: the power gain (factor 0.70) applies only if pre-2020 perp funding were available. It is NOT available from the free sources checked, so the realized gain today is 0 years.

## 5. Verdict

NO. A pre-registered carry test on 2016-2019 data is not worth building now.
- No reachable free source gives BTC/ETH perp funding before 2020. Binance starts 2020-01, BitMEX files are not served, Deribit is API-only with an empty sample window, OKX is unverified, and Bybit has no funding files seen.
- The spot data that is reachable (2017-08..2019-12) is already on the server, and it carries no funding leg.
- Even under the hypothetical full history, the gain is a 30% MDE reduction, and it does not change the funding-regime question for the 2022-23 floor.

Open route (user decision, not taken): BitMEX XBTUSD funding from 2016-05 is the only candidate. The REST endpoint `/api/v1/funding` is public and needs no auth, but the task rule is public files only, so the endpoint is outside the approved scope. It would need a separate approval. No prereg draft was written, since the verdict is NO.

Corrections to inventory: `crypto/wonyotti_bitmex/raw` is an account execution log, not public trades (D5 row 12). `D5_DATA_INVENTORY.md` should be updated in a separate pass.

Commands and outputs (server):
- Probes: HEAD and GET results in section 1 (run ids not stored).
- `python3 -I scripts/research/E6_qc_spot1h.py` printed `zips {'BTCUSDT': 29, 'ETHUSDT': 29}` and the boundary dict in section 3.
- `sha256sum` manifest over 116 files.

Not checked: OKX and Bybit inverse paths beyond the probes above; BitMEX REST; Deribit full history; the .part file mentioned in D5 (not inspected).

## 6. Addendum: BitMEX REST funding fetch (coordinator request, 2026-12-23)

- Request: `GET https://www.bitmex.com/api/v1/funding?symbol=XBTUSD&count=500&start=N&reverse=false` with startTime 2016-05-01 and endTime 2020-01-01 (exclusive), then the same for ETHUSD. Script `scripts/research/E6_fetch_bitmex_funding.sh`, log `E6_dl/bitmex_funding/fetch.log`.
- Result: HTTP 403 on the first request for XBTUSD and for ETHUSD. Body is a CloudFront HTML page, "ERROR: The request could not be satisfied. Request blocked." Per the stop rule (401/403/429), the fetch stopped. No funding rows were obtained.
- A plain request with `count=1&reverse=true` also returned 403, so the block is not caused by the window parameters. I did not change user-agent, IP path, or retry patterns to get past it, because that would be evading a block.
- Therefore: no BitMEX funding rows, no manifest, no quality checks, no overlap check with the account log. Nothing past 2019-12-31 was read.

Descriptive power update (no data, so no coverage numbers):
- Funding-regime coverage added by 2016-05..2019-12 (2016-17 bull, 2018 bear, 2019 low funding): unknown. It cannot be measured without the series.
- Share of days above break-even: not computable. For reference only, a flat 0.0001 per 8h baseline (3 settlements per day) gives 0.0003 per day, or 10.95% per year gross per unit notional. This is an assumption, not an observed level. The D2 break-even of 0.00004 per day was derived for Binance, not BitMEX.
- Transfer risk: XBTUSD is an inverse, BTC-margined contract with a different margin profile. Its funding is not Binance funding. A BitMEX carry test would be a new venue with its own collateral, liquidation, and cost model.

Verdict update: NOT worth building a pre-registered BitMEX-style carry test on 2016-05..2019-12 yet. The only reachable funding source is blocked, and the regime question cannot be answered without the data. No E6_PREREG_DRAFT.md was written. Revisit only if a funding source is obtained by an approved route (a different access path would need the user's or coordinator's OK).
