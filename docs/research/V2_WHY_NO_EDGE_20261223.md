# V2: why nothing beat BTC buy-and-hold after costs, and what could (2026-12-23)

Status: DESCRIPTIVE. No new backtest, no parameter variant, no new signal. Inputs: M1, M2/M3, M4, M5, U1, XS6, F4, CLOSED_DIRECTIONS, Z_DESIGN shortlist, registry rows 305-384, and the saved series in `trading_data/cache/{m1_krk_20261223,m5_holdout_20261223,u1_20261223}`. Two extra descriptive reads: BTCUSDT funding (`external/crypto/binance/um_fundingRate`, up to 2026-10) and the BTC BVOL index (`external/crypto/binance/opt_BVOLIndex`, 2023-06..2026-11). Nothing dated 2026-12-01 or later was read. No US data was read. G pass 0. Every number here comes from consumed windows, so none of it is evidence. It shows where to look and where not to.

Bottom line: the strategies did not lose to BTC because of bad parameters. They lost because (1) on average alts lose to BTC and momentum picks do not make up the gap outside one alt season, (2) turnover cost is larger than whatever gross selection edge exists, and (3) BTC at 1x is already about the growth-optimal size, so holding cash or adding leverage cannot add return on average. Nothing on the server beats BTC in a strong bull without one of two things: a return stream added on top of full BTC exposure that holds up without leverage, or a payer who is structurally forced to overpay. Two candidates are below. Neither turns a +100% BTC year into a large win.

## 1. Where the return came from and where it went

Method. Strategy log return s_t, BTC log return b_t, strategy exposure e_t (saved). Excess s-b is split three ways:
- under-exposure: log(1+ē·r_btc) - b, where ē is the mean exposure (the cost of holding about half cash).
- gate timing: log(1+e_t·r_btc) - log(1+ē·r_btc), which measures whether exposure was high when BTC went up.
- selection net of cost: s - log(1+e_t·r_btc), meaning alts instead of BTC at the same exposure, after 20 bp per side.

Units are total log return. Saved series reproduce the result files exactly (exp(sum): M1 28.27x, M2 94.34x, BTC 9.34x, M5 0.668x vs 1.724x).

### M2 (4-hour rotation), OOS 2019-01..2023-10, mean exposure 0.50

| Year | BTC | Strategy | Excess | Under-exposure | Gate timing | Selection net |
|---|---|---|---|---|---|---|
| 2019 | +0.66 | -0.06 | -0.72 | -0.27 | +0.22 | -0.66 |
| 2020 | +1.40 | +1.27 | -0.12 | -0.63 | +0.32 | +0.19 |
| 2021 | +0.48 | +3.68 | +3.21 | -0.14 | +0.02 | **+3.33** |
| 2022 | -1.04 | -0.46 | +0.58 | +0.57 | +0.31 | -0.30 |
| 2023 (to Oct) | +0.74 | +0.11 | -0.63 | -0.35 | -0.10 | -0.19 |
| All | +2.23 | +4.55 | +2.31 | -0.83 | +0.77 | +2.37 |

### M1 (daily rotation), same window, mean exposure 0.48

| | BTC | Strategy | Excess | Under-exposure | Gate timing | Selection net |
|---|---|---|---|---|---|---|
| All | +2.23 | +3.34 | +1.11 | -0.87 | +0.94 | +1.03 |
| of which 2021 | +0.47 | +2.99 | +2.52 | -0.16 | +0.30 | **+2.38** |
| without 2021 | +1.76 | +0.35 | -1.41 | -0.71 | +0.64 | -1.35 |

### M5 (M2 on the holdout 2023-11..2026-11), no exposure series saved, so a regression is used instead

Beta to BTC 0.53. BTC +0.54 log, strategy -0.41 (walk-forward). Beta part +0.29, so under-exposure costs -0.25. Residual (selection net of cost) -0.69, which is -0.22 log/yr. By year the residual was +0.50 (Nov-Dec 2023), -0.50 (2024), -0.70 (2025), +0.01 (2026).

