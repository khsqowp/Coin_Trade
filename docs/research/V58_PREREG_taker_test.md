# V58_PREREG_taker_test: one-shot confirmation of F17 on coin data 2023-11-06..2026-05-31

Status: prepared 2026-12-28 on the server. NOT RUN. The test runs only after the user writes docs/research/V58_TEST_APPROVAL.txt, which this prep never creates.
Runner: scratchpad/strategy_bt/harness/V58_taker_test.py (sha256 prefix 792f376364a8174a). Backfill: scratchpad/strategy_bt/harness/V58_backfill.py (sha256 prefix 9d29cf594cb1ecb0). Engine: forward_score_taker.py (F17 with A2 fixes, sha256 prefix d65c4bf664ff74d2).
Outputs: cache/v58_dq/ receipts (data-quality only, any number of times); cache/v58_test/results.json (written once).

## 0. Order (enforced by the runner)
1. --dq-only (approval needed for this window). Prints data-quality counts with the full symbol and date lists. No return numbers. Writes a receipt with the manifest sha256 at that time.
2. Backfill for the test window (approval needed). Recorded in the manifest with status ok.
3. --dq-only again. Its receipt must pass and must carry the current manifest sha256.
4. The test run. Refuses unless: the approval file exists; results.json does not exist; the latest dq-only receipt for the test window passed and matches the current manifest; the manifest records a successful backfill job ending 2026-05-31; and the V42 reproduction passes (silent).
Any backfill after step 3 invalidates the receipt; step 3 must then be repeated.

## 1. Rule (F17 rule, no change to the signal)
- Config: V42 C_W28_K10_s+. Signal at close t: mean of the daily aggressive-buy share s = taker buy quote volume / quote volume over the last 28 calendar days, all 28 required.
- Universe at t: point-in-time top 45 by 30-day median quote volume (FSR.pit_mask, level f12). USDT-M perpetuals after the V25 exclusions (ROT_orderlevel.why_excluded). A symbol with unknown contract class is kept as PERPETUAL (V42/V25 rule; the unknown-type base list still applies inside why_excluded).
- Bars: each symbol is cut at its last bar with quote volume > 0. Flat zero-volume bars after delisting are not trade.
- Position: long top 10 at +0.5/10 each, short bottom 10 at -0.5/10 each. Rebalance every 7 days from 2020-03-01. Constant weights between rebalances.
- Fill: next open (lag 1). Sensitivity: one day later (lag 2). A target whose fill day has no open (or open <= 0) gets weight 0 (F17 A2).
- Cost: one-way 10bp and 20bp per unit traded. Funding: daily sum of 8h prints.
- Exit: a held name with no later open exits at its last close, with cost (F17 exit rule).

## 2. Inputs and the seal
- Archive files are chosen by file name: months from 60 days before the window start to the window end month. The test loads 2023-09..2026-05. Rows are clipped at 2026-05-31. Return days 2023-11-06..2026-05-30.
- Not opened: any file or row from 2026-06-01 on, including archive months 2026-06 to 2026-11 and the forward store (F17 forward, run separately).
- Backfill: free public Binance USDT-M REST (/fapi/v1/klines 1d and /fapi/v1/fundingRate, no key, no paid data). Files under external/crypto/binance_backfill/<kind>/<SYM>__<START>__<END>.csv. MANIFEST.json records every job with status ok, error or stopped, written after each job.
  - Any job ending after 2026-05-31 is refused, with or without approval (sealed period).
  - Any job ending on or after 2023-11-06 needs the approval file. Checked before any network call.
  - A non-403/429 error on one job is recorded with its error and the run continues. HTTP 403 or 429 stops the run.
- The runner uses a backfill file only where the archive has no value (missing daily bar or open; day with no archive funding print). Archive values are never overwritten. Backfill files are used only if their END is on or before the window end (name-based filter).

## 3. Pass criteria (fixed now)
PASS needs all four. Window totals are compounded net returns over the return days.
- P1 (F17 rule 1): net total > 0 at 10bp AND at 20bp, next-open fill.
- P2 (F17 rule 2): net total > 0 at 10bp, fill one day later.
- P3 (F17 rule 3): one-sided t on 7-day block net returns at 10bp, next open: p < 0.05. Only blocks lying fully inside the window count.
- P4 (added, stricter than F17): net total > 0 at 10bp, next open, in BOTH sub-windows. Test: A = 2023-11-06..2024-12-31, B = 2025-01-01..2026-05-30. Pseudo windows split at their midpoint.
- Verdict: PASS if P1 to P4 all hold; FAIL otherwise.

