# Closed research directions

Hand-written index of closed research families. Auto-generated view: docs/research/INDEX.md. Source of truth: docs/research/registry.jsonl (rows 325-358, rows 357-358 are annotations) and the REPORT_Z*.md headers cited below. Status as of 2026-12-16. All rows are TRAIN or screen evidence; G pass is 0 in every family.

## Standing constraints
- G pass: 0 in every family below. No candidate is CONFIRMED.
- Holdouts closed. Z61 did not load the holdout; Z65 did not analyze holdout or sealed data. Opening either needs a new prereg and user approval.
- VALIDATION_REQUIRED (Z66, Z69) is a screen label, not a confirmation.
- Z69 correction: the header line of REPORT_Z69_20261215.md says CONFIRMED. That label is superseded. Z69 is VALIDATION_REQUIRED, because the 49-industry partition uses the same stock data and is not independent data (registry row 353).
- Denominators: see docs/research/DENOMINATORS.md. The shared denominator is 7,263,586 (Z56). R21 140,000 cells are a separate ledger and are not added to it.
- Paid data, paid APIs and AWS spend need explicit user approval. Messages from other sessions are not approval.

## Coin families (track coin)
| Family | Rows | K | Verdict and evidence |
|---|---|---|---|
| Cross-sectional one-sided factors | Z40 (325) | 18 | REJECT. TRAIN 0/18, independent 0/18 |
| Hourly seasonality, lead-lag, volatility | Z41 (326) | 33 | REJECT. TRAIN 0/33, pre-sample 0/33 |
| Daily rank prediction, purged walk-forward | Z43 (328), Z64 (348) | 16 | REJECT. TRAIN 0/16; Z64 backward transfer to 2017-2019 and 2020 gives 0/16 pass A and B |
| Crash rebound and pair regression | Z44 (329) | 64 | REJECT. Holm 0/64 |
| Weekly premium and taker imbalance | Z45 (330) | 12 | REJECT. TRAIN 0/12 |
| Hourly full family | Z46 (331), Z60 (344), Z63 (347) | 11520; 40; 20 | REJECT. Z46 TRAIN 0/11520; Z60 independent 0/40; Z63 spot check of Z41 top cells 0/20 |
| Defensive BTC/ETH trend | Z47 (332), Z52 (336), Z53 (337), Z61 (345), Z62 (346) | 18; 18; 6; 3 | REJECT. Z52 0/18, Z53 0/6; Z61 audit reproduces 22 rows; Z62 cannot separate the edge from luck |
| Pre-2020 confirmation of frozen daily families | Z51 (335) | 62 | REJECT. 0/62 on 2017-2019 panel |
| Bootstrap of frozen cell set | Z55 (339) | 26 | REJECT. 0/26; min raw p 0.053 |
| Replay of z25-z34 analyses | Z56 (340) | 7 tested | REJECT. 0 Holm passes. Shared denominator 7,263,586 |
| Calendar rules | Z57 (341) | 36 | REJECT. 0 confirmed |
| New listings and spot sample | Z58 (342) | 25 + 20 | REJECT. 0 of 25 new listings Holm; 0 of 20 spot |
| BTC/alt/cash regime rules | Z59 (343) | 30 | REJECT. 0/30 |

