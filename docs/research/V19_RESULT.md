# V19 result: 14/3/8 signal on Binance spot 2018-02..2019-12

Verdict: does not hold. Runner `scratchpad/strategy_bt/harness/V19_spot.py`, output `trading_data/cache/v19_20261224/result.json`.

| Run | Total | CAGR | MDD | Sharpe |
|---|---|---|---|---|
| 10bp, borrow 10% | -7.2% | -3.8% | -21.3% | -0.14 |
| 20bp, borrow 30% | -19.0% | -10.4% | -28.7% | -0.55 |
| one-day delay | -12.8% | -6.9% | -23.0% | -0.34 |

- Lag-shift null p = 0.89 (1,000 shifts).
- Weak test: at least 24 coins qualify only from 2019-04-18, so a position was held on 254 of 699 days. Shorting spot coins was mostly impossible then, so this says nothing about tradability.
- Not checked: no separate earlier run of this long-short rule on the window was searched for beyond the registry.
