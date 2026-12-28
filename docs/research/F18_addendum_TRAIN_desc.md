# F18 addendum: TRAIN descriptive run (one run, no pass role)

Prereg: `F18_PREREG_forward_taker_top20.md` (committed 4cafc24 before this run). Tool: `paper_f17.py --rule F18 --train-desc`
(scorer engine, `prereg` exit rule, F18 = top 20 and K = 5 via in-process scorer globals; F17 = same run with top 45 and K = 10 for reference).
Span: archive <= 2023-10, FULL = 2020-03-01..2023-10-30, halves H1 and H2 as in V42. Run once. Not tuned. No other universe or K tried.

**Caveat, funding:** this run used zero funding (the scorer's selfcheck path with funding set to 0), for both F18 and F17.
So the figures are gross of funding, same for both, and differ from V42's stored numbers. Keep this in mind when reading them.

| figure (net of 10 or 20 bp fees, no funding) | F18 (top 20, K 5) | F17 same run (top 45, K 10) |
|---|---|---|
| 10 bp, next open, H1 total return | +141.2% | +145.8% |
| 10 bp, next open, H2 total return | -8.3% | +28.4% |
| 20 bp, next open, H1 | +130.0% | +136.0% |
| 20 bp, next open, H2 | -13.0% | +22.4% |
| 10 bp, plus 1 day, H1 / H2 | +105.3% / -3.2% | +129.1% / +42.1% |
| block t, p (7-day blocks, 10 bp, FULL, n = 192) | 1.63, p = 0.053 | 2.44, p = 0.008 |
| gross full, avg turnover per rebalance | +144.7%, 0.54 | +245.1%, 0.48 |

Correlation of daily net returns, 10 bp next open, FULL: 0.60 (F18 vs F17 same run).

Descriptive reading only. On TRAIN, F18 is weaker than F17 in H2 and its block test misses 0.05. It has no pass role.
The keep rule is unchanged and applies to the forward window from the 2027-01-03 rebalance.
