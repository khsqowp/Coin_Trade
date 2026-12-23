# D2 root cause: funding-carry family (A1, A2, A3 a3_007, A4 a4_009, XS xs_006)

Status: DESCRIPTIVE post-hoc diagnosis of closed results. No pass claims, no new trials, no criteria changed. Scope: TRAIN windows only (BTC/ETH 2020-07..2023-10; XS 2021-02..2023-10). CONFIRM (12-01+, 12-16..21) and holdouts (2023-11+) not read; panel arrays sliced to index <1095.
Method: XS replay uses the job's own `L1XS_carry.py` helpers and reproduces the closed JSON exactly (xs L30_K3_m0.5_always -0.2846 / no-writeoff +0.1223, forced 6). A3/A4 component splits were NOT instrumented (OPEN, see below).

## Root cause table

| strategy | root cause | evidence (number) | fixable? |
|---|---|---|---|
| A1 (362) | Cost churn: sleeve rebalances too often for the carry it earns | 46 position changes; cost 5.5% vs gross +1.6%; mean net -0.004%/day (band5) | Only by slower rebalancing, which is a new trial. Not fixable within the closed prereg |
| A2 (364) | 2x perp leverage breaches the liquidation buffer; net below bar | ann net 6.6% vs G1 7%; max DD -0.3%; 41 days perp >=45% above quarter reference (2021-08..2023-04) | No, without a new prereg (leverage change) |
| A3 (371-372) | Fixed 1.2x collateral with no top-up. Liquidation (G4) fails at a +114.5% short rally; BTC rose ~173% in one quarter (breach 2020-12-31). C1 also misses G1 by 0.5pt | C1 9.06% vs T 9.54%; G4 breaches C1 16, C3 75; C1 G2 pass; MDD -0.2% | Design fix = top-up (became A4). Not reopened here |
| A4 (373-374) | Top-up keeps the account safe (0 breaches) but reduces notional on rallies, so funding income is cut below the bar. Carry remains positive in low-funding years but too small | C1 7.42% vs T 8.34%; HG (2022-23) 2.00% vs 3.0% floor; C3 8.09%, HG 1.38%; cost ~2.2% of equity over sample; funding sum 0.294 (C1) | No. Lane closed by its own rule |
| XS xs_006 (367-370) | Write-off of a perp-delisted leg, applied at 100% of spot notional with zero recovery | 6 / 3 / 8 forced events (K3 m0.5 always / notbear / K10). Write-off fraction of equity summed 1.08 (K3 m0.5 always), 0.42 (K10 m0.5). Ann -28.5% with write-off vs +12.2% without | Write-off policy is an accounting choice; a different policy would be a new trial |

## (1) Waterfall per strategy

- A4 C1 (JSON, sum over sample, fraction of equity): funding +29.35%; roll/trading cost -2.23%; top-up/release cost included in cost; spot/perp fee split not computed (OPEN, 50/50 approx since cost is charged on both legs); delisting write-off 0 (BTC/ETH only); idle collateral opportunity cost not charged (cash earns 0 by construction).
- A3 C1: total ann 9.06%; funding/cost split not stored in the result JSON (OPEN, needs instrumented copy of A3 sim). Structure: notional = E/2.2 per leg, collateral = 1.2/2.2 = 54.5% of equity idle at 0%.
- XS: write-off is the dominant item: K3 m0.5 always writeoff sum 1.08 of E, so the write-off accounts for ~40-45pp of annual return (12.2% no-writeoff vs -28.5% with). Funding and basis split OPEN.
- Idle-collateral drag is structural for A3/A4: 54.5% of equity sits idle at 0%. At any positive cash yield y, opportunity cost = 0.545*y per year (descriptive; y not chosen).

## (2) Why return is concentrated in 2020-21

BTC daily funding (mean, share above break-even), from the job's own loader:
- 2020H2: 0.000524 mean, 90% of days above break-even
- 2021: 0.000839, 92% above break-even
- 2022: 0.000114, 73% above break-even
- 2023: 0.000170, 85% above break-even
- ETH 2022: 0.000022 mean, 61% above break-even.

