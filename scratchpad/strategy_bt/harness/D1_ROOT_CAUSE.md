# D1 root-cause diagnosis: why T2 DEV strategies make no profit (DESCRIPTIVE ONLY)

Scope: post-hoc decomposition of already-run T2 DEV cells (399,200; DEV slice 2026-10-28..2026-12-01 exclusive, 26 complete days, 7 segments). Loader refuses CONFIRM rows (12-01+ incl. 12-16..21 extension). No closed holdouts read. No pass claims, no new trials, no new grid, no criteria changed. Every number below is DESCRIPTIVE.

Artifacts (server): trading_data/cache/d1_diag/ (D1_cells_*.csv, D1_family_summary.csv, D1_family_by_L.csv, D1_analysis.json). Code: scratchpad/strategy_bt/harness/D1_diag_cells.py, D1_checks.py, D1_analyze.py, D1_chain.sh.

Integrity: decomposition net_tot matches T2 CSV strat_total (max abs diff 7e-14); bench identical; bar-level sleeve formula matches engine (max abs diff 7e-18).

Cost components are compounded totals: gross = no fee, no funding; fee = +7bp taker per side on exposure change; net = fee + funding. Spread, slippage and market impact are NOT modeled in the engine, so all costs below are lower bounds.

## Window
- 26 complete days: 5 up (>+1%), 10 down (<-1%), 11 sideways.
- Benchmark (equal-weight spot buy and hold) -21.2%.
- Per-day bench quantiles 5/25/50/75/95%: -6.4 / -2.1 / +0.2 / +0.8 / +2.2 %.
- Sample is very small, so family-level sign conclusions are weak.

## Family table (medians over cells; full table in D1_family_summary.csv, per-L in D1_family_by_L.csv)

| family (cells) | root cause | evidence (descriptive) | fixable? |
|---|---|---|---|
| A_trend (118,272) | Direction/timing loss plus cost. Long-only trend misses up days and is exposed on down days. | Median gross -1.20%; gross < 0 in 79% of cells; fee -0.76%; funding ~0. Up-day net -0.58% vs bench +10.1%. | Partly (signal design). Cost tweaks alone cannot flip the sign. |
| A2_dual (73,920) | Same as A_trend, higher turnover. | Median gross -1.38%; fee -2.15%; gross < 0 in 84%; turnover 1.45/day. | Partly |
| C_donch_vt (67,584) | Mostly cost. Gross near zero and negative, fees drag it under. | Median gross -0.61%; fee -2.20%; gross < 0 in 62%; cost flips sign in 24% of cells. | Partly |
| D_carry (25,344) | Mechanical zero. The carry rule never opens a position on DEV. | Max abs unit signal = 0 over all 288 groups; 100% of cells have zero exposure, so net = gross = 0. Funding series is sparse (516 nonzero settlement bars across 6 symbols, mean rate 4e-5), and the rule thresholds (5e-5 to 1.6e-3) on a rolling mean of that sparse series are unreachable (max achievable mean ~4e-7 at fw=480). Their +21.2% excess vs bench is an artifact of flatness, not profit. | Yes, a units/threshold defect in the signal. Not evidence about carry itself. |
| E_xs (1,440) | Direction (long top-k in a bear) plus heavy cost. | Median gross -1.94%; fee -5.54%; turnover 3.77/day; gross < 0 in 93%; down-day net -5.6% vs gross -1.5%. | Direction: no. Cost: only by turnover cuts. |
| F_regime (112,640) | Cost and whipsaw. Only family with positive median gross (+1.37%), but cost wipes it out. | Median fee -6.41%; cost flips sign in 65% of cells; turnover 4.08/day; down-day net -4.9% vs gross -1.2%. | Maybe, via turnover reduction, but only as a new pre-registered hypothesis. |
| 7,385 Holm-significant cells (all negative t) | Fee drag on high-turnover cells, not an inverse directional signal. Median t -9.7. | Median gross +0.73%; median fee -80.6%; median turnover 108 equity-units/day; 88% of these cells are net long on average (median mean exposure +2.4%, long share 88%); family split F_regime 6,517 / A2_dual 525 / A_trend 234 / E_xs 102 / C_donch_vt 7. | Not applicable. These cells fail. |
| Funding (all families) | Negligible in DEV. | Median funding cost ~1e-5 to 1e-4 per cell. | Not a driver here. |
| Lag (diagnostic only, look-ahead variant) | Not the main cause. | Trend families: lag0 minus gross about +0.1% to +0.4% median. F_regime: -1.8% median (anomaly, not interpreted). | n/a |

