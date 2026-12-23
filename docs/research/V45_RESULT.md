# V45 result: Binance USD-M metrics cross-section (TRAIN only, signal days 2021-12-08..2023-10-31)

Verdict: REJECT for all 12 pre-registered configs. 0 of 12 pass. Preregistration: `docs/research/V45_PREREG_oi.md`. Runner: `scratchpad/strategy_bt/harness/V45_oi.py`. Output: `trading_data/cache/v45_train/results.json`.

## Data
- Metrics files: 33,374 ok, 152 HTTP 404 (not published for that symbol-day), 0 HTTP 403 or 429. Manifest: `trading_data/external/crypto/binance_um_metrics_train/MANIFEST.csv` (437 MB).
- QA: 52 files unusable (fewer than 200 valid five-minute rows after the section 3 rules); 11,802 rows dropped as off-grid or duplicate.
- Top-trader signal (S3) had at least 2K valid names on only 399 of 693 signal days, so its active days are fewer.

## Results (mean net daily return, bp; H1 / H2; L = fill lag; c = one-way cost)
Cells: L1 = next open, L2 = one day later. Positive is required in both halves for every cell.

| config | L1 c10 | L1 c20 | L2 c10 | L2 c20 | full t (L1 c20) |
|---|---|---|---|---|---|
| oi7_pos_K5 | -22.7 / -13.3 | -42.7 / -33.3 | -34.5 / -17.7 | -54.5 / -37.7 | -5.83 |
| oi7_pos_K9 | -29.8 / -13.6 | -49.8 / -33.6 | -29.0 / -14.8 | -49.0 / -34.8 | -9.21 |
| oi7_neg_K5 | -17.3 / -26.7 | -37.3 / -46.7 | -5.5 / -22.3 | -25.5 / -42.3 | -6.66 |
| oi7_neg_K9 | -10.2 / -26.4 | -30.2 / -46.4 | -11.0 / -25.2 | -31.0 / -45.2 | -8.96 |
| oivol_pos_K5 | -4.5 / -20.8 | -24.5 / -40.8 | 2.6 / -21.9 | -17.4 / -41.9 | -4.75 |
| oivol_pos_K9 | -7.0 / -20.5 | -27.0 / -40.5 | -5.7 / -24.0 | -25.7 / -44.0 | -6.63 |
| oivol_neg_K5 | -35.5 / -19.2 | -55.5 / -39.2 | -42.6 / -18.1 | -62.6 / -38.1 | -6.50 |
| oivol_neg_K9 | -33.0 / -19.5 | -53.0 / -39.5 | -34.3 / -16.0 | -54.3 / -36.0 | -8.66 |
| tls_pos_K5 | -6.8 / -25.5 | -12.0 / -41.8 | -3.2 / -21.0 | -8.3 / -37.3 | -8.82 |
| tls_pos_K9 | -8.1 / -20.6 | -13.3 / -36.9 | -7.0 / -15.7 | -12.2 / -32.0 | -9.95 |
| tls_neg_K5 | -3.5 / -7.0 | -8.7 / -23.3 | -7.2 / -11.5 | -12.4 / -27.8 | -5.32 |
| tls_neg_K9 | -2.3 / -11.9 | -7.5 / -28.1 | -3.3 / -16.8 | -8.5 / -33.0 | -7.36 |

Bonferroni threshold (12 configs, one-sided): t >= 2.638. No config is positive in any half at any cost or fill. P1 fails for all 12, so P2 to P4 are not reached as passes.

## Reading
- Every cell is negative, including at 10bp with the next-open fill. The daily-rebalanced one-day hold pays 2 x c per day (entry plus exit), so the cost alone is 20bp or 40bp per day. The configs are negative before most of that cost is considered, which is a sign that these signals carry no long-short edge in this span.
- Sign flips (momentum versus contrarian) do not rescue any config: both signs are negative in both halves.
- Not a result: a first run used cost in the wrong unit (bp as a raw fraction, which charged 40 per day). Its output was invalid and was overwritten by the corrected run. The corrected run is the only one reported. The design was not changed.

## Not done
- No registry write, no commit. Result stays in TRAIN; no further tests on this data.

## Addendum: netted turnover rerun (2026-12-24)

Trigger: the coordinator noted that the oi7 and oivol configs lost a full 2 x c per day, which means turnover 2.0 per day. That charge assumed every position is closed and reopened each day, with no netting. Other studies in this repo charge |w_new - w_prev| on netted books. The prereg text (section 4) specified the unnetted 2 x c, so this is a convention question, not a signal change.

- Corrected runner: `scratchpad/strategy_bt/harness/V45_oi_netted.py`. Output: `trading_data/cache/v45_train_netted/results.json`. The original `trading_data/cache/v45_train/` is kept unchanged.
- Changed only the cost: cost = c x sum|w_new - w_prev| per day, with weights on the fixed symbol grid. Signals, universe, K, fills, funding and halves are unchanged. No configs were added.
- Mean daily turnover (L1): OI 7d and OI/volume configs 0.63 to 0.79; top-trader ratio configs 0.19 to 0.22. The unnetted run charged 2.0 per active day.

Corrected L1 cells, mean net daily return in bp (H1 / H2):

| config | turnover | gross price H1 / H2 | c10 H1 / H2 | c20 H1 / H2 |
|---|---|---|---|---|
| oi7_pos_K5 | 0.79 | -3.6 / 2.2 | -11.0 / -0.9 | -19.4 / -8.4 |
| oi7_pos_K9 | 0.69 | -10.4 / 3.5 | -17.2 / -0.1 | -24.6 / -6.7 |
| oi7_neg_K5 | 0.79 | 3.6 / -2.2 | -5.6 / -14.2 | -13.9 / -21.7 |
| oi7_neg_K9 | 0.69 | 10.4 / -3.5 | 2.4 / -12.9 | -5.0 / -19.4 |
| oivol_pos_K5 | 0.75 | 15.7 / 5.5 | 8.2 / -8.4 | 0.9 / -16.0 |
| oivol_pos_K9 | 0.63 | 13.3 / 3.6 | 7.0 / -6.9 | 1.0 / -13.4 |
| oivol_neg_K5 | 0.75 | -15.7 / -5.5 | -22.8 / -6.8 | -30.1 / -14.4 |
| oivol_neg_K9 | 0.63 | -13.3 / -3.6 | -19.1 / -6.0 | -25.1 / -12.5 |
| tls_pos_K5 | 0.22 | -1.6 / -6.3 | -3.2 / -12.0 | -4.7 / -14.7 |
| tls_pos_K9 | 0.19 | -2.9 / -1.1 | -4.2 / -6.7 | -5.5 / -9.0 |
| tls_neg_K5 | 0.22 | 1.6 / 6.3 | 0.1 / 6.6 | -1.4 / 3.9 |
| tls_neg_K9 | 0.19 | 2.9 / 1.1 | 1.6 / 2.1 | 0.3 / -0.2 |

Gross price return is before funding and cost. Full fill-lag L2 cells are in the results.json file.

Verdict: REJECT. 0 of 12 configs pass under netted turnover. Sign flips do not rescue any config. The best cell is tls_neg_K9 (gross +2.9 and +1.1 bp, about 0.3 bp net at 20bp in H1), which is too small to clear the rule. Under the pre-registered unnetted convention the verdict was also REJECT (0 of 12), so the verdict does not depend on the convention.
