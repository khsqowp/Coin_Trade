# V7 result: stablecoin supply and exchange-flow signals for BTC exposure (2026-12-23)

REJECT. Historical test fails conditions 1, 2 and 4 at every lag, so no forward snapshot job is proposed.

| 2018-03-05..2026-11-30, 20 bp | Final value | Maximum drawdown | Calmar |
|---|---|---|---|
| BTC hold | 5.55x | -77% | 0.28 |
| F4 four price signals | 14.22x | -50% | 0.71 |
| V7, lag 3 | 4.44x | -66% | 0.28 |
| 200-day rule at V7's average exposure | 7.54x | -66% | 0.39 |

Lag 7: 4.62x; lag 14: 3.17x. Placebo share below the real series at lag 3: circular shift 60 percent, block 74 percent (needs 95). The flow data, even with their hindsight advantage from revisions, added nothing over holding BTC or over a plain price rule. Numbers: trading_data/cache/v7_20261223/v7_results.json.

## Independent audit (2026-12-23)

Reproduced. REJECT stands on the drawdown condition in the 2021-04, 2021-11 and 2025-10 episodes. The DefiLlama supply values from 2017-11 to 2018-01 are broken (about 110 thousand dollars, one-day jumps of 273 times), so the 2018 readings of the supply signal are unreliable and this is not evidence that stablecoin supply carries no information. The preregistered revision-sensitivity rejection (lag 3 against lag 14 Calmar gap 25 percent) also applies and was left out of the code. F4 is 14.22x here against 13.5x in XS6 because this runner starts flat for the first two days.
