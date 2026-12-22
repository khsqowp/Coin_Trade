# L3 review log (statistics / leak / multiplicity adversary), 2026-12-22 to 12-23

Scope: review requests in trading_data/cache/goal_20261223/review/, and job results in results/w0/. No CONFIRM (2026-12-01+), extension (2026-12-16..21) or closed holdout data was opened. No AWS action. Verdict files are on the server under review/.

## 1. Request reviews (verdict files in review/)

| Request | Round | Verdict | Main points |
|---|---|---|---|
| L1_XS_CARRY (XS v2) | 1 | FIX | Multiplicity sentence missing (cumulative ledger not stated). Spot load read the 2023-11-01 boundary row. Causality test used one fixed cut. B&H reported only at 6 bp. Job dir and run.sh not named. |
| L1_XS_CARRY (XS v3) | 2 | OK | Round-1 items addressed. Selftest re-run: closed form 1.1e-16, causality, oracle 0.98, null 0.00. |
| L1_XS_CARRY_fix | 3 | FIX | NaN cost fix is fail closed and rule-neutral. evaluate() dropped ABORT cells from the Holm family (family shrinks below 16). Also flagged that xs_002 touched the real panel before any verdict. |
| L1_XS_CARRY_fix2 | 4 | OK | Holm family fixed at 16 (ABORT as p=1). Registry rows 367/368 present. Minor: ids stored as strings. |
| L1_XS_CARRY_v4 | 5 | FIX | Base force-close is optimistic: exit at the day-t close, trigger is day-d data. Base must write off the spot leg. "Data accounting only" needs the rejected option stated. Self-test needs a closed form for the forced close. |
| L1_XS_CARRY_v4b | 6 | OK | Base and stress write off the spot leg. No-write-off is diagnostic only. Forced-close closed form 2.2e-16. |
| L1_A3 (prereg 135297dc, engine 1b28bd60) | 1 | FIX | Roll-day settlement rule not in the prereg (old units get the 00:00 settlement, new do not). Engine is consistent: no double credit, no gap. Causality test does not garble the settlement path (st_t, st_r, st_m). Memory about 300 MB per worker at 32 workers. Liquidation threshold 1.145 and K-scaled threshold 9.54% (K=4) verified. ETH QA passes (0.12% missing). |
| L1_A3_preflight (job a3_007) | 1 | PASS | Static: run.sh uses ./data only, imports numpy and stdlib only, no ext/CONFIRM/holdout reference, data 2020-01-01..2023-10-31, job.tar sha matches. Addressed to L4 in the L3 queue; answered here. |

## 2. Result reviews (Task 2)

### xs_006 (XS v4b, 16 cells) on w0
- STATUS exit 0, run.log: selftest all_ok true, round_pass False. sha.log OK.
- Reproduction on the server with the same code (sha 8862654d...) and the same panel (sha 1102ba71...): every field of L1XS_results.json matches the instance output within 1e-9 relative (0 differences over 16 cells). selftest.json identical by hash. Reproduction output: trading_data/cache/goal_20261223/repro_L3_xs006/.
- Outcome: 16/16 cells FAIL. Holm p = 1.0 for all cells. Best cell by ann: L90_K3_m1.0_notbear (-0.67%/yr). Not too good: every cell is negative after the spot write-off.
- Flag (LOW): registry row 370 says "best cell L90_K3_m1.0_always" at -0.7%. By ann the best is L90_K3_m1.0_notbear (-0.67%) vs always (-0.69%). Labelling only.
- Flag (informational): diagnostic no-write-off figures (+6.8 to +13.0%/yr) are large. The spot-leg write-off accounts for the whole gap. They must not appear as a headline. Registry row 370 labels them diagnostic.

### xs_004 (v3, all 16 cells ABORT) on w0
- STATUS exit 0 and "DONE exit=0" in QUEUE_DONE, but every cell is ABORT. The runner exit code does not reflect an all-ABORT run. Flag (LOW): treat an all-ABORT run as a failure in STATUS.

### xs_002 (void, NaN bug) on w0
- STATUS exit 0. Output is all NaN equity. Kept as a bug record. Not reproduced (void by design). Registry row 367 counts it as a trial.

### hello_001
- Smoke job only. No review.

## 3. Multiplicity and denominator notes
- XS trials: v1 through v4b, with runs xs_002 (void), xs_004 (aborted), xs_006 (NULL). Registry rows 367-370.
- A3 prereg states the cumulative denominator (7,263,586 shared plus L1 cells after 2026-12-16) and keeps the screen-level label. Holm over the K cells only. Acceptable as screen-level, not a cumulative correction.

## 4. Open items for the lanes
1. A3: add addendum 2 (roll-day settlement rule), add the causality garble of st_t, st_r, st_m, and check instance RAM before a 32-worker run (or cap the pool). Re-verdict needed before the real run.
2. XS: no open review item after v4b. The registry label fix (best cell) is cosmetic.
3. Runner: all-ABORT should give a non-zero STATUS.