Break-even (cost only, cash 0): daily funding per unit notional ~0.000040 (A4 cost 0.67%/yr of equity / (1/2.2 notional share) / 365). 2022 clears break-even on most days but by a thin margin. Gross funding on equity (BTC, mean x 365 / 2.2): 2022 1.9%/yr, 2023 2.8%/yr, 2021 13.9%/yr.
- Share of trade-window funding sum from 2020H2+2021: BTC 81%, ETH 90%.
- A3 C1 leave-2021-out 4.7%; A4 C1 leave-2021-out 3.7%.
- XS: trade window starts 2021-02-01, so XS never trades 2020-H2, the highest-funding period.

## (3) Gate failure and minimum flip (descriptive)

- A3 C1: G1 fails by 0.48pt (9.06 vs 9.54). Exact funding scaling needed to flip is OPEN (needs instrumented component split). G4 fails (16 breaches), as for C2 and C4; a flip requires collateral >= 1.79x (1.73 + 0.055) for BTC's observed +173% rally, which is a design change, not a funding change.
- A3 C3 (BTC+ETH): G1 and G2 pass; only G4 fails (75 breaches). Same collateral mechanism.
- A4 C1: G1 fails by 0.92pt (7.42 vs 8.34). HG fails (2.00 vs 3.0). HG needs about +1.0pt in 2022-23 net, roughly 2.7x the 2022-23 funding level on this structure. Not reachable with observed 2022-23 funding (BTC 0.000114).
- XS: all 16 cells fail G1-G6 (none reaches Holm p below 1). Flip needs the write-off to be near zero, which is a policy change.

## (4) XS: write-off vs survivorship

- The 17-name universe is NOT a survivor set: 9 names end before 2023 (LUNA, FTT, SRM, ANC, BZRX, BTTS, KEEP, COCOS, HNT; YFII perp ends 2022-04). Survivorship in names is therefore not the source of the +7-13% figure.
- Every write-off event (all cells) is a perp-NaN event where the spot leg was still alive afterwards (spot_alive_after True in all logged events). The write-off zeroes the spot leg at the last close, not at a real delisting price path.
- Examples: YFII perp ends 2022-04, spot trades to 2023-08 (last close -78% vs event price); KEEP spot +0.5%; COCOS spot +19%; SRM -14%; ANC -66%. So the write-off is not a delisting outcome. It is a policy: 100% loss of the spot leg, 0 recovery, triggered by the perp ending.
- The +7-13% no-writeoff figure = exit at last valid close with no spot loss. That is a frictionless-exit assumption (optimistic), not survivorship of names. Its gap to the write-off figure (40-45pp) is the write-off policy itself.
- Conclusion: the +7-13% is an upper bound, not a survivorship artifact. A realistic answer needs the actual spot path after perp death, which requires a new prereg (OPEN).

## (5) Mechanical defects

1. XS write-off trigger: forced exit fires on any NaN of S, P, F or H for a held name, including internal gaps (BTCST spot 3 gaps; COCOS spot 3; LUNA perp 5; YFII perp 5). All logged events are perp-NaN, so no gap-only event appears in the log. Gap-only triggers remain possible in principle.
2. XS write-off on a live spot leg: spot continues trading after perp death, yet is written off at 100%.
3. XS entry credit: entry day gets g = 2/3 of daily funding (approximation of 2 of 3 settlements); stress uses 0.
4. XS sample start: trade window 2021-02-01 excludes 2020-H2.
5. A3/A4 collateral: fixed 1.2x (A3) or 1.0x with top-up (A4); cash earns 0, so idle collateral drag is charged at 0%. Liquidation proxy uses 5.5% maintenance, conservative vs tiered maintenance.
6. A3/A4 base spot fee 6 bp per leg is below a typical 10 bp taker; the 12 bp stress is included.
7. A3 timing: perp and funding start 2020-01 but trading starts 2020-07-01 (prereg), so only 6 months of 2020 are traded.

## OPEN (not established in this pass)

- A3 and A4 spot/perp/funding/fee split for the waterfall (needs instrumented copy of the A3 sim and A4 sleeve, with identity check against the JSON E path first).
- Exact funding scaling needed to flip A3 C1 G1 and A4 C1 G1 (requires the component split above).
- XS realistic exit (spot path after perp death) and gap-only event count: needs a new prereg.

