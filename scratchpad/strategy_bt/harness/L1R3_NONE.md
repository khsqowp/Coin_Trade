# L1R3 (2026-12-23): DEV-only power screen, corrected per L3R3 FIX

Status: superseded for class (a) by L1R3_PREREG_funding_window.md (A1, A2). Class (b) and (c) remain NONE. PROVISIONAL, DEV-only, G pass 0.
Data: tick_bars_20261216 1m bars (perp), DEV window [2026-10-28, 2026-12-01) UTC, 6 symbols. CONFIRM-class rows exist in the source file (raw max 2026-12-16) and are cut at load (see prereg A1 item 6).
Cost: round trip 12 bp (2 x 5 bp taker + 2 x 1 bp half spread, assumed). Maker fills not modelled.
Entry: decision at the settlement minute close; entry at the open of minute t0+1 (1-bar delay); exit at open of t0+1+H. The delay is included in all numbers below.
MDE uses 2.8 x sigma / sqrt(N_eff). iid MDE is shown only for reference and is not used for decisions.

| class | definition | events n | clusters K | N_eff | sigma, bp | clustered MDE, bp | vs 12 bp cost |
|---|---|---|---|---|---|---|---|
| (a) H=15, all f != 0 | side -sign(f) | 555 | ~100 | ~113 | 30.5 | ~8.0 | clears (kept, prereg A2) |
| (a) H=15, abs(f) >= 1 bp | | ~135 | | ~28 | 30.5 | ~16 | fails |
| (a) H=60, all f != 0 | | 612 | 102 | 123 | 55.7 | 14.0 | fails |
| (b) spot-perp basis, abs(z) > 10 bp, 60m reversion | | 560 (iid count) | bursty, not counted | far below 560 | 104.5 | 12.4 (iid), larger when clustered | fails |
| (c) session drift, daily close-to-close | | 198 | 34 days | ~34 | 308 | 61.2 | fails |

Correction to the earlier version of this file: the earlier decision text said classes (a) and (b) pass the test. That is wrong. Class (b) MDE 12.4 bp is above the 12 bp cost, so it fails, and its iid event count is not usable because events cluster. The earlier "mean +18.4 bp, t about 4.2" for class (b) is removed: an iid t-statistic is invalid for clustered events, and no N_eff was established for that count.
Class (a) H=15 with all nonzero funding is the only class that clears power, and it is handled by L1R3_PREREG_funding_window.md.

## Cumulative denominator (disclosed)
- Shared ledger 7,263,586 cells as of 2026-12-16, plus L1 cells after that date (registry 361-375). This screen added 0 cells.