### Cost drag (from the saved stress runs; the walk-forward re-selects at each cost, so this is approximate)

| | 20 bp cost, total log | per year | Source |
|---|---|---|---|
| M2 | 2.60 (cost0 +4.92 vs base +2.31) | 0.54 | results_m2 `total_log_excess` |
| M1 | about 1.09 (base +1.11 vs 40 bp +0.02, assumed linear) | 0.23 | M1 results |
| M5 | 0.68 (base -0.95 vs 40 bp -1.63) | 0.22 | m5_results |

M2 traded 139 pick turnovers a year.

### Putting it together
1. The market gate is about zero against BTC over a full cycle. Under-exposure and timing net to +0.07 (M1) and -0.06 (M2) over 2019-2023. The gate lost in every BTC up-year (M2: 2019 -0.05, 2020 -0.31, 2023 -0.45) and won in 2022 (+0.88). It lowers drawdown. It does not add return.
2. All of the excess is alt selection in 2021. M2's top 10 days add up to +2.38 log, more than its whole +2.31 excess. Without the best three months (2021-01, -04, -05) the excess is +0.35 over 4.8 years. In M1, selection without 2021 is -1.35.
3. Gross selection outside 2021 is small and does not hold up. For M2, selection net without 2021 is -0.96. Adding back an estimated cost of about 2.06 gives about +1.10 gross over 3.8 years, roughly +0.29/yr gross, against 0.54/yr of cost. In M5 the residual of -0.69 is about the same size as the 20 bp cost of 0.68, so gross selection was about zero, which matches the selection null (p 0.50, null median -0.41). In M4 (2017-18) the selection null was p 0.39.
4. The base rate is negative. Equal-weight top-20 alts, gross: +0.04 log/yr against BTC +0.46 (2019-23). By year: 2019 -0.16 vs +0.66, 2020 +0.71 vs +1.39, 2021 +1.33 vs +0.47, 2022 -1.92 vs -1.03, 2023 +0.24 vs +0.74. On 2023-11..2026-11 it was -0.50/yr against +0.18 (XS5). A long-only alt book starts 0.4-0.7 log/yr behind BTC before it trades anything.
5. U1 (short new perps, long BTC) is the one overlay that came out positive in both windows: overlay +0.205 log/yr in DEV and +0.124 in CONFIRM, correlation with BTC -0.11 and -0.06, Sharpe 1.04 then 0.54, overlay drawdown -0.31 then -0.61 log. The placebo (shorting old perps) earned +0.19 of the +0.41 log, so what it harvests is the general tendency of alts to lag BTC, not anything specific to new listings. The family is rejected and is not proposed again below.

## 2. Root causes

**RC1. No selection edge that persists, starting from a negative base rate.** Momentum picks beat random picks only in 2019-2023 (selection null p 0.003-0.021), and that edge was concentrated in the 2021 alt season (+2.4 to +3.3 log of +1.0 to +2.4 total). It was absent in 2017-18 (p 0.39) and 2023-26 (p 0.50). Alts as a group trailed BTC by 0.42 log/yr (2019-23) and 0.68 log/yr (2023-26). Only 31-38% of coins beat BTC over any 30-day window. One alt season every 4 years is too rare to estimate or to time.

**RC2. Turnover costs more than the gross edge.** At 20 bp per side, M2 lost 0.54 log/yr to cost, against an estimated gross selection edge of about 0.29/yr outside 2021 and about 0 on the holdout. At 40 bp M1's whole 4.8-year excess falls to +0.02, and with one day of delay it is -1.56. Hourly families broke for the same reason: Z41 best cell +60% at 6 bp, -69% at 12 bp, against BTC +151%. Most of the edge that does exist is gone within a day (M2 excess at 24h lag +0.95 vs +2.31), so it cannot be traded slowly to save cost.

