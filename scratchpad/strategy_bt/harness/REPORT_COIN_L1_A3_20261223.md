# REPORT COIN L1 A3 (2026-12-23): BTC/ETH delta-neutral funding carry with a 1.2x collateral buffer, K=4 cells. CLOSED NULL.

Status: SCREEN-LEVEL, lane closed. No cell passes all gates (prereg A3 section 7). Not G. Not evidence of beating buy&hold.

## Prereg chain (all frozen before the strategy ran on real values)
- Base (pre-addendum) sha256 221dbc6ef25d8435110a8c48766ca4c8fde3f147ecfd2359124933158d09f9b0 (PREREG_COIN_L1_A3_20261223_base.md).
- Addendum 1 (data handling: settlement minute rounding, mark fallback to perp open, ETH rule) sha256 135297dcb7d272caa0b073f49208e7e1ace77d41894627316182926252d314cc (_add1.md).
- Final v2 (addendum 2: roll-day crediting, causality on settlements, memory cap) sha256 0f779ff44661ebb7eac8f4438b0234cd37baf5753151090feb697cb62dbecdaf (PREREG_COIN_L1_A3_20261223.md). The job ran this version.
- Engine A3_engine.py sha256 646683a125d9bc248ec7c26e2e5a033c914025bd949cb885dad147e70617b89d. Prep A3_prep.py sha256 03398993cac3f8e0f843ea84a4b2d39f5f87642795b008bafbf0aa3a75031329.

## Data (ranges and QA)
- Store: trading_data/external/crypto/binance. Months 2020-01..2023-10 only (funding, UM perp, mark), BTC spot 2019-01..2023-10 for the regime rule only. No month >= 2023-11 was opened.
- Pre-2020 perp and funding does NOT exist in this store (earliest UM perp and funding file is 2020-01). The sample therefore has about 3.3 years of trading (2020-07-01..2023-10-31, 1,218 days), not 4.
- QA: BTC spot 2325 missing minutes of 2,016,000 (0.12%); ETH 2326 (0.12%). Perp 0 missing. 1400 of 1400 days with 3 settlements. Settlement mark fallback to perp open of the same minute: BTC 24 of 4200, ETH 6 of 4200. ETH rule (<= 1% missing, >= 99% of days with 3 settlements) PASSES, so K = 4.
- d1 cross-check: BTC perp daily close and daily funding sum match the d1 panel (2020-11-01..2023-10-31) exactly.
- Consumed status: spot 2020 and earlier TRAIN-reused (A1, A2 and XS). Perp and funding for 2020-01..2020-10 are new to the carry lane; 2020-11+ was used by A2 and XS.

## Oracle and causality (ONE official attempt: job a3_007, 50 + 50 seeds, B = 1,000,000)
- Closed form: fill 0.0 error; delayed fill 1.1e-16; liquidation boundary: breach below 1.145 = no, above = yes.
- Causality: 5 seeds, random cut, all 4 cells, settlement rates and marks after the cut garbled: PASS.
- Planted edge (settlement funding mean 0.00025): C1 passes all gates on 94% of seeds (threshold >= 80%): PASS. Null (zero-mean funding): any-cell pass 0.00 (threshold <= 10%): PASS.
- Note: before the review, I ran code-path smoke tests on synthetic data only (B = 2000, 4 seeds). They were not the verdict. They used the same code.

## Result (real panel, prereg section 7, threshold T(4) = 9.54%/yr)
| cell | ann net | stress | MDD | breaches | G1 | G2 | G3 | G4 | G5 | G6 | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 BTC, theta 1e-4 (primary) | 9.06% | 8.91% | -0.2% | 16 | FAIL | pass | pass | FAIL | pass | pass | 0.0017 |
| C2 BTC, theta 2e-4 | 7.92% | 7.77% | -0.2% | 16 | FAIL | FAIL | pass | FAIL | pass | pass | 0.0039 |
| C3 BTC+ETH, theta 1e-4 | 10.97% | 10.88% | -0.1% | 75 | pass | pass | pass | FAIL | pass | pass | 0.0036 |
| C4 BTC+ETH, theta 2e-4 | 10.18% | 10.11% | -0.1% | 75 | pass | FAIL | pass | FAIL | pass | pass | 0.0039 |

- Round PASS: none. C3 misses only G4 (liquidation). C1 misses G1 (by 0.5 point) and G4.
- Sub-year (C1): 2020-H2 +13.4%, 2021 +20.0%, 2022 +1.8%, 2023 +3.2%. C3: 2020-H2 +18.0%, 2021 +26.3%, 2022 +1.1%, 2023 +2.4%. C4 2023 = 0.0% (not positive).
- Switches: 14 quarterly decisions for every cell (4 per year).

## Why liquidation fails (the decisive mechanism, verified)
- The rule keeps the perp collateral fixed at 1.2x notional between fills, with no top-up from the spot leg (prereg section 5). A short that rises more than about 114.5% above its fill open is a breach.
- BTC rose about 173% within the quarter after the 2020-10-01 fill (breach on 2020-12-31). ETH rose about 117% after the 2020-07-01 fill and about 178% after the 2021-01-01 fill. These are real intra-quarter moves, not data errors.
- So the 1.2x collateral is not enough for a quarterly hold without a top-up. The G4 failure is a design result. It is not a funding result.
- Carry itself is fine: the spot and perp legs are delta-neutral, and the MDD is about 0.1 to 0.2%.

## Regime and funding (C1; C3 in JSON)
- Regime (BTC rule): bull 626 days, sum of daily returns +25.4%; bear 331 days, +1.75%; sideways 261 days, +1.74%.
- BTC funding, daily sum: 2020 mean 0.00047 (share positive 86%), 2021 mean 0.00084 (92%), 2022 mean 0.00011 (80%), 2023 mean 0.00017 (91%). The carry return is concentrated in 2020-21. 2022 was weak.
- Robustness (C1): quarterly phases (90 offsets) annualized net min 8.0%, median 8.8%, max 10.0%; 10% of phases reach 9.54%. Start dates 2020-07..2021-06: min 3.7%, median 8.4%. Leave-one-year-out: dropping 2021 gives 4.7%; dropping 2022 gives 12.3%. C3 leave-2021-out 5.0%.

## Why the lane is closed, not extended
- The prereg is frozen. Its rule (fixed collateral, no top-up) fails G4 for both cells that approach the claim. Changing it now (for example adding a spot-to-perp margin top-up) would be a new hypothesis chosen after a G4 failure. That is a post-hoc rule change, so it is not run here.
- If the coordinator wants that variant, it needs a new prereg (A4) with its own cells, K, and disclosure. It would still be screen-level on consumed data, and its MDD and liquidation rule would need a fresh oracle.
- Carry remains dependent on the 2020-21 funding regime (LOYO and 2022-23 weakness).

## Trial accounting (registry)
- Registry 371 (A3 prereg, pending). New row for this result. Cumulative denominator 7,263,586 (shared, 2026-12-16) plus L1 cells after that date, disclosed in section 0 of the prereg.
- Prior L1 trials: A1 362, A2 364, XS 367-370 (xs_002 void, xs_004 aborted, xs_006 NULL).

## Caveats
- Screen-level on consumed data. A PASS would still need a fresh-data prereg.
- Base cost 6 bp per leg is below a typical 10 bp spot taker fee. The 12 bp stress is included.
- Funding-settlement timing is exact (settlement minutes). Two substitutions are documented (mark fallback 0.6%/0.1% of settlements, and ms-to-minute rounding).
- Cash earns 0. No external yield on idle equity is assumed (idle equity is about 55% of the book at 1.2x collateral).
