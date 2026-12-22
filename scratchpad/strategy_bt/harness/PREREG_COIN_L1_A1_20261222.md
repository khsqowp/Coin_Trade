# PREREG COIN L1 A1 (2026-12-22): delta-neutral funding-carry sleeve, screen-level on reuse range

Status: FROZEN before any real-data read. Supersedes nothing: the first prereg `PREREG_COIN_L1_20261222.md`
(sha256 76be5fe291f573948d545919f7b8da14dac0721c0fc6e7a3c716162df1fc3278, BLOCKED at oracle gate) stays on record.
Label: SCREEN-LEVEL on TRAIN-reused data. A PASS here is a sleeve candidate for a future fresh-data prereg, not G, not
a beat-buy&hold claim. This design does NOT meet the goal "beat bull-market buy&hold"; it is judged on its own return.

## 0. Why this design (synthetic power study first, `a1_power.py`, log `a1_power_20261222.log`)
- Design X (pooled paired excess vs buy&hold, 6 symbols, rho 0.7, daily d sd 2.5%, 1749 days, 60-day cluster block bootstrap,
  one-sided alpha 0.05, 200 sims): power 0.115 @0.02%/day, 0.31 @0.05%, 0.59 @0.10%, 0.865 @0.15%, 0.98 @0.20%.
  MDE (80%) = 0.15%/day ~ 45%/yr after costs. Plausibility bound 0.03%/day. **FAILS, closed.**
- Design X's variant (drawdown-cut claim): not simulated. Independent drawdown episodes in 2019-2023 are about 2-3, so a paired
  drawdown test has effective N near 3. Argued, not simulated.
- Design C (carry sleeve, 1095 days, daily net sd 0.20% declared, 60-day block bootstrap): false-pass 0.055 at mu 0;
  power 0.97 @0.02%/day, 1.00 @0.05%. MDE (80%) = 0.02%/day ~ 7%/yr. Plausibility bound 0.03%/day. **PASSES synthetic gate.**
  Sensitivity: the sd assumption is the lever. The real sleeve sd is measured below and checked against the bound.

Synthetic gate (fixed): MDE <= 0.03%/day AND false-pass at mu=0 <= 0.10.

## 1. Data (reuse, screen-level)
- `trading_data/d1_daily_panels_20261206.npz`: `um_closes`, `um_funding`, `um_index_ms` (BTCUSDT perp, 2020-11-01..2023-10-31);
  `spot_closes`, `spot_index_ms` (BTCUSDT spot). Date alignment by UTC day. Rows dated 2023-11-01 excluded (settlement row).
- Window: E2 = 2020-11-01..2023-10-31 (1095 days). Consumed by Z41/Z46/Z55/Z62/Z64 and the first L1 prereg (reuse).
- Not read: 2023-11-01 onward, CONFIRM (2026-12-01+), extension (2026-12-16..21), sealed (2026-06-01+).
- Regime labels: BTC spot close, SMA200 and 20-day slope rule, exactly as in the first prereg section 2 (bull / bear / sideways).

## 2. Rule (2 cells)
- SMA200_t = 200-day mean of spot close. Dev_t = |spot_close_t / SMA200_t - 1|.
- Fund30_t = mean of um_funding over days t-29..t (daily sum of settlement rates).
- Active_t = (Dev_t < band) AND (Fund30_t > 0.0001). Else inactive.
- Weight w_t = 1 if Active_t else 0 (delta-neutral: long spot 1 unit, short perp 1 unit). Decision at close t,
  position held on day t+1 (one-day lag).
- Grid: band in {5%, 10%}. 2 cells.

## 3. Sleeve P&L and costs (fixed)
- Day k, position w_{k-1}. Basis return b_k = spot_k/spot_{k-1} - 1 - (perp_k/perp_{k-1} - 1). Funding f_k = um_funding_k
  (short perp receives if positive).
- Gross_k = w_{k-1} * (b_k + f_k).
- Cost_k = 2 legs * 6 bp * |w_{k-1} - w_{k-2}| (base); stress: 12 bp per leg, plus one extra day of delay (use w_{k-2}).
- Net_k = Gross_k - Cost_k (additive simple returns; no leverage; no cash yield).
- Benchmark shown for context only (not a test): BTC buy&hold over E2 (spot).

## 4. Primary test and gates (per cell; all required)
- G1 (primary): mean Net_k > 0 over E2, cluster block bootstrap (60-day blocks, B=2000, seed 20261222), one-sided p <= 0.05, Holm over 2 cells.
- G2 (sideways profile): sum of Net on sideways days > 0 AND sideways trades per year <= 12 (trade = |w change| >= 0.5).
- G3 (bear profile): sum of Net on bear days >= 0 (carry must not lose in bear markets).
- G4 (stress): mean Net under stress > 0.
- G5 (bull profile, reported, not gated): mean Net on bull days and active fraction on bull days.
- PASS = G1 and G2 and G3 and G4 for that cell. Round PASS = at least one cell passes. Otherwise NULL.

## 5. Failure criteria (explicit)
- A cell fails if any of G1-G4 fails. No re-selection after results. Thresholds fixed here.
- Measured real sleeve daily sd must be <= 0.20% (the synthetic assumption). If it is higher, the synthetic MDE does not hold
  and the result is reported as UNDERPOWERED, not PASS or NULL.
- A PASS does not claim to beat buy&hold, does not claim fresh-data validation, and does not establish a strategy.

## 6. Reporting
- Report the power table (section 0), the measured real sd, the 2 cells, G1-G5, regime-by-regime net, and the BTC benchmark.
- Log in registry (track coin, phase L1-A1). Commit prereg, code, and report (path-specific).