## Q2 direction, cost, whipsaw, or lag?
- Cost (fee drag) dominates the high-turnover families (F_regime, C_donch_vt, E_xs, and every Holm-significant cell). Turnover is the main lever.
- Direction and timing dominate the trend families (A_trend, A2_dual). Gross is negative even before fees.
- Whipsaw shows as high turnover combined with negative gross in those families.
- Lag is small for trend families (+0.1% to +0.4%), so the 1-bar execution lag is not the main cause.
- Funding is negligible in this window.

## Q3 regime split (median cell, sum of daily returns; bench = same for all cells)
- Up days (5), bench +10.1%: A_trend net -0.58%, A2_dual -0.79%, C_donch_vt -1.31%, E_xs -1.14%, F_regime -0.20%. No family captures the up-days gain.
- Down days (10), bench -37.7%: A_trend and A2_dual are essentially flat (net 0.0% and -0.81%). C_donch_vt +0.82% (short-biased). E_xs -5.61% net, F_regime -4.94% net (gross -1.24%, rest is cost). Losses on down days come from long exposure plus cost.
- Sideways days (11), bench +5.0%: all families lose (A_trend -1.17%, A2_dual -2.17%, C_donch_vt -3.41%, E_xs -1.65%, F_regime -0.29%; F_regime gross +1.95%).

## Q4 "significant negative t" (descriptive only; not tested as a new hypothesis)
- Significant cells have median net -81.6% and median gross +0.7%. Negative t comes from fee drag on high-turnover positions, not from a consistent wrong-way directional edge.
- By linearity of the engine: flipping the sign of exposure flips the gross directional P&L and funding, but leaves the |exposure change| fee term unchanged. So a sign flip would still pay the same fee drag (median -80% in these cells), and the gross would be about -0.7%. Arithmetic only; no flipped cell was computed.
- No evidence in this data that the significant negative cells contain a cost-surviving inverse signal.

## Q5 engine and data defects (mechanical)
1. Free drift rebalancing (material for leveraged cells). Engine returns use constant-fraction exposure with per-minute compounding. Drift back to target is not charged, only the change in target is. For all-long L=3, engine gross is -54.5% vs -58.6% for static notional over the same window. Implicit drift turnover is 3.06 equity-units/day; charging 7bp on it would cost roughly 5.4 percentage points over the window. Direction: optimistic for L>=2 cells. It does not reverse any sign found above.
2. Execution cost model. Fee is 7bp taker per side on exposure change only. No spread, no slippage, no market impact. Fills at next-bar open. All costs are lower bounds.
3. D_carry zero signal (see table). Units mismatch between a rolling mean of sparse settlement rates and per-minute thresholds. A defect in the signal code, not a finding.
4. Benchmark is spot buy and hold with 12bp entry and exit per segment (7 segments, so 14 fees). Strategies are perp. Basis effects are not modeled. Small effect.
5. Timestamp alignment: bar_open_ms, minute-aligned, joint missing-bar rule; signal at close k executes at open k+1 (lag 1). No look-ahead found in the lag-1 path. The lag-0 variant is look-ahead and is used here only as a diagnostic.
6. Funding timing: settlement minute M uses rate at M-1, applied to exposure at M. Sign convention checked (positive rate: longs pay). Effect negligible in DEV.
7. Liquidation approximation: 0 events in all cells. Not a driver.
8. Holm over 399,200 cells counts duplicate signatures (288,224 unique). Conservative, not inflationary.

## Other families (from registry, not re-run here)
- L1 coin H1-H4 (registry 361): BLOCKED at oracle gate. Oracle planted-edge spec mu=0.15%/day was underpowered: power log hit rate 0.00 at mu=0.0015 and 0.03 at mu=0.003; the probe needed about mu=0.005 to give raw p<0.05 in most seeds. So the L1 regime-timing and regime-leverage cells were never evaluated on real data. "No profit" is not established for them.
- L1 A1 (362) and A2 (364) carry: REJECT on cost churn (A1: 46 rebalances, cost 5.5% vs gross +1.6%) and buffer breach (A2). Their root cause is cost plus margin, not direction.
- L1 XS carry (GOAL_20261223_FINAL_R2): gross basically flat; write-off of delisted spot legs decides the sign.

## Not done
- No spread or slippage sensitivity (not in engine; would be a new assumption).
- No sign-flipped backtest. The question is answered by arithmetic only.
- No regime-conditional tests. Splits are descriptive over 26 days.
