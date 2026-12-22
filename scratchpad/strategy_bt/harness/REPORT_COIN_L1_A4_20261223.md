# REPORT COIN L1 A4 (2026-12-23): delta-neutral BTC/ETH carry with a pre-fixed spot-to-perp top-up and release, K = 2. CLOSED NULL, lane closed for good.

Status: screen-level, on TRAIN-reused data. No cell passes. Not G. Not evidence that carry beats buy&hold.

## Prereg chain (sha256)
- Base (pre-addendum) 47122e7f8cd248fe9a30e25b89be623f6f5a6ba828f6257b5a3e46880cd91163.
- Final (addendum 1: funding-regime criterion, sleeve-level tests, ETH note) 109532cd1af1143342de4cf4a9fd2151235db3d528f35dd0387d4996bd065773. The job ran this version.
- Job file A4_job.py (single file: A3 helpers + A4 engine) b8a7c8b5b8f50b52a12b3a7848ec42c56afb03141d4c3718832e85a35219eaaa. Job tar ed7a52c6383c9e758f952140a8904312c23754def1ea912170e52a9a245daee1.

## Prior trials and denominator (disclosed)
- A1 362; A2 364 (REJECT, 2x leverage); A3 371 (prereg), 372 (NULL: C1 9.06%, C3 10.97% with 75 liquidation breach days); XS chain 367-370 (v1-v4b; xs_002 void, xs_004 aborted, xs_006 NULL).
- Cumulative denominator: 7,263,586 (shared, 2026-12-16) plus all L1 cells after that date (A1, A2, XS 16 cells x 3 attempts, A3 4, A4 2). Screen-level; threshold and Holm use K = 2 for this round.

## Design response to A3's G4 failure (fixed in advance)
- Perp collateral starts at 1.0x notional (entry account = u P). Top-up when the margin falls below 0.60; release when it rises above 1.60; target 1.00. Top-up sells delta spot and closes delta of the short (delta-neutral), proceeds move into the perp account; release is the reverse.
- Breach test at the intraday high: C + u(P_ref - H) <= 0.055 u H.
- Costs: 6 bp per leg on moved notional (full close and reopen at each roll; delta on each top-up or release). Stress: 12 bp plus one-day delay for decisions and actions.
- Hard gate HG (new): 2022-01-01..2023-10-31 annualized net return >= 3.0%/yr, base returns.

## Oracle and self-tests (ONE official attempt: job a4_009, 50 + 50 seeds, B = 1,000,000)
- Closed form: entry 1e-16; hold 0; forced top-up and release (both legs +70% then back): identity error 0, pre-cost margin error 0, both actions seen; liquidation boundary both sides: PASS.
- Causality (5 seeds, both base and stress): PASS.
- Planted edge (funding 0.00020 per settlement): C1 passes G1-G6 and HG on 100% of seeds (threshold 80%): PASS. Null: any-cell pass 0.00 (threshold 10%): PASS.
- Disclosure: before the L3 review I ran code-path smoke tests on synthetic data only (B = 2000, 4 seeds) and a closed-form test run. They are not the verdict. The A3 self-test ordering (oracle before closed-form gate) was corrected for A4 and is noted in the L3 verdict. A3 had already run with its oracle passing.

## Real-panel result (BTC trading 2020-07-01..2023-10-31; C3 adds ETH)
| cell | ann net | stress | MDD | breaches | top-ups / releases | rolls | HG 2022-23 | G1 | G2 | G3 | G4 | G5 | G6 | HG |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 BTC, theta 1e-4 | 7.42% | 6.88% | -0.3% | 0 | 13 / 5 | 14 | 2.00% | fail (T = 8.34%) | pass | pass | pass | pass | pass | fail |
| C3 BTC+ETH, theta 1e-4 | 8.09% | 7.68% | -0.2% | 0 | 28 / 15 | 28 | 1.38% | fail | pass | pass | pass | pass | pass | fail |

- Sub-years C1: 2020-H2 +9.9%, 2021 +16.8%, 2022 +1.6%, 2023 +2.6%. C3: 2020-H2 +13.1%, 2021 +18.8%, 2022 +0.9%, 2023 +2.0%.
- Costs: total cost about 2.2% of equity for C1 and 2.2% for C3 over the sample; rebalance notional 5.5 (C1) and 7.0 (C3) equity-units cumulative. Runtime identity error 2e-16 and margin error 2e-16.
- Round PASS: none. The liquidation fix works (0 breaches), but both cells miss G1 and HG.
- Robustness (not gates): C1 across 90 roll phases 6.3%..7.5% (0 phases above 8.34%); start dates 3.0% (min) to 7.0% (median); leave-one-year-out: drop 2021 gives 3.7%, drop 2022 gives 10.0%, drop 2023 gives 9.1%.
- Regime (C1): bull 626 days, sum +21.1%; bear 331 days, +1.4%; sideways 261 days, +1.4%.
- Funding (BTC daily funding sum, mean): 2020 0.00047, 2021 0.00084, 2022 0.00011, 2023 0.00017.

## Funding-regime verdict (criterion fixed in addendum 1)
- Criterion: YES iff at least one cell has HG >= 3.0%/yr. Best HG = 2.00% (C1).
- VERDICT LINE: NO. Carry remained positive in the low-funding years 2022-2023 (about +1% to +2.6% per year net on equity), but no cell reaches the 3.0%/yr floor. The evidence that carry still pays in the low-funding regime is weak: it is positive, small, and not above the pre-set bar.
- The return concentrates in 2020-21 (funding mean 0.00047 to 0.00084 per day). Dropping 2021 leaves 3.7% for C1.

## Why the lane is closed
- The prereg rule is frozen. A4 fails G1 and HG in both cells. Per the coordinator's instruction, A4 failing closes the lane for good. No A5 or threshold change is run.

## Caveats
- Screen-level, consumed data; a PASS would still need a fresh-data prereg. No PASS was reached.
- 1.0x collateral with the top-up rule reduces notional (and funding income) on rallies; this is the drag that cuts G1 below the 8.34% bar. The drag is counted, not added back.
- Cash earns 0. Base cost 6 bp per leg is below a typical 10 bp spot taker fee; the 12 bp stress is included.
- Funding settlement timing is exact (A3 prep, minute-rounded); mark fallback 24 BTC and 6 ETH settlements.
