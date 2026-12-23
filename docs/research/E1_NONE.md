# E1 (2026-12-23): improved coin strategies, power screen NONE + turnover bound (DESCRIPTIVE)

Status: NONE. No candidate is pre-registered, no input is staged, no job is queued. PROVISIONAL, G pass 0. Descriptive analysis of stored results only; no new trial, no data read beyond the stored D1 cell totals and the D1/D2/D3/D5/L1R3 notes. No CONFIRM-class (12-01+, incl. 12-16..21) and no closed holdout (2023-11+ daily) was read.

Denominator: shared ledger 7,263,586 cells as of 2026-12-16, plus L1 cells since (registry 361-375). This lane added 0 cells.

## (1) Turnover bound for F_regime (the only family with positive median gross)

Source: `trading_data/cache/d1_diag/D1_cells_*.csv` (399,200 DEV cells, 2026-10-28..12-01 exclusive, 26 days). Script: `scratchpad/strategy_bt/harness/E1_turnover_bound.py`. Output: `trading_data/cache/goal_20261223/E1_turnover_bound.json`.

Model (descriptive): net(c, s) = net_tot + c*(gross_tot - net_tot) - (1-c)*T*s/1e4. c = fraction of turnover removed (linear between the exact with-fee anchor c=0 and the no-fee gross anchor c=1). s = extra spread+slippage in bp per unit traded (not in engine). T = |fee_tot| / 7bp (engine taker). Gross path is held fixed, so a min-hold or no-trade band would change gross too: these numbers are an optimistic bound for turnover-only changes.

F_regime, 112,640 cells: gross > 0 in 85.5% (median gross +1.37%); net median -4.01%; net > 0 in 20.3%.

| turnover cut c | spread+slip s | median net | share net > 0 |
|---|---|---|---|
| 0 | 0 bp | -4.01% | 20.3% |
| 0 | 5 bp | -6.88% | 20.3% |
| 0.5 | 0 bp | -1.25% | 33.1% |
| 0.5 | 5 bp | -2.74% | 29.1% |
| 0.75 | 0 bp | -0.05% | 48.7% |
| 0.75 | 5 bp | -0.68% | 40.9% |
| 0.9 | 0 bp | +0.59% | 64.0% |
| 0.9 | 5 bp | +0.33% | 55.3% |
| 1.0 (no fee) | any | +1.37% | 85.5% |

Minimum turnover cut that makes a gross-positive, net-negative cell net positive (s=0): median c* = 0.80; 19.7% of such cells need c* <= 0.5; 67% need c* <= 0.9. Reading: a turnover cut of about 90% (or 75% with zero spread) is needed to make the median cell break even, and the upper quartile of cells is the only place a positive net appears. Spread and slippage (5 bp per unit, not in engine) take about 0.3-0.6 pt off every cell.

Inconsistency logged, not resolved: `turn_day * nd` is about half of |fee_tot| / 7bp (median 3.98 bp per unit implied). The D1 note says 7bp per side on exposure change, so `turn_day` seems to count half the traded units. Fee scaling here uses |fee_tot| / 7bp.

## (2) Power of the candidate designs (design stage; no data read)

Strategy daily sd is approximated as mean |exposure| x sigma_bench, with sigma_bench ASSUMED 2.4%/day (from the D1 daily bench quantiles; not measured). MDE is 2.8 x sd / sqrt(N) (80% power, two-sided 5%). Script: `scratchpad/strategy_bt/harness/E1_power_daily.py`; output `trading_data/cache/goal_20261223/E1_power_daily.json`.

- DEV (26 days): MDE on the 26-day total, median 4.9% (min 0.3%). Median F_regime gross is +1.4%, so the median cell is about 3.6x below the MDE. Only 5,283 cells (4.7%) have gross >= MDE, and that count uses the observed effect, so it is a best case. Sensitivity: MDE scales linearly with sigma_bench, so a 2x larger sigma would double it.
- TRAIN daily panel (about 1,095 days, consumed, screen-level only): MDE median 10.7%/yr (p10 3.0%/yr, the low-exposure cells). Realistic funding-carry gross is 2-8%/yr (A3/A4, 2022-23 net 1.4-2.0%), so the median cell is not detectable at any realistic effect.

## (3) Candidate designs considered and not pre-registered

- C1, F_regime with a turnover cap (no-trade band and minimum hold on the existing F_regime signal). Its target (cut turnover by 75-90%) is the (1) table. Power in DEV fails (section 2). A cap that alters gross needs a new gross estimate that does not exist yet, so no pass criteria could be fixed without data already read. Not run.
- C2, D_carry fix (funding summed over a fixed window in per-settlement units, threshold recalibrated). DEV has 516 nonzero settlement bars across 6 symbols (D1), so a DEV test has no power. Recalibrating a threshold after the rule never traded is a new hypothesis, and TRAIN funding was already used for A1-A4 (closed). Perp-only carry without roll would still be bounded by the 2-8%/yr gross of the carry family. Not run.

Planted-signal oracle: not built, because no candidate passes the power screen. Any future candidate needs its own oracle (recovery >= 80%, null false-pass <= 0.10) fixed before any real read.

## What would change this

- A DEV-measured sigma well below 2.4%/day (lower MDE by the same ratio), or a longer clean window with no holdout use. Neither exists on the server today.
- A turnover cut of >= 90% that keeps the F_regime gross (needs a new trial; not a result).

## Limits

- Fee/turnover scaling is linear and additive; compounding differences are ignored (anchors are exact at c=0 and c=1).
- sigma_bench 2.4%/day is an assumed value used only for power, not a measured result.
- L3 review items: no L3R4_* file exists on the server as of this run, so there was nothing to fix.
- Descriptive only: no pass claim, G pass 0.