## 5. A3 job a3_007 on w1 (result review, 2026-12-23)

- STATUS exit 0, sha.log OK (job.tar 6d31072b...). run.log: workers 32. selftest all_ok true (fill closed form 0.0, delay closed form 1.1e-16, liquidation boundary both sides, causality all, oracle C1 pass rate 0.94 (>= 0.80), null any-pass 0.0). round_pass False.
- Reproduction (driver repro_L3_a3/drv.py in trading_data/cache/goal_20261223/): the deterministic metrics (ann, stress_ann, mdd, breaches, switches, sub-years) of all 4 cells match the instance output exactly. The oracle was NOT re-run (one attempt only). The bootstrap p-values were not compared (B differs in the reproduction).
- Cells: C1 ann 9.06% (stress 8.91%), C2 7.92%, C3 10.97% (stress 10.88%), C4 10.18%. Threshold 9.54%. Breaches: C1 16, C2 16, C3 75, C4 75. No cell passes G1 to G6. C3 passes G1, G2, G3, G5, G6 and fails only G4 (75 breaches). Round NULL under the prereg.
- Too-good check: mdd about -0.2%, Holm p about 0.001 to 0.004, which looks strong. It is not a leak by the checks above (causality test, closed form, delayed-fill test). The G4 breach count is the binding gate, and the prereg is clear on it.
- One-episode dependence: 2021 contributes most of the return (C1 2021 20.0%, leave-one-year-out 2021 drop gives 4.7%). 2023 is 0.0 exactly for C2 and C4 (gate off all year, plausible from the funding series).
- Regime concentration: bull days sum about 0.25 of the C1 daily-return sum versus bear 0.018 and sideways 0.017. The return is concentrated in bull-funding periods. Report this with the result.
- Survivorship: none. The universe is BTC and ETH only.
- Note for the report: keep the screen-level label. No cell is G. G4 is the binding gate.

## 6. A4 job a4_009 on w1 (result review, 2026-12-23) and final reviews

Reviews in this block (verdicts in review/): L1_A4 FIX (margin rule verified; YES/NO criterion undefined; sleeve-level test missing), L1_A4_preflight PASS, L1_A4_r2 FIX (oracle ran before the closed-form/causality gate, consuming the one attempt), L1_A4_r3 OK (gate in place, main exits 2 on failure, tar members clean).

- STATUS exit 0. run.log: workers 32. selftest all_ok true (entry and hold closed form 1.1e-16 and 0.0, forced top-up and release identity 0.0, margin 2.2e-16, liquidation boundary both sides, causality, oracle C1 pass rate 1.0, null any-pass 0.0). round_pass False.
- Reproduction (repro_L3_a4/drv.py, same A4_job.py sha b8a7c8b5..., same data): ann, stress_ann, mdd, breaches, topups, releases, rebal_notional, hg_ann, rolls, cost, funding and sub-years match the instance output for C1 and C3 exactly. The oracle was NOT re-run.
- Cells: C1 ann 7.42% (stress 6.88%), HG 2.00%, breaches 0, G1 fails (threshold 8.34%), HG fails. C3 ann 8.09% (stress 7.68%), HG 1.38%, breaches 0, G1 fails (8.09% < 8.34%), HG fails. Round NULL. No cell passes G1 and HG.
- Too-good check: zero liquidation breaches and mdd about -0.2% are the design intent (top-up and release keep margin at 1.0). Breach-free is not an artifact of the test: ident_err and margin_err are 0.0 at every event, and the forced top-up and release run through sleeve(). Nothing looks too good. The HG hurdle is the binding gate (2022-23 about 1-2%/yr).
- One-episode dependence: 2021 contributes most (C1 2021 16.8%). Same pattern as A3.
- Process flag: the A3 engine selftest ran the oracle before the closed-form and causality gate (same flaw as A4 round 2). a3_007 passed anyway, so no harm, but do not reuse that ordering.

## 7. Reproducibility summary (all jobs reviewed)
- xs_006: full 16-cell JSON reproduced, 0 differences.
- a3_007: deterministic metrics of 4 cells reproduced exactly (no oracle re-run).
- a4_009: deterministic metrics of 2 cells reproduced exactly (no oracle re-run).
- xs_004 (all ABORT, exit 0) and xs_002 (void, NaN) not reproduced; bug records only.

## 8. Open items
1. Runner: an all-ABORT run should give a non-zero STATUS.
2. Registry row 370: "best cell" label is off (L90_K3_m1.0_notbear is best by ann).
3. Lane must write the A4 report with the YES/NO line (criterion: YES iff some cell passes HG, here NO) and the best HG value (2.00%).
