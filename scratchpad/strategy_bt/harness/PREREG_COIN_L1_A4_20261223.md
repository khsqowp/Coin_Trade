# PREREG COIN L1 A4 (2026-12-23): delta-neutral BTC/ETH funding carry with a PRE-FIXED spot-to-perp top-up and release, K <= 2

Status: FROZEN before any run on real values. Any later change = new prereg. Sha256 recorded in PREREG_COIN_L1_A4_20261223.sha256 before the first run.
Label: SCREEN-LEVEL on TRAIN-reused data (spot 2017-08..2023-10, perp and funding 2020-01..2023-10 used by A3 and earlier rounds). A PASS is a candidate for a fresh-data prereg. NOT G. Not evidence of beating buy&hold.

## 0. Prior trials and cumulative denominator (disclosed)
- A1 (registry 362), A2 (364, REJECT G4 leverage 2x), A3 (371 prereg, 372 NULL: C1 9.06%/yr fails G1 and G4; C3 10.97%/yr fails only G4 with 75 breach days, the intra-quarter rallies of BTC +173%, ETH +117% and +178%).
- XS chain (367-370): v1 bb9459e8, v2 b76a867c, v3 90490aa2, v4a 926c239c, v4b aaa3c323; xs_002 VOID, xs_004 ABORT, xs_006 NULL.
- Cumulative denominator: shared TrialLedger 7,263,586 cells (DENOMINATORS.md, 2026-12-16) plus all L1 cells after that date (A1, A2, XS 16 cells x 3 attempts, A3 4 cells, A4 2 cells). Recorded in the A4 registry row. Screen-level: no correction is applied beyond this round's K = 2 (threshold and Holm).
- A4 is a design response to A3's G4 failure. The margin numbers below were fixed in advance, not tuned on returns. A4 uses the same data and the same return gates as A3, plus one new HARD gate (section 5, HG) that addresses A3's finding that return sits in 2020-21.

## 1. Data (fixed, same as A3)
- trading_data/cache/goal_20261223/a3/ (A3_BTCUSDT.npz, A3_ETHUSDT.npz, A3_btc_regime.npz, A3_qa.json) from A3_prep.py. Days 2020-01-01 (idx 0) to 2023-10-31 (idx 1399). Trading 2020-07-01 .. 2023-10-31 (1,218 days). Settlements at 00:00, 08:00, 16:00 UTC, rounded to the minute; marks from the mark kline or, if missing, the perp 1m open of the same minute (A3 addendum 1).
- ETH inclusion: A3_qa.json passes (K = 2 requires ETH only for C3).
- Not read: CONFIRM (2026-12-01+), extension (2026-12-16..21), 2023-11+ holdout, sealed (2026-06+), any tick data.

## 2. Structure, capital and the margin rule (fixed)
- Per sleeve (BTC; BTC sleeve in C3 is separate, each with own equity E_s and gate). Holding = spot long u units and perp short u units (delta-neutral).
- At entry (fill at the open, base) with sleeve equity E_s: u = E_s / (S_open + P_open). Spot notional u S; perp collateral (account) C = u P_open. So the capital is the spot notional plus the perp account: total E_s = u (S + P). Notional / capital = 1/2, so the return on capital is about half the funding yield. No idle reserve; cash earns 0.
- Perp account (isolated margin): C plus unrealized PnL since the last reference. Reference price P_ref = perp close at the last rebalance (or entry open).
- Margin ratio at close t: m_t = (C + u (P_ref - P_t)) / (u P_t).
- Trigger (fixed): top-up if m_t < 0.60; release if m_t > 1.60.
- Top-up or release action at close t (fixed formula): realize the perp PnL into the account (A = C + u (P_ref - P_t)); set delta = (u P_t - A) / (S_t + P_t) (target margin 1.00). Then:
  - delta > 0 (top-up): sell delta spot and close delta of the short. Sale proceeds go into the perp account (spot-to-perp transfer). New units u' = u - delta; C' = A + delta S_t - cost; P_ref = P_t. Clamp delta <= u.
  - delta < 0 (release): buy |delta| spot from the perp account and open |delta| short. New units u' = u + |delta|; C' = A - |delta| S_t - cost; P_ref = P_t.
- Breach test (liquidation): at each day, with the intraday high H_k and the sleeve's account before any action that day: breach if C + u (P_ref - H_k) <= 0.055 x u x H_k (0.005 maintenance plus 0.05 safety). Any breach = that cell FAILS G4.
- Delta neutrality is preserved by every top-up and release (both legs move by the same |delta|). Any residual difference is a bookkeeping error and aborts the run.

## 3. Rule and cells (K = 2, fixed)
- Quarterly decisions (1 Jan, 1 Apr, 1 Jul, 1 Oct UTC). Gate: trailing 180-day mean of the daily funding sum (3 settlements) over [d-180, d-1] > theta, theta = 1e-4 per day. Gate on: full close of the old position at the open, then open at the open of d (base). Gate off: flat.
- Cells: C1 = BTC sleeve (E_s = E). C3 = BTC and ETH sleeves, each with its own gate and E/2, no re-split. K = 2, threshold T(2) below.
- Stress: all decisions and all top-up/release actions execute one day late (a decision at d fills at the open of d+1; a trigger at close t acts at close t+1), at 12 bp per leg.
- Costs (base 6 bp per leg, stress 12 bp): applied to all notional moved: full close and full reopen at each roll (entry and exit, both legs), and delta on each top-up or release.
- Funding (exact, A3 rule): on a switch day the OLD units are credited the 00:00 settlement and the NEW units are credited settlements strictly after the open. Held-through days: all three settlements. Funding = rate x u x mark (short receives when rate > 0).

