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

## 12. Amendment A3 (2026-12-23; written before the l1r3_fw2 job runs; criteria in section 6 and the A1/A2 cell definition are unchanged)
Reason: L3R3 re-review FIX (a79073f). Items 1-4 below are the disclosures and fixes.

1. Cut at read (item 1 of FIX). v1 loaded the whole source file with pandas, so CONFIRM-class rows were decoded in memory before the DEV filter. This happened in the v1 smoke runs and in the power check L1R3_neff_check.py, which printed the raw max (2026-12-15 23:59 UTC). Those rows were not analysed or written. v2 takes the raw maxima from parquet row-group statistics (metadata only) and applies the DEV predicate inside pq.read_table (filters on bar_open_ms and minute_open_ms, limited columns). LIMIT, stated plainly: the source file has one row group with no page pruning, so the reader still decodes the bytes of the 2026-12-01..16 rows and drops them with the predicate before any computation. A strict "never decoded" guarantee needs a DEV-only source file built upstream. That is a data-build decision for main; it is not made here.
2. Smoke disclosure (item 2 of FIX). Real DEV reads already done, all before this amendment:
   - Smoke S1: 2-day slice [2026-10-28, 2026-10-30) with the quantile cell C1 (|f| >= q75 of DEV |f|, f != 0). Aborted at n = 13, K = 4, mean12 -5.9 bp, p 1.0. No output written.
   - Smoke S2: 20-day slice [2026-10-28, 2026-11-17) UTC with quantile cells C1 (q75) and C2 (q90). Both produced the identical event set: n = 116, K = 41, mean12 -14.2 bp, Holm p 1.0. Dropped in A2.
   - Smoke S3: 20-day slice [2026-10-28, 2026-11-17) UTC, the A2 cell defined exactly as: all settlements t0 at 00/08/16 UTC with f != 0, where f = last_funding_rate of grid row t0-1 min; side = -sign(f); entry = open of minute t0+1; exit = open of minute t0+1+15; gross = side x log(exit/entry); net12 = gross - 12 bp; net24 = gross - 24 bp. Result: n = 328, K = 59, mean net12 = -11.8 bp, mean net24 = -23.8 bp, half1 -11.3 bp, half2 -16.7 bp, Holm p = 1.0, FAIL on criteria 1-3 and 5.
   These numbers are reported as they are. The smoke result is not a PASS. It does not change any criterion.
3. Multiplicity (item 3 of FIX). The earlier "1 cell" statement is wrong. Real-DEV cell evaluations on this hypothesis family before the full job: S1 (1), S2 (2), S3 (1) = 4 evaluations, covering 3 distinct event definitions (q75, q90 identical to q75, and f != 0). The full-DEV job adds 1. Family size for disclosure = 5 evaluations (not 1). Holm inside the job is over its single cell as specified in A1/A2 and is not changed. Any PASS is reported with the 5-evaluation family and is not multiplicity-cleared at the family level. The shared denominator is 7,263,586 cells (2026-12-16) + L1 cells 361-375 + these 5 evaluations, and the registry rows must state the 5.
4. Alignment (item 4 of FIX). Settlement t0 uses the grid row for minute t0-1. Grid row keyed by minute m holds the rate known at the close of minute m (receipt-time keyed, minute close = m+1), and that rate carries last_next_funding_ts_ms, the settlement it applies to. Required: for the row t0-1, last_next_funding_ts_ms == t0. Implementation: grid_to_arrays() assigns fa[t0] and nf[t0] from row t0-1. The unit test (unit_tests() in the script) plants a rate B at row t0-1, an older rate A before it, and a decoy C at the settlement row t0 itself; it asserts fa[t0] == B and nf[t0] == t0. The job asserts align_mismatch == 0 on the real DEV settlements (align_checked = number of settlements with finite f) and aborts with exit 3 otherwise.
5. Overlap (disclosure). The full-DEV job covers 34 days (2026-10-28..11-30). 20 of those days (2026-10-28..11-16) were already read in smoke S2 and S3. A PASS from the job is therefore NOT an independent finding. Label: PROVISIONAL, screen-level, DEV-only, G pass 0, no CONFIRM access. Only the 14 days 2026-11-17..11-30 are new, and they are still not an out-of-sample test.
6. Oracle and gates. Unchanged from A2 (recovery >= 0.80, null false-pass <= 0.10, both computed on synthetic panels before any real read; local selftest: recovery 1.00, null false-pass 0.055).

