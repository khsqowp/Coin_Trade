# L1R3 RESULT: funding-settlement 15m fade, C1 (2026-12-23)

Status: NULL. PROVISIONAL, screen-level, DEV-only, not independent (20 of 34 days were already read in smoke runs), G pass 0. Registry row 376.

## Result (job l1r3_fw4, exit 0, S3 results/w0/l1r3_fw4/)
- Oracle gate: pass (recovery 1.00; null false-pass 0.055).
- DEV cut and alignment: max timestamp 2026-11-30 23:59 UTC; align_checked 606; mismatch 0.
- C1 (H=15 min, all settlements with f != 0, side = -sign(f), 1-bar delay, entry open t0+1): n = 549, K = 101 settlement clusters.
- Mean net return: 12 bp cost -11.5 bp; 24 bp stress -23.5 bp. Implied gross about +0.5 bp.
- Halves: -11.3 bp (first), -11.8 bp (second).
- Cluster bootstrap one-sided p = 1.0; Holm = 1.0. PASS = False.

## Criteria
Unchanged from A1-A2 section 6 (Holm p <= 0.05; net12 > 0; net24 > 0; n >= 50 and K >= 20; both halves net12 > 0). C1 fails criteria 1, 2, 3, 5.

## What it implies
- No gross edge at a 15-minute fade after the funding settlement. Gross is +0.5 bp; the 95% band on gross is roughly -5 to +6 bp (N_eff about 125, sigma 30.5 bp, so SE about 2.7 bp).
- The design had clustered MDE 7.6 bp gross (N_eff 125, computed in L1R3_neff_check before the cells were read). An effect of that size or larger would have been detectable; the observed gross is well below it.
- This does not test class (b) (spot-perp basis dislocation). It stays untested: the spot series for full DEV is not built (only 2026-11-01..02 for parity).
- Any 15-minute funding-window variant on the same 34 days would reuse the same data and is not a new independent test.
