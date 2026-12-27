# V58_PREREG_taker_test: one-shot confirmation of F17 on coin data 2023-11-06..2026-05-31

Status: prepared 2026-12-27 on the server. NOT RUN. The test runs only after the user writes docs/research/V58_TEST_APPROVAL.txt. This prep never creates that file.
Runner: scratchpad/strategy_bt/harness/V58_taker_test.py (sha256 prefix 06b6ca27cb5ab4d0). Engine: forward_score_taker.py (F17 with A2 fixes, sha256 prefix d65c4bf664ff74d2; see F17_PREREG_forward_taker.md A2).
Output when run: trading_data/cache/v58_test/results.json, written once. The runner refuses to run a second time.

## 1. Rule (fixed; F17 rule, no change to the signal)
- Config: V42 C_W28_K10_s+. Signal at close t: mean of the daily aggressive-buy share s = taker buy quote volume / quote volume over the last 28 calendar days, all 28 required.
- Universe at t: point-in-time top 45 by 30-day median quote volume (FSR.pit_mask, level f12). USDT-M perpetuals after the V25 exclusions (ROT_orderlevel.why_excluded). A symbol whose contract class is unknown is kept as PERPETUAL, the V42/V25 rule (the unknown-type base list still applies inside why_excluded).
- Bars: each symbol is cut at its last bar with quote volume > 0. This removes flat zero-volume bars after delisting. Without it a delisted name keeps a fake open.
- Position: long top 10 at +0.5/10 each, short bottom 10 at -0.5/10 each. Rebalance every 7 days from 2020-03-01. Constant weights between rebalances.
- Fill: next open (lag 1). Sensitivity: one day later (lag 2). A target whose fill day has no open gets weight 0 (F17 A2).
- Cost: one-way 10bp and 20bp per unit traded. Funding: sum of 8h prints per day from the archive.
- Exit: a held name with no later open exits at its last close, with cost (F17 prereg exit rule).

## 2. Window and the seal
- Archive files are chosen by file name: months from 60 days before the window start through the window end month. The test loads 2023-09..2026-05 only. Rows are clipped at 2026-05-31.
- Return days are 2023-11-06..2026-05-30. The 2026-05-31 open is the last one used.
- Not opened: any file or row from 2026-06-01 on. That includes the archive months 2026-06 to 2026-11 and the forward store (F17 forward, which runs separately and is not touched).
- Funding is read from the archive only. The forward store is not read.

## 3. Pass criteria (fixed now)
PASS needs all four. Window totals are compounded net returns over the return days.
- P1 (F17 rule 1): net total > 0 at 10bp AND at 20bp, next-open fill.
- P2 (F17 rule 2): net total > 0 at 10bp, fill one day later.
- P3 (F17 rule 3): one-sided t-test on 7-day block net returns at 10bp, next open: p < 0.05. Only blocks lying fully inside the window count. About 133 full blocks.
- P4 (added here, stricter than F17): net total > 0 at 10bp, next open, in BOTH sub-windows. For the test: A = 2023-11-06..2024-12-31, B = 2025-01-01..2026-05-30. (Pseudo-test windows split at their midpoint; that is the only difference.)
- Verdict: PASS if P1 to P4 all hold. FAIL if any fails.

## 4. Data-quality gate: REFUSE, counts only
- Before any window return statistic is computed, printed or written, the runner counts, over the return days: held return-days with no open (per lag), and held return-days with no funding print (per lag). Engine daily arrays exist in memory only.
- If any count is above zero, the runner refuses. It writes no results.json and prints counts and per-symbol attribution only. No verdict is given. Nothing is re-run to get around it.
- Backfill is the only route past a refusal. Procedure, after the user's approval and before the test:
  1. Fetch from the free public Binance futures REST (/fapi/v1/fundingRate, no key, no paid data), per symbol, paged by fundingTime (limit 1000), for the days with holes.
  2. Store as trading_data/external/crypto/binance_funding_backfill/<SYM>.csv (ts, rate) with a MANIFEST (row counts, sha256, fetch time).
  3. The loader adds a backfilled print only on a day with no archive print.
  4. Re-run the gate. The test runs only if it passes. If holes remain after backfill, the runner stays refused and the user decides. No zero-funding assumption is made automatically.
