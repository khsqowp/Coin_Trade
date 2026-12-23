# E8 carry framing: carry versus cash and versus BTC buy-and-hold (DESCRIPTIVE)

Status: DESCRIPTIVE. No new trials, no pass claims, no gate or criteria change. Window: TRAIN only (BTC/ETH 2020-01-01..2023-10-31; carry trades from 2020-07-01). No CONFIRM-class (2026-12-01+) read, no closed holdout (2023-11+) read. Stablecoin lending: no series on the server, not computed.

Sources: `E3_APPROACHES.md` (sections 2, 3b), `D2_ROOT_CAUSE.md` (closure pass), `PREREG_COIN_L1_A4_20261223.md`, `REPORT_COIN_L1_A4_20261223.md`. Scripts: `scratchpad/strategy_bt/harness/E8_numbers.py` (output `E8_numbers.json`), `E8_regime.py` (output `E8_regime.json`). The scripts re-run the stored D2 instrumented engines with the closed parameters; full-sample results match the stored numbers to 0 difference (A3 C1 9.0590%, A4 C1 7.4198%, A4 C3 8.0852%).

## Assumptions

- Cash benchmark: FRED `DGS3MO` (3-month constant-maturity Treasury), because `DTB3` is not on the server. Daily simple accrual at rate/365, compounded. This is a proxy for the 3-month bill.
- Annualization: period return compounded, ann = (1+tot)^(365.25/n) - 1. 2020-H2 and BTC annualized figures are not meaningful for a half-year; use the period return.
- "2023" means 2023-01-01..2023-10-31 (304 days).
- Carry: A3 C1 (BTC, 1.2x collateral, roll on the stored quarterly schedule), A4 C1 (BTC) and A4 C3 (BTC+ETH, top-up rule). Costs as stored: 6 bp per leg, roll and top-up costs; cash earns 0 inside the position.
- Model excludes: venue or exchange failure, stablecoin depeg on collateral, basis moves beyond the 5.5% maintenance proxy, auto-deleveraging, transfer latency for top-ups, slippage beyond 6 bp.
- Regime labels (E3 convention): prior 90-day BTC return > +20% bull, < -20% bear, else sideways. Ex post; they describe, not forecast.
- Regime bootstrap: daily excess mean x 365 (arithmetic), 20-day blocks, 2000 draws, seed 20261223, 90% interval = 5th to 95th percentile.

## (1) Net per year: carry versus cash (ann %; period return in brackets where relevant)

| period | days | A3 C1 | A4 C1 | A4 C3 | cash (DGS3MO) | excess A3 C1 | excess A4 C1 | excess A4 C3 | BTC B&H |
|---|---|---|---|---|---|---|---|---|---|
| 2020-H2 | 184 | 13.4 [6.5] | 9.9 [4.9] | 13.1 [6.4] | 0.1 [0.05] | +13.3 | +9.8 | +13.0 | [+216.5] |
| 2021 | 365 | 20.0 | 16.8 | 18.8 | 0.05 | +20.0 | +16.7 | +18.8 | +59.8 |
| 2022 | 365 | 1.8 | 1.5 | 0.9 | 2.1 | -0.3 | -0.6 | -1.2 | -64.2 |
| 2023 Jan-Oct | 304 | 3.2 | 2.5 | 2.0 | 5.4 | -2.2 | -2.8 | -3.4 | +143 [+109.4] |
| full 2020-07..2023-10 | 1218 | 9.06 | 7.42 | 8.09 | 1.98 | +7.1 | +5.4 | +6.1 | 49.1 |

Excess by BTC regime, A4 C1 (A3 C1 in brackets), annualized, 90% block-bootstrap interval:
- bull (462 days): +14.5 [+10.2, +20.1] (A3: +17.9 [+12.8, +24.7])
- sideways (477 days): -0.8 [-1.9, +0.2] (A3: -0.2 [-1.4, +0.9])
- bear (279 days): +0.0 [-1.1, +1.2] (A3: 0.0 [-0.9, +1.0])
- all days: +5.2 [+2.9, +7.9] (A3: +6.7 [+4.0, +10.0])

## (2) Risk: carry versus cash versus BTC (sample 2020-07..2023-10, model marks)

| series | worst day | worst week | max drawdown |
|---|---|---|---|
| A3 C1 | -0.11% | -0.14% | -0.17% |
| A4 C1 | -0.15% | -0.16% | -0.32% |
| A4 C3 | -0.12% | -0.14% | -0.18% |
| cash (DGS3MO) | ~0 (positive every day) | positive | 0 |
| BTC buy-and-hold | -15.4% | -33.3% | -76.6% |

These carry drawdowns are model outputs. They omit the unmodeled risks listed below and are optimistic.

Funding sign flips (BTC, 1218 days, from the stored daily funding sums):
- 144 days with negative funding (11.8%); longest run 8 days; worst single day -0.255% of notional.
- Paid on negative days: 2.32% of notional over the sample, about 1.05% of equity for A3 C1 (equity = 2.2 x notional) and about 1.15% for A4 C1 (notional about 0.497 of equity).
- By period, paid on negative days vs net funding (both per unit notional): 2020-H2 0.32% vs 9.6%; 2021 0.73% vs 30.6%; 2022 1.12% vs 4.2% (72 negative days; about 21% of 2022 gross positive funding of 5.3%); 2023 0.14% vs 5.2%.