## 4. Capital drag and rebalancing cost (fully counted)
- The return on equity E_s is the net P&L (funding, basis, costs, top-up costs) divided by equity. Equity includes the perp account, so there is no hidden idle capital.
- Notional is half of equity, so the funding yield on equity is about half of the notional yield. This drag is in the reported numbers, not added back.
- Top-up count, release count and total rebalance notional are reported per cell.

## 5. Gates (ALL must hold for a cell PASS)
- G1 (claim): whole-sample annualized net return on E_s >= T(2) = 7.0% x z(0.025)/z(0.05) = 8.34%/yr.
- G2 (sub-years): positive annualized net return in each of 2020-H2 (2020-07-01..12-31), 2021, 2022, 2023 (Jan..Oct).
- G3 (drawdown): max drawdown of E >= -10%.
- G4 (liquidation): zero breaches (section 2).
- G5 (stress): whole-sample annualized net return under stress > 0.
- G6 (significance): stationary bootstrap over days (block 20, B = 1,000,000 draws, seed 20261223), recentered, one-sided p for mean daily return > 0, Holm over K = 2 cells; adjusted p <= 0.05.
- HG (HARD, new in A4): annualized net return over 2022-01-01..2023-10-31 is >= 3.0%/yr (pre-fixed floor). This addresses the A3 finding that the return concentrates in 2020-21 (leave-2021-out 4.7%; 2022 +1-2%; 2023 0-3%). HG is not a robustness item: failing HG fails the cell.
- ROUND PASS = at least one cell passes G1..G6 and HG. Otherwise CLOSED NULL. The lane closes for good if A4 fails. No re-selection, no threshold changes.

## 6. Robustness (reported, not gates)
- All 90 roll phases (decision schedule shifted 0..89 days, 90-day spacing), all 365 start dates in 2020-07-01..2021-06-30 (returns truncated at 2023-10-31), leave-one-year-out (drop each of 2020-H2, 2021, 2022, 2023).
- Regime profile (BTC rule as in L1 prereg): bull, bear, sideways days and sums.
- Funding by year (BTC and ETH): mean, median, share positive.
- Funding regime caveat (mandatory in the report): state whether there is any evidence that carry pays in a low-funding regime. Define low-funding as 2022-01..2023-10 (BTC funding mean below 0.00020 per day in 2022 and 2023). The verdict line must say YES or NO with the HG value.

## 7. Self-tests (synthetic only, must pass BEFORE the real panel)
- Closed form, fill: one pair, no switch, price moves, funding after the open only (exact to 1e-9).
- Equity identity: at every top-up and release, equity before = equity after + the cost on moved notional (error <= 1e-9). Delta neutrality holds after each step (|u_spot - u_perp| = 0).
- Liquidation boundary: breach iff C + u(P_ref - H) <= 0.055 u H (both sides tested).
- Delayed execution (stress): decision at d holds nothing on d; a trigger at close t acts at close t+1.
- Causality: all cells, 5 seeds, random cut, garbage after the cut (prices, funding, settlement rates, marks): equity up to the cut identical.
- Oracle (planted edge, ONE attempt, 50 seeds, B = 1,000,000): planted funding 0.00020 per settlement (about 1.3 x T(2)); cell C1 must pass G1..G6 and HG on >= 80% of seeds. Null (zero-mean funding noise, sd 0.00015): any-cell PASS rate <= 0.10.
- Any self-test or oracle failure = the lane stops; no real result.

## 8. Reporting
- JSON out/L1A4_results.json, report REPORT_COIN_L1_A4_20261223.md (with the funding-regime caveat and the explicit YES or NO verdict line), registry row (cumulative denominator), commit.
- No CONFIRM, extension, holdout (2023-11+) or sealed read.

## 9. Addendum 1 (written after L3 FIX on the A4 review, BEFORE the oracle attempt and before any real-data output; base kept as PREREG_COIN_L1_A4_20261223_base.md)
- Funding-regime verdict criterion (fixed now): the verdict line is YES if and only if at least one cell passes HG (2022-01-01..2023-10-31 annualized net return on base E >= 3.0%/yr). Otherwise NO. The report must also state the best HG value across the cells. HG uses base returns (not stress).
- Sleeve-level self-test (added to section 7, must pass before the oracle): a synthetic path forcing one top-up (both legs +70%, margin falls below 0.60) and one release (both legs back down, margin above 1.60). Checks at each action: equity before minus equity after equals the cost on moved notional (error <= 1e-9); the pre-cost margin after the action equals 1.00 (error <= 1e-9); the per-sleeve funding and price P&L identity holds. The engine records these events and reports the maximum identity error for each cell.
- ETH: C3 always runs in the code; the A3 QA rule passes, so ETH is included (no effect on the rule).
