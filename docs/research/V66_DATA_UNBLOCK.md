# V66: Data unblock options for KR adjusted prices and US survivorship-free daily prices

Scope: documentation research only. No key was requested or used, no account was registered, no data was downloaded, no strategy or benchmark was run. Blocked items are V32 (KR point-in-time momentum), V56 (KR panel check), and the US survivorship-free requirement in OPERATING_MANUAL.md section 1-2 (US PIT / delisted data, which the manual lists as purchase-pending).

Verification date: 2026-12-28. Anything marked UNVERIFIED was not confirmed from a primary page.

## Why the KR data is blocked (from the server audit)
- No corporate-action table on the server (V56, V32). The `change` column is the raw return (V56). 283 suspected unadjusted split drops (V32).
- 63 large listed names missing, 69% of listed cap (V56). 76% of TRAIN-window delistings have no prices (V56).

## (a) KR daily prices adjusted for corporate actions, and corporate-action tables

| Source | Cost | Key / registration | Automated-use terms (verified) | Coverage | Delisted | Verdict |
|---|---|---|---|---|---|---|
| KRX OPEN API (openapi.krx.co.kr) | Not stated on page | Yes. KRX-issued API Service Authentication Key, 1-year validity, free | Art 6.2: non-commercial use only. Art 11.2: may not give KRX data to any third party. Art 11.3: no use after the Data Use Agreement ends. Art 10.3: attribution "KRX statistical information". Art 8.4: max 10,000 requests/key/day. Art 8.5: key deleted after 12 months unused | Services listed: indices, stocks, securities products, bonds, derivatives, general commodities, ESG. Page does NOT list daily OHLCV, adjusted prices or corporate actions by name | UNVERIFIED | Candidate. Confirm the 주식 service list and fields after key issuance |
| KRX Data Marketplace (data.krx.co.kr) | Market-data products under a separate 마켓데이터 상품 구매 및 이용약관 (not read) | Account | Site terms Art 10: prohibits unauthorized collection by automated means. Art 12(2): no copy/distribution without KRX permission. Art 12-2: market data governed by separate purchase terms | Not checked | UNVERIFIED | Do NOT scrape. Automated collection is prohibited (manual rule 11) |
| OpenDART (opendart.fss.or.kr) | Free per the intro page | Yes. Account and API key ("인증키 신청") | Terms page returned 404 when fetched; UNVERIFIED | Disclosure originals, 주요사항보고서 (major matters report, which covers 분할/감자/무상증자 events per the report type; not confirmed on the page), financial statements, shareholding. The intro page does not list the request limit | Not stated | Only source here for corporate-action events (ex-dates and factors are NOT provided as a table; they must be parsed from filings). Good for the action table, not for prices |
| data.go.kr 금융위원회 KRX상장종목정보 (dataset 15094775) | Free | Yes (public data portal key) | Korea Open Government License Type 1 (attribution; share-alike for modified works) | Listing info only: base date, short code, ISIN, market type, name, corp reg no. No price fields. Update: daily after 1 PM next business day | Not stated | Useful as a code-to-ISIN master for joins, not for prices |
| data.go.kr 금융위원회 주식시세정보 (dataset 15094808) | Free (listed on portal; not read) | Yes | Public-data license (not read) | UNVERIFIED | UNVERIFIED | Check fields and history depth in one call if needed |
| pykrx (github.com/sharebook-kr/pykrx) | Free library | Login-required endpoints need KRX member ID/password in env vars (third-party doc) | Library license and KRX terms not verified. Adjusted-price source changed across versions (NAVER in old versions, KRX in newer per a GitHub issue) | Unverified | UNVERIFIED | Not a permitted-source answer by itself: it scrapes KRX/NAVER pages |
| FinanceDataReader (github.com/FinanceData/FinanceDataReader) | Free library | None for most | Docs say price data is adjusted; underlying source (KRX/NAVER/Yahoo) varies | Unverified | UNVERIFIED | Same terms problem as pykrx. Do not use until the source's terms are confirmed |

Conclusion for (a): no verified source gives adjusted daily prices plus a corporate-action table under clear automated-use terms at zero cost. The only verified permitted-channel candidates are the KRX OPEN API (key needed; must confirm the stock price service exists) and OpenDART (key needed; disclosures only).

