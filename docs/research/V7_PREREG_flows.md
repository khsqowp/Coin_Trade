# V7 preregistration: non-price flow signals for BTC exposure (phase 1, frozen 2026-12-23)

Status: phase 1 = data collection and this preregistration only. No relation between any flow or supply series and BTC price or return has been computed. Only row counts, date ranges, non-empty counts and status labels were checked. Evidence window for any decision starts 2026-12-24 (forward). Historical tests are descriptive until the forward record passes.

Collector: `scratchpad/strategy_bt/harness/V7_flows.py`. Store: `trading_data/external/crypto/flows/` (server only). Manifest: `MANIFEST.sha256` (verified with `sha256sum -c`, 5/5 OK at freeze).

## 1. Data

| Series | Source | Coverage (as fetched 2026-12-23) | Notes |
|---|---|---|---|
| BTC exchange inflow `FlowInExNtv` (native BTC, daily) | Coin Metrics community API v4 | 2011-04-24 .. 2026-11-30, 5,700 days with values | all rows carry `-status = flash` |
| BTC exchange outflow `FlowOutExNtv` | same | same | same |
| BTC active addresses `AdrActCnt` | same | 2010-01-01 .. 2026-11-30 | collected, NOT a primary signal in phase 1 |
| Total stablecoin supply `totalCirculatingUSD` (sum of pegs, daily) | DefiLlama `stablecoins.llama.fi/stablecoincharts/all` | 2017-11-29 .. 2026-11-30, 3,289 days, no zero rows | timestamps are 00:00 UTC |

Cut-off: any row dated 2026-12-01 or later is dropped (done). Price data is not part of phase 1.

Fetch: generic User-Agent `research-probe/1.0`, no key, no paid endpoint, 2 requests per run (one Coin Metrics page, one DefiLlama call), 2 runs, all HTTP 200, each response stored raw with its fetch time (`raw/`, `fetch_log.json`). No refusal occurred. Any 401/402/403 stops collection; no evasion.

## 2. License finding

- Coin Metrics community API: the marketing page (`coinmetrics.io/community-network-data`, "free ... for research, learning") and the legal page (`coinmetrics.io/legals/terms`) were fetched, but the governing community licence text was NOT found in them. Response header shows plan `download`, limit 6000 requests per 20 s (sliding). Status: free access is advertised; use terms are NOT verified. Allowed now: internal research storage. Not allowed until confirmed: redistribution of raw rows, publication of the CSV, commercial use, attribution-free use. Action for the user: confirm the licence text before any sharing.
- DefiLlama terms (`defillama.com/terms`): personal, non-commercial use of the Site. Prohibited: programmatic access other than "our official public API", scraping or harvesting for commercial purposes without written consent, and automated access to the Site. The `stablecoins.llama.fi` endpoint is free and keyless, but I did not confirm it is the "official public API" named in the terms. Allowed now: research storage, one daily-or-less request. Not allowed: commercial use, redistribution, high-frequency polling. The paid `emissions` endpoint (HTTP 402) was not requested.

## 3. Signals (at most two; mechanisms fixed in advance)

S1 Exchange net flow shock. `net_t = FlowInExNtv_t - FlowOutExNtv_t`. `F7_t = sum of net over the last 7 days`. `z_t = (F7_t - mean of F7 over the prior 365 days) / std of F7 over the prior 365 days`.
Mechanism: BTC moved onto exchanges is supply available for sale. A sustained net inflow above its own one-year norm signals selling pressure or de-risking by holders.
Fixed parameters: 7-day sum, 365-day reference, threshold z > 1. Chosen from the mechanism (one week of selling, one year of normal), not from data.
Signal value: `a_t = 0` if z_t > 1, else `a_t = 1`.

S2 Stablecoin liquidity contraction. `g_t = log(Supply_t / Supply_{t-90})`, 90 days.
Mechanism: new stablecoin issuance is fresh dollar liquidity that can enter crypto venues; a shrinking supply means the marginal buyer pool is shrinking.
Fixed parameters: 90-day window (a quarter; 30 days judged too noisy for a slow series). No threshold search.
Signal value: `b_t = 0` if g_t < 0, else `b_t = 1`.

Not primary: `AdrActCnt` (usage, weaker link to the flow mechanism, kept for a possible later preregistration).

## 4. BTC exposure rule

`w_t = (a_t + b_t) / 2` in {0, 0.5, 1}. Long BTC or cash only. No leverage, no short.
Publication lag: every input for decision day t must be dated `<= t - 3` (see section 5). Execution: weight set at the close of day t applies to the return from the close of t+1 to the close of t+2 (same convention as F4).

## 5. Publication lag, revisions and look-ahead

