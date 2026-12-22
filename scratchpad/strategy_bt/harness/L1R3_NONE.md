# L1R3 (2026-12-23): DEV-only power screen for 3 intraday classes, no prereg

Status: NONE (no prereg, no job, no QUEUE.txt entry). PROVISIONAL, DEV-only, G pass 0.
Data: tick_bars_20261216 1m bars (bars/1m/crypto_spot, crypto_perp), DEV window 2026-10-28..2026-11-30 UTC, 6 symbols (BNB, BTC, DOGE, ETH, SOL, XRP). No CONFIRM (12-01+) or 12-16..21 data was read. Only DEV bars were used.
Cost model (assumed, not measured): round trip 12 bp = 2 x 5 bp taker + 2 x 1 bp half-spread. 1-bar delay not added to MDE. Maker fills not assumed (no defensible fill model).
MDE = 2.8 x sigma / sqrt(N) (alpha 0.05 two-sided, power 0.80, iid assumption; overstates N when events cluster).

## Numbers

| class | definition | N events | sigma (60m fwd) | MDE gross, bp | cost, bp | verdict |
|---|---|---|---|---|---|---|
| (a) funding settlement windows | perp 60m fwd return from 00/08/16 UTC, 6 symbols | 594 | 56.3 bp | 6.5 | 12 | MDE < cost. N counts symbol-events; cross-symbol correlation makes N_eff smaller |
| (b) spot-perp basis dislocation | abs(log perp/spot - median) > 10 bp, sign-reversion 60m | 560 | 104.5 bp | 12.4 | 12 | MDE about cost. Mean +18.4 bp, t about 4.2 on iid N; events come in bursts, so N_eff is far lower. Not evaluable as a finding: 1-bar timing and stale quotes not checked |
| (c) session drift | daily close-to-close per symbol, 34 days | 198 | 308 bp | 61.2 | 12 | fails: MDE 61 bp is 5x cost |

Basis threshold sensitivity (BTC only): >5 bp 84 events, >10 bp 0, >25 bp 0. Median |basis| 1 bp, p99 6.7 bp, so the 10 bp cut is already a tail event.

## Decision and deviation
- Classes (a) and (b) pass the MDE-versus-cost test on paper. Class (c) does not.
- The rule asks for a prereg with an analytic oracle and a queued job for any class that clears power. That was not built in this round: the oracle, runner test, pack and queue entry are not done. This file is therefore a deviation from the required outcome, not a clean NONE. Recommend (a) as the next round's prereg; (b) needs a timing/stale-quote check first.
- No result here is evidence of an edge. DEV is 34 calendar days, so the screen is provisional.

## Cumulative denominator (disclosed)
- Shared ledger 7,263,586 cells as of 2026-12-16, plus all L1 cells after that date (registry 361-375). This round added 0 cells (power screen only, no hypothesis tested).
