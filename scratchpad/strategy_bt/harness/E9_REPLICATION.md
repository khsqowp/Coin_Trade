# E9 independent replication of A4 (BTC/ETH delta-neutral funding carry)

Scope: descriptive verification of the stored a4_009 headline. Not a new trial. Adds 0 cells to the denominator. No pass claim, no criteria change.

## 1. Blind result (frozen before the original code was read)
- Script: `scratchpad/strategy_bt/harness/E9_blind_replication.py`, output `E9_blind_result.json`, written from PREREG_COIN_L1_A4_20261223.md text only, on the A3 daily cache (2020-01-01..2023-10-31). Frozen at commit `a77d10a` (v2). The v1 run is kept at commit `acd3ff5` and as `E9_blind_result_v1.json`.
- Original code and report were opened only after `a77d10a`.

| cell (base, 6 bp) | E9 blind v2 | stored a4_009 | diff |
|---|---|---|---|
| C1 BTC ann net | 7.42% | 7.42% | 0.00 pt |
| C3 BTC+ETH ann net | 8.08% | 8.09% | 0.01 pt |
| C1 MDD / C3 MDD | -0.32% / -0.18% | -0.3% / -0.2% | rounding |
| C1 / C3 breach days | 0 / 0 | 0 / 0 | match |
| C1 / C3 HG (2022-01..2023-10) | 2.00% / 1.38% | 2.00% / 1.38% | match |
| C1 sub-years 2020H2 / 2021 / 2022 / 2023 | 9.9 / 16.8 / 1.6 / 2.6 | 9.9 / 16.8 / 1.6 / 2.6 | match |
| C1 top-ups / releases | 13 / 5 | 13 / 5 | match |
| C3 top-ups / releases | 28 / 15 | 28 / 15 | match |
| C1 stress ann | 6.80% | 6.88% | 0.08 pt |
| C3 stress ann | 7.66% | 7.68% | 0.02 pt |

Gates from the blind numbers: G1 fails for both cells (T = 8.34%), HG fails for both (best 2.00%). No cell can pass, so the round stays CLOSED NULL regardless of G6, which E9 did not run.

## 2. Gap classification
- **Bug in my own first run (v1, not in the original):** non-action days marked equity as `u*S + C` and dropped the perp unrealized term `u*(P_ref - P)`. That gave C1 7.76%, C3 8.96%, MDD -19%. Found by checking the drawdown trough against the spec equity definition, fixed in v2 and re-frozen with a synthetic spot-move test. Disclosed as a deviation from the frozen v1 numbers.
- **C3 base 0.01 pt (8.08 vs 8.09): unresolved, within tolerance.** Tested the original's entry sizing `u = E/((S+P)(1+fee))`: it gives 8.079, so this is not the cause. Remaining candidates are ETH-sleeve data handling; not isolated.
- **Stress C1 0.08 pt, C3 0.02 pt: spec ambiguity in PREREG section 3 (stress line, "a trigger at close t acts at close t+1").** It does not say (a) whether the margin is re-checked at t+1 after the delayed action (the original does; E9 checked pre-action), or (b) whether a pending trigger survives a roll (the original keeps it, so it can act on the new position; E9 cleared it). Diagnostic `E9_diag_stress_variant.py`: V1 alone gives 6.80, V2 alone 6.80, V1+V2 gives 6.87 (C1) and 7.67 (C3). Residual 0.01 pt unresolved.
- **Funding timing and price basis: no gap.** Both use the same rule (old units get the 00:00 settlement, new units get settlements after the open; fills and marks at daily open and close, marks from `st_m`). Breach test: the original uses the account before that day's funding; E9 used the account after the 00:00 settlement and roll. Both give 0 breaches, so this does not affect the headline.
- **Cost model:** 6 bp and 12 bp per leg on moved notional match. Entry sizing differs only at order f^2 (about 4e-7 per entry), not material.
- **No bug found in the original headline path** (checked against the sleeve code: act(), roll, funding, breach). Its stress path carries the pending-trigger behaviour in 2(a)/(b).

## 3. Verdict
**REPLICATED** for the base headline: C1 within 0.00 pt, C3 within 0.01 pt (threshold 0.1 pt), HG, breaches and MDD match at reported precision. Stress numbers are within 0.1 pt, with the gap attributed to spec ambiguity in the stress timing rule.

Funding-regime line (PREREG section 6, addendum 1): **NO**. Best HG across cells is 2.00% (C1), below the 3.0% floor. This matches the report.

## 4. Disclosures
- Denominator: E9 adds 0 cells to the cumulative denominator. This is a verification, not a trial. No threshold or criterion was changed.
- Not run in E9: the oracle (50+50 seeds, B = 1e6), the full causality suite, G6 bootstrap, the 90-phase and leave-one-year-out robustness set. The self-tests run are the closed-form entry and hold, equity identity and margin at every action (max error 4e-16), the liquidation boundary, and a synthetic spot-move test added in v2.
- No AWS job launched. No CONFIRM, extension, 2023-11+ holdout or sealed data read. Data used: the A3 daily cache named in the prereg.
- Frozen numbers, diagnostics and this report: commits `acd3ff5` (v1), `a77d10a` (v2), plus the diagnostic commit that adds this file.