## (b) US survivorship-free daily stock data at no cost

| Source | Cost | Key / registration | Terms (verified) | Coverage | Delisted | Verdict |
|---|---|---|---|---|---|---|
| SEC EDGAR | Free: "Anyone can access and download this information for free" (sec.gov/os/accessing-edgar-data) | No key. User-Agent with contact required | Max 10 requests/second. No crawlers beyond policy | Filings only, no prices | Filings show delisting events; can build a delisting universe | Free universe source, not a price source |
| Massive (formerly Polygon.io) | Paid plans listed (Stocks Advanced $199/mo, individual use only). Free tier not confirmed on page | API key | "Individual use only" on paid plans. Free tier terms UNVERIFIED | Free tier history depth unverified (third-party: 1 year) | Docs say the ticker endpoint can find inactive symbols (third-party summary, UNVERIFIED on primary page) | Not confirmed free and survivorship-free |
| Nasdaq Data Link, Sharadar SEP | Paid. Price UNVERIFIED (2021 post: $299/yr via old Quandl API; aggregator: $9-39/mo personal). Professional pricing is quote-based | Account; professional use must buy through Nasdaq Data Link | Not read (page returned title only) | Third-party sources: equities survivorship-free back to 1998, includes delisted | Yes (third-party) | Best-known paid candidate. Needs user purchase approval |
| Norgate Data | Paid. Third-party: about $630/yr entry for survivorship-free tier. Official pricing page returned 404 | Software/account | UNVERIFIED | UNVERIFIED | Yes (third-party) | Paid. Needs user approval |
| CRSP, QuantRocket EDI | Paid, institutional | Account | UNVERIFIED | Delisted coverage per vendor listing | Yes | Paid, out of scope for zero cost |
| Stooq, Tiingo free tier, Yahoo | Free | None for Stooq; Tiingo key | Personal-use line per third-party summaries only. Not verified | Not verified | Not verified. Yahoo lacks most delisted names (r-bloggers 2021) | Not survivorship-free, not verified |

Conclusion for (b): no verified free source gives survivorship-free US daily prices. The only free survivorship-bias-relevant input is SEC EDGAR (universe of delistings, no prices). Clean US data requires a paid purchase, which needs the user's approval.

## Recommended single path
1. KR: user obtains a KRX OPEN API key (free, non-commercial, 10,000/day cap) and an OpenDART key. First confirm whether the KRX stock service provides daily OHLCV and any adjustment fields. If it does not, KR adjusted prices remain blocked and V32/V56 stay blocked. OpenDART is then used to build a corporate-action table from 주요사항보고서 filings (split, bonus, rights, capital reduction).
2. US: the user decides whether to buy Sharadar SEP through Nasdaq Data Link (confirm price and terms on its pricing page first). This is the only verified-candidate route to survivorship-free US prices. No purchase is made without explicit approval.
3. Until then: keep V32/V56/V55 blocked. Do not scrape KRX Data Marketplace, pykrx, or FinanceDataReader for KR adjusted data.

## Exact steps for the user (no action taken by the agent)
1. KRX OPEN API: sign up at https://openapi.krx.co.kr (use your own account; the agent sent no identity). Apply for an API key for the stock service. Read the 주식 service list and tell the agent whether a daily price/adjusted price service exists. Key goes in an env var only (for example `KRX_OPENAPI_KEY`), never in code or git.
2. OpenDART: apply for an API key at https://opendart.fss.or.kr (인증키 신청). Put it in env var `DART_API_KEY`.
3. US: open https://data.nasdaq.com/databases/SEP, confirm the current price and the delisted coverage and terms. Reply with "approve SEP <amount>" if you want it bought. Nothing is bought until then.
4. Reply with the one-line decision for each of 1-3.

## Not checked
- KRX OPEN API service-by-service list (page is a category menu only).
- Whether any KR source supplies delisted-name prices.
- OpenDART 이용약관 (404 on fetch) and request limits.
- Massive, Tiingo, Stooq free-tier terms and delisted coverage.
- Norgate and Sharadar current prices and terms (primary pages not retrieved).
