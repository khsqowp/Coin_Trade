# V65 audit: V62_DIAG and the F18 TRAIN addendum (adversarial)

Audit only. No new rule, no pass role. TRAIN only: archive months <= 2023-10, filtered by file name before opening (klines and funding), data max 2023-10-31.
Script: `scratchpad/strategy_bt/harness/V65_audit_taker.py`; output `trading_data/cache/v65_audit/results.json`. The script asserts that it reproduces F17 291.0 / 165.8 / 47.1 (full / H1 / H2, 10 bp, funding).

## Bottom line
1. The F17 TRAIN return depends on very few name-weeks. Dropping the 30 best of 3,720 (0.8%) takes the compounded return from 291% to 12%, H1 to -13%, p to 0.34.
2. No single calendar quarter carries it: every drop-one-quarter run stays positive with p < 0.05. The largest is 2020Q4 (291% to 165%), not Jan-Feb 2021.
3. No look-ahead was found in V62's per-trade inputs, and the impact units are right. Two statements in V62 are wrong and its tercile cuts use the full sample (below).
4. The F18 addendum's zero funding understated both rules. With funding, F18 H2 turns from -8.3% to +12.1% and p from 0.053 to 0.017.

## F17 concentration (compounded %, 10 bp next open, funding, V42 rule)
p = one-sided t on 7-day block sums. "Drop name-week" removes its price and funding PnL and leaves its fee. Name-weeks are ranked after the fact, so these are stress figures, not tests.

| case | full | H1 | H2 | block p |
|---|---|---|---|---|
| base | 291.0 | 165.8 | 47.1 | 0.0026 |
| drop top 10 name-weeks | 109.1 | 48.3 | 41.0 | 0.033 |
| drop top 30 | 12.0 | -12.7 | 28.2 | 0.34 |
| drop top 10 and bottom 10 | 232.7 | 84.7 | 80.1 | 0.0009 |
| drop top 30 and bottom 30 | 204.9 | 58.1 | 92.8 | 0.0013 |
| drop 2021-01..02 | 235.5 | 128.0 | 47.1 | 0.0019 |
| drop 2021-01..02 and top 10 | 135.4 | 67.0 | 41.0 | 0.015 |

The symmetric trims show both tails are large: the result is not only lucky winners, but it cannot be had without them. A live book that misses, caps or cannot fill the big winners while still taking the losers gets the "drop top" rows.

Drop one quarter (full % / block p):

| year | Q1 | Q2 | Q3 | Q4 |
|---|---|---|---|---|
| 2020 | 291.0 / 0.0026 (no positions) | 285.4 / 0.0027 | 238.2 / 0.0056 | 164.8 / 0.016 |
| 2021 | 270.9 / 0.0008 | 230.2 / 0.0047 | 243.8 / 0.0041 | 261.5 / 0.0037 |
| 2022 | 264.6 / 0.0033 | 343.3 / 0.0006 | 246.6 / 0.0046 | 232.1 / 0.0058 |
| 2023 | 363.9 / 0.0007 | 234.4 / 0.0059 | 247.3 / 0.0042 | 270.4 / 0.0034 (Oct only) |

H1 / H2 for the half containing the dropped quarter: 2020Q2 162.0, Q3 129.9, Q4 80.0; 2021Q1 152.2, Q2 124.5, Q3 133.7, Q4 145.8 (H1); 2022Q1 37.2, Q2 66.8, Q3 30.4, Q4 25.0; 2023Q1 74.5, Q2 25.8, Q3 30.7, Q4 39.4 (H2). The other half is unchanged.

## V62 findings
- **Wrong (concentration).** "Removing those 10 leaves about 87 pp, roughly 42 in H1 and 17 in H2": 42 + 17 = 59, not 87. Nine of the full-period top 10 are in H1; what remains is H1 45.3 pp and H2 42.1 pp. The 42 / 17 figures are each half's own top 10 removed (20 name-weeks).
- **Wrong (impact).** "10k and 100k lose under 2% of the H1 return": true for 10k only. 100k goes 165.8 to 157.4, about 5% of the return (V62's own table).
- **Full-sample bucketing.** Tercile edges ($78M, $210M) are pooled over 2020-2023, so buckets mix liquidity with calendar time. Ranking inside each decision date instead (additive pp, T1 / T2 / T3): H1 -27.7 / +27.5 / +106.2, H2 +12.2 / +24.4 / +9.8. "Not from the illiquid tail" still holds for the total; H1 T1 is clearly negative, and H2 is not a high-liquidity result.
- **Impact with a growing account.** V62 holds order size at the starting USD value while the book grows to 3.9x. At 1m: fixed size 232.2% (p 0.0063), size growing with the book 213.9% (H1 134.9, H2 33.6, p 0.0084). Both p values are above the 12-configuration Bonferroni line 0.0042 that V42 passed. 8 trades had no sigma or volume and were charged nothing.
- **No look-ahead found** in the 30-day volume and sigma (data through the decision close, fill next open) or the point-in-time universe. Impact units are dimensionless as written. Additive rows reconcile to the daily series.

## Engine assumptions checked (shared by V42, V62, F17)
- Constant weights imply a free daily re-balance. Holding units between weekly fills and charging fees on actual traded notional gives 336.5% (H1 176.3, H2 58.0, p 0.0007). The assumption does not inflate the result.
- The 00:00 funding print on a fill day is given to the new book. Giving it to the old book: 290.1%. Immaterial.
- **Missing funding.** 422 of 25,920 held name-days have no funding record and are booked as zero, almost all ICPUSDT (archive funding starts 2022-09, klines 2021-05), TLMUSDT (2023-03 vs 2021-07) and BNXUSDT (2023-02 vs 2022-04). Illustration only: at 0.1% a day either way on 0.05 weight, about 2 pp additive. The true rates were not fetched.

## F17 and F18 TRAIN with funding (same engine and exit rule as the addendum)
Zero-funding reruns reproduce the addendum figures.

| figure | F18 zero | F18 funding | F17 zero | F17 funding |
|---|---|---|---|---|
| 10 bp next open, H1 / H2 % | 141.2 / -8.3 | 166.8 / 12.1 | 145.8 / 28.4 | 165.8 / 47.1 |
| 20 bp next open, H1 / H2 % | 130.0 / -13.0 | 154.4 / 6.3 | 136.0 / 22.4 | 155.2 / 40.2 |
| 10 bp plus 1 day, H1 / H2 % | 105.3 / -3.2 | 126.5 / 17.3 | 129.1 / 42.1 | 147.1 / 62.0 |
| 10 bp full % | 121.2 | 199.1 | 215.7 | 291.0 |
| block t, p | 1.63, 0.053 | 2.13, 0.017 | 2.44, 0.008 | 2.83, 0.0026 |
| funding, additive pp | 0 | +30.2 | 0 | +21.4 |

Daily net correlation F18 vs F17 with funding: 0.60. F18 stays weaker than F17 in H2 and over the full period. The F18 keep rule and forward window are unaffected.

## Not covered
Selection bias (1 of 12 after several hundred configurations in the project), market or beta exposure, drawdown and margin or liquidation on the short leg, real fills, and any data after 2023-10-31.