- Known archive funding holes (names checked, months <= 2023-10): ICPUSDT funding files start 2022-09 (its bars exist earlier); TLMUSDT starts 2023-03; BNXUSDT starts 2023-02; LUNAUSDT ends 2022-05 (delisted; its last 2 to 3 held days are exit days, which the backfill check must confirm).

## 5. Reproduction gate (silent)
- The runner first runs the V42 reproduction on TRAIN with the same code. It must give H1 +165.8% and H2 +47.1% at 10bp next open, within 0.05 pp, and match results.json. Otherwise it refuses. It prints nothing for that step.

## 6. Pseudo-test (TRAIN only, no approval, no write)
Run with --pseudo-test on four windows ending 2023-10-30. The exact test path runs, including the data-quality gate. Results (2026-12-27):
- 2020-03-09..2023-10-30: REFUSED. held missing open days 21 (next open), 28 (plus one day). Held missing funding days 420 (both lags). Funding holes: ICPUSDT 238, TLMUSDT 147, BNXUSDT 35, LUNAUSDT 2. Open holes: FILUSDT, KNCUSDT, LRCUSDT, LUNAUSDT, NEARUSDT, ONEUSDT, XRPUSDT, 3 days each (21 in total).
- 2021-01-04..2023-10-30: REFUSED. Same counts as above.
- 2022-01-03..2023-10-30: REFUSED. Missing open days 21 / 28. Missing funding days 196 (ICPUSDT 112, TLMUSDT 49, BNXUSDT 35, LUNAUSDT 2).
- 2022-11-07..2023-10-30: REFUSED. Missing open days 0. Missing funding days 35 (BNXUSDT 35).
All four refusals trace to the named holes above. None is a bug in the gate. None writes output. The open-gap days (3 per symbol, 7 symbols) are not yet traced to calendar dates; that is a check to do before the test. Backfill (section 4) is the planned fix.
The earlier refusals (unknown contract class, trailing zero-volume bars, whole-universe gap check) are removed as data-quality items. The whole-universe gap check was dropped because it refused on any symbol gap, not only on held positions.

## 7. Power estimate (from TRAIN dry run)
- Window: 133 full 7-day blocks.
- TRAIN per-block effect d = t / sqrt(n) = 2.80 / sqrt(191) = 0.203 (full-block variant; V42's own block test gives t = 2.833, n = 192, p = 0.0026). Annualised Sharpe equivalent 1.46.
- Power of P3 (one-sided, alpha 0.05) at the TRAIN estimate: 0.75. At half of it: 0.32. Effect detectable at 80% power: d = 0.217 per week, annualised Sharpe 1.56.
- The TRAIN estimate is the best of 12 configs, after several hundred tried, so it is probably high. P4 lowers the pass chance further.

## 8. What a fail means
- The frozen rule shows no confirmed edge in this window. The lane closes for this rule: no re-tuning, no other config, no re-run of this window.
- A fail does not prove there is no edge. A true effect below about 1.56 annualised Sharpe passes with less than 80% probability.
- Data from 2026-06 onward stays sealed. Any later look needs a new prereg and the user's approval.

## 9. Known problems a pass does not fix (V42_RESULT, V44_RESULT, V50_RESULT)
- V44 T8 (spot out-of-sample 2018-2019) BROKEN: negative in 2019 at every cost level tested.
- V44 T1 first failed, then was corrected by an addendum (wrong exclusion rule in the attack runner). V42 stands.
- V42 H1 is very large for a dollar-neutral book. V50: fill cost p90 up to 529bp on the 24h window; short-squeeze upper bounds are large in 2020-2021.
- Gate G stays 0 regardless. Any use beyond this test needs a new prereg and the user's approval.

## 10. Guards in the runner
- Test mode refuses without docs/research/V58_TEST_APPROVAL.txt. It never creates that file.
- Refuses if results.json already exists (one shot).
- File names filtered before any read. Rows clipped at the window end. Forward store not read.
- Runs with TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data, through safe_run.
- Registry and ledger: not written by this prep. After any run, log it with scripts/research/registry.py before reading results.

## 11. Results
Not run. Pending the user's approval and the data-quality gate.
