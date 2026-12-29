# V63_RESULT: F4 BTC/cash gate as core plus F17 taker sleeve (TRAIN only)

Prereg: docs/research/V63_PREREG_gate_plus_sleeve.md (committed 7076f1c before any V63 computation). Runner: scratchpad/strategy_bt/harness/V63_gate_sleeve.py. Output: trading_data/cache/v63_train/results.json (log run.log). Diagnostic (boot_p inputs only, no rule change): run in the same session, not saved as a file.
Run: 2026-12-28, server only, one run, rc 0, safe_run 3G. Files opened: UM klines and funding with YYYY-MM <= 2023-10 (by name). No holdout read, no registry write, no AWS, no paid data, no docker.
Checks in run: sleeve A reproduces V42 H1 and H2 at 10 and 20bp (all four True).

## Verdict
NO_PASS. Gate G stays 0. Neither sleeve weight passes the frozen rule. g=1.0 fails P4 (p 0.095), P5 (core turnover 15.5/yr against 12) and P6 (liquidation days 384 under the frozen margin convention). P1, P2, P3 and P7 pass.

## Results (20bp, FULL 2020-03-01..2023-10-30 unless stated; BTC hold = perp with funding, same convention)
| config | CAGR | MDD | excess pp | H1 CAGR / excess | H2 CAGR / excess | boot p | core turn/yr | sleeve turn/yr | liq days | P1-P7 |
|---|---|---|---|---|---|---|---|---|---|---|
| BTC hold | 27.3% | -78.9% | 0 | 99.8% | -19.0% | - | 0 | 0 | - | - |
| core only (g=0, reference) | 46.1% | -52.5% | +18.7 | 116.7% / +16.9 | -1.7% / +17.3 | 0.536 | 15.5 | 0 | 0 | not a candidate |
| core + sleeve g=0.5 | 75.2% | -48.3% | +47.9 | 182.5% / +82.7 | 8.4% / +27.5 | 0.237 | 15.5 | 12.1 | 383 | Y Y Y N N N Y |
| core + sleeve g=1.0 | 106.9% | -46.2% | +79.6 | 260.5% / +160.7 | 18.4% / +37.5 | 0.095 | 15.5 | 24.3 | 384 | Y Y Y N N N Y |

10bp: g=1.0 CAGR 115.3%, MDD -43.9%, boot p 0.072. g=0.5 CAGR 80.1%, boot p 0.207.
Minimum margin ratio at g=1.0: -0.18 (below zero, so the convention shows a shortfall).

## Regime table (20bp, FULL; labels fixed in prereg section 6, ex post)
Quarter labels: bull (quarter return > +20%): 2020Q2, 2020Q4, 2021Q1, 2021Q3, 2023Q1, 2023Q4. Bear (< -20%): 2021Q2, 2022Q2. Sideways: the rest.
| regime | days | BTC return | core only | core + sleeve g=1.0 | MDD BTC / g=1.0 | core turn/yr |
|---|---|---|---|---|---|---|
| bull | 485 | +1535% | +683% | +1097% | -27% / -35% | 14.1 |
| bear | 182 | -76% | -29% | -27% | -78% / -41% | 16.5 |
| sideways | 672 | -38% | -28% | +64% | -54% / -29% | 16.3 |

## Reading
- The combination loses much less in bears and gains in sideways quarters. It trails BTC in bull quarters (+1097% against +1535%), so it does not meet the bull objective.
- Core turnover is about 14 to 17 per year in every regime. The F4 four-signal gate does not "trade little sideways". This is the reason for the P5 failure.
- The core-only CAGR gain (+18.7pp) comes with a mean daily excess of about -0.2 bp. It is a variance effect (lower volatility, shallower drawdown), not a higher mean return. The one-sided block bootstrap on the mean daily excess therefore does not see it, which is why p is 0.54. Diagnostic check: mean daily excess -0.17 bp, daily sd 254 bp, iid t -0.02, boot sd 6.3 bp.
- P6 fails because of the frozen margin convention (cash is not collateral). When the core holds no BTC, the sleeve has no collateral against its own adverse daily move, so a liquidation flag follows almost every cash day. V54 reported the same P6 failure for g of 0.5 or more. This is a convention issue, not evidence of a sleeve loss. It was not separately verified by weight bucket.
- Not checked: exact 1h path margin, spot-only execution, data after 2023-10-31.

## What this means
TRAIN gives no pass. The sleeve adds CAGR and cuts bear losses, but the frozen rule needs a mean edge (P4) and low turnover (P5) that this combination does not show. Only a forward observation of the 1.0x version is allowed (F20, observation only). Any use needs the user's approval and a new prereg.

## Correction after verification V68 (2026-12-28)
- The runner did not apply the prereg warm-up (weight 0 until 200 closes). By the prereg text, core + 1.0x is CAGR 100.1% (not 106.9%), MDD -46.2%; core only 41.2% (not 46.1%). The verdict NO_PASS stands.
- The "384 liquidation days" come from not counting cash as collateral; with cash counted there are none (minimum margin ratio 0.32, maintenance 0.05).
- The bear-quarter improvement over BTC is from the gate, not the sleeve (with the sleeve the bear drawdown is deeper: -41.0% vs -32.8%).
