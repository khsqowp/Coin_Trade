# Z design fact check A (READ-ONLY, DESCRIPTIVE)

Checked 2026-12-23 KST against stored docs only (E4_FEE_AUDIT, D2_ROOT_CAUSE, E8_CARRY_FRAMING, E3_APPROACHES, D5_DATA_INVENTORY; plus L1R3_Z_next and L1R3B_NEFF for shortlist item 2). No data read, no AWS, no trial. Z docs not edited. Line refs: Z-FL = Z_DESIGN_fee_levers.md, Z-SL = Z_DESIGN_next_goal_shortlist.md. Deadline-bound: arithmetic rechecked by hand, no script re-run.

## MISMATCH

1. Z-FL:18 (and Z-FL:3 cites E4): "E4 confirms the engine charges exactly 7bp/6bp times traded notional". E4_FEE_AUDIT:3-5,18-19 audits the T2 engine (`t2_core.bar_returns_full`) on the T2 DEV panel 2026-10-28..2026-11-30 and confirms 7 bp x traded notional only. It does not mention 6 bp and does not audit the A3/A4 carry engine or the TRAIN 2020-23 sample. The 6 bp per leg for A4 comes from D2:58 item 6 and E8:12, not E4. The fee base for A4 is therefore not confirmed by E4.
2. Z-SL:15 vs Z-FL:18: A4 maker lever sizes disagree between the two Z docs. Z-SL: maker 2 bp +0.44 pt, 0 bp +0.67 pt (E3:50-51 and E8:70: both legs, rolls and top-ups, 0.111 pt per bp). Z-FL: perp leg only, +0.22 pt and +0.33 pt (0.0556 pt per bp). Each matches its own scope; the combined-lever totals differ accordingly (Z-FL 8.33% stack vs E8:71 realistic 8.36%). Z-SL does not say it uses both legs.
3. Z-SL:13 "A4 structure, L about 0.56". E3:104 heading uses 0.56, but E8:54 shows E3's L = 1/(r+m) overstates; the spot-funded convention gives 0.36 at r = 173% (E8:62), and A4 mean spot notional share is 49.7% of equity (D2:105; E8:47 "about 0.497"). So "L about 0.56" is carried from E3 and contradicted by E8.
4. Z-SL:32 "-18.1 pt on ETH" and "(E3 3a)": E3:81 text says -18.1, but the E3:72-74 table gives 68.7 - 86.7 = -18.0 (BTC +1.8 = 50.9 - 49.1 matches). Source-internal rounding; Z copies the text figure. Minor.
5. Z-FL:10 "Idle collateral about 50% (E8, D2)": D2:20 says 54.5% idle for A3/A4 (earlier pass, A3 structure 1.2/2.2); the closure pass D2:84 gives 50.2% for A3 C1 only, and A4 ~50% comes from E3:11,56 and E8:65, not D2. The 50% is supported, the D2 attribution is partial (D2 has no A4 idle figure; D2:105 gives A4 spot share 49.7%).

## MATCH (file:line of source)

Z-FL
- 7.42% A4 C1 base: D2:13, E8:25. 6 bp per leg: D2:58, E8:12. Sample 2020-07..2023-10, 1218 days: E8:25; 3.335 yr = 1218/365.25 (E8:16 convention; D2:74 uses 3.34).
- Total cost 2.227% = roll 1.895 + top-up 0.333: D2:100. Perp leg 0.947 + 0.166 = 1.113: D2:96,98 (spot and perp equal, D2:96-99).
- Derived per year: 2.227/3.335 = 0.668; 1.895/3.335 = 0.568; 1.113/3.335 = 0.334; 0.334/6 = 0.0556 pt per bp. All recomputed OK (total 0.111 pt per bp = E3:46, E8:70).
- 4/6 x 0.334 = +0.22; 0 bp +0.33: arithmetic OK. Halved roll 0.568/2 = 0.284 OK; after (a): spot 0.947/3.335 = 0.284 + perp 0.284 x 2/6 = 0.095, halved = 0.19 OK.
- Yield 1% on 50% = +0.50, 4% = +2.00: E3:53,58; E8:70. No yield series stored: E8:71,72.
- A4 HG semiannual 1.45 vs 2.00 (-0.55): D2:119; E3:55. A3 semiannual 77 breaches: D2:114; E3:55.
- A4 T 8.34% (G1), HG 2.00 vs 3.0: D2:13. Stack 7.42+0.22+0.50+0.19 = 8.33, +0.91 pt: arithmetic OK.