- Coin Metrics flow values are labelled `flash` on every row. Revisions after first publication are not visible in the stored data: I have one vintage (today), and no historical vintages exist. Revisions can therefore make a historical backtest look better than real time (the history was cleaned after the fact, and the cleaned values are what the test uses).
- DefiLlama restates history (backfills, reclassifies pegs). Same problem.
- Conservative treatment: (a) every input is lagged 3 days in the primary test; (b) the whole historical test is repeated at lags 7 and 14 days, and a pass needs the result to hold at lag 7; (c) the forward record is the only decisive evidence: from 2026-12-24 a daily snapshot of both sources is saved with its fetch time (`fetch_utc`), so each day's value is the one actually seen; (d) revision check: for the forward period, each new fetch is compared with the previous snapshot of the same date; if more than 5% of flow values change by more than 10% in a month, the revision is material and that month's data is excluded and the test is marked invalid.
- Limitation: a 3-day lag does not remove revisions that arrive later than 3 days. Lags 7 and 14 are the sensitivity check, not a fix.
- The historical test is descriptive. It cannot pass on its own.

## 6. Costs and benchmarks

- Cost: 20 bp per unit of weight traded (`|w_t - w_{t-1}| * 0.002`), same as F4. Entry into BTC at the start counts once.
- Benchmark 1: BTC hold (spot close, Binance), same cost convention.
- Benchmark 2: F4 gate (`docs/research/F4_PREREG_forward_btc_gate4.md`), the price-trend defensive rule. It is the bar: V7 must add something over F4, not only over BTC.
- Benchmark 3 (matched-exposure price rule): `P_t = 1` if close > 200-day SMA, else `0`. Its off-day weight `f` is set to `(mean(w_flow) - mean(P_on)) / (1 - mean(P_on))`, clipped to [0, 1]. `f` is set from average exposure only, not returns. If clipping binds, report the comparison as inconclusive.

## 7. Pass criteria (all must hold)

Primary metric: Calmar = CAGR / |max drawdown|, net of costs.

Historical test (test window 2013-01-01 .. 2026-11-30, descriptive, lag 3):
1. Calmar(V7) > Calmar(BTC hold) and > Calmar(matched price rule).
2. Circular-shift placebo: shift the composite signal series circularly by a uniformly drawn offset of 30 days to N-30 days, 1,000 shifts, fixed seed. The actual Calmar difference against BTC must exceed the 95th percentile of the shifted differences. A block placebo (60-day blocks, 1,000 permutations) must also be exceeded at the 95th percentile.
3. Lag robustness: conditions 1 and 2 hold at lag 7 days.
4. F4 drawdown condition: in each BTC drawdown episode deeper than 40%, V7 has a max drawdown at least 15 points shallower; V7 final value is at least 75% of BTC final value.
5. Also report V7 against F4 on the same metrics (no pass/fail, descriptive).

Forward test (decisive, evidence from 2026-12-24, review at 2027-12-31 with at least 12 months):
6. Conditions 1 and 4 hold on the forward record, and the forward Calmar difference against F4 is positive.
7. Revision check (section 5d) passed in every month, otherwise the forward test is invalid.

## 8. Rejection conditions

Reject the signal (and V7 as a whole) if any of these holds:
- Condition 1 fails on the historical test at lag 3 or lag 7.
- Condition 2 fails (placebo beats the actual result at 95%).
- Forward test covers 12 months and conditions 6 or 4 fail.
- Revision check fails in any month (forward), or the historical revision bias check shows a Calmar gap above 20% between lag 3 and lag 14 (material revision sensitivity).
- Flow data gap above 5% of days in any year, or any non-flash fetch status change on historical rows that cannot be explained.
- A weight rule other than section 4, or a parameter other than section 3, is used. Any change restarts the preregistration.
- F4 beats V7 on the forward Calmar by any margin.

If all historical conditions pass but the forward test is not yet 12 months: status = provisional, no claim, no trading use.

## 9. Not done in phase 1

No returns, no price-data join, no correlation or regression between any flow series and price, no trading, no AWS, no paid source, no daily snapshot job (the daily forward snapshot needs a job, which requires a separate user decision; no services were started or stopped).

## Amendments 2026-12-23, before any result
A1 Test window starts 2018-03-05, not 2013-01-01: the stablecoin series begins 2017-11-29 (90-day change needs it), and the Binance BTC closes used for F4 and the 200-day rule begin 2017-08-17. Both signals, F4 and the price rule exist on every tested day.
A2 Condition 2 is applied to the composite weight series; the block placebo permutes whole 60-day blocks of that series.
A3 The DefiLlama and Coin Metrics use terms are unconfirmed (section 2): results stay internal.
