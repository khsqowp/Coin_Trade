# V14 result: momentum rotation on a point-in-time universe, 2023-11..2026-11 (kill test, in-sample)

| | 10bp | 20bp |
|---|---|---|
| V14-A 14/3/8 baseline, CAGR | +28.3% | +16.6% |
| V14-B design C overlay, CAGR | +27.1% | +13.5% |
| BTC hold | +19.2% | |

Neither is rejected by the prereg. Neither can pass: both rules were selected on data that includes the window. The result file of V14-B says OUT_OF_SAMPLE; that label is wrong. The overlay adds nothing over the baseline here.

## Audit of V14-A (independent implementation; V14-B not audited)
- Numbers reproduce. No look-ahead.
- Prereg violation: non-crypto contracts were not excluded (XAU, XAG, CL, NVDA, TSLA and others, up to 297 days). Excluding them: 30.4% / 18.6%. V14-B uses the same loader and is presumably affected.
- Offsets differ widely: 38.4 / 0.06 / 46.5 at 10bp; offset 1 is -9.1% at 20bp.
- Without the best 3 coins (EVAA, MYX, LAB): 4.9%. Without the best 10 days: -4.4%.
- One-day-late fill: 14.1%. Weights drifting between rebalances (as the live code does) give 55.1% / 40.0% with MDD up to 49%.
- Single shorts rose 2.8 to 3.5 times and cost 22-27% of equity.
- Live code (read only) differs from the test: 4bp fee assumption, fixed 45-coin list, ranking on the unfinished daily bar, BTC crash filter on. With the drifting convention the 35% drawdown kill switch would have fired in 2024-08/09 on two offsets.

## Combined view, SEEN (decides nothing), 2023-11..2026-11, 10bp
| | CAGR | MDD |
|---|---|---|
| BTC hold | +19.2% | 53.0% |
| F4 BTC/cash | +29.2% | 29.5% |
| F9 funding-2d | +2.6% | 29.1% |
| V14-A rotation | +28.6% | 39.1% |
| BTC + 0.25 F9 + 0.25 rotation | +31.1% | 48.1% |
| F4 BTC + 0.25 F9 + 0.25 rotation | +41.5% | 33.2% |

Daily correlation of either sleeve with BTC is about zero. The mixes use 1.5x gross and components picked after seeing them.

## Correction: V14 with the prereg exclusion applied (non-crypto removed before ranking)

| 2023-11..2026-11 CAGR | 10bp | 20bp |
|---|---|---|
| V14-A baseline | +21.1% (was 28.3) | +10.1% (was 16.6) |
| V14-B design C | +31.4% (was 27.1) | +17.2% (was 13.5) |
| BTC hold | +19.2% | |

V14-A with BTC plus half the sleeve: 27.1% / 21.2%. Both remain not rejected under the prereg rule; V14-A alone is below BTC at 20bp. The audit figures 30.4 / 18.6 came from an incomplete exclusion list (27 of 190 names). F12 uses the V11 list plus BZUSDT. The list is static: newly listed non-crypto contracts must be added at review.

## F13 descriptive run, SEEN
Next-open fill, 2023-11..2026-11: F12 CAGR 43.2% MDD 44.7%; F13 (short guard) 39.3% MDD 49.4%. The guard did not reduce drawdown here. The rule stays as frozen. These figures use the drifting-weight convention with a list that still included BZUSDT.

## Final correction: every TRADIFI contract excluded (these figures replace all earlier V14 figures)

| 2023-11..2026-11 CAGR | 10bp | 20bp |
|---|---|---|
| V14-A baseline | +16.7% | +6.1% |
| V14-B design C | +38.1% | +23.3% |
| BTC hold | +19.2% | |

Exclusion: V11 list, BZ and every Binance TRADIFI_PERPETUAL base (today's contract types applied to history), 268 names. V14-A alone is below BTC; with BTC plus half the sleeve 25.3% / 19.4%, so the prereg rule still does not reject it. V14-B moved 27.1 to 31.4 to 38.1% as the list was corrected, so it is sensitive to universe membership. V11 and V13 were not rerun with this list.

## Independent audit of V14-B (design C)
- Reproduces (per offset 31.4 / 44.8 at 10bp); truncation test shows no look-ahead; next-open 39.8, one day late 33.9.
- Parts, 10bp: base 30.0, trend switch only 18.9, crash reversal only 53.9, both 38.1. The trend switch hurts in this window.
- With drifting weights 33.1 (offsets 18.7 / 47.6). Without the best 10 days: 3.1 / 11.9.
- Picked from a 1,302-configuration grid plus walk-forward designs.

## Rotation convention reconciliation, SEEN (2023-11..2026-11, F12 wording: three offsets a third each, drifting weights, next-open fill, flat start)
| | 10bp | 20bp |
|---|---|---|
| CAGR | 49.8% | 35.2% |
| MDD | 44.8% | 45.9% |
| BTC plus half the sleeve | 41.7% | 34.7% |
| BTC hold CAGR | 19.2% | |

Earlier figures differ because of convention: constant daily weights with close fill 16.7% (V14-A), mean of per-offset CAGRs 39.8% (old scorer headline, now secondary), 52.1% in the order-level simulator (it kept the gold tokens PAXG and XAUT). Over 2020-03..2026-11 the order-level run gave 38.4% (20bp 25.1%) with MDD about 47%, BTC 33.4% with MDD 76.7%; 2022..2023-10 was -5% (20bp -14%). The window overlaps rule selection, so none of this is evidence of future return. F13_seen.json still holds mean-of-offsets figures.
