# V42_RESULT: cross-sectional aggressive-buy share, daily USDT-M (TRAIN only)

Prereg: docs/research/V42_PREREG_taker.md. Runner: scratchpad/strategy_bt/harness/V42_taker.py. Output: trading_data/cache/v42_train/results.json (log: trading_data/cache/v42_train/run.log).
Run: 2026-12-24, server only. Files opened: 5,453 archive monthly zips, all YYYY-MM <= 2023-10 (chosen by file name before read). Data max date 2023-10-31. 232 symbols in the non-crypto-excluded panel; PIT top 45 each day. Funding from v25 panel (missing funding = 0). 24 missing-open name-days in total. No holdout read. Registry not written.

## Verdict
1 of 12 configs passes the prereg rule: C_W28_K10_s+ (long top 10 by 28-day mean aggressive-buy share, short bottom 10, weekly rebalance). Screen-level only, not a confirmation. Needs a fresh pre-registered lane before it counts. Gate G stays 0.

## Results (per config)
| config | Bonf p (10bp, next open) | neighbours holding | all 8 cells > 0 | truncation | pass |
|---|---|---|---|---|---|
| C_W3_K5_s+ | 0.131 | 1/2 | no | no | no |
| C_W3_K5_s- | 0.971 | 0/2 | no | no | no |
| C_W3_K10_s+ | 0.012 | 1/2 | no | no | no |
| C_W3_K10_s- | 0.999 | 0/2 | no | no | no |
| C_W7_K5_s+ | 0.006 | 2/3 | yes | no | no (neighbours 2/3, need 3) |
| C_W7_K5_s- | 0.999 | 0/3 | no | no | no |
| C_W7_K10_s+ | 0.0002 | 2/3 | yes | yes | no (neighbours 2/3, need 3) |
| C_W7_K10_s- | 1.000 | 0/3 | no | no | no |
| C_W28_K5_s+ | 0.040 | 2/2 | yes | yes | no (Bonferroni: 0.040 > 0.0042) |
| C_W28_K5_s- | 0.981 | 0/2 | no | no | no |
| C_W28_K10_s+ | 0.0026 | 2/2 | yes | yes | yes |
| C_W28_K10_s- | 0.999 | 0/2 | no | no | no |

Bonferroni cutoff 0.05/12 = 0.00417. The s- configs are the mirror of the s+ configs and lose money in both halves. This is consistent with a single sign, not two independent findings.

## Passing config detail (C_W28_K10_s+)
- Compounded return H1 (2020-03..2021-12) / H2 (2022-01..2023-10-30), next open: 10bp 165.8% / 47.1%; 20bp 155.2% / 40.2%.
- Fill one day later: 10bp 147.1% / 62.0%; 20bp 137.3% / 54.5%.
- Block t (7-day blocks, 192 blocks, full period, 10bp next open): 2.83, p = 0.0026.
- Truncation (drop first 90 days per half, 20bp next open): H1 167.1%, H2 31.4%.
- Gross (no cost) full-period 245.1%; funding sum 0.214; average turnover 0.478 per rebalance.
- Neighbours (same sign): C_W7_K10_s+ and C_W28_K5_s+, both hold.

## Concerns before any further use
- H1 compounded return of 150% or more for a dollar-neutral book is large. The same is true of C_W7_K10_s+ (242% H1 at 10bp). The H2 numbers are much smaller (30% to 60%). Possible causes are illiquid tail names with extreme open-to-open moves, or a compounding effect. The prereg has no liquidity cap and no per-name concentration check. Not checked here.
- The rebalance offset is a single one (2020-03-01 mod 7). Not tested across offsets.
- One pass out of 12 with Bonferroni is what the rule allows. The effect is one-sided (s+ wins, s- loses), which fits the hypothesis direction but is not a second confirmation.

## Next (not done, needs a new prereg)
- Liquidity-capped rerun (for example, excluding the bottom volume tail or capping per-name weight), with the same 12-config grid and the same rule, as a new lane.
- Offset robustness (three offsets) on the same config.
- Confirmation only on data that is not yet used (after 2023-11-06), pre-registered first, and only with the user's explicit approval for any holdout read.