**RC3. BTC at 1x is already near growth-optimal, and a test against BTC cannot detect realistic edges.**
- Kelly from the saved BTC series, net of BTCUSDT funding as the financing cost (2020 17.2%, 2021 30.6%, 2022 4.2%, 2023 7.9%, 2024 11.9%, 2025 5.1%, 2026 to Oct 3.1% a year, from um_fundingRate; 2019 proxied by 2020): f* about 1.16 (2019-23) and 0.99 (2023-26). Arithmetic, daily rebalanced, not a strategy: 1.25x BTC gives 9.23x vs 9.34x and 1.68x vs 1.72x, with drawdown -86% vs -77% and -63% vs -53%. 1.5x gives 7.69x and 1.58x. Leverage wins only in up-years (2020 +1.58 vs +1.39, 2024 +0.92 vs +0.79) and loses more in down-years (2022 -1.36 vs -1.03). It is a bet that the next year is a bull, with no return gain on average. Picking when to lever is the regime-timing family, already rejected (Z47/Z52/Z53/Z59, timing MDE 27-36%/yr in row 363).
- Holding cash has the same problem in reverse. At mean exposure 0.5 and BTC +0.46 log/yr, a strategy needs +0.23 log/yr of selection just to tie. Z_DESIGN's break-even figure for a bull is 150%/yr.
- Statistical power: tracking error against BTC was 0.82-0.88/yr, so the 80%-power minimum detectable excess is about 2.8 × 0.85 / √T, which is 1.06 log/yr over 5 years. Detecting +0.23/yr would take about 100 years. That is why a 94x result against 9.3x still gave p 0.14. Any long-only alt strategy judged against BTC cannot be confirmed in a reasonable time. Only a low-volatility sleeve added on top of BTC can be tested.

Multiplicity adds to all three: shared denominator 7,263,586 cells, M1 picked from 87,552 configurations (21% beat BTC), M2 from 50,688 (19.5%).

## 3. Approaches that could raise net return (two; no third worth proposing)

Ruled out up front: alt momentum or rotation of any form, gate or regime timing (including F4 changes), funding carry (A1-A4, XS carry), short-alt or new-listing overlays (U1, Z58), cross-sectional factors, hourly or calendar rules, spot-perp basis reversion, and leverage (RC3 arithmetic). What remains has to keep 1.0 BTC beta and add a return stream paid by someone identifiable.

### A. Short-volatility sleeve on BTC collateral (harvesting the variance risk premium)

- **Mechanism and payer.** Option buyers pay implied volatility above the volatility that later occurs: retail buying upside lottery calls, and hedgers buying puts. The seller earns that spread and in exchange takes the losses from jumps in both directions. Structure: keep 1 BTC spot, post BTC as collateral on an options venue, sell delta-hedged 30-day ATM straddles at 0.5x notional. BTC beta stays 1.0.
- **Measured on the server (descriptive, consumed window, BVOL index, not traded prices).** 2023-11..2026-10: mean BVOL 51.7 against next-30-day realized 45.0, a spread of +6.7 vol points; IV was above RV on 74% of days. Spread by year: 2023 12.0, 2024 8.8, 2025 8.5, 2026 1.2, so it is shrinking. Proxy for a delta-hedged ATM straddle, 36 non-overlapping months, P&L ≈ 0.8·IV·√T·(1 − RV/IV) per 1x notional: mean +1.43%/month (+17.5%/yr), sd 3.39%/month, t 2.54, worst month -9.6% (2026-01). Net of an assumed 1 or 2 vol points of round-trip cost: +14.7% or +11.9%/yr at 1x, so about +6-7%/yr on top of BTC at 0.5x.
- **Effect size source.** The server measurement above. Published work also finds a positive crypto variance premium (for example Alexander and Imeraj on the Bitcoin implied-volatility index). The size was not checked here.
- **Bluntly: it cannot beat BTC in a strong bull by a meaningful amount.** Losing months include the breakout rallies (2024-02 -1.8%, 2024-10 -2.2%) as well as the crashes (2025-02 -4.4%, 2026-01 -9.6%). The best case is about +6%/yr in calm or grinding markets, small next to a +100-300% BTC year. BTC collateral and short gamma lose together in a crash, which is wrong-way risk.
- **Data needed.** Deribit DVOL (2021-03 onward, free public API) and option trade history (history.deribit.com, free) for real prices, spreads and fees. Historical quotes need a paid source (approval required). Not on the server today. BVOL (2023-06..2026-11) is on the server but is an index, not tradable prices.
- **Power.** Per-month signal-to-noise about 0.36 (0.0121/0.0339 at 1 point of cost). The untouched window 2021-03..2023-10 (31 months, DVOL plus Deribit trades) gives an expected t of about 2.0 and roughly 63% power at one-sided α 0.05. Reaching t 2.8 needs 62-94 months, so a forward test alone takes 5-8 years.
- **Kill criterion (fix before any data is pulled).** On 2021-03..2023-10 with Deribit trade-based cost: close the idea if the mean net monthly P&L is ≤ 0, or the worst month at 0.5x is below -15% of BTC equity, or mean DVOL minus realized is below 3 vol points. If it passes, run forward at a fixed size; stop after 24 months if cumulative net is below 0 or if the spread averages under 3 points over any 12 months (2026 so far: 1.2).

