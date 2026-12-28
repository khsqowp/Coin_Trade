# V64_RESULT: F17 names with beta-neutral leg sizes (TRAIN only)

Prereg: docs/research/V64_PREREG_taker_beta_neutral.md (commit 3c01fb8, frozen before the run). Runner: scratchpad/strategy_bt/harness/V64_taker_beta.py. Output: trading_data/cache/v64_train/results.json (log run.log). Server only. TRAIN only: 5,453 archive files, all YYYY-MM <= 2023-10, filtered by name. Data max 2023-10-31. 232 symbols. No holdout read, no registry write.

## Verdict: FAIL (pass rule not met in either half)
Primary cell (10bp, next open, L=1), V64 vs F17:

| half | F17 ret / Sharpe / maxDD | V64 ret / Sharpe / maxDD |
|---|---|---|
| H1 | 165.8% / 1.92 / -17.7% | 140.7% / 1.70 / -20.1% |
| H2 | 47.1% / 1.15 / -19.4% | 33.8% / 0.89 / -20.4% |

V64 has lower Sharpe and deeper drawdown than F17 in both halves. No improvement. The other 7 cells show the same direction (20bp H2 V64 27.2% vs F17 40.2%; 10bp plus-one-day H1 122.5% vs 147.1%).

## Reproduction
F17 through the same code path matches V42 results.json for 10bp next open (H1 and H2 absolute diff 0.0).

## Realised beta (daily net return on BTCUSDT open-to-open return, 10bp next open)
- F17: H1 -0.01, H2 0.00. Full period about 0.
- V64: H1 -0.02, H2 +0.02. Ex-ante book beta averaged 0 (about 2e-18) over the 192 rebalances, so the sizing did hit beta zero.

## Reading
1. The F17 book already has near-zero realised beta on daily data (about 0.00 in both halves). The V62 hypothesis that the H1/H2 leg flip is market beta is not supported. The flip is not explained by BTC beta.
2. Forcing beta to zero by resizing the legs made Sharpe and drawdown worse. The F17 equal-weight dollar-neutral sizing is the better one in this sample.
3. Counts: 192 rebalances, 0 zero-hold rebalances, 21 name-rebalances used the beta fallback (1.0) for missing 60-day beta.

## Outcome
No F21. Gate G stays 0. F17 is unchanged. The registry row for this lane is for the user or the registry process to add (this lane did not write registry.jsonl).
