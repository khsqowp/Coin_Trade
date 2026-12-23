# M5 result: M2 on the unopened period 2023-11-01 to 2026-11-30 (2026-12-23)

NOT_CONFIRMED. M2 loses money on the new period. It should not be traded. All seven criteria fail. Opened once, on the user's order. December 2026 was not opened. 2023-11 to 2026-11 is now consumed and cannot confirm a later idea.

Parity gate, before the holdout was computed: panel data up to 2023-09-30 identical, strategy bar difference 0.0 over 10,404 bars.

| 2023-11..2026-11, net of 20 bp per side | BTC hold | M2 walk-forward | M2 frozen 50 | M3 switch | BTC with gates only |
|---|---|---|---|---|---|
| Final value | 1.72x | 0.67x | 0.74x | 0.34x | 1.58x |
| Maximum drawdown | -55% | -81% | -78% | -85% | -37% |

M2 CAGR -12.2 against +19.3 percent. p 0.82. H7 (selection null, 300 draws): the walk-forward's -0.40 log sits at the middle of the null (p 0.50, null median -0.41), so choosing coins by momentum added nothing on this period. Excess -0.95 log, -1.93 without the best three months, -1.63 at 40 bp, -1.64 at four-hour lag. Years (M2, BTC): 2023 Nov-Dec +84, +23; 2024 -8, +122; 2025 -52, -7; 2026 to November -18, -32. M1 (daily, secondary): 0.61x against BTC 1.72x, drawdown -82 percent. Results pulled and SHA256SUMS verified (15 of 15) in trading_data/cache/m5_holdout_20261223/results.

Why (descriptive, XS5_diagnose.py, no costs): the 20 most traded alts held in equal weight made -0.50 log a year against +0.18 for BTC (2019-01..2023-10: +0.04 against +0.46). Only 31 percent of coins beat BTC over a 30-day window (38 percent before). A rotation that buys rising alts started from a weak base. M2's 94x on 2019-2023 rested on the 2021 alt surge, and M4 (2017-2018) had already found no selection edge.

What is left: BTC held only while the gates are on gave less return than BTC and a much smaller drawdown (1.58x, -37 percent). A drawdown reducer, not a return raiser. It was a secondary measure with no criterion, so it is a lead and nothing more. The simplest form of it is frozen for forward observation in F4_PREREG_forward_btc_gate4.md (see XS6_RESULT.md).

Run notes. First instance run (i-0b8a9bf37b248a77c) stopped at the parity gate: the column-reordered panel was column-major and the C kernel read it as row-major; no holdout number was computed. Its fake-data smoke failed but the job script did not stop on it; both fixed before the second run (i-061714b9c67a39412).
