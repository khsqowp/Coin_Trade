# Z64 pre-registration · 2026-12-15 (backward transfer of the Z43 family)

Written and committed before any Z64 metric is computed. Hash is recorded in the commit message and in the report.

## 1. Question and interpretation
Does the Z43 ML family, fitted once on TRAIN (2020-11-02..2023-10-31) with frozen hyperparameters and not refitted, rank coins well enough to beat three benchmarks on two earlier windows:
- B: 2020-01-02..2020-10-31 (DATA1 presample)
- A: 2017-08-17..2019-12-31 (Binance spot 1d panel, `trading_data/external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz`)

This is a backward regime-transfer test. Training on later data and testing on earlier data is not a causal forecast. No A or B label is used in fitting, feature standardisation, hyperparameter choice or thresholds.

## 2. Feature restriction (spot-computable subset)
A has no funding (`view_funding` is all NaN) and only quote volume (no base volume). The same 31 features are therefore used on TRAIN, B and A.
- Kept (31): log close diffs 1/3/7/14/28d; log quote-volume diffs 1/3/7/14/28d; daily log-return std 3/7/14/28d; BTC close diffs 1/3/7/14/28d and BTC return std 7/28d; cross-sectional percentile ranks of close diffs (5) and quote-volume diffs (5) over eligible names.
- Dropped from Z43's 49 (18): base-volume diffs (5), all funding features (13).
- Quote volume is `qvol_eff` on TRAIN/B and `quote_volume` on A. Same Binance field assumed, not verified across sources.

## 3. Model (frozen, no re-tuning, no walk-forward)
- Hyperparameters are the final Z43 values (REPORT_Z43, last TRAIN fit 2023-10-22): Ridge L2 = 100; depth-1 squared-error boosting, 24 stages, learning rate .15, 20/40/60/80% threshold quantiles, minimum leaf 25.
- Targets are Z43's two next-open-to-open percentile ranks (1d and 7d).
- Standardisation and fit use TRAIN only: all labelled TRAIN days whose 7-day label ends at least 5 days before TRAIN end, the same purge rule as Z43.
- Z43's monthly hyperparameter selection is not repeated. The Z43 TRAIN family is not re-evaluated.
- Predictions for day t use features at close t only, trade the next open, and are applied unchanged to B and A.

## 4. Family K = 16 (same cells as Z43 FAMILY)
2 models × 2 horizons (1d daily rebalance, 7d every 7 days) × 2 rules (long-only top 20%; long-short top 20% / bottom 20% at 50% each) × 2 one-way costs (6bp, 12bp). Headline cost 6bp. Fewer than 10 eligible names or a constant score means cash. Ties are broken by symbol order (as Z43).

## 5. Windows and benchmarks
- Each window starts at its first day with at least 10 ready names and is liquidated at its last close (Z43 `window()`).
- Benchmarks on the same window, start, cost and fill rule:
  - BTC spot buy-and-hold;
  - BTC/cash 50/50, rebalanced weekly;
  - equal-weight of eligible spot names, rebalanced daily. This differs from Z43's weekly EW, per the Z64 spec. Futures EW is not available on A.

## 6. Stress and concentration (computed for each window)
- Time halves; symbol halves (seed 20261207, `symbol_groups`).
- Delay stress: +1 bar at 6bp.
- Other cost cell (12bp counterpart of a 6bp cell, and vice versa).
- Leave-best-year-out: remove the calendar year contributing most to log excess versus BTC, then check that the excess over all three benchmarks is still positive.
- Per-year net and excess are printed. Max drawdown is recorded.

## 7. Statistics
- p = max over the HAC one-sided p (lag 20, `z29_stats.hac_p`) of the net log return and the three log excesses.
- Holm adjustment within K = 16, separately for A and B.
- Cumulative Bonferroni p × 4,327,751 and p × 5,205,418 recorded per cell.
- IC is the mean of daily Spearman cross-sectional correlations with the valid-day count, reported as a diagnostic only, not a gate.

## 8. Pass rule (a cell passes only if every condition holds)
1. In A and in B separately: full net > 0, and excess > 0 against all three benchmarks. Same sign in both windows is required.
2. In A and in B: both time halves have excess > 0 against all three benchmarks.
3. In A and in B: both symbol halves have excess > 0 against all three benchmarks.
4. In A and in B: the other cost cell has net > 0 and excess > 0 against all three benchmarks. The +1 bar delay (6bp) has excess > 0 against all three benchmarks.
5. In A and in B: leave-best-year-out excess > 0 against all three benchmarks.
6. In A and in B: max drawdown > -50%.
7. Holm (K = 16) ≤ 0.05 in both A and B.
8. max(p × 4,327,751, p × 5,205,418) ≤ 0.05, the same cumulative gate as Z43.

A passing cell is a backward-transfer candidate only. It is not a forward confirmation and does not count toward G. G pass stays 0 whatever the outcome. A failing result is reported as is.

## 9. Holdout and sealed data
Coin data is never read after 2023-11-06. US/KR equity data is not used. Sealed data from 2026-06-01 is not read. No AWS, paid data, approval tokens, or live services.

## 10. Unit and mutation tests (before the run)
- No look-ahead: features at day t are unchanged when all closes and quote volumes after t are perturbed.
- Label leakage: a mutant whose feature uses the next open is flagged by the causality test.
- Cost removed: a mutant with cost 0 is flagged by the cost-sensitivity test (6bp net strictly below 0bp net on a trading tape).
- Same-bar fill: delay 0 is rejected by the guard in `account()`.

## 11. Stated limitations
- Spot only. Carry and funding are absent. The EW benchmark is spot, not futures.
- A universe: 37 names with at least 30 bars (survivor-biased toward names still listed).
- The 31-feature subset is not Z43's 49 features. Results are not comparable to Z43's cell values.