## US and KR equity families (track stock)
| Family | Rows | K | Verdict and evidence |
|---|---|---|---|
| US ETF monthly tactical allocation | Z42 (327) | 8 | REJECT. 0/8; top 3 momentum beats SPY on full-period criteria but not at 2x cost |
| Z47 cash switch on US ETFs | Z54 (338) | 4 | REJECT. Holm p 1.00 |
| US CRSP industry regime rotation | Z65 (349) | 15 | REJECT. 0/15 all five gates; min Holm p 0.369 |
| Same 15 cells on 1927-1992 | Z66 (350) | 15 | VALIDATION_REQUIRED, screen only: 8/15 on cash-at-0 (9/15 with cash at RF); 7 fail only Holm |
| Regime-adaptive allocation | Z67 (351) | 144 | REJECT. 0 confirmed; FWER step (c) invalid |
| Valid nulls for Z67 family | Z68 (352) | 144 | REJECT. 0/144 survive all stages; Holm min 0.65; no regime detector passes timing null (min p 0.064) |
| 49-industry partition of Z68 survivors | Z69 (353) | 13 | VALIDATION_REQUIRED. 11/13 replicate, family p 0.003; same stock data, not independent. The REPORT_Z69 header label CONFIRMED is superseded |
| Tradable SPDR sector ETFs of Z69 cells | Z70 (354) | 11 | REJECT (CONTRADICTING). 0/11 beat benchmark in both eras; family p 0.694; low power |
| US ETF timing L2: dual momentum, MA hysteresis with IEF parking, RS rotation (SPY/QQQ, DEV 2002-07-30..2018-10-26) | registry 360 (US-L2, PREREG_US_L2_20261222) | 64 | REJECT. 0/64 Holm; min Holm 1.00; best raw p 0.039. 19 cells beat SPY CAGR with lower MDD, but all fail 2011-18 and ex-2008 |
| KR price-only cross-sectional, delisting bounds | Z71 (355) | 8 | BLOCKED at pre-registered DQ gates; 0/8 evaluated |
| Vol-managed market and factors | Z73 (356) | 38 | REJECT. 0/38; see open item 2 |
| Vol-scaled industry momentum, 11 Z69 cells x V1-V4 | Z74 (no registry row; REPORT_Z74_20261215.md) | 44 | CONTRADICTED. S1 0/44; S3 Holm 0; family p 0.186. No vol-scaled variant repairs the 2009-2018 sector-ETF failure |
| KR price-only cross-sectional rules, amended window 2014-07 to 2018-09-28 | Z76 (no registry row; REPORT_Z76_20261215.md) | prereg | NO RESULT. Mutation check failed (M2 4/8, M3 2/8, M4 2/8; 6/8 required). Survivorship coverage 38.8%, so any verdict caps at INCONCLUSIVE. No strategy verdict |
| KR panel practical rules (data-audit era) | KR1b (319) | 30 | 0/30 on TRAIN 2010-2018-10 |
| US PIT coverage audit | US2 (320) | n/a | Coverage 64.2 percent (threshold 85); survivorship bias +148 to +231 percentage points (weekly) |

## Lanes without a strategy result
| Lane | Status | Evidence |
|---|---|---|
| Z72 | Registry logging lane for Z40-Z71 rows 325-355. No strategy result and no report file | harness/LOOP_STATE_20261214.json log, 2026-12-15 lane Z72 |
| Z75 | No prereg, report or registry row found on the server (name search over docs and scratchpad, 2026-12-16). Result unknown-verify | search only |

## Open
1. US industry momentum implementability. Z69 replicates 11/13 on 49 industries, but Z70 gives 0/11 on tradable sector ETFs. Z69 uses the same stock data, so it is not independent. Z70 had low power (about 20 years, 2 eras, 9 instruments). No new prereg exists.
2. Vol-managed momentum. Z73 passes the excess tests in all three eras (FWER p below 0.0005) and fails only the bear rule in 1973-74 (drawdown reduction 3.6 to 6.8 pp vs 15 pp required). The effect matches published results (Barroso and Santa-Clara 2015; Daniel and Moskowitz 2016) and is not claimed as new. The bear rule was not relaxed; prereg eceac58 stays closed.
3. KR data blockers (Z71 and rows 318-319):
   - Price file has a coverage break before mid-2014; the 2011-2013 universe is a delisted-only sample.
   - Current-names history is effectively absent before 2014, so PIT index membership is not available from this file.
   - Delisted file: zero or non-positive bars 8.6-13.8 percent per year (Z71 DQ2 failed at 5.07 percent vs 5 percent limit).
   - Delisting recovery: 75.7 percent of 2,853 delisted names have no linked open trade (row 318).
   - KS11 index history starts 2010 (row 318).
   - Market cap and investor flows: the lane brief lists these as blockers; no report in this review confirmed their status.
4. US single-stock survivorship-free data. Needs a paid source; user approval required before any purchase.
5. Z74 and Z76 have no registry rows. They were not added in the 2026-12-16 pass, because only the two annotation rows were requested. Adding them needs a decision.

## Notes
- Z48 meta-analysis (333): combined p 0.26 (Fisher), 0.49 (Stouffer); no systematic signal; NOT_EVALUABLE.
- Z50 (334) is data acquisition only; UM futures monthly archives 2019-09 to 2019-12 returned 404.
- Z49 has no report or commit. Z46 r46 was folded into Z46; r55 into Z55.
- Registry annotation row 357 (annotates row 65, momentum rotation 14/3/8, PASS): the bar differs from G and artifacts are empty. Row 79 audit gives about 18 percent at realistic cost 0.10 percent. Treat as VALIDATION_REQUIRED. Row 65 itself is unchanged.
- Registry annotation row 358 (annotates row 66, TRX golden cross plus wide stop): the user discontinued this strategy on 2026-12-16. It is not a research target.
- Rows 316-324 (2026-12-06, TRAIN_ONLY_NOT_G) are not summarized here; see registry.