Z-SL
- Break-even 150.7 (BTC T=1), 133.7 (ETH), 16.0 (SPY): E3:28,32,35. Carry 7-9%/yr: E3:114.
- Item 1: total cost 0.67%/yr E3:12; funding 30.6/4.2/6.2 E3:13; net 7.42, HG 2.00 vs 3.0 E3:104; yield +0.50 per 1%, ~2.0% lifts HG to 3.0 E3:53,58; 5.6 equity-units/yr E3:42; 81% of BTC funding in trade window E3:104, D2:35; D5 rows 1, 2, 5 D5:14,15,18; 2023-11+ holdout closed E3:3,104.
- Item 3: regime shares 37.7/22.9/39.4 E3:22; hedge edges 1.7/3.5/5.2 and 37.6/75.3/112.9 E3:98; T=14 -> 0.84, T=52 -> 3.12 E3:24; binary turnover 14.1, +1.8 BTC, const 0.5 CAGR 28.5 vs 49.1, MDD -48.8 vs -76.6 E3:68-70; ~376 cells E3:112.
- Item 4: SPY vol target CAGR 5.7 vs 8.3 (-2.6), MDD -20.7 vs -55.2, turnover 5.0, 5 bp E3:62,79,110; D3 ~17 years at 5% vol for 3%/yr E3:110; SPY bull 15.9 E3:22; DEV 2002-07..2018-10-26 D5:10,32.
- Item 5: N_eff ~5,400, MDE 3.8 gross / ~13.8 net per flip, plausible 1-3 bp, factor ~4 miss, sigma 1.0% 4h assumed, 10 bp RT, rows 234 BLOCKED / 260 gate only, 2023-01..2026-11, ~300 d: D5:20,57,61,73,81.
- Item 2 cost: "4-10 bp tick-scale, 10 bp perp" D5:57,63. Not-shortlisted list (short-volume, BVOL, SEC accruals, House PTR, 5-min flow, lead-lag fail D5; liquidation and on-chain not testable): D5:62-69.
- Denominator 7,263,586 as of 2026-12-16: D5:6. G pass count 0: D5:6, E3:3.
- Update paragraph (Z-SL:60-62): 563 events, K = 16, BNB 518, 11-02/11-03, clustered MDE 73 bp vs ~12 bp, 595 clusters: L1R3B_NEFF.md lines 5,7. Item 2 inputs (560 iid events, 12.4 bp, N_eff 125, MDE 7.6 bp, C1 gross +0.5 bp, 61 bp, 2026-11-01..02 parity): scratchpad/strategy_bt/harness/L1R3_Z_next.md:3.

## CANNOT VERIFY from the assigned sources

- (resolved) Z-SL:62 commit 0d5744c exists: "docs: L1R3B class (b) N_eff groundwork, NOT_POWERED (K=16 clusters, MDE 73bp vs 12bp)" (git log).
- Z-SL:21 "D5 uses ... and 'only 2026-11-01..02 for parity'" only in L1R3_Z_next:3, which Z-SL itself lists as an input; and Z-SL:20 "full-DEV spot bars never built" is superseded by L1R3B_NEFF:5 (now built), as the update paragraph says. The pre-update text in Z-SL:19-25 is stale but flagged by the update.
- Z-SL:24 "L1R3 NULL (C1 gross +0.5 bp) ... not favourable" quoted from L1R3_Z_next:3 (outside the five assigned docs; only text-checked).
- Z-SL:16 "buying it needs approval": E3:108 states it; D5 silent.
- Z-FL:15-16 assumptions (maker fill, adverse selection, roll halved, 1%/4% yield) are labelled assumptions in the doc; nothing to check. Z-FL:18 "largest lever per unit of assumption" and Z-SL ordering are judgement.
- Z-SL:13 "5.6 equity-units/yr implied" is E3:42 derived from cost, E3:120 says it may not match rebalance count.
- Z-SL:15 "funding per unit notional 2021 30.6%": D2 gives gross funding on equity 13.9% for 2021 (D2:32) and E8:48 gives net funding per unit notional 30.6% (2021); E3:13 labels 30.6 "per unit notional". Consistent only if read as net of negative-funding days; not re-derived.
