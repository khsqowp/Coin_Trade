# V44_RESULT: adversarial checks of V42 config C_W28_K10_s+ (TRAIN, pre-registered)

Prereg: docs/research/V44_PREREG_taker_attack.md (frozen before computing; sha256 prefix 1df4964e323c6830). Runner: scratchpad/strategy_bt/harness/V44_taker_attack.py. Output: trading_data/cache/v44_train/results.json (log: trading_data/cache/v44_train/run.log).
Run: 2026-12-24, server only, one run, under 1 minute. Files opened (name-filtered): USDT-M klines 5,467 and funding 5,424, max YYYY-MM 2023-10; spot 777, 2018-01..2019-12. No holdout read. No registry write, no commit, no AWS.

## Verdict
C_W28_K10_s+ does NOT survive the attack. Two tests are BROKEN under the pre-registered rules: T1 (the independent reproduction of V42 does not match) and T8 (the out-of-sample spot test fails). The V42 pass is not carried forward. Gate G stays 0.

## Results (H1 = 2020-03..2021-12, H2 = 2022-01..2023-10, 20bp, next-open fill unless stated)
| test | verdict | key numbers |
|---|---|---|
| T1 reproduction of V42 | BROKEN | H1 cells match. H2 differs: 10bp 46.4% (V42 47.1%), 20bp 39.5% (V42 40.2%). Block t 2.825 (V42 2.833). Gross full 243.3% (V42 245.1%). Symbols 233 (V42 232). |
| T2 look-ahead and fill | SURVIVES | L1 155.2% / 39.5%; L2 137.3% / 53.5%; close-fill reference 155.1% / 42.3%; 0 leak mismatches in 50 sampled decision dates. |
| T3 rebalance offsets | SURVIVES | All 7 offsets positive in both halves at 20bp. H1 120.5% to 173.6%; H2 39.5% to 67.3%. Average of 7: 152.4% / 50.5%. Average of {0,2,4}: 154.0% / 45.8%. |
| T4 delisting | SURVIVES | 50% terminal loss on frozen names: 155.2% / 11.9%. Dropping names that end within 90 days: 155.2% / 58.4%. 24 missing-open name-days; 12 names ended before END; their share of gross PnL is -11.8%. |
| T5 concentration | SURVIVES | Drop top-3 names (DOGE, ETH, LINK): 96.5% / 40.9%. Drop best 10 days: full-period 87.5% (still positive). Market-adjusted leg sums: long +0.475, short +0.913. Gross price-only 156.0% / 34.1%; funding is 0.215 of 1.351 gross. |
| T6 liquidity and capacity | SURVIVES | Floor 1M: 151.6% / 39.5%. Floor 10M: 142.8% / 39.5%. Top 30: 131.8% / 58.1%. Impact (square-root, coefficient 1.0): 10k 152.7% / 38.6%; 100k 147.4% / 36.9%; 1m 131.2% / 31.5%. |
| T7 cheap explanations | SURVIVES | Mean Spearman with momentum 0.38, size (log ADV) 0.33, low volatility -0.03. Residual signal after neutralising: 130.3% / 10.0%. Factor regression alpha +0.00102/day, t 3.07 (betas: momentum 0.265, size 0.148, low-vol -0.151). |
| T8 spot out-of-sample (2018-02..2019-12) | BROKEN | No positions before 2019-03-18 (86 spot symbols, 42 rebalances with positions). 10bp, 30% borrow: H1 0.0% (flat), H2 -12.1%, full -12.1%, block t -0.67, p = 0.75. Diagnostics: H2 -4.9% at 10% borrow; H2 -13.6% at 20bp and 30% borrow. |

T8 note: the 2018 half is flat under the at-least-20-names rule, so its 0.0% triggers the rule mechanically. The 2019 half is negative on its own at every cost level tested, so the failure does not depend on that rule.

## Why T1 fails and what it means
- V44 applied only excluded(sym, 'f12'). The V25 panel also removes symbols through ROT_orderlevel.why_excluded (non-PERPETUAL contract types and an unknown-type base list), which V44 did not apply. That leaves 233 symbols against V42's 232. The gap sits only in H2, which is consistent with one symbol entering the PIT top 45 only in H2. Not confirmed symbol by symbol.
- Funding rebuilt from the raw zips matches V42's H1 exactly; the funding total differs by 0.0001 in H2.
- Per the pre-registration, a failed reproduction is BROKEN and is not fixed by changing settings. T2 to T7 therefore ran on the 233-symbol universe and are diagnostic only. They do not rescue the config, because T1 and T8 fail.

## Clarifications made while writing the runner (no threshold changed)
- T4b: "ends within 90 days" is applied only to names whose last bar is before 2023-10-30. Names still alive at END are not treated as delisted.
- T5c: the leg test uses the arithmetic sum of daily market-adjusted leg returns over the full period.
- T6c: 8 held-name impact terms with missing sigma or ADV were not charged (counted in results.json).
- T8 warm-up: 2017 spot files were not opened, so the 30-bar PIT rule starts at 2018-01-01. Names listed earlier are eligible later than in reality.
- T2 leak test sampled 50 of all decision dates (all offsets, seed 44).

## Process note
Two Python one-liners ran without safe_run, against the rule: a funding-zip probe (failed on a missing path, read no data) and a no-op check (python3 -c 1, no effect). Every other Python run used safe_run --mem 2G.

## Next (not done; needs a new pre-registered lane)
- Re-run T1 with the V25 why_excluded rule applied. A new lane is needed, because the verdict above stands as written.
- Any further use of C_W28_K10_s+ needs a new prereg. A holdout read after 2023-11-06 needs the user's approval.

## Addendum: T1 re-run with the V25 exclusion rule (after the verdict above)

The attack runner had applied a different exclusion rule from V42. With `ROT_orderlevel.why_excluded` in place of `excluded(sym, 'f12')` (nothing else changed; output `trading_data/cache/v44_rerun/`), T1 to T7 all SURVIVE and only T8 is BROKEN. So the failed reproduction was an error in the attack runner, not in V42. The preregistered verdict above still stands as written; this is a correction after seeing it.
