# V47_RESULT: intraday-shape daily cross-sectional signals from 1h bars (TRAIN only)

Prereg: docs/research/V47_PREREG_intraday_shape.md. Runner: scratchpad/strategy_bt/harness/V47_intraday.py. Output: trading_data/cache/v47_train/results.json (log: trading_data/cache/v47_train/run.log). Registry: not written.

## Verdict
0 of 10 configs pass the prereg rule. Nothing to carry forward under the pre-registered signs.

## Registry near-duplicates (checked before the run)
- V42 (registry/V42_RESULT): daily aggressive-buy share on the same bars. The within-day taker share is the same signal, so it was dropped; TBDISP (within-day dispersion) was used instead.
- Z41 / Z46 / Z63 (registry 326, 331, 347): hourly volatility and seasonality on a different universe; not the same cross-section.
- Registry 44 and 47: semivariance and realized-vol decile on daily stock data, both archived or rejected.
- V37 (registry 432): 1h bars used for execution cost only.
No near-duplicate of this exact feature set was found.

## Results (net compounded return, H1 2020-03..2021-12 / H2 2022-01..2023-10, 10bp next open)
| config | block p (Bonf 0.005) | 8 cells positive | neighbour holds | truncation | pass |
|---|---|---|---|---|---|
| RV_R7 (sign -1) | 0.395 | no | no | no | fail |
| RV_R3 (sign -1) | 0.419 | no | no | no | fail |
| UMD_R7 (sign -1) | 0.997 | no | no | no | fail |
| UMD_R3 (sign -1) | 0.998 | no | no | no | fail |
| LATE_R7 (sign -1) | 0.986 | no | no | no | fail |
| LATE_R3 (sign -1) | 1.000 | no | no | no | fail |
| MAX_R7 (sign -1) | 0.489 | no | no | no | fail |
| MAX_R3 (sign -1) | 0.592 | no | no | no | fail |
| TBDISP_R7 (sign -1) | 0.837 | no | no | no | fail |
| TBDISP_R3 (sign -1) | 0.743 | no | no | no | fail |

UMD and LATE are negative in both halves at every cost and fill, with block t around -2 to -4. That is the mirror image of the registered sign. The reverse sign was not pre-registered and is not tested here; any test of it needs its own prereg.

## Notes
- Universe: point-in-time top 45 (V42 pit_mask, f12). 232 symbols had 1h data; 45 valid names on every median rebalance, so the ranking was not thin.
- Files opened: 5453 daily archive months and 5453 1h monthly zips, all month <= 2023-10. Data max date 2023-10-31.
- Deviations from V42: H2 ends 2023-10-31 (V42 used 10-30). Neighbour = the other cadence of the same feature (1 neighbour).
