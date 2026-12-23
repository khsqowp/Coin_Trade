# V7 result: stablecoin supply and exchange-flow signals for BTC exposure (2026-12-23)

REJECT. Historical test fails conditions 1, 2 and 4 at every lag, so no forward snapshot job is proposed.

| 2018-03-05..2026-11-30, 20 bp | Final value | Maximum drawdown | Calmar |
|---|---|---|---|
| BTC hold | 5.55x | -77% | 0.28 |
| F4 four price signals | 14.22x | -50% | 0.71 |
| V7, lag 3 | 4.44x | -66% | 0.28 |
| 200-day rule at V7's average exposure | 7.54x | -66% | 0.39 |

Lag 7: 4.62x; lag 14: 3.17x. Placebo share below the real series at lag 3: circular shift 60 percent, block 74 percent (needs 95). The flow data, even with their hindsight advantage from revisions, added nothing over holding BTC or over a plain price rule. Numbers: trading_data/cache/v7_20261223/v7_results.json.
