# V12 prereg: perp momentum 14/3/8 on 2020-2021, backward out-of-sample (2026-12-23, before it was run)

The rule was picked on 2022-01..2026-10 (registry 65, 78, 79). 2020-2021 took no part in that choice. It is earlier data, not later data, so a pass is weaker than a forward pass.

- Rule: exactly the registry 78 baseline (14-day return rank, K=8, rebalance every 3 days, equal weight, long-short, 1x) as in the code and docs/research/alpha.md. No parameter change.
- Universe on each day t: Binance USDT-M perpetuals, delisted included, data up to t only: at least 30 daily bars, top 45 by median quote volume of the last 30 days, without stablecoins and index contracts.
- A held coin that stops trading is closed at its last price with costs. Costs 0.10% one way plus actual funding. All three rebalance offsets, averaged.
- Window: 2020-03-01..2021-12-31, run once.
- Criteria: net > 0 at 10bp, at 20bp, and with a one-day delay; one-sided p < 0.05 from 1,000 circular shifts. All must hold for FORWARD_CANDIDATE, else REJECT.
- If an earlier study is found that ran this rule on 2020-2021, the result says so and is labelled IN_SAMPLE.
- Reported, not deciding: MDD, Sharpe, per year, BTC hold, BTC plus half the sleeve.
