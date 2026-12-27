# V57 result: US ETF volatility-managed exposure and risk budget vs SPY (TRAIN only, 2026-12-27)

Verdict: REJECT for both families on TRAIN. No cell passes all preregistered gates (P1 to P5). The walk-forward (WF) path fails P6.
Prereg: docs/research/V57_PREREG_us_volmanaged_leverage.md (committed aca8a02 before any return was computed).
Runner: scratchpad/strategy_bt/harness/V57_runner.py (sha256 prefix ea4722798d161bf8; run once after a synthetic self-test). Output: TRADING_DATA_DIR/v57_us_volmanaged/V57_results.json (not committed).
Window: 2002-07-30 to 2018-10-26, 4,092 sessions. Eval 2003-08 onward. Holdout after 2018-10-26 not opened. Screen-level only, G pass 0.

## Numbers (base costs unless stated; net of 10 bp per unit traded, 0.0945% SPY expense, RF + 0.5% financing above 1x)
- SPY buy-and-hold: CAGR 8.69%, MDD -55.3%.
- Best of 20 cells, A(N=63, tv=0.22, Lmax=1.5): CAGR 12.05% (+3.4pp), MDD -44.5%, bear DD (2007-10 to 2009-06) about -44% vs -55%. Turnover 0.68/yr, sideways-year turnover 0.63/yr. Stress (20 bp, 1% financing): CAGR 11.8%.
  - Halves: H1 9.05% vs SPY 5.18%; H2 14.98% vs SPY 12.14%.
  - Block bootstrap (raw one-sided p): full 0.017, H1 0.07, H2 0.09. Holm over 20 cells: 0.33. Fails P3.
- Same rule with N=20 and tv 0.22, Lmax 1.5: CAGR 12.03%, Holm p 0.59, fails P3 and P5 (sideways turnover 2.2/yr).
- Cells beating SPY CAGR in both halves: 4 of 24 (both families). Cells passing P1 to P5: 0 of 24.
- Family B (SPY/TLT, trend gate + inverse-vol + vol target, 4 cells): CAGR 6.7% to 8.6% vs SPY 8.7%. MDD -13% to -18%. Lower return, lower drawdown. Fails P1 in all cells.
- WF path (yearly past-only selection from 2005): OOS CAGR 7.49% vs SPY 7.88%; MDD -34.7% vs -55.3%; bear DD -34.7% vs -55.2%. Fails P1, so P6 = False.
- Real 2x SSO check (WF path, 2006-06-22 to 2018-10-26, descriptive): CAGR 7.34% vs SPY 8.36%; MDD -35.6% vs -55.3%; average exposure 0.48. Return does not rise.

## What was chosen after seeing results
- Nothing in the spec was changed after the first run. All 20 + 4 cells and the gates were fixed in the prereg.
- The "best cell" above is the grid's top CAGR cell, chosen by reading the table. It is reported post hoc, not as a candidate.
- Two implementation choices were not in the prereg text and are disclosed here:
  - Section 8 (SSO check) was run as SSO weight y = e/2 with cash otherwise, not the (e-1)/2 formula in the prereg. The prereg formula would double-count financing (SSO's price already embeds it). Decided while writing the runner, before the run. Descriptive only, no gate.
  - Buy-and-hold SPY is entered with the same 1-day fill delay as the timing cells (exposure from the second session after burn-in).

## Duplicate check (what this run does not repeat)
- Registry 26, 48, 49, 68, 72: SMA200 gates and vol-target overlays on US momentum. Same finding: lower drawdown, lower CAGR.
- Registry 267 to 300 (NEWI-09/23/24/28/35/36/42/43, NEWG-US-01/03/04/07, H1 and H3 families): risk parity, bucket caps and credit tilts lost to SPY on TRAIN. Family B is close to NEWI-36 and was kept only as a fixed check.
- Registry 327, 338, 349, 354, 360, 365, 366: Z42/Z54/Z65/Z70/US-L2 timing and rotation, all rejected.
- Registry 377 (E2, drawdown-scaled and vol-target SPY): oracle gate failed, no real read. This is the first real-data read of a volatility-managed SPY with financing cost. Its grid differs from E2, so it is not a rerun.

## Reading
- Leverage with vol targeting can raise the TRAIN CAGR above SPY while cutting the drawdown. The best cell does this on both halves, and it survives stress costs.
- That result is not significant after the 20-cell search (Holm 0.33), and it is not reached by a past-only rule (WF path). The return gain comes from the top of the grid, set by hindsight.
- Drawdown reduction is consistent across rules. Return above SPY is not.
- No cell can be promoted. A new prereg on data not yet read would be the only way to test the best cell (for example, a forward window), and that is outside this task.

## Not checked
- No holdout. No intraday fills. No borrow availability, margin calls or futures roll costs. No taxes.
- Financing spread 0.5% (base) and 1.0% (stress) is an assumption. A real leveraged-ETF path was checked only for the WF path, not for the best fixed cell.
- Gold and other assets were excluded (GLD starts 2004-11). Bear window is only 2007-10 to 2009-06. Sideways years are SPY calendar years in [-5%, +5%].
- Halves use fixed calendar splits. Half-period turnover is computed on the sub-series.
