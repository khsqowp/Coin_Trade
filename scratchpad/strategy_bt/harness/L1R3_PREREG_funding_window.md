# L1R3 PREREG: funding-settlement window fade (DEV only, screen-level)

Registered before any real read of the funding-window outcome. Date 2026-12-23. Status: PROVISIONAL, G pass 0 by design, DEV-only.

## 1. Data and window
- Source: `tick_bars_20261216` 1m bars (`bars/1m/crypto_perp.parquet`; spot not used) and `funding/funding_minute_grid.parquet`. Symbols: BNB, BTC, DOGE, ETH, SOL, XRP perps.
- DEV window: [2026-10-28T00:00Z, 2026-12-01T00:00Z). Everything from 2026-12-01 onward (CONFIRM, including the 12-16..21 extension) is excluded and must not be loaded. The job reads only the DEV slice of each file.
- Settlement events: minute opens at 00:00, 08:00, 16:00 UTC, about 102 settlements in DEV, times 6 symbols = up to 612 events.

## 2. Hypothesis (economic rationale)
- When funding is high and positive, longs pay shorts at settlement. Crowded long positioning that pays may unwind after the settlement, so the price drifts down after the settlement. The mirror holds for negative funding.
- Trade: side = -sign(f), where f is the funding rate known at the start of the settlement minute.
- Filter: |f| at or above a DEV quantile q (pooled across symbols, cut computed on the DEV settlement set only).

## 3. Timing and cost (fixed)
- Decision bar: settlement minute t0 (its close is the last information used). f is taken from the grid row for minute t0-1 min, i.e. known at t0.
- Execution: 1-bar delay. Entry at open of minute t0+1. Exit at open of minute t0+1+H.
- Gross return r = side x log(exit/entry).
- Cost: round trip 12 bp (2 x 5 bp taker + 2 x 1 bp half spread), deducted per event. Stress: 24 bp.
- Maker fills are not modelled (no defensible fill model).

## 4. Cells (4, cap 8)
| cell | horizon H (min) | quantile q on abs(f) |
|---|---|---|
| C1 | 15 | 0.75 |
| C2 | 15 | 0.90 |
| C3 | 60 | 0.75 |
| C4 | 60 | 0.90 |

Cells are pooled across the six symbols. Not tuned after data.

## 5. Inference (event-cluster-robust)
- Cluster = settlement timestamp (all symbols at the same settlement form one cluster; they are cross-correlated).
- Statistic: mean net event return (net = gross - cost) across cell events.
- Cluster block bootstrap: resample clusters with replacement, B = 2000, seed 20261223. One-sided p = share of bootstrap means <= 0.
- Holm across the 4 cells.
- N_eff: report both event count n and cluster count K for each cell. Power is judged on K, not n.

## 6. Pass criteria (fixed now; all must hold for a cell)
1. Holm-adjusted p <= 0.05.
2. Mean net return at 12 bp > 0.
3. Mean net return at 24 bp stress > 0.
4. n >= 50 events and K >= 20 clusters.
5. Mean net return at 12 bp > 0 in both DEV halves (split at 2026-11-15T00:00Z).
A cell that fails any criterion is reported as REJECT or FAIL. The job does not change criteria.

## 7. Reporting
- Also report: buy-and-hold benchmark (equal-weight mean of 6 perp log returns over DEV, not gating), missing-minute counts per event, n and K per cell.
- Multiplicity: shared ledger 7,263,586 cells (as of 2026-12-16) + L1 cells after that date (registry 361-375) + these 4 cells. Oracle runs are not counted as real cells. Registry gets 4 new rows.
- Any pass is DEV-only and screen-level. G pass 0. It cannot open CONFIRM.

## 8. Oracle (analytic planted signal), fixed before any real read
- Synthetic panel: 34 days, 6 symbols, 1m log-price random walk with sigma1m = 56.3 bp / sqrt(60) = 7.27 bp (matching the 60m sigma from the power screen). Synthetic funding f ~ N(0, 1e-4) per settlement.
- Recovery run (planted): side-aligned drift delta = 40 bp gross added evenly across the H minutes after entry. Replications: 200. Gate: each cell passes criteria 1-5 in >= 80% of replications.
- Null run (calibration): no drift, cost 0 (c = 0). Gate: each cell's false-pass rate <= 0.10.
- Analytic check (must agree with simulation): iid t-stat for planted net mean = (40-12)/(56.3/sqrt(n)); n about 153 for q=0.75 and about 61 for q=0.90 (before cluster correction). Cluster correction inflates SE, so recovery may be below the iid value. The oracle gate uses the bootstrap as written.
- If the oracle gate fails, the job exits 2 and no real data is read. No retry after a failure without a new prereg.

