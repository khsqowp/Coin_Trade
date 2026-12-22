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
