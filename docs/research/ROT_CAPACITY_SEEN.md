# Rotation capacity and execution, SEEN (decides nothing), 2023-11..2026-11

Square-root impact, 0.5 x daily volatility x sqrt(order / same-day quote volume), stated in advance. Base run is the order-level simulator (52.1% CAGR; it includes two gold tokens the F12 prereg excludes, so read the size of the drop, not the level).

| account | CAGR | impact cost a year | median order | orders not executable (minimums) |
|---|---|---|---|---|
| no impact | 52.1% | | | |
| 10k USD | 49.6% | 2.2% | 412 USD | 4.2% |
| 100k USD | 44.9% | 6.3% | 4,116 USD | 0.5% |
| 1m USD | 33.5% | 16.1% | 41,158 USD | 0.05% |

- At 1m USD, 23% of orders exceed 1% of the first hour's volume and 4.8% exceed 5% (1h data missing for 63% of orders).
- Profit is not concentrated in thin names: the lowest-volume third gave 38% of positive PnL with 41% of entries.
- Short funding below -0.1% per 8h: 3.6% of prints, 9% of short episodes.
- Limits: impact uses the fill day's full volume (not known in advance); contract minimums are today's.
