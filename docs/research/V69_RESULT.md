# V69_RESULT: F4 gate core at 1.5x plus F17 sleeve at 0.5x (TRAIN only)

Prereg: docs/research/V69_PREREG_levered_gate.md (committed a3d059c before any computation). Runner: scratchpad/strategy_bt/harness/V69_levered_gate.py (committed 3834738 before the run). Output: trading_data/cache/v69_train/results.json (log run.log).
Run: 2026-12-28, server only, one run, rc 0, safe_run 3G. Files opened: UM daily klines and funding by name (YYYY-MM <= 2023-10); BTC UM 1h zips by name (YYYY-MM 2020-03..2023-10). No holdout, no registry write, no AWS, no paid data, no docker.
Checks in run: sleeve A reproduces V42 H1 and H2 at 10 and 20bp (all True).

## Verdict
NO_PASS at the 20bp headline. A1, A2, A3 pass. A4 fails: block bootstrap p = 0.057 (needs < 0.05). At 10bp (reported only) p = 0.041. Gate G stays 0. No change to the registry.

## Registry check (before the prereg)
- 428 (V38): GATE_m2 is the four-signal gate at 2x (daily spot, borrow 10%/yr above 1x, other windows). It beat BTC on CAGR in two of three windows, failed the drawdown rule in 2017-19, raw p 0.043, adjusted 0.51. 1.5x was never tested. V38 found exposure above 1x raised drawdown in P2 and P3.
- 447 (V54): leverage on the sleeve only. P6 failed under the cash-not-collateral convention. Crediting cash was left as the next step. V69 does that.
- 452 (V63): core 1.0x with sleeve g 0.5 or 1.0. No core leverage.
- 364 (L1 A2): 2x perp carry, different core, rejected for a liquidation breach. 361 (L1): BTC leverage above 1 blocked, never evaluated.
- No prior row tests 1.5x on the gate core.

## Results (FULL 2020-03-01..2023-10-30, 20bp unless stated; BTC hold = perp with funding)
| config | CAGR | MDD | excess pp | boot p | H1 excess | H2 CAGR / excess | core turn/yr (levered) | liq days 1h / daily |
|---|---|---|---|---|---|---|---|---|
| BTC hold | 27.3% | -78.9% | 0 | - | - | -19.0% / 0 | 0 | - |
| core 1.5x, g=0 (reference) | 65.1% | -69.6% | +37.8 | 0.185 | - | - | 23.3 | 0 / 0 |
| core 1.5x + sleeve g=0.5 (candidate) | 98.1% | -64.4% | +70.8 | 0.057 | +174.1 | 4.7% / +23.7 | 23.3 | 0 / 0 |
| same, 10bp (reported only) | 105.3% | -63.0% | +77.9 | 0.041 | - | - | - | - |

Margin (candidate, 20bp): min equity/notional 0.37 on the 1h path, 0 liquidation days, IM check ok by construction (max gross 2.0 at IMR 50%).

## Regimes (20bp, FULL; labels fixed in prereg section 7, ex post; compounded over label days)
| regime | days | BTC return | core 1.5x g=0 | candidate g=0.5 | MDD BTC / candidate |
|---|---|---|---|---|---|
| bull | 485 | +1535% | +1746% | +2212% | -27% / -43% |
| bear | 182 | -76% | -41% | -40% | -78% / -46% |
| sideways | 672 | -38% | -42% | -11% | -54% / -57% |

## Reading
- The candidate beats BTC on CAGR in every regime and on the full window. It is shallower than BTC on full-window MDD (-64% against -79%). It is shallower in bear days too (-46% against -78%).
- The bootstrap fails. Mean daily excess is positive but small against the block variance, so p sits at 0.057. The 1.5x core alone (g=0) has p 0.185. Sleeve add-on is what brings p near 0.05.
- My prior (stated in the prereg) was that leverage raises drawdown against BTC. The result did not follow it for MDD on this TRAIN window. The gate's cash state does most of the MDD work, so the gain comes from the gate and the sleeve, not from leverage alone.
- Bull-day MDD of the candidate (-43%) is deeper than BTC's bull-day MDD (-27%). That is leverage in trend phases, and it is why bull participation is the cost to watch.
- Levered core turnover is 23.3 per year (V63 1.0x was 15.5). Not a pass criterion here.

## Caveats
- Liquidation check: cash counted 1:1 as collateral, MMR 5% (V54 constant, stricter than the exchange tier-1 rate). BTC leg on the 1h path. Sleeve leg on the daily bound (no sleeve 1h data). One of 1340 days had no 1h file and fell back to the daily bound.
- "Gate on" read as position = 1.5 x F4 share (fractional). A binary 1.5x-only-at-all-four reading is a different rule and was not tested.
- "Bull, bear and sideways taken together" was read as the full window (A1). Per-regime CAGR is reported, not a pass condition.
- TRAIN only. Sleeve 0.5 was chosen from V63 TRAIN, so the result is a screen, not a confirmation. Any forward observation needs a new prereg and the user's approval.
- Not checked: spot-only execution, sleeve on 1h path, tax, any data after 2023-10-31.

## What this means
A4 misses by 0.007 at 20bp. The result does not pass the frozen rule. A 10bp p of 0.041 is reported only and cannot change the verdict. Closing this combination on TRAIN is the rule-consistent step.
