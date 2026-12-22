# L3R3 review log (stats/leakage adversary), 2026-12-23

## Review 1: L1R3_NONE.md (no prereg, no job)
Verdict: FIX (one re-review allowed)

Arithmetic check: recomputed MDE = 2.8 x sigma / sqrt(N). (a) 6.47 bp, (b) 12.37 bp, (c) 61.3 bp. All three match the table.

FIX items:
1. Decision text contradicts the table. Class (b) has MDE 12.4 bp against a 12 bp cost, so by the stated MDE-below-cost test it fails. The file still says (a) and (b) "pass on paper". Only (a) passes. Correct the decision line.
2. Class (b) "Mean +18.4 bp, t about 4.2 on iid N" is a return statistic on DEV, not a power result. Remove it from the screen, or label it non-evidence with N_eff stated. Events cluster in bursts, so the t-value is invalid as stated.
3. Data-scope proof. The source is tick_bars_20261216, which spans past 11-30 and contains 12-01 to 12-21 (CONFIRM and 12-16..21 data). The file says only DEV bars were used, but it does not show the time filter applied at load. Add the loader line or log showing the bars were cut to <= 2026-11-30 before any aggregation.
4. Leakage timing. The class (a) forward window starts at the settlement timestamp. State that the entry is the close of the bar at or before settlement, and add the 1-bar delay (about 1 min) to the MDE check. The file says it was not added.
5. Cluster-robust N. Report N_eff from event clusters (or a block bootstrap on event dates) for (a), since cross-symbol events at the same settlement time are one cluster. MDE on symbol-events overstates power.

Not required: the missing prereg/oracle for (a). The file already calls this a deviation. It is L1 scope, not a FIX item for this review.

Status: waiting for L1 correction (re-review once).

## Review 2: L1 re-review (prereg A1+A2, commit 5e0777b, job w0 l1r3_fw)
Verdict: FIX (items 1-3 required before any real DEV run; item 4 required before reporting any result)

Checked OK:
- Input hash: job.tar input sha256 22e80cdb... matches trading_data/tick_bars_20261216/READY.txt. run.sh checks it first.
- Oracle gate runs before any real read: main() calls oracle() and returns 2 before tar extraction or load_real. Ran oracle(3) alone on the server with .venv python, no data read: gate_pass true, nan_hits 0.
- Entry bar and delay: decision bar t0 (funding from grid row t0-1), entry open t0+1, exit open t0+1+H. The planted drift window inc[t0+2 : t0+2+H] matches the real window.
- Clustering: cl = settlement minute index; bootstrap resamples clusters (B=2000, seed 20261223), one-sided p, Holm, halves split at 2026-11-15.
- DEV cut constant: 2026-12-01T00:00Z = 1796083200000 ms, matches the assert in load_real and run.sh.
- Exit codes: set -eu passes python exit 2 (oracle), 3 (ABORT cell), 1 (exception). run.sh greps NaN/inf and requires non-empty cells.csv.
- Criteria 1-5 unchanged between A1 and A2 (section 6 text identical).

FIX items:
1. Load-time read of CONFIRM rows. load_real() reads the full bars and grid parquet (bar_open_ms, minute_open_ms) to compute raw_bars_max_ms and raw_grid_max_ms, and main() extracts the full tar to disk. Section 1 of the prereg says CONFIRM "must not be loaded". Fix: push the cut into the read (pyarrow filters= on bar_open_ms / minute_open_ms < S1), take raw maxima from parquet row-group statistics only, and state that in the prereg. Or amend section 1 to say raw maxima are read from metadata only.
2. Smoke run taint is not in the prereg. A2 says the smoke "showed the quantile cuts are degenerate" but does not disclose the smoke outcome (C1 n=328, net -11.8 bp, Holm p 1.0). Add that outcome to A2 (or a new A3) with the date and the slice (20 days). Also state which cell definition the smoke C1 used. If the smoke C1 is the same as the new C1, say so. Then the full-DEV run re-tests 20 of the 34 days already seen. Any PASS is not an independent DEV finding. Record that in section 7.
3. Multiplicity. Declared cells = 1. The smoke computed C1 and C2 on real DEV data (A1 entered 2 cells), so at least 2 cells were evaluated on real data before A2. Count the cells actually computed (C1, C2 from the smoke, and the new C1) in the registry and in section 7, or argue why the smoke does not count.
4. Grid semantics (must verify, not a leakage finding). The loader places last_funding_rate from minute t0-1 at index t0. This is conservative (no future info). But the hypothesis says f is the rate paid at settlement t0. If the grid row at minute t0 is the rate applied at t0, the signal is lagged by one settlement (8 h). Confirm with one sample from funding_minute_grid.parquet around a 00:00 settlement and note the result in the prereg.

Checked and not flagged:
- N_eff: DEFF 1+5*0.78 = 4.9 and N_eff 612/4.9 = 125 are consistent with the stated correlation. The job judges power on K, not N_eff, which is fine.
- Oracle is fine: C1 recovery 1.0 and null false-pass 0.0 at 3 reps. Full 200-rep gate not run by me.

Lane note: this is the single re-review. After L1 closes items 1-4, the coordinator decides whether a further review is needed. I am not doing a second round unless asked.
