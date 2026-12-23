# V51_RESULT: V42 C_W28_K10_s+ with the taker share from SPOT klines (TRAIN only)

Prereg: docs/research/V51_PREREG_spot_signal.md. Runner: scratchpad/strategy_bt/harness/V51_spot_signal.py. Output: trading_data/cache/v51_train/results.json (log: trading_data/cache/v51_train/run.log).
Run 2026-12-24, server only. Perp archive: 5,453 files; spot archive: 7,685 files, all month <= 2023-10, chosen by name before read. Data max date 2023-10-31. No holdout read. No registry write.
Not independent evidence: same period, same PIT top-45 names, same fills and funding as V42.

## Verdict
Against the spot signal on the pre-registered rule: A5 triggered (mean perp-vs-spot Spearman in H1 = 0.148 < 0.2). A1-A4 passed, but A2 only just (block p = 0.046 vs 0.05). The spot signal is positive in both halves, so it does not reject the perp result outright, but it ranks names differently from the perp signal in H1.

## Reproduction
Perp run inside V51 matches V42 C_W28_K10_s+ exactly (10bp next_open H1 165.8%, H2 47.1%, block p 0.00256). Harness OK.

## Results (compounded, next open unless stated)
| variant | 10bp H1 / H2 | 20bp H1 / H2 | 10bp plus1d H1 / H2 | block p (10bp) | trunc 20bp H1 / H2 |
|---|---|---|---|---|---|
| perp (V42 reference) | 165.8% / 47.1% | 155.2% / 40.2% | 147.1% / 62.0% | 0.0026 | 167.1% / 31.4% |
| spot | 58.4% / 34.9% | 50.8% / 28.0% | 47.0% / 31.6% | 0.046 | 57.7% / 16.6% |
| combined (avg rank) | 207.9% / 29.6% | 193.8% / 23.1% | 162.3% / 39.8% | 0.0035 | 216.1% / 7.6% |

- Spot: gross full period 109.6%, funding sum 0.122, avg turnover 0.547 per rebalance, all 8 cells positive.
- Coverage: spot value present for 99.2% of PIT top-45 slots in H1 and 96.7% in H2. Of 161 names that entered the PIT top-45, 155 have spot data; 6 never have a spot market and are excluded. 217 of 232 perp symbols have spot data.
- Rank correlation (Spearman, perp vs spot, per rebalance date): H1 0.148 (92 dates), H2 0.385 (96 dates).
- Rules: A1 pass, A2 pass (p 0.046, marginal), A3 pass, A4 pass, A5 FAIL.

## Reading
- The spot share carries the same sign and a positive return in both halves, which is some support for real buying pressure. The magnitude is about a third of the perp result.
- The H1 rank correlation is weak. The two signals mostly disagree on which names to buy or sell in 2020-2021. H2 agrees better. A pre-set threshold of 0.2 was used; a different threshold would change the verdict and was not tuned.
- Combined rank has the best full-period p-value but its H2 result is weak (7.6% truncated). Not a gate, reported only.
- Known open issues from V42 still apply: no liquidity cap, one rebalance offset, large H1 compounding.

## Next (not done, needs a new prereg)
- Spot-vs-perp disagreement in H1: check whether it comes from the tail of illiquid names.
- Offset robustness, liquidity cap. Any confirmation needs data after 2023-11-06 and explicit approval.
