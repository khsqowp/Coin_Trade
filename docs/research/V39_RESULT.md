# V39 result: equal-weight ensemble of the preregistered sleeves vs spot BTC, TRAIN only

Verdict: no mix passes. None of the four mixes beats spot BTC hold in both halves, at both costs and both fill lags, with no worse drawdown. Nothing is frozen and TEST stays closed.

Prereg: `docs/research/V39_PREREG_ensemble.md`. Runner: `scratchpad/strategy_bt/harness/V39_ensemble.py`. Output: `trading_data/cache/v39_train/results.json` (log `trading_data/cache/v39_train/run.log`). Data strictly before 2023-11-06.

Disclosure: the four families (V25 A-D, V26 A-C) were already run on these same data. Sleeves are the grid-position centres (S1 `A_L60_LF_V30`, S2 `B10`, S3 `vol_C`/`don_C`/`dt_C` equal weight, S4 `K8_H3`), not performance picks.

## Verification of sleeves before combining

- S1 (V26 A) and S4 (V25 base): per-half CAGR at 10bp base match the stored results exactly (difference 0.0).
- S2 (V26 B, `B10`): compounded totals match to about 0.002. The stored stats mask the return dates with `SEL[:T-1]`, a one-day shift at the half edges. The ensemble uses aligned dates.
- S3 (V26 C): trade counts match exactly (vol_C 103/176, don_C 99/51, dt_C 191/245). CAGR differs by at most 0.012 (vol_C H1 0.609 vs stored 0.597). Funding is rebuilt from the panel's daily sum (see prereg), so this is the expected approximation. Missing-funding counts differ (e.g. dt_C H2 27 vs stored 145 in the 10bp check cell).
- The ensemble uses its own CAGR (365-day basis). Sleeve figures printed in `run.log` therefore differ from stored values by about 0.0007 on S4 H1.

## Cells (CAGR, max drawdown); P = passes the rule in that cell

| cost | fill | half | spot BTC | M1 equal | M2 0.5 BTC + 0.5 ens | M3 BTC + 0.5 market-neutral | M4 inverse-vol |
|---|---|---|---|---|---|---|---|
| 10bp | base | H1 | 1.505, -0.532 | F 1.476, -0.342 | P 1.617, -0.395 | P 2.275, -0.500 | F 0.816, -0.172 |
| 10bp | base | H2 | -0.140, -0.669 | F -0.344, -0.656 | F -0.235, -0.639 | F -0.132, -0.682 | F -0.176, -0.424 |
| 10bp | delay | H1 | 1.504, -0.532 | F 1.220, -0.341 | F 1.474, -0.400 | P 2.015, -0.512 | F 0.657, -0.163 |
| 10bp | delay | H2 | -0.155, -0.670 | F -0.269, -0.571 | F -0.201, -0.596 | F -0.154, -0.683 | P -0.109, -0.322 |
| 20bp | base | H1 | 1.504, -0.532 | F 1.323, -0.348 | P 1.535, -0.398 | P 2.151, -0.506 | F 0.715, -0.180 |
| 20bp | base | H2 | -0.140, -0.669 | F -0.395, -0.699 | F -0.266, -0.651 | F -0.166, -0.692 | F -0.233, -0.485 |
| 20bp | delay | H1 | 1.503, -0.532 | F 1.083, -0.347 | F 1.396, -0.403 | P 1.900, -0.517 | F 0.565, -0.170 |
| 20bp | delay | H2 | -0.155, -0.670 | F -0.326, -0.625 | F -0.233, -0.612 | F -0.187, -0.694 | F -0.171, -0.398 |

Sleeves, 10bp base (CAGR, H1 / H2): S1 2.18 / -0.80; S2 0.55 / 0.04; S3 1.34 / -0.34; S4 0.72 / -0.05.

## Reading

- Equal weight of the sleeves (M1) has the shallowest drawdowns in H1 (-34%, against BTC -53%) but earns less than BTC in H1 and far less in H2.
- M2 and M3 beat BTC in H1 at the base lag, but every H2 cell fails. M3 is closest in H2: it beats BTC's CAGR at 10bp base, but its drawdown is deeper (-68% against -67%).
- M4 passes only one cell (10bp delay, H2), where it has the shallower drawdown and a higher CAGR, and fails the other seven.
- Caveats: the mixes do not charge rebalancing between sleeves or the BTC leg beyond one entry fee. The spot BTC benchmark has no funding while the sleeves pay it.

Multiplicity: 4 mixes, reported in full. Nothing is selected from them.