Files: scratchpad/strategy_bt/harness/D2_xs_forensics.py, D2_xs_events.py, D2_xs_events.json, D2_breakeven.py.

---

## Closure pass (DESCRIPTIVE; instrumented copies; no pass claims; TRAIN only)

Verification first: `D2_A3_engine_instr.py` and `D2_A4_job_instr.py` are text-patched copies of the job engines (originals untouched; each patch asserted to match exactly once). Equity paths equal the originals (A3 max diff 0.0; A4 C1 ann/HG identical). Identity checks: A3 (E-1) minus (spot+perp+funding-cost) = 1e-15; A3 fee split vs stored cost = 0.0; A4 cost split vs stored cost = 3e-18. Headline reproduction: A3 C1 9.0590489% / C3 10.974152%; A4 C1 7.419768% / C3 8.085195% (all to 0 difference). Raw: `D2_waterfall.json`, `D2_final.json`.

### (1) CLOSED: A3 waterfall (cumulative over sample, fraction of equity; per-year = additive sum / 3.34 yr)

| item | A3 C1 (BTC) | A3 C3 (BTC+ETH) |
|---|---|---|
| funding income | +34.07% (+10.22%/yr) | +42.11% (+12.63%/yr) |
| basis PnL (spot leg + perp leg) | -0.16% (-0.05%/yr) | -0.20% (-0.06%/yr) |
| spot fee | -0.186% | -0.195% |
| perp fee | -0.186% | -0.195% |
| roll cost (= spot+perp fees above) | -0.372% (-0.11%/yr) | -0.390% (-0.12%/yr) |
| margin top-up drag | 0 (no top-up in A3) | 0 |
| idle collateral (mean share of equity, 0% cash) | 50.2% | 54.1% |
| delisting write-off | 0 | 0 |

Note: the additive per-year sum (10.06%) is above the compounded ann (9.06%); the ~1pt difference is compounding and timing of an equity-scaled sum, not a cost item. Idle-collateral drag at cash yield y is about 0.50 x y per year of equity (descriptive; y not chosen).

### (2) CLOSED: A4 waterfall (cumulative, fraction of equity)

| item | A4 C1 | A4 C3 |
|---|---|---|
| funding | +29.35% | +32.02% |
| spot fee on rolls | -0.947% | -0.869% |
| perp fee on rolls | -0.947% | -0.869% |
| spot fee on top-ups / releases | -0.166% | -0.209% |
| perp fee on top-ups / releases | -0.166% | -0.209% |
| **total cost** | **-2.227%** (roll -1.895%, top-up drag -0.333%) | **-2.155%** (roll -1.738%, top-up -0.418%) |
| basis (derived residual) | -0.17% | -0.27% |
| top-ups / releases / rebalanced notional | 13 / 5 / 5.54 | 28 / 15 / 6.96 |
| mean spot notional share of equity | 49.7% | 43.9% |

Top-up drag in HG terms: with the top-up band switched off (no top-ups), A4 C1 HG = 2.17% (vs 2.00% base) but with 4 liquidation breaches. So the top-up costs about 0.17 pt of HG net, and its main effect is the safety it buys (0 breaches).

### (3) CLOSED: single-lever sensitivity (DESCRIPTIVE; not results; no cell claimed)

| gap | lever | value tried | result | closes it? |
|---|---|---|---|---|
| A3 C1 G1: 9.06% vs T 9.54% (0.48 pt) | fee bps | 0 bp (base 6) | 9.16% | No (0.10 pt only; no fee bracket reaches T) |
| | funding threshold theta | 0 to 1e-4 | 9.06% (no change) | No (2e-4 gives 7.92%) |
| | collateral ratio | 1.20 -> 1.091 | 9.54% at 1.091 | Yes on G1 only; G4 breaches rise 16 -> 26, so G4 still fails |
| | roll frequency | semiannual (180 d) | 10.16%, breaches 77 | Yes on G1 only (new cell; G4 still fails); monthly 7.78% |
| A4 C1 HG: 2.00% vs 3.0% (1.00 pt) | fee bps | 0 bp | HG 2.59% | No (closes 0.59 pt; no fee bracket reaches 3.0%) |
| | funding threshold theta | 0 to 1e-4 | 2.00% (no change); 2e-4 gives 0.40% | No |
| | top-up band (M_MIN, M_MAX) | M_MIN 0.30 to 0.60; M_MAX 1.6 to 2.5 | best 2.19% (0.30, 1.6) | No |
| | top-up off | no top-ups | HG 2.17%, 4 breaches | No |
| | roll frequency | monthly / semiannual | 1.06% / 1.45% | No |

