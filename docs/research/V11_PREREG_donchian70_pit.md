# V11 prereg: donchian70 hysteresis on a point-in-time universe (2026-12-23, before it was run)

Why: the D1 kill test (V10) returned FORWARD_ONLY using 45 coins chosen because they are alive today. This removes that survivorship bias. Selection bias (1 of 239 combinations, chosen on data through 2026-10) stays, so nothing here can be a PASS.

- Rule, sizing, slots, holding and exits: exactly round 14 as reproduced in D1. No parameter change.
- Universe on each signal day t: Binance USDT-M perpetuals, delisted included, with data up to t only: at least 200 daily bars, ranked by median quote volume of the last 30 days, top 45. Excluded: stablecoins, index contracts (e.g. BTCDOM, DEFI) and non-crypto (stock, commodity, fx) contracts. The excluded list is written to the result file.
- A held coin that stops trading is closed at its last available price with costs.
- Data: the public Binance archive / fapi daily klines, nothing after 2026-11-30. Costs: 0.10% one way plus actual funding.
- Window: 2023-11-01..2026-11-30, run once. 2020-01..2023-10 is reported separately and decides nothing.
- Verdict: REJECT if net CAGR in the window is not above BTC hold, or if at twice the cost it is not above BTC hold. Otherwise FORWARD_CANDIDATE.
- Reported, not deciding: MDD, Sharpe, per-year returns, the same run on the fixed 45 for comparison, one-sided p from 1,000 circular shifts, correlation with BTC, result without the best 3 coins.
