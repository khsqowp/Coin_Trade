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
