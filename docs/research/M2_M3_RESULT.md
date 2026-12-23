# M2 and M3 results (2026-12-23)

Both REJECT. Data after 2023-10-31 was not opened. G pass 0, PROVISIONAL. OOS 2019-01-01 to 2023-10-31, net of 20 bp per side, against BTC buy and hold at 9.3x, CAGR 58.7 percent, maximum drawdown -77.0 percent.

| | M1 daily | M2 4-hour | M3 BTC core + M2 switch |
|---|---|---|---|
| Final value | 28.3x | 94.3x | 94.5x |
| CAGR | 99.6% | 156.1% | 156.2% |
| Maximum drawdown | -69.3% | -67.4% | -64.2% |
| p, growth above BTC | 0.268 | 0.142 | 0.085 |
| Total log excess | +1.11 | +2.31 | +2.31 |
| Same without the best year (2021) | -1.42 | -0.89 | -0.18 |
| 2019, 2020, 2021 | +52, +128, +1889 | -5, +257, +3876 | +54, +317, +1840 |
| 2022, 2023 to October | -54, -11 | -37, +11 | -52, +60 |
| BTC in those years | +94, +302, +60, -64, +109 | +94, +304, +61, -65, +110 | same |
| Criteria passed | 2 of 6 | 4 of 6 | 3 of 6 |

M2 (50,688 configurations, instance i-0c3653e07931ef5db). Validity gate PASS: false-pass 0.00, recovery 0.00, 0.88 and 1.00 at 0.5, 1 and 2 percent a day of planted drift. Passes 2022, drawdown, stress and the selection null (p 0.0033, the smallest value 300 draws allow). Fails growth (p 0.142 against 0.01) and drop-best-year. Total log excess by execution lag: 0h +1.57, 1h +2.31, 2h +2.37, 4h +2.51, 12h +1.59, 24h +0.95. By cost: 0 bp +4.92, 10 bp +3.10, 20 bp +2.31, 40 bp +0.92. The idea that the value sits in the first hours is not supported: a four-hour lag is no worse than one hour. The signal fades over about a day.

M3 (16 variants averaged, no selection). Fails growth (p 0.085), 2022 (12 points better, 15 required) and drop-best-year. All 16 variants beat BTC over the window. The first run was void because of a NaN switch signal; see the prereg.

What stands and what does not. Coin selection by momentum beats random selection among the same coins, in both the daily and the 4-hour version. The profit over BTC comes from one alt season. The window holds only one, so no further variant tested on it can settle the question, and M2 and M3 were already designed after seeing it. New evidence has to come from data after 2023-10-31 or from forward trading.

Not modelled: order-book depth. At three coins per configuration, capacity in 2019 and 2020 is small. Tax is ignored.