Read: for A4 no single lever in the tested ranges reaches 3.0%; the residual gap is the 2022-23 funding level (BTC mean 0.000114 per day). For A3 C1, G1 can be closed by collateral or roll frequency, but G4 (liquidation) still fails, so the cell does not pass.

### (4) CLOSED: XS write-off bound table (fraction of spot-leg notional lost on forced exit; 0% = no write-off, 100% = job result)

| cell | 0% | 25% | 50% | 75% | 100% |
|---|---|---|---|---|---|
| L30_K3_m0.5_always | +12.2% | +2.1% | -8.1% | -18.2% | -28.5% |
| L30_K3_m0.5_notbear | +12.2% | +5.1% | -2.3% | -10.2% | -18.7% |
| L30_K3_m1.0_always | +9.1% | +1.7% | -5.7% | -13.1% | -20.5% |
| L30_K3_m1.0_notbear | +9.1% | +3.9% | -1.4% | -6.9% | -12.8% |
| L30_K10_m0.5_always | +10.5% | +6.4% | +2.4% | -1.6% | -5.5% |
| L30_K10_m0.5_notbear | +9.8% | +6.7% | +3.6% | +0.4% | -2.7% |
| L30_K10_m1.0_always | +7.9% | +4.9% | +1.9% | -1.1% | -4.0% |
| L30_K10_m1.0_notbear | +7.4% | +5.0% | +2.7% | +0.4% | -1.8% |
| L90_K3_m0.5_always | +13.0% | +9.6% | +6.1% | +2.3% | -1.6% |
| L90_K3_m0.5_notbear | +12.5% | +9.2% | +5.8% | +2.2% | -1.6% |
| L90_K3_m1.0_always | +9.7% | +7.2% | +4.7% | +2.1% | -0.7% |
| L90_K3_m1.0_notbear | +9.3% | +7.0% | +4.5% | +2.0% | -0.7% |
| L90_K10_m0.5_always | +9.9% | +6.3% | +2.7% | -1.0% | -4.8% |
| L90_K10_m0.5_notbear | +9.1% | +5.6% | +2.0% | -1.7% | -5.4% |
| L90_K10_m1.0_always | +7.4% | +4.8% | +2.1% | -0.6% | -3.3% |
| L90_K10_m1.0_notbear | +6.8% | +4.2% | +1.6% | -1.0% | -3.7% |

Bound reading: the +7-13% figure is the 0% row. It holds only if a delisted spot leg can be exited at its last close. At 25% loss most cells stay positive; at 50% or more, the K3 cells turn negative. Bound table, not a result.

### (5) CLOSED: XS NaN forced-exit defect, event count (16 cells, 72 events total)

- Trigger: `bad = held & ~(finite S,P,F,H on day d)` forces exit on any non-finite value, including single-day data gaps.
- Events: 72 forced-exit events across the 16 cells (K3 cells 2-8 each, K10 cells 5-8 each). Trigger in all 72 is a perp NaN; 0 are spot NaN.
- Gap-type (perp value resumes after the event, i.e. a data gap, not a delisting): **20 of 72**. Each one writes off a spot leg that a data gap, not a delisting, made untradeable.
- Permanent perp endings: 52 of 72.
- Unique (name, day) events: 10, shared across cells.
- Effect of the gap-type events on the headline is not separated here (OPEN, needs a no-gap-trigger variant, which is a new trial).

Files: `scratchpad/strategy_bt/harness/D2_A3_engine_instr.py`, `D2_A4_job_instr.py`, `D2_waterfall.py`, `D2_waterfall.json`, `D2_final.py`, `D2_final.json`.