## 9. Stop conditions
- Any NaN, empty cell, or ABORT in the real run gives non-zero exit. Output is not interpreted as a result.
- Missing minute bars > 2% of events in any cell gives ABORT.

## 10. Amendment A1 (2026-12-23, written before any oracle run or real read of the outcome; supersedes sections 4, 3 entry detail, 5 N_eff, 8 oracle sigma/structure)
Reason: the L3 review (L3R3 / FIX items) and a cluster-aware power recheck. Both are on DEV data for power only, not for outcomes.
1. Cells: only C1 (H=15, q=0.75) and C2 (H=15, q=0.90) are run. C3 and C4 (H=60) are dropped. Cluster-aware MDE for H=60 is 14.0 bp gross, above the 12 bp cost, so they cannot clear power.
2. Entry bar and delay (explicit): decision bar = settlement minute t0 (its close is the last information used). Entry bar = minute t0+1, filled at its OPEN (1-bar delay after the decision bar). Exit = OPEN of minute t0+1+H. Gross = side x log(exit/entry).
3. Power with delay included (DEV only, 612 events, 102 settlement clusters, 6 symbols): H=15 sigma(delayed 15m return) = 30.5 bp, mean pairwise cross-symbol correlation 0.78, design effect DEFF = 1+5*0.78 = 4.9, N_eff = 612/4.9 = 125 (clusters K = 102). Clustered MDE = 2.8 x sigma / sqrt(N_eff) = 7.6 bp gross < 12 bp cost: C1/C2 clear power. For H=60: sigma 55.7 bp, N_eff 123, clustered MDE 14.0 bp > 12 bp: fails. The iid MDE (3.5 / 6.3 bp) is shown for reference only and is not used.
4. N_eff for class (a) is therefore about 125, not 612. Events of the same settlement across symbols form one cluster; the inference in section 5 uses clusters, so N_eff is about 125 and K = 102.
5. Oracle (section 8) is revised: per-minute sigma = 30.5 bp / sqrt(15) = 7.9 bp; a shared market factor gives cross-symbol correlation 0.78 (the DEV value), so the oracle reproduces the clustering. Planted drift: 40 bp gross over the 15-minute window. HS = [15]. Gates unchanged: recovery >= 0.80 per cell, null false-pass <= 0.10 per cell (null uses cost 0).
6. DEV-only enforcement: the loader filters bars and grid to [2026-10-28, 2026-12-01) and asserts max timestamp < 2026-12-01 UTC after filtering. The raw maxima (before the cut) are written to input_check.json as proof that CONFIRM-class rows exist in the source and were removed.
7. Input hash: run.sh checks sha256 of the input tar against the value recorded in tick_bars_20261216/READY.txt (22e80cdb170f8145478873559782f72b16f63ea43a872a9dd13f593abc3dae34) and aborts on mismatch.
8. Multiplicity: cells entered in this job = 2 (not 4). Registry rows for C3/C4 are not created; they are recorded here as dropped before any run.

## 11. Amendment A2 (2026-12-23, after a DEV settlement-distribution check, before any outcome read or oracle run of the final spec)
Reason: the smoke run showed the quantile cuts in sections 4 and 10 are degenerate. Funding rates sit on a 1 bp floor (116 of 612 DEV settlements are exactly +/-1 bp; 57 are exactly 0). Only 19 of 612 settlements have |f| > 1 bp, and none reach 3 bp. q=0.75 and q=0.90 select the identical set, and the extreme-conditioned cells cannot reach n >= 50.
1. Cells: only C1 = all DEV settlements with f != 0, horizon H = 15 min, side = -sign(f). No funding-magnitude filter. Other cells are dropped.
2. Power (DEV, same delayed-entry definition, clustered): f != 0 gives about 555 events; N_eff about 113 (design effect 4.9); clustered MDE about 8.0 bp gross < 12 bp cost, so it clears power.
3. Dropped with reason: |f| >= 1 bp (about 135 events, N_eff about 28, clustered MDE about 16 bp > 12 bp, fails power); |f| > 1 bp (19 events, fails n >= 50 by design); all H = 60 cells (MDE 14.0 bp > 12 bp).
4. Multiplicity: 1 cell in this job. Registry gets 1 row.
5. Oracle: unchanged except cells: recovery >= 0.80 and null false-pass <= 0.10 for C1. Synthetic funding is drawn with a 1e-4 scale and includes nonzero values, so C1 is always eligible in the oracle.
6. Pass criteria 1-5 (section 6) unchanged. Holm over one cell equals the bootstrap p.
