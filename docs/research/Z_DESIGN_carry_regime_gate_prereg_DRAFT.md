# Z DESIGN: carry funding-regime gate, preregistration skeleton

**DRAFT, NOT FROZEN, NOT L3 REVIEWED.** Design only. Nothing was run. No trial cell exists. No AWS. No data dated 2026-12-01 or later was read. Every number below is copied from `D2_ROOT_CAUSE.md` (D2) or `E8_CARRY_FRAMING.md` (E8); numbers marked "derived" are hand arithmetic on those, not tool output, and need a check.

## 1. Hypothesis (one sentence)
H1: Carry (A4 C1 structure, BTC, top-up rule) held only when trailing funding exceeds break-even, and in cash otherwise, earns higher annualized excess over the 3-month bill than always-on carry in low-funding periods, without losing the high-funding (2020-21) excess.
H0: gated excess minus always-on excess is <= 0 in the low-funding periods.

## 2. Evidence the design rests on (docs only)
- Carry excess lives in 2020-21: A4 C1 excess +9.8 (2020-H2), +16.7 (2021), -0.6 (2022), -2.8 (2023 Jan-Oct); by regime: bull +14.5 (462 d), sideways -0.8 (477 d, 90% CI -1.9..+0.2), bear +0.0 (279 d, CI -1.1..+1.2) (E8).
- Break-even funding per unit notional ~0.000040/day, cost only, cash at 0 (D2). Daily funding mean: 2020H2 0.000524, 2021 0.000839, 2022 0.000114, 2023 0.000170; share of days above break-even 90/92/73/85% (D2).
- Existing precedent against this idea: D2 single-lever table tried funding threshold theta 0..1e-4 on A3 C1 and A4 C1 and found NO change (A4 HG 2.00%, A3 9.06%); 2e-4 made it worse (A4 0.40%). A daily threshold at the 0.00004 break-even sits inside the tested range. A trailing-window gate is not identical to that test, but the prior that it helps is weak. The gate removes cost-only-unprofitable days, which are only 8-27% of days (D2); 2022 is below cash because cash paid 2.1% (2023: 5.4%), not because funding was below the cost-only break-even.
- Threshold ambiguity (OPEN, must be fixed before freeze): cost-only break-even (0.00004) versus cash-adjusted break-even. Derived: 2023 cash 5.4% x 2.2 / 365 ~ 0.00033/day exceeds the 2023 mean funding 0.000170, so a cash-adjusted gate would be mostly off in 2023 while a cost-only gate would be mostly on. The two definitions give different trades. Pick one in the freeze, state the other as sensitivity only.

## 3. Primary metric (one)
Annualized excess return over cash (DGS3MO proxy, same accrual as E8) of the gated strategy minus that of always-on A4 C1, computed per funding-regime episode, then the mean across episodes in the evaluation window. Same engine, same costs (6 bp per leg, roll and top-up costs as stored), same top-up rule; the gate only toggles position on/off, with entry and exit costs charged. Secondary metrics (descriptive only, no pass role): bull-day excess retained (E8 benchmark +14.5), max drawdown, count of gate switches.
Parameters to fix before freeze (not chosen here): trailing window length, threshold definition (section 2), hysteresis, switch cost model.

## 4. Power inputs (N_eff by regime episode, not by day)
| input | value | source |
|---|---|---|
| days in sample | 1218 (bull 462, sideways 477, bear 279) | E8 |
| calendar periods | 4 (2020-H2, 2021, 2022, 2023 Jan-Oct) | E8 |
| funding regimes | 2 (high: 2020-H2+2021; low: 2022+2023) | D2 |
| per-period excess SD (A4 C1) | about 9 pt across the 4 periods | E8 |
| always-on excess in low periods | -0.6 (2022), -2.8 (2023) | E8 |
| full-sample excess | +5.4 pt/yr (A4 C1) | E8 |
| BTC-regime episode count (contiguous bull/sideways/bear runs) | NOT IN DOCS, OPEN | none |
| autocorrelation of funding/regime | NOT IN DOCS, OPEN | none |

Days are not independent: E8's own block bootstrap (20-day blocks) "treats the sample as one regime mix and understates regime risk". Daily N=1218 is therefore not the sample size. Upper bound on N_eff is the number of regime episodes; from the docs that is 4 periods and 2 funding regimes, of which the gate acts differently in at most 2 low-funding periods.

Derived power arithmetic (hand, approximate): SE of a mean over 4 periods = 9/sqrt(4) = 4.5 pt. With df=3, two-sided 5% t critical is about 3.18, and 80% power adds about 0.98, so the minimum detectable effect is about 18 pt/yr. The most a gate can recover in the low periods is the always-on shortfall versus cash, i.e. about +0.6 (2022) and +2.8 (2023) pt, and only if it were fully in cash. Required effect is roughly 6x to 30x larger than the maximum possible effect. Power at the available N_eff is far below 80%.

## 5. Stop rule (proposed; L3 to confirm)
- Count N_eff = independent funding-regime episodes of each type in the window the freeze will name (gate-on episodes and gate-off episodes counted separately). Procedure for counting is fixed before any outcome is computed.
- If N_eff < 8 total or < 4 in either type, STOP: no confirmatory test, no pass/fail claim, no gate or threshold tuning to "find" more power, no splitting days into more "episodes". Report the study as DESCRIPTIVE with the episode count and the always-on versus gated per-episode table, and close the lane.
- Based only on the docs, the available TRAIN window gives 2 funding regimes (4 periods): the rule triggers. Without a new data window containing at least 4 additional low-funding episodes, this prereg should not proceed to a confirmatory run.
- Design-after-data caveat: the gate idea was formed after reading D2/E8 on 2020-07..2023-10 TRAIN data. That window cannot serve as confirmatory evidence for H1; only data not yet read can. Closed holdout (2023-11+) and CONFIRM (2026-12-01+) status and eligibility are not checked here.

## 6. Open items before any freeze
1. Threshold definition (cost-only vs cash-adjusted), trailing window, hysteresis.
2. BTC-regime and funding-regime episode counts; funding autocorrelation (from series, not from docs).
3. Whether a new trial needs user approval under the registry (`docs/research/INDEX.md`, `scripts/research/registry.py`) and the AWS-only-on-explicit-order rule.
4. L3 review. Until then this file is not a preregistration.

## Corrections 2026-12-23 (from Z_DESIGN_FACTCHECK_B.md, main thread)

1. The rough minimum detectable effect stated as about 18 pt/yr recomputes to 18.7 pt/yr (multiples 6.7x to 31x); the conclusion (far below 80% power) is unchanged. 2. Funding autocorrelation is unmeasured; E7 assumes a 30-day block and E8 reports negative-funding run lengths, neither is a measured autocorrelation. 3. E8 reports the all-period excess as +5.4 in its table and +5.2 in its bootstrap row; this draft used +5.4.
