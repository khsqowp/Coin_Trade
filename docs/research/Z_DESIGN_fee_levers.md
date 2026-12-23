# Z design: fee levers on A4 C1 carry net return (DESIGN ONLY, arithmetic)

Status: DESIGN ONLY. No new trial, no AWS, no data dated 2026-12-01 or later read, no pass claim. Arithmetic on numbers already stored in `E4_FEE_AUDIT.md`, `D2_ROOT_CAUSE.md`, `E8_CARRY_FRAMING.md` (TRAIN sample 2020-07..2023-10, 1218 days = 3.335 yr). Additive on annual figures; compounding ignored (assumption).

| Input | Value | Label |
|---|---|---|
| A4 C1 base net, annualized | 7.42% | sourced (D2, E8) |
| Cost model, per leg | 6 bp | sourced (D2, E8) |
| A4 C1 total cost, cumulative | 2.227% of equity (roll 1.895, top-up 0.333) | sourced (D2 waterfall) |
| Perp-leg share of cost | half: 0.947 + 0.166 = 1.113% cumulative | sourced (D2: spot and perp fees equal) |
| Cost per year, derived | total 0.668; roll 0.568; perp leg 0.334 (0.0556 pt per bp) | derived (cumulative / 3.335 yr) |
| Idle collateral share of equity | about 50% (0.50 pt per 1% yield) | sourced (E8, D2) |
| Perp maker fee tested | 2 bp (also 0 bp) | assumption |
| Yield on idle collateral tested | 1% (also 4%) | assumption; no yield series stored |
| Roll count change | halved (quarterly to semiannual) | assumption |
| Perp maker fill, adverse selection, missed fills | zero cost | assumption (unmodeled) |

Paragraph. On the A4 C1 base of 7.42% per year, (a) maker execution on the perp leg only, 6 bp to 2 bp, removes 4/6 of the 0.334 pt per year perp-leg cost, +0.22 pt (0 bp: +0.33 pt), and E4 confirms the engine charges exactly 7bp/6bp times traded notional, so the fee base is not mis-stated; (b) yield-bearing collateral at 1% on the idle 50% adds +0.50 pt (4%: +2.00 pt), which is the largest lever per unit of assumption but rests on an assumed yield that no stored series supports and ignores venue and depeg risk; (c) fewer rolls, halving roll cost 0.568 pt per year, is at most +0.28 pt by cost arithmetic alone, or +0.19 pt if (a) is already applied (remaining roll cost spot 0.284 plus perp 0.095, halved). The stored tests point the other way for (c): A4 HG semiannual is 1.45% versus 2.00% base (-0.55 pt) and A3 semiannual has 77 liquidation breaches, so the fee saving is likely offset by larger exposure drift; this arithmetic does not account for that. Stacking (a) at 2 bp, (b) at 1% and (c) halved gives 7.42 + 0.22 + 0.50 + 0.19 = 8.33% per year (+0.91 pt), all of it conditional on the assumptions above; the other D2 and E8 figures (A4 T 8.34% for G1, HG 3.0% on 2022-23) are on a different sample or window and are not compared here, so no pass or fail is claimed.

Not checked: compounding interaction, maker fill rate, 2022-23 sub-window effect of each lever, any post-2026-11 data.

## Corrections 2026-12-23 (from Z_DESIGN_FACTCHECK_A.md, main thread)

1. E4 audited only the T2 engine at 7 bp on the 2026-10-28..11-30 panel; it does not confirm the A4 engine charges 6 bp times traded notional (the 6 bp comes from D2 and E8). 2. The maker lever here (+0.22 pt at 2 bp, +0.33 pt at 0 bp) covers the perp leg only; the shortlist figures (+0.44, +0.67) cover both legs; they are not in conflict. 3. The 50% idle collateral figure for A4 comes from E3 and E8, not D2 (D2 gives 54.5% and 50.2% for A3). 4. All three levers remain assumptions with no pass claim.
