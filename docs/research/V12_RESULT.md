# V12 result: perp momentum 14/3/8 on 2020-03..2021-12 (backward out-of-sample)

Verdict FORWARD_CANDIDATE (backward data, weaker than a forward pass).

| | 10bp | 20bp | one-day delay |
|---|---|---|---|
| Total return, mean of three offsets | +158% | +119% | +66% |

Average CAGR 65%, MDD 26%, Sharpe 1.40. BTC hold over the same span: CAGR 151%, MDD 53%.

## Independent audit
- Reproduces. No look-ahead in signal, universe or fill; funding sign correct; no missing price while held.
- The first null was wrong: the circular shift wrapped around and used future signals, so the reported p 0.028 and null mean 645% are invalid. With a non-wrapping lag shift (1,000 draws) the null is mean -3.4%, p95 18.2%, max 57.5% (CAGR), and the observed 65.3% is above all of them: p < 0.001. This corrects a statistic after seeing the result; the verdict is the same under both.
- Weakness: without the best 10 days the total falls from about +150% to +16%. Without the best three coins (THETA, ADA, AXS) +74%.
- Delay by offset: +87%, +97%, +14%.
