# V20 result: 14-day cross-sectional momentum on 30 US industries, 1926-07..2018-10-26

Verdict: FAIL. Runner `scratchpad/strategy_bt/harness/V20_ind_rot.py`, output `trading_data/cache/v20_20261224/result.json`.

| One-way cost | Total over the span |
|---|---|
| 0bp | +6139% |
| 10bp | -99.8% |
| 20bp | -100.0% |

- Periods positive at 10bp: 1 of 3 (1954-86 only).
- Lag-shift null p = 0.011: a gross signal exists, but it is smaller than the trading cost of a three-day rebalance.
- What follows: for this signal family turnover, not direction, is the binding limit. Industry portfolios are not tradable instruments, so cost is an assumption.
