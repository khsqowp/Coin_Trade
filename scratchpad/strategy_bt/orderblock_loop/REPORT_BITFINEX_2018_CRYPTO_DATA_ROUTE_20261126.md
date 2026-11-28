# Bitfinex 2018 crypto data route screen

Checked: 2026-11-26
Scope: Official exchange API/product documentation, public market-data license pages and launch announcements. No API request, account creation, key generation, download, price-row read, backtest, or ledger access.

## Finding

Bitfinex has a plausible no-key historical **spot-candle** route, but it is not yet cleared for this research. Its derivatives venue launched in September 2019, so Bitfinex derivatives cannot supply a 2018 perpetual-contract test. Spot history could only be considered under a separately preregistered spot-market hypothesis after public-API terms and fixed-cohort coverage are proven.

## Official product and access evidence

- The public candle API documents OHLCV for a specified trading pair, `start`/`end` millisecond filters, up to 10,000 rows per response and a 30-request-per-minute limit. Intervals include 1h. Documentation states public API endpoints do not require a Bitfinex account. This proves the interface exists, not that each needed historical pair has complete candles.
- The current API requirements page explicitly says any API use must comply with the API Terms of Service. The public endpoint being account-free does not waive those terms. The linked API terms page rendered its legal navigation but not the operative terms in the inspected web view; therefore public REST data-use rights for local backtests remain unverified.
- Bitfinex’s Legal & Privacy index separately lists “Market Data Terms” as well as “API Terms of Service.” The linked market-data terms page also rendered only legal navigation in the inspected web view. Whether this separate policy governs public API historical candles, and what local retention/internal research it permits, remains unverified; absence of visible text is not evidence of permission.
- Bitfinex Terminal is a distinct product with its own express license: subscribing binds the user to a perpetual, non-transferable internal-purpose license, and the Basic candle/trading feed is listed free. The terms prohibit redistribution, disclaim completeness, and exclude U.S. Persons and people in specified jurisdictions. The user’s eligibility is unknown, so do not accept the terms or subscribe on the user’s behalf. These Terminal terms have not been shown to govern public REST retrieval.
- Bitfinex's official 2019 retrospective says derivatives trading launched in September 2019. The platform therefore cannot provide Bitfinex perpetual trades for any part of 2018. Historical margin-funding candles, if available, would not be equivalent to a perpetual-contract funding series.

## Gate assessment

1. **2018 perpetual gate: fail.** The Bitfinex derivatives venue did not exist until September 2019.
2. **Spot data route: conditional/unverified.** No official source inspected here proves full 2018 and 2022 1h coverage for the frozen 30-asset cohort, including listing identity and delisted assets.
3. **Rights: unresolved for public REST; conditional for Terminal.** API documentation makes API Terms compliance mandatory. A separate Market Data Terms page exists, but neither page exposed operative text in the reviewed web view. Terminal has a separate express internal-use license, but it carries eligibility restrictions and requires acceptance; user eligibility is unknown. Do not call the REST endpoint, accept Terminal terms, or store either response until the applicable route is cleared.
4. **Research status: no change.** No candles were requested or downloaded. No preregistration or venue was changed. Crypto OB remains 0/2 candidates.

## Next admissible step

Continue official-document review for the API Terms and Market Data Terms operative text and the exact Terminal card/cohort mapping. Any metadata-only symbol screen must be preregistered and must preserve CMC identities (no replacing dead assets or treating BitConnect as BCH). If a free route is eligible and permitted, preregister a separate spot-only 2018/2022 coverage probe before any endpoint or P2P feed request. Keep it separate from perpetual/funding experiments. Stop if the exact frozen cohort or full-window continuity cannot be proven.

## Official sources

- [Bitfinex public candles endpoint](https://docs.bitfinex.com/reference/rest-public-candles)
- [Bitfinex API public/authenticated access and rate limits](https://docs.bitfinex.com/docs/requirements-and-limitations)
- [Bitfinex API Terms of Service](https://www.bitfinex.com/legal/general/api-terms/)
- [Bitfinex Market Data Terms](https://www.bitfinex.com/legal/general/market-data/)
- [Bitfinex Terminal terms and Basic feed fee schedule](https://github.com/bitfinexcom/bitfinex-terminal/blob/master/terms-of-use/README.md)
- [Bitfinex derivatives launch announcement](https://blog.bitfinex.com/announcements/ahead-of-ethereum-merge-ifinex-financial-technologies-limited-offers-new-chain-split-tokens-csts/)