## 13. Amendment A4 (2026-12-23; written before any real read by the l1r3_fw3 job; criteria in section 6, cell in A2, oracle in A3 unchanged)
Reason: L3R3 final FIX (16e916d) item (c). The v1/v2 input read the tick_bars_20261216 grid and bar files, which contain CONFIRM-period rows, and the earlier smoke runs used them. A4 replaces the source. Disclosure of the earlier reads stays as in A1-A3.
1. New source: built by L1R3_build_dev_source.py (committed with this amendment) directly from archive hour files /mnt/hdd2tb/tick_archive/2026/MM/DD/HH/{crypto_perp,crypto_spot,crypto_funding}.jsonl for 2026-10-28..2026-11-30 UTC only. Hour paths are generated from dates in that range and asserted to contain no /2026/12/ path. No 12-xx file was opened or listed by content.
2. Genuinely absent hours (path existence check): 2026-11-04 18:00..22:59 UTC for all three categories (15 files), recorded in missing_hours.json. No settlement falls in that gap. Perp bars for those minutes are missing (perp rows 290,916 of 293,760), so any cell event whose entry or exit lands there is a missing event. The 2% missing rule in section 9 applies.
3. Input file: dev_source.tar, sha256 9688b0fe323e9477657a3a475b987787d06012d22d7344fb08ef67208c74e9bb, containing bars/1m/crypto_perp.parquet (minute open, close) and funding/funding_minute_grid.parquet (last_funding_rate, last_next_funding_ts_ms). run.sh checks this hash. The file is delivered as $INPUT/dev_source.tar, not as part of job.tar.
4. Parity vs the existing T2 DEV panel on 2026-11-01..11-11 UTC only (panel is DEV-only; overlap is inside DEV): perp open and close match exactly on 92,668 overlapping minutes (0 mismatches; 2 minutes present only in the rebuild, which the panel NaN-masked). Spot close (2026-11-01..11-02, the spot days built) matches exactly on 17,280 of 17,280 minutes. Funding: the panel's paid rate at settlement minute t0 equals grid row t0-1 on all 198 settlement-symbol pairs (0 mismatches at offset -1; 84 and 114 mismatches at offsets 0 and +1). This confirms the convention in section 3 and A3 item 4. Panel symbols are BTCUSDT-style and were mapped to BTC etc.
5. Source-level assertions carried into the job: max bar and grid timestamp < 2026-12-01 UTC (asserted on the DEV-only file), alignment check on every real settlement (align_mismatch == 0 required), missing-minute rule 2%.
6. Multiplicity (unchanged from A3): real-DEV cell evaluations before l1r3_fw3 total 4, on earlier sources. The l1r3_fw3 run adds 1. The disclosed family is 5. Holm is over the single cell.
7. Overlap (unchanged from A3): 20 of the 34 days (2026-10-28..11-16) were already evaluated in the earlier smoke runs, so a PASS is PROVISIONAL, screen-level, DEV-only, not independent.
8. Oracle and gates: unchanged. Local selftest with the server venv: unit tests OK, recovery 1.00, null false-pass 0.055, gate pass.

## 14. A4 notes (2026-12-23; evidence only, no criteria or job change; job tar fw3 unchanged)
1. Funding parity, settlement minutes only (L1R3_parity_settlement.py, output L1R3_parity_funding_settlement.json): on the 198 settlement-symbol pairs in 2026-11-01..11-11, the panel rate equals grid row t0-1 with 0 mismatches (offset -1). Offset 0 gives 84 mismatches.
2. All-minute mismatch explained: the T2 panel's funding array is zero except at settlement minutes (about 0.2% nonzero), while the grid carries the rate as a step value on every minute. The roughly 90k all-minute mismatches are non-settlement minutes where the step is nonzero and the panel is zero. They are not a convention error; the settlement-only check is the relevant one.
3. Spot: the spot close match (17,280 of 17,280 minutes, 2026-11-01..11-02) comes from spot_parity.parquet, which is not inside dev_source.tar. It is committed as L1R3_parity_fw3_spot_perp.json (output of L1R3_parity_check.py). The job signal does not use spot.
4. Environment (fix 3): userdata.tpl builds /work/venv with numpy, pandas, scipy and pyarrow (goal_requirements.txt) and runs an import check at boot; run.sh calls /work/venv/bin/python.

## 15. A5 note (2026-12-23; wording and PY default only; no logic or criteria change)
1. Job tar changed from fw3 to fw4 (sha256 e22665090f263baf1099c8cb73409228aa7c3f7925034f55ca3ff29a2fafbb7d). Changes: the docstring at the loader now reads "no post-DEV data" instead of the CONFIRM wording; run.sh sets PY=${L1R3_PY:-python} (the runner puts /work/venv/bin first on PATH) instead of the absolute /work/venv path.
2. dev_source.tar sha256 is unchanged: 9688b0fe323e9477657a3a475b987787d06012d22d7344fb08ef67208c74e9bb.
3. fw3 was voided before any run (QUEUE_DONE.txt). preflight.sh w0 l1r3_fw4 first line: PASS.