### B. Kimchi-premium inventory cycling (Upbit KRW against Binance USDT), BTC beta kept at 1

- **Mechanism and payer.** Korean capital controls stop institutions from closing the gap, so Korean retail demand pushes KRW BTC prices above global prices during frenzies. The payer is the Korean retail buyer at the premium. Structure: hold BTC on both venues. When the premium is high, sell BTC on Upbit and buy the same amount on Binance. When it is low or negative, do the reverse. Rebalance by moving BTC between venues (crypto transfer, no bank remittance). Net BTC never changes.
- **Why it is listed.** It is the only mechanism found whose payoff tends to be largest in retail bull frenzies. It does not need the bull to continue.
- **Effect size source.** Makarov and Schoar (2020, Journal of Financial Economics) document Korean premia of up to about 40% that lasted weeks in late 2017 to early 2018. The size and frequency in 2019-2026 are unknown here. Measuring them is the first gate, not a result.
- **Data needed.** Upbit KRW-BTC candles (free public API) and daily USDKRW (free, for example FRED DEXKOUS). Not on the server; no registry row has ever used it. Also needed: fees (Upbit about 0.05%, Binance about 0.1%), BTC withdrawal fees, transfer and confirmation times, and whether direct Binance-Upbit transfers are allowed under the travel rule.
- **Capacity and limits.** Small. Bounded by Upbit order-book depth, inventory split across two venues, and how often the premium flips sign. Legal status under the Foreign Exchange Transactions Act has to be checked first: any version that needs bank remittance to repeat cycles is excluded. Even when it works it adds a few percent a year on a small account. It does not produce multiples.
- **Power.** It is an arbitrage with a locked spread per round trip, so the uncertainty is about how many round trips there are and how much each captures, not about prediction. Gate on DEV 2019-01..2023-10 (premium data never used): at least 20 independent entry-to-exit round trips are needed to estimate the mean capture with useful precision.
- **Kill criterion (fix before download).** Close if, on 2019-01..2023-10, fewer than 20 round trips occur at entry ≥ +3% and exit ≤ +0.5%, or if the median captured spread after all fees, withdrawal costs and a 60-minute transfer-delay haircut is below 1.0%, or if the legal path needs bank remittance.

### Not proposed
- Leverage: arithmetic in RC3 (f* 0.99-1.16). It wins only in a bull, which cannot be known in advance.
- Cheaper execution (maker orders, fee tier): lowers cost but creates no edge. It matters only as a cost input for A and B.
- Any further variant tested on 2019-2023 or 2023-11..2026-11 daily prices: both windows are used up (M5, U1).

## Recommendation
Hold BTC. Keep F4 as a frozen forward drawdown observation only. If more research is wanted, spend it on the measurement gates of A (DVOL plus Deribit trades for 2021-03..2023-10) and B (Upbit premium for 2019-01..2023-10), with the kill criteria above committed before any download. Do not run more price-pattern backtests on BTC or alt daily data.
