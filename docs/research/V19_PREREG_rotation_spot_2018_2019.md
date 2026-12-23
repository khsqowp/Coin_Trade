# V19 prereg: 14/3/8 signal on Binance spot 2018-02..2019-12 (2026-12-24, before it was run)

A backward test of the signal only, on data from before USDT-M perpetuals. Shorting these coins was not generally possible then, so this says nothing about tradability.

- Rule: 14-day return rank, long 8 short 8, every 3 days, drifting weights, next-open fill, three offsets a third each. 10bp one way, plus an assumed 10% a year borrow on the short notional (20bp and 30% borrow reported).
- Universe: point-in-time top 45 Binance USDT spot pairs by 30-day median quote volume, delisted included, stablecoins, fiat and leveraged tokens excluded, at least 30 daily bars. If fewer than 24 coins qualify on a day, no position.
- Window 2018-02-01..2019-12-31, once. Signal holds only if net total > 0 at 10bp and with a one-day delay, and p < 0.05 from 1,000 non-wrapping lag shifts.
- If an earlier study ran this long-short rule on this window, say so and label it IN_SAMPLE.
