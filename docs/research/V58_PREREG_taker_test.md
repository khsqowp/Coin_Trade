# V58_PREREG_taker_test: one-shot confirmation of F17 on coin data 2023-11-06..2026-05-31

Status: prepared 2026-12-27 on the server. NOT RUN. The test runs only after the user writes docs/research/V58_TEST_APPROVAL.txt, which this prep never creates.
Runner: scratchpad/strategy_bt/harness/V58_taker_test.py (sha256 prefix 4859ee29bc03cdd6). Backfill: scratchpad/strategy_bt/harness/V58_backfill.py (sha256 prefix 70d251ec15833a15). Engine: forward_score_taker.py (F17 with A2 fixes, sha256 prefix d65c4bf664ff74d2).
Output when run: trading_data/cache/v58_test/results.json, written once.

## 1. Rule (F17 rule, no change to the signal)
- Config: V42 C_W28_K10_s+. Signal at close t: mean of the daily aggressive-buy share s = taker buy quote volume / quote volume over the last 28 calendar days, all 28 required.
- Universe at t: point-in-time top 45 by 30-day median quote volume (FSR.pit_mask, level f12). USDT-M perpetuals after the V25 exclusions (ROT_orderlevel.why_excluded). A symbol with unknown contract class is kept as PERPETUAL (V42/V25 rule; the unknown-type base list still applies inside why_excluded).
- Bars: each symbol is cut at its last bar with quote volume > 0 (flat zero-volume bars after delisting are not trade).
- Position: long top 10 at +0.5/10 each, short bottom 10 at -0.5/10 each. Rebalance every 7 days from 2020-03-01. Constant weights between rebalances.
- Fill: next open (lag 1). Sensitivity: one day later (lag 2). A target whose fill day has no open gets weight 0 (F17 A2).
- Cost: one-way 10bp and 20bp per unit traded. Funding: daily sum of 8h prints.
- Exit: a held name with no later open exits at its last close, with cost (F17 prereg exit rule).

## 2. Inputs and the seal
- Archive files are chosen by file name: months from 60 days before the window start to the window end month. The test loads 2023-09..2026-05. Rows are clipped at 2026-05-31. Return days 2023-11-06..2026-05-30.
- Not opened: any file or row from 2026-06-01 on, including archive months 2026-06 to 2026-11 and the forward store (F17 forward, run separately).
- Backfill: free public Binance USDT-M REST (/fapi/v1/klines 1d and /fapi/v1/fundingRate, no key, no paid data). Stored under external/crypto/binance_backfill/<kind>/<SYM>__<START>__<END>.csv with a MANIFEST.json (rows, first/last ts, sha256, fetch time; empty results are recorded). Stops at the first HTTP 403 or 429. The script refuses any job reaching 2023-11-06 or later unless the approval file exists.
- The runner uses a backfill file only where the archive has no value: a missing daily bar or open is filled, and a day with no archive funding print gets the backfilled prints. Archive values are never overwritten. Backfill files are used only if their END is on or before the window end (name-based filter).
- For the test window, the backfill is run only after the user's approval. Its jobs (symbols x kind x 2023-11-06..2026-05-31) are then logged in the manifest before the runner is started.

## 3. Pass criteria (fixed now)
PASS needs all four. Window totals are compounded net returns over the return days.
- P1 (F17 rule 1): net total > 0 at 10bp AND at 20bp, next-open fill.
- P2 (F17 rule 2): net total > 0 at 10bp, fill one day later.
- P3 (F17 rule 3): one-sided t on 7-day block net returns at 10bp, next open: p < 0.05. Only blocks lying fully inside the window count.
- P4 (added, stricter than F17): net total > 0 at 10bp, next open, in BOTH sub-windows. Test: A = 2023-11-06..2024-12-31, B = 2025-01-01..2026-05-30. Pseudo windows split at their midpoint.
- Verdict: PASS if P1 to P4 all hold; FAIL otherwise.

