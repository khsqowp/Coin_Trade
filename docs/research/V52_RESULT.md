# V52_RESULT: V42 taker-share rule on PIT ranks 46-100 and 101-200 (TRAIN only)

Prereg: docs/research/V52_PREREG_taker_other_names.md (frozen before the run). Runner: scratchpad/strategy_bt/harness/V52_taker_bands.py (imports V42_taker.py unchanged). Output: trading_data/cache/v52_train/results.json (log: trading_data/cache/v52_train/run.log).
Run: 2026-12-24, server only, one run, no tuning. Files opened: 5,453 archive monthly zips, all YYYY-MM <= 2023-10 (filtered by name before read). Data max date 2023-10-31. Universe 232 names (231 after the f12 filter). Funding: panel F only; no band name was outside the panel, so the raw funding path was not used. Registry not written.

## Verdict
FAIL. Band B1 (PIT ranks 46-100) has positive net return in all 8 required cells, but the block t-test is p = 0.098, above 0.05. The pre-registered rule needs p < 0.05. Gate G stays 0. No confirmation lane opens.

## Results (C_W28_K10_s+, net compounded return H1 / H2)
| band | 10bp next open | 20bp next open | 10bp +1d | 20bp +1d | 30bp next open | 30bp +1d | block t / p | active days (full period, next open) | flat rebalances |
|---|---|---|---|---|---|---|---|---|---|
| B1 ranks 46-100 | 19.5% / 33.8% | 16.0% / 26.2% | 24.8% / 28.5% | 21.1% / 21.3% | 12.5% / 19.0% | 17.5% / 14.5% | 1.30 / 0.098 | 1051 of 1339 | 41 of 192 |
| B2 ranks 101-200 | 2.2% / -12.3% | 1.7% / -16.8% | 0.2% / -21.3% | -0.4% / -25.2% | 1.1% / -20.9% | -0.9% / -28.9% | -0.35 / 0.637 | 659 | 97 of 192 |
| control ranks 1-45 (V42 universe) | 165.8% / 47.1% | 155.2% / 40.2% | 147.1% / 62.0% | 137.3% / 54.5% | (not in V42) | (not in V42) | 2.83 / 0.0026 | 1296 | 6 of 192 |

- B1 full period: gross 63.3% (no cost), funding sum 0.068, turnover sum 88.5, 17 missing opens, mean valid names per rebalance 40.2.
- Control check: the harness reproduces V42 C_W28_K10_s+ exactly (H1 165.8%, H2 47.1%, block p 0.0026, plus-one-day H1 147.1%, H2 62.0%).
- B2 is negative in H2 at every cost and fill. It does not carry the effect.

## Reading
- The taker-share signal shows a weaker, non-significant effect on names 46-100 by liquidity. The sign and positive H1 and H2 returns match V42, but the block test does not clear 0.05 on this fresh band.
- The effect fades quickly in the less liquid band 101-200, which fits the V42 concern about illiquid tails.
- Band B1 is one prereg test. Its p value is not tuned, and it is not a holdout. The block p of 0.098 is near the threshold but still fails. A rerun or re-weighting would be a new lane.

## Limits
- Same period as V42 (2020-03..2023-10). Not a confirmation, and not a holdout. Data after 2023-11-06 was never opened.
- One rebalance offset and one W, K, sign, as the prereg fixes them.
- The universe has 232 names. Names outside the panel that were excluded by RO.why_excluded were not traded, per the prereg.