## 4. Data-quality gate and pre-registered treatment (counts only, before any return statistic is printed or written)
Counted over the return days, per fill lag, against held name-days (weight != 0 on a return day):
- Missing open on a held day: no open on the day or the next day, with the name still having later bars. Counted by the engine.
- Dropped target (A2): a target chosen for a fill day with no open (or open <= 0) while the name still has later bars. Counted as a gap and added to the missing-open count. Targets whose name has already gone are not counted (exit rule).
- Missing open treatment: the V42 rule. The name earns 0 that day and keeps its weight. Allowed if (missing opens + dropped targets) <= GAP_TOL = 0.5% of held name-days.
- Held name-day with no funding print after backfill. This includes a held name's last day when it has no print: the code counts it, so it is not exempt. Treatment: the day's market median daily funding over symbols with a print is charged (funding proxy; applied to traded symbols with no print). Allowed if the count is <= FUND_TOL = 2% of held name-days.
- Above either tolerance: REFUSED. No results.json and no verdict. The dq-only output gives counts and full lists only. Nothing is re-run to get around it; the only route past a refusal is more backfill for holes the exchange serves, followed by a new dq-only receipt.
- A new prereg is needed to change any tolerance or treatment.

## 5. Trace of the holes found so far (TRAIN)
- Held missing opens, next-open lag: 21 days = FILUSDT, KNCUSDT, LRCUSDT, LUNAUSDT, NEARUSDT, ONEUSDT, XRPUSDT, each on 2022-02-26, 2022-02-27 and 2022-02-28. The archive has no bar or open on those days; the exchange serves them (backfill). The plus-one-day count of 28 has one more held day on the 2022-04-01 or 04-02 gaps (inferred, not separately traced).
- Held funding holes, before backfill (window 2020-03-09): ICPUSDT 238, TLMUSDT 147, BNXUSDT 35, LUNAUSDT 2. Archive funding starts ICP 2022-09, TLM 2023-03, BNX 2023-02; LUNA ends 2022-05. The exchange serves ICP funding from 2021-05-11, TLM from 2021-07-16, BNX from 2022-03-31, LUNA up to 2022-05-13. The LUNA 2 days are exit days with no print after delisting; they are counted under section 4.
- Backfill jobs run on TRAIN (2019-09-01..2023-10-30): funding ICP, TLM, BNX, LUNA; klines FIL, KNC, LRC, LUNA, NEAR, ONE, XRP. All ok. A deliberately invalid symbol was run once to prove error recording (status error, run continued, manifest kept).

## 6. Pseudo-test (TRAIN windows ending 2023-10-30; exact test path; no approval; no write)
After backfill, all four windows pass the gate with zero held missing opens, zero dropped targets, zero held funding gaps.
- 2020-03-09..2023-10-30: PASS (P1 to P4; block p 0.0024). Held name-days 25,900. Filled: 35 klines open days, 1,378 funding days.
- 2021-01-04..2023-10-30: PASS (block p 0.029). Held 20,580. Filled: 513 klines, 1,378 funding days.
- 2022-01-03..2023-10-30: FAIL (P3 block p 0.077). Held 13,300.
- 2022-11-07..2023-10-30: FAIL (P3 block p 0.078). Held 7,140.
These are TRAIN windows. They test the plumbing and the gate, not the rule. Their verdicts are in-sample and are not evidence.
A TRAIN dq-only receipt was written for 2020-03-09..2023-10-30 (passed, no return numbers).

## 7. Power estimate (TRAIN dry run)
- Window: 133 full 7-day blocks.
- TRAIN per-block effect d = t / sqrt(n) = 2.80 / sqrt(191) = 0.203 (full-block variant; V42's block test gives t = 2.833, n = 192, p = 0.0026). Annualised Sharpe equivalent 1.46.
- Power of P3 at the TRAIN estimate: 0.75. At half of it: 0.32. Effect detectable at 80%: d = 0.217 per week, annualised Sharpe 1.56.
- The TRAIN estimate is the best of 12 configs, so it is probably high. P4 lowers the pass chance further.

## 8. What a fail means
- The frozen rule shows no confirmed edge in this window. The lane closes for this rule: no re-tuning, no other config, no re-run of this window.
- A fail does not prove there is no edge. A true effect below about 1.56 annualised Sharpe passes with less than 80% probability.
- Data from 2026-06 onward stays sealed. Any later look needs a new prereg and the user's approval.

## 9. Known problems a pass does not fix (V42_RESULT, V44_RESULT, V50_RESULT)
- V44 T8 (spot out-of-sample 2018-2019) BROKEN: negative in 2019 at every cost level tested.
- V44 T1 first failed, then was corrected by an addendum (wrong exclusion rule in the attack runner). V42 stands.
- V42 H1 is very large for a dollar-neutral book. V50: fill cost p90 up to 529bp on the 24h window; short-squeeze upper bounds are large in 2020-2021.
- Gate G stays 0 regardless. Any use beyond this test needs a new prereg and the user's approval.

## 10. Guards
- Test mode and dq-only (test window) refuse without docs/research/V58_TEST_APPROVAL.txt. Neither creates it. The backfill applies the same guard, plus the sealed refusal, before any network call.
- Test mode refuses if results.json exists (one shot).
- The reproduction gate (V42 H1 165.8%, H2 47.1%, within 0.05 pp; results.json match) runs silently.
- Runs with TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data, through safe_run.
- Registry and ledger: not written by this prep. After any run, log it with scripts/research/registry.py before reading results.

## 11. Results
Not run. Pending the user's approval and the data-quality receipts.