## 4. Data-quality gate and pre-registered treatment of holes (counts only, before any return statistic)
Counted over return days, per fill lag, on held name-days (weight != 0):
- Missing open on a held day (no open on the day or the next day, name not exiting). Treatment: the V42 rule. The name earns 0 that day and keeps its weight. Allowed if the count is at most GAP_TOL = 0.5% of held name-days.
- Held name-day with no funding print after backfill. Treatment: the day's market median daily funding over symbols with a print is charged (the funding proxy; direction as for any position). Allowed if the count is at most FUND_TOL = 2% of held name-days.
- Above either tolerance: REFUSED. No results.json, no verdict, counts and attribution only. Nothing is re-run to get around it. The only route past a refusal is more backfill (for holes the exchange does serve), followed by the gate again.
- Exit-day funding (a held name's last day with no print) is handled by the engine's exit rule and is not counted as a hole.
- A new prereg would be needed to change any tolerance or treatment.

## 5. Trace of the holes found so far (TRAIN, before backfill)
- Held missing opens, next-open lag: 21 days = FILUSDT, KNCUSDT, LRCUSDT, LUNAUSDT, NEARUSDT, ONEUSDT, XRPUSDT, each on 2022-02-26, 2022-02-27 and 2022-02-28. The archive has no bar or open on those days; the exchange serves them (backfill). The plus-one-day count of 28 has one more held day on the 2022-04-01 or 04-02 gaps (inferred, not separately traced).
- Held funding holes, before backfill: ICPUSDT 238, TLMUSDT 147, BNXUSDT 35, LUNAUSDT 2 (window 2020-03-09). Archive funding starts ICP 2022-09, TLM 2023-03, BNX 2023-02, LUNA ends 2022-05. The exchange serves ICP funding from 2021-05-11, TLM from 2021-07-16, BNX from 2022-03-31, LUNA up to 2022-05-13. The LUNA 2 days are exit days (no print after delisting).
- Backfill jobs run (TRAIN only, 2019-09-01..2023-10-30): funding ICP, TLM, BNX, LUNA; klines FIL, KNC, LRC, LUNA, NEAR, ONE, XRP. All 11 returned data, none stopped on 403/429.

## 6. Pseudo-test (TRAIN windows ending 2023-10-30, exact test path with backfill, no approval, no write)
After backfill:
- 2020-03-09..2023-10-30: PASS (P1 to P4; block p 0.0024). Held name-days 25,900. Missing opens 0. Missing funding after backfill 0. Filled: 35 klines open days, 1,378 funding days.
- 2021-01-04..2023-10-30: PASS (block p 0.029). Held 20,580. Missing opens 0. No funding 0. Filled: 513 klines, 1,378 funding days.
- 2022-01-03..2023-10-30: FAIL (P3 block p 0.077). Held 13,300. Missing opens 0. No funding 0.
- 2022-11-07..2023-10-30: FAIL (P3 block p 0.078). Held 7,140. Missing opens 0. No funding 0.
These are TRAIN windows. They test the plumbing and the gate, not the rule: any verdict here is in-sample and is not evidence.
The pseudo-test refusals before backfill (funding 420/196/35 days, open 21/28 days) are resolved. No exchange-unserved held hole remains in the four TRAIN windows, so no treatment was needed for them.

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
- Test mode refuses without docs/research/V58_TEST_APPROVAL.txt. It never creates that file. The backfill script applies the same guard before any network call.
- Refuses if results.json already exists (one shot). The reproduction gate (V42 H1 165.8%, H2 47.1%, within 0.05 pp; results.json match) runs first and prints nothing.
- Runs with TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data, through safe_run.
- Registry and ledger: not written by this prep. After any run, log it with scripts/research/registry.py before reading results.

## 11. Results
Not run. Pending the user's approval and the data-quality gate.
