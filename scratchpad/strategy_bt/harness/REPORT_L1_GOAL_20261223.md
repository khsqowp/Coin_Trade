# REPORT L1 (COIN) goal 2026-12-23: XS funding carry, screen-level NULL

Status: PROVISIONAL, screen-level on TRAIN-reused data. Not G. Not evidence of beating buy&hold.

## Result
- Outcome: NULL. No cell passes G1 to G6 (prereg v4b section 6). Best cell L90_K3_m1.0_always: annualized net -0.7%/yr (stress -1.3%), Holm p = 1.0, max drawdown -24.6%, 2 forced exits (after the write-off).
- All 16 cells: annualized net between -5.4% and -0.7% (base). Stress set is 0.1 to 0.5 points worse.
- Regime profile, best cell (days, sum of returns, label of day t-1): bull 411 days, +24.2%; bear 331 days, -1.9%; sideways 261 days, -21.0%. Trades 8 to 12 rebalances/yr.
- Reference only (not a gate): BTC spot buy&hold net over 2021-02-01..2023-10-31 is +1.6%/yr (6 bp), +1.6% at 12 bp.
- Diagnostic only (never a gate input): without the spot write-off on force-closed pairs the same cells return +6.8% to +13.0%/yr. The write-off, not the carry, decides the sign in this window. The true value is probably between the two, nearer the write-off case because the delisting events are real.

## Data (TRAIN reuse only)
- Panel `d1_daily_panels_20261206.npz`, days 2020-11-01..2023-10-31 (1095 rows). Spot and perp rows after 2023-10-31 are not loaded. Sha of the panel 1102ba71... (matches input/SHA256SUMS).
- Universe with spot hedge: 17 names of the 34 UM perps. Trading sample 2021-02-01..2023-10-31, 33 monthly decisions.
- Not read: CONFIRM (2026-12-01+), extension, tick data, 2023-11+ holdout, sealed.

## Prereg and code chain (all before any performance read)
- v1 bb9459e8... (superseded before any real read) -> v2 b76a867c... (eligibility window, recentered bootstrap) -> v3 90490aa2... (L3 FIX items: denominator, 12 bp buy&hold, 5-seed causality, spot slice) -> v4a 926c239c... (force-close on missing held data) -> v4b aaa3c323... (base write-off, L3 FIX). Current v4b is the frozen rule.
- Code L1XS_carry.py final sha 8862654d8f2506d730fe3aba6f3a78530c7620128c131d97cafd15082eac8ac0.
- Self-tests (synthetic only, all pass): closed form 1.1e-16; forced-exit closed form 2.2e-16; NaN robust; causality (5 seeds, random cuts, 16 cells); oracle planted pass 0.98 (>= 0.80 required); null false pass 0.00 (<= 0.10 required).

## Runs (each counted in the trial ledger)
- w0 xs_002: VOID. Every cell returned NaN equity (cost summed 0*NaN over unheld names with NaN spot). The run did touch real panel values. No number is reported. Registry 367.
- w0 xs_004: ABORTED (v3 rule). All 16 cells aborted at 2022-02-16 on a held pair whose data ends (BZRXUSDT spot last 2021-12-20, BTTUSDT spot last 2022-01-17). This led to v4. Registry 369.
- w0 xs_006: valid. Result above. Registry 370.

## Review trail (lane L3)
- round 1 FIX (6 items, applied), round 2 OK; NaN fix FIX (Holm family), re-verdict OK; v4 FIX (base write-off, decision basis, closed form), v4b OK. Each verdict is in trading_data/cache/goal_20261223/review/.

## Caveats
- The window is TRAIN reuse. A PASS would still be screen-level; no PASS was reached.
- The 6 bp base is below the usual 10 bp spot taker fee. The 12 bp stress does not change the sign.
- The entry-day funding weight g = 2/3 is an unverified timing assumption (stress uses g = 0).
- The force-close is causal but treats a single NaN day as a delisting. forced_exits per cell is reported (2 to 8). Base and stress both write off the spot leg.
- The breach test is verified: the m=1.0 breaches are real (BNBUSDT perp intraday high reached 3.4x its reference price on 2021-02-10; LUNA and BZRX show the same pattern), not a reference-price bug.
- Multiplicity is over 16 cells in this round, not the cumulative ledger (see prereg section 11).

## Goal check
- Beat bull buy&hold after costs: not shown. The carry book earns +24% in bull days and is flat over the window overall.
- Cut bear loss: the bear-day sums are close to zero (-2% for the best cell), but the sideways losses are large under the write-off convention.
- Few trades in sideways markets: 8 to 12 rebalances per year, a monthly cadence by construction.

## Not done, and why
- No further grid. A next step needs a new hypothesis and a fresh-data prereg. This window is consumed, and no fresh coin DEV window is available. A delisting-risk screen (avoid names whose series end) is a possible next hypothesis; it is not run here because it would be a new family on the same consumed window.
