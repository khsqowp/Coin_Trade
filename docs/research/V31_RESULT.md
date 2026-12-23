# V31 result: diagnosis of V24 row 412 (data through 2018-10-26 only)

Prereg: `docs/research/V31_PREREG_reversal_diagnosis.md` (written before computing). Script: `scratchpad/strategy_bt/harness/V31_rev_diag.py`. Output: `trading_data/cache/v31_diag_20261224/summary.json`.

## Verdict
Row 412 should be read as REJECT. The pre-registered flags did not fire, so the mechanical rule returns VALIDATION_REQUIRED. The REJECT call is a judgment on top of that rule: the 103% figure is not a test of short-term reversal, and no candidate explains it.

## Results (n = 24,348 days, 1926-07-01 to 2018-10-26)
- C0 reproduction: LO_net CAGR 103.41% matches V24 (103.41%). Market 9.80%.
- C1 timing: the long-only figure uses no signal. Lag-1 reversal on the Lo-Hi daily spread gives -27.8% CAGR; lag-1 momentum gives +35.2%. The same-day sign bound (248.7%) is mechanical, not a finding. No look-ahead is needed to explain the figure.
- C2 mix-up and alignment: no column equals Lo PRIOR; corr(Lo, Mkt) peaks at lag 0 (0.743 vs 0.053 and 0.072). Median |Lo| is 0.66%, consistent with percent units. 129 prior-file dates are absent from the factor file and are dropped. Flag: not fired.
- C3 bounce: ac1(Lo) = +0.12 (no bounce). VR5 = 1.28. Next-day mean after Lo > +10% is +3.7% (n=95) and after Lo < -10% is +5.4% (n=28). These asymmetries are not in the rule, but they are a second anomaly: after large days the series keeps moving the same way. Not explained here.
- C4 outliers: top-10 days hold 4.8% of the log sum; the top 1% of |r| days hold 20.1%. Setting the 21 days with |r| > 20% to zero leaves CAGR at 98.98%, so only 9.9% of the excess is removed. The largest day, +79.5% on 1932-08-02, sits in the 1930s. Flag: not fired.
- C5 deciles, long-only CAGR: Lo 108.8%, then 31.5, 18.2, 12.7, 11.3, 11.6, 6.5, 3.8, -1.5, Hi -23.2 (market 9.8%). The effect is monotone across deciles and concentrated in the lowest one.
- C6 costs: monthly rebalancing, 1,108 months. At 20 bp one-way and 200% monthly turnover, CAGR is 99.5%. Break-even one-way cost at 100% turnover is 551 bp per month. Costs cannot explain the figure. Flag: not fired.
- C7 value vs equal weighting: NOT TESTABLE. The raw zip holds no equal-weighted or size file.

## Period dependence (from V24 summary, same data, not new loading)
LO_net CAGR is 379% in 1926-1954, 50% in 1954-1986, and 31% in 1986-2018. Max drawdown on Lo is -70%. LS_net (50/50 Lo-Hi, held) is 60.8% full sample, 200% in the first third and 19% in the last.

## Why REJECT
1. The 103% number is a buy-and-hold of the lowest prior-return decile, not a timed reversal. The reversal timing test on the same data is negative (C1).
2. The excess is concentrated in 1926-1954, and it is not removed by outlier trimming (C4) and not explained by alignment, bounce or cost (C2, C3, C6).
3. The mechanism that produces 379% CAGR in the first third is not identified in these files. It stays an unexplained data property, so the figure is not a usable finding.

## Limits
- VW vs EW (C7) and size-controlled deciles cannot be tested with these files. Any reversal claim needs stock-level data with liquidity filters.
- No external data was fetched (no downloads, no AWS). Comparison with published French series was not done.
- The V31 reader stops at the first line after the cutoff; that line is read to detect the stop and is not parsed or kept.
- Registry row 412 is not changed here (no registry write). Recommended status: REJECT, with this file as the reason.