Unmodeled, listed not quantified: exchange or venue failure with withdrawal freeze (counterparty loss on the whole equity, not just the modeled drawdown); stablecoin depeg on the USDT or USDC collateral; basis blow-out beyond the 5.5% maintenance proxy, gap moves, and auto-deleveraging of the short perp; tiered maintenance margin; latency and failed transfers on top-ups in a fast market; funding-rate caps. No stored series covers these.

## (3) Capital efficiency

E3 section 3b writes L_max = 1/(r+m) and treats the full equity as perp margin. The stored A3 structure (spot notional E/2.2 per leg, collateral 1.2/2.2 of equity) shows the spot leg is funded from equity too. The correct notional per equity is L = 1/(1+r+m). With A3's own rally of 114.5% this gives 0.45, which matches A3's realized 0.4545, while E3's 0.83 overstates it. E3's equity returns therefore scale down by (r+m)/(1+r+m): 0.64 at r = 173%, 0.55 at r = 114.5%.

Using E3's funding-minus-cost per year (2021 29.3%, 2022 2.9%, 2023 4.9%, from f = 30.6, 4.2, 6.2 and cost 1.34%):

| convention | L (notional/equity) | rally buffer r | equity return 2021 / 2022 / 2023 (%) | margin needed / equity | return per unit margin used 2021 / 2022 / 2023 (%) |
|---|---|---|---|---|---|
| E3 as written | 0.56 | 173% | 16.4 / 1.6 / 2.7 | 1.00 | 16.4 / 1.6 / 2.7 |
| E3 as written | 0.83 | 114.5% | 24.4 / 2.4 / 4.0 | 1.00 | 24.4 / 2.4 / 4.0 |
| spot-funded (A3 structure) | 0.36 | 173% | 10.5 / 1.0 / 1.7 | 0.64 (idle 0) | 16.4 / 1.6 / 2.7 |
| spot-funded (A3 structure) | 0.45 | 114.5% | 13.3 / 1.3 / 2.2 | 0.55 (idle 0) | 24.4 / 2.4 / 4.0 |

Per unit of margin used, the return is (f-c)/(r+m) and does not depend on L. Idle collateral comes from posting more buffer than the observed rally needs. Realized idle is about 50% (A3 C1 50.2%; A4 about 50% per E3). Realized per unit posted margin: A3 C1 9.06/0.545 = 16.6%; A4 C1 7.42/about 0.50 = about 14.8%.

## (4) Combined-lever best case (A4 C1 base, full sample, arithmetic)

- Base: 7.42%.
- Upper bound: maker 0 bp (+0.67; 6 bp x 0.111 pt per bp per yr from E3) plus 4% yield on 50% idle collateral (+2.00; 0.50 pt per 1%). Total 7.42 + 0.67 + 2.00 = 10.09%, about 10.1%, or about 8.1 pt over cash. The semiannual roll is not added: no full-sample A4 semiannual figure is stored (A4 HG semiannual is 1.45 vs 2.00, a loss), and A3 semiannual (+1.10) has 77 liquidation breaches, so it is inadmissible.
- Realistic: maker 2 bp (+0.44) plus 1% yield on idle (+0.50). Total 7.42 + 0.44 + 0.50 = 8.36, about 8.4%. This is about 35% of the lever uplift (0.94 of 2.67 pt).
- The 2022-23 floor (HG, 3.0%): base 2.00. Upper bound (0 bp, 4%): 2.00 + 0.59 + 1.5 = 4.1, clears. Realistic (2 bp, 1%): 2.00 + 0.39 + 0.5 = 2.9, just below. Clearing HG needs about 2% yield alone (E3) or about 0.8% yield with 0 bp fees.
- The yield lever is an assumption, not data: no stored lending or margin-yield series exists for 2020-23.

## (5) Answer

In the stored 2020-23 sample, carry does not beat cash after its modeled costs in sideways or bear markets, by a margin distinguishable from zero. For A4 C1, excess over the 3-month bill is -0.8 pt per year in sideways days (90% interval -1.9 to +0.2) and about 0.0 in bear days (-1.1 to +1.2). Calendar 2022 trailed cash by 0.6 pt (1.5% vs 2.1%); 2023 to October trailed by 2.8 pt (2.5% vs 5.4%). The full-sample excess of +5.4 pt per year comes from bull-regime days (+14.5 pt per year) and the 2020-21 funding regime (2021 excess +16.7). The error bar is wide: per-year excess runs from -2.8 to +16.7 pt, with a standard deviation of about 9 pt across the four periods. The 90% block-bootstrap interval on the full-sample excess is +2.9 to +7.9 pt, but it treats the sample as one regime mix and understates regime risk, so treat any single-year figure as +/- 5 pt or wider. Stored robustness: carry from start dates runs 3.0-7.0% per year (excess about +1 to +5 pt), and dropping 2021 leaves 3.7% (excess about +1.7 pt, cash near 2%). Venue, depeg and basis risks are unmodeled and would lower these figures, not raise them.
