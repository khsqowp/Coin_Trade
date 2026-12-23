# E4 fee-accounting audit (T2 / D1, DEV only, descriptive)

Date: 2026-12-23. Post-hoc diagnosis of already-run DEV results. No new trial, no threshold, no pass claim.
Script: `scratchpad/strategy_bt/harness/E4_fee_audit.py`. Output: `trading_data/cache/goal_20261223/E4_fee_audit/` (E4_cells20.csv, E4_family_summary.csv).
Input: the T2 DEV panel (`t2_20261216/job_t2/inputs/t2_panel_dev_1m.npz`), sliced by the engine loader to 2026-10-28..2026-11-30. No 12-xx data was read.

## Definitions (from source)
- `t2_core.bar_returns_full`: sleeve = H*gap + P*intra - |P-H| * 7bp - P*funding. P = exposure/S, S = 6. Fee is 7bp on |change in P| per bar, once per change (entry and exit each charged once).
- `t2_grid.cell_eval`: `trades` = count of nonzero weight changes (a count, not notional). Leverage L is inside w = L*s*mask, so turnover already includes L.
- D1 `turn_day` = sum over bars of |P-H| summed over symbols, divided by nd. So `turn_day * nd` = total traded notional in equity units (sum |dw|/S), with L included.
- D1 `fee_tot` = compounded total return with fee on and funding off. It is NOT fee paid. `gross_tot` = fee off, funding off. Fee drag = gross_tot - fee_tot.

## Checks on 20 cells (18 with turnover; 2 D_carry cells with zero turnover)
Cells span A_trend (5), A2_dual (3), C_donch_vt (3), E_xs (3), F_regime (4), D_carry (2), with L in {0.5, 1, 2, 3}. Draw seeded before results were read.

| Check | Result |
|---|---|
| turn_day*nd vs re-run sum\|dP\| | ratio 1.000000 on 18/18 cells (all L levels) |
| Fee charged vs 7bp x traded notional | ratio 1.000000 on 18/18 (min and max) |
| Liquidation events | 0 across the 20 cells |
| Re-run net vs stored D1 net_tot | max abs diff 1.3e-15 (engine reproduced) |
| Compounded fee drag / linear fee (median) | 0.83 (range 0.68-0.99) |
| E1-style implied notional, -fee_tot/7bp over traded | 0.07 to 10.2 (not a constant factor) |

Classification: (a) one-way vs two-way: not found (factor 1.0). (b) leverage: not found (L is inside turnover, factor 1.0 at L=0.5 to 3). (c) entry+exit double count: not found (fee = 7bp x traded exactly). (d) funding vs fee mix-up: not the cause (D1 fee_tot excludes funding; the E1 ratio used fee_tot, which is a with-fee return). (e) real engine bug: not found.

## Reading of the E1 "half" finding
E1 divided `-fee_tot` by 7bp and compared it with `turn_day*nd`. `fee_tot` is a compounded return that includes directional P&L, so it is not a fee amount, and the ratio mixes return with notional. The 20-cell check shows the fee amount is exactly 7bp x traded. The remaining gap to the compounded drag (0.83) comes from compounding on a mostly losing equity path, where later losses shrink the fee's effect. This is not an overcharge.

## Effect on the D1 conclusions
- No fee amount changes, so no cell changes net sign and no Holm verdict changes. Counted flips: 0 (by construction; fee numbers are unchanged).
- D1 "fees dominate", restated with an explicit descriptive rule (median compounded fee drag > |median gross_tot|), on all stored D1 cells:

| Family | n | median gross | median fee drag | median net | net>0 share | fees dominate |
|---|---|---|---|---|---|---|
| A_trend | 118,272 | -1.20% | +0.76% | -2.28% | 13.5% | FALSE |
| A2_dual | 73,920 | -1.38% | +2.15% | -4.28% | 4.5% | TRUE |
| C_donch_vt | 67,584 | -0.61% | +2.20% | -3.35% | 13.7% | TRUE |
| E_xs | 1,440 | -1.94% | +5.54% | -8.75% | 0.3% | TRUE |
| F_regime | 112,640 | +1.37% | +6.41% | -4.01% | 20.3% | TRUE |
| D_carry | 25,344 | 0 | 0 | 0 | 0% | FALSE (no trades) |

Correction to the D1 narrative: "fees dominate" holds for A2_dual, C_donch_vt, E_xs, F_regime. It does not hold for A_trend, where the gross P&L is the larger loss.

## Other finding (outside E4 scope, flagged)
All 25,344 D_carry cells have zero turnover (`turn_day` = 0), so the carry signal never trades on DEV. Check `sig_carry` and the thresholds before reading any D_carry result as evidence. Not tested further here.

## Limits
20-cell sample (18 with turnover). The compounded drag ratio is computed on 20 cells only. Spread, slippage and impact are not modeled (as in D1). Nothing here is a pass claim.
