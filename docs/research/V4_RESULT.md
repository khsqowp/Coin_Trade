# V4 result: short after delisting and monitoring-tag notices (2026-12-23)

REJECT (E1, E3, E4 fail). 53 notices, 159 coin events, 2021-2026; 193 named coins had no perpetual to short.

7 days, after 15 bp per side, funding and BTC hedge, mean per notice: +0.8 percent (p 0.44, needs below 0.05); median +5.3 percent; 62 percent of notices positive; at 40 bp +0.3; without the five best notices -3.4; placebo share 90.6 percent (needs 95). Worst single coin event -142 percent of position. Other horizons (mean, median): 1 day -1.8, +2.4; 3 days -0.5, +4.1; 14 days +2.1, +7.7. By kind: monitoring tag +1.6, delisting +0.0.

Reading. The typical named coin keeps falling against BTC, but a few squeeze hard enough to erase the average. The notice-level standard deviation was 34 percent, more than twice the assumed 15, so the test could only have seen effects near 13 percent a week. A tighter stop or a filter would be chosen after seeing this and is not tried. Code V4_announce.py, numbers trading_data/cache/v4_20261223/v4_results.json.

## Independent audit (2026-12-23)

Reproduced with a separate implementation (53 notices, 159 events, mean +0.79, p 0.444, placebo 90.6 percent). REJECT stands on E1 and E3. E4 is not usable either way: a stopped position is charged the whole day's unfavourable funding; charging only up to the stop hour (estimated from spot bars) gives mean +1.39 percent and would pass E4, with E1 and E3 still failing. The same rule exists in U1. Title parser misses BADGER and two one-letter tickers and includes a staking notice; fixing it gives 52 notices, mean +0.68, p 0.45, placebo 85.8. The -142 percent event (ALPACA, 2025-04-25) is real: stop at -100 and recorded funding of -2 percent an hour. Audit code: trading_data/cache/v4_20261223/audit/.
