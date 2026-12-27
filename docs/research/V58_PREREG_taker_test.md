# V58_PREREG_taker_test: one-shot confirmation of F17 on coin data 2023-11-06..2026-05-31

Status: prepared 2026-12-27 on the server. NOT RUN. The test runs only after the user writes docs/research/V58_TEST_APPROVAL.txt. This prep does not create that file.
Runner: scratchpad/strategy_bt/harness/V58_taker_test.py (sha256 prefix 44c8706d9d8b9f82). Engine: forward_score_taker.py (F17, sha256 prefix 204ca3b55651c5b7), which is the V42 rule.
Output when run: trading_data/cache/v58_test/results.json. Written once; the runner refuses to run a second time.

## 1. Rule (fixed, no change from F17)
- Config: V42 C_W28_K10_s+. Signal at close t: mean of the daily aggressive-buy share s = taker buy quote volume / quote volume over the last 28 calendar days, all 28 required.
- Universe at t: point-in-time top 45 by 30-day median quote volume (FSR.pit_mask, level f12). USDT-M perpetuals only, after the V25 exclusions (ROT_orderlevel.why_excluded). The contract class must be PERPETUAL.
- Position: long top 10 at +0.5/10 each, short bottom 10 at -0.5/10 each. Rebalance every 7 days from 2020-03-01. Constant weights between rebalances.
- Fill: next open (L=1). Sensitivity: one day later (L=2).
- Cost: one-way 10bp and 20bp per unit traded. Funding charged from the archive (sum of 8h prints per day).
- Exit: a held name with no later open exits at its last close, with cost (F17 rule, not the V42 zero-earn rule).

## 2. Data window (the seal)
- Archive files are chosen by file name: months 2023-09 through 2026-05 only. Loaded rows are clipped at 2026-05-31.
- Returns are evaluated for 2023-11-06 through 2026-05-30. The 2026-05-31 open is the last one used. Positions before 2023-11-06 come from the same rule. They use only history before the window.
- NOT opened: any file or row from 2026-06-01 on. That includes the archive months 2026-06 to 2026-11 and the forward store from 2026-12 (F17 forward, which runs separately and is not touched here).
- The forward store is not read by V58 (funding is read from the archive only, by file name).
- Universe note: the TEST universe is the F17 live definition (perp + why_excluded + contract class PERPETUAL). The TRAIN dry run uses the V42 panel universe (232 symbols). V44 found that the two can differ by one symbol. The runner refuses if any symbol in the PIT lookback has no known contract class.

## 3. Pass criteria (fixed now)
All four must hold for PASS. Window totals are compounded net returns over 2023-11-06..2026-05-30.
- P1 (F17 rule 1): net total > 0 at 10bp AND at 20bp, next-open fill.
- P2 (F17 rule 2): net total > 0 at 10bp, fill one day later.
- P3 (F17 rule 3): one-sided t-test on 7-day block net returns at 10bp, next open: p < 0.05. Only blocks that lie fully inside the window count (partial edge blocks dropped). 133 full blocks are expected.
- P4 (added here, stricter than F17): net total > 0 at 10bp, next open, in BOTH sub-windows: A = 2023-11-06..2024-12-31 and B = 2025-01-01..2026-05-30. This blocks a pass from a single lucky stretch.
- Data quality gate (not a pass criterion): zero held name-days with a missing open (not counting delisting exits), and zero held name-days without funding, inside the window. If it fails, the verdict is INVALID, not PASS or FAIL. Nothing is re-run to fix it.
- Reproduction gate: the runner first runs the TRAIN dry run with the same code. It must give V42's H1 +165.8% and H2 +47.1% (10bp, next open, within 0.05 pp). Otherwise the test is not run.

Verdicts: PASS = all of P1 to P4 and the data-quality gate. FAIL = data-quality gate passed and any of P1 to P4 fails. INVALID = data-quality gate or reproduction gate fails.
One config, one window: no multiplicity correction is needed beyond the single p < 0.05 test.

## 4. What a fail means
- The frozen rule does not show a confirmed edge in this window. The lane closes for this rule. No re-tuning, no other config, no re-run of this window.
- A fail does not prove there is no edge. Power is limited (section 5). A true effect below about 1.56 annualised Sharpe would pass with less than 80% probability.
- The 2026-06 onward data stays sealed. Any later look needs a new prereg and the user's approval.

## 5. Power estimate (from TRAIN, dry run output, no window data read)
- Window: 133 full 7-day blocks (2023-11-06..2026-05-30).
- TRAIN per-block effect: d = t / sqrt(n) = 2.80 / sqrt(191) = 0.203 per week (full-block variant; V42's own block test gives t = 2.833, n = 192, p = 0.0026). Annualised Sharpe equivalent: 1.46.
- Power of P3 (one-sided, alpha 0.05) if the true effect equals the TRAIN estimate: 0.75.
- Power if the true effect is half the TRAIN estimate: 0.32.
- Effect detectable at 80% power: d = 0.217 per week, annualised Sharpe 1.56.
- The TRAIN estimate is the best of 12 configs, after several hundred tried in this project, so it is probably high. Real power is likely lower. P4 lowers the pass chance further, so the full-rule power is below the P3 figure.
- The window can confirm an effect about as large as the TRAIN estimate. It cannot reliably confirm a smaller one.

## 6. Known problems that a pass does not fix (from V42_RESULT, V44_RESULT, V50_RESULT)
- V44 T8 (spot out-of-sample, 2018-2019) BROKEN: negative in 2019 at every cost level tested. Not resolved by this test.
- V44 T1 (reproduction) BROKEN as first written, then corrected in an addendum: the runner used the wrong exclusion rule. V42 stands.
- V42 H1 is very large for a dollar-neutral book. V44 T5 and T6 (concentration, capacity) survive, but the tails are fat. V50: fill cost p90 up to 529bp on the 24h window; short-squeeze upper bounds are large in 2020-2021.
- Gate G stays 0 regardless of the result. Any use beyond this test needs a new prereg and the user's approval.

## 7. Guards in the runner
- Refuses without docs/research/V58_TEST_APPROVAL.txt. It does not create that file.
- Refuses if results.json already exists (one shot).
- File names filtered to 2023-09..2026-05 before any read. Rows clipped at 2026-05-31. Forward store not read.
- Runs with TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data only, through safe_run.
- Registry and ledger: not written by this prep. After any run, log it through scripts/research/registry.py before reading results.

## 8. Results
Not run. Pending the user's approval.
