# E3 Approaches: feasibility bounds and return-raising levers (DESCRIPTIVE)

Status: DESCRIPTIVE and PROVISIONAL. No new trials, no pass claims, no criteria changed. No CONFIRM-class read (2026-12-01 onward), no closed holdout read (coin 2023-11+, US after 2018-10-26). G pass count 0. Every number is a recomputation from stored data or from stored result JSON or docs. None is a result.

Sources: `D1_ROOT_CAUSE.md`, `D2_ROOT_CAUSE.md` (A3/A4 waterfalls, single-lever sensitivity), `D3_ROOT_CAUSE.md`, `D5_DATA_INVENTORY.md`, `L1R3_NONE.md`, `GOAL_20261223_FINAL_R2.md`. Daily series: `yahoo_daily_crypto_yf` (BTC-USD, ETH-USD adj_close, cut to 2020-07-01..2023-10-31) and `yahoo_daily_us_etf` (SPY adj_close, cut to 2002-07-01..2018-10-26). Script: `scratchpad/strategy_bt/harness/E3_numbers.py`.

## 0. Stored anchors

- Coin B&H, TRAIN window 2020-07-01..2023-10-31 (1217 days): BTC CAGR 48.7%, vol 63.9%, MDD -76.6%. ETH CAGR 85.6%, vol 84.4%, MDD -79.4%.
- US B&H, SPY 2002-07-01..2018-10-26 (4111 days): CAGR 8.5%, vol 22.5%, MDD -55.2%.
- A3 C1 (D2): net 9.06%/yr. Funding +10.22%/yr, basis -0.05%/yr, roll fees -0.11%/yr, idle collateral 50.2% at 0% cash.
- A4 C1 (D2): net 7.42%/yr. Funding +8.79%/yr, total cost -0.67%/yr, mean spot notional 49.7% of equity. A4 HG (2022-23) 2.00%.
- Funding per unit notional (D2 BTC daily means, derived): 2021 30.6%/yr, 2022 4.2%/yr, 2023 6.2%/yr. A4 cost per unit notional ~1.34%/yr.

## 1. Requirement table: edge needed to match B&H net

Model: strategy return = e x R + edge - T x c. Here e is market exposure, R is the B&H rate in the regime (arithmetic annual, mean daily return x 365 on regime days), T is one-way exposure change per year, and c is cost per side. Break-even: edge* = (1 - e) x R + T x c.

Regimes are ex-post labels from the prior 90-day return: coin bull > +20%, bear < -20%; SPY uses +/-10%.
- BTC: bull R = 150.6% (37.7% of days), bear 3.9% (22.9%), sideways 7.0% (39.4%).
- ETH: bull 133.6% (45.3%), bear 96.9% (16.9%), sideways 56.1% (37.8%).
- SPY: bull 15.9% (18.5%), bear -1.1% (7.3%), sideways 15.2% (74.2%).

edge* (%/yr, gross, market-neutral e = 0, c = 6 bp): T = 1, 4, 12, 52, 250 per year. Turnover cost T x c = 0.06, 0.24, 0.72, 3.12, 15.0 %/yr.

| series / regime | T=1 | T=4 | T=12 | T=52 | T=250 |
|---|---|---|---|---|---|
| BTC bull | 150.7 | 150.8 | 151.3 | 153.7 | 165.6 |
| BTC sideways | 7.05 | 7.23 | 7.71 | 10.11 | 21.99 |
| BTC bear | 3.92 | 4.10 | 4.58 | 6.98 | 18.86 |
| BTC full window | 48.8 | 49.0 | 49.5 | 51.9 | 63.7 |
| ETH bull | 133.7 | 133.9 | 134.3 | 136.7 | 148.6 |
| ETH sideways | 56.2 | 56.4 | 56.9 | 59.3 | 71.1 |
| ETH bear | 96.9 | 97.1 | 97.6 | 100.0 | 111.9 |
| SPY bull | 16.0 | 16.2 | 16.7 | 19.1 | 31.0 |
| SPY sideways | 15.2 | 15.4 | 15.9 | 18.3 | 30.2 |
| SPY bear | -1.0 | -0.9 | -0.4 | 2.0 | 13.9 |
| SPY full window | 8.5 | 8.7 | 9.2 | 11.6 | 23.5 |

Half exposure (e = 0.5, c = 6 bp) lowers R by half: BTC bull 75.4 to 90.3, BTC sideways 3.6 to 18.5, BTC full 24.4 to 39.4, SPY bull 8.0 to 23.0, SPY full 4.3 to 19.2 (T = 1 to 250).

Reading (descriptive): each extra 1 unit of T per year adds 0.06 pt/yr at 6 bp (0.05 at 5 bp). Turnover matters little until T is around 50. The A4 C1 implied turnover is about 5.6 equity-units/yr (cost / (2 legs x 6 bp) / 3.34 yr). A4 net 7.42% is +0.4 pt above the BTC sideways rate (7.05%). A3 net 9.06% is +2.0 pt above it. Neither clears the bull rate (150%) or the BTC full-window rate (48.7%).

## 2. Cost-reduction lever sizes (%/yr, on A3 C1 and A4 C1)

Per bp per side per year, from stored cost totals at 6 bp: A3 0.0186 pt/yr (roll fees only), A4 0.111 pt/yr (roll plus top-up fees).

| lever | assumption | A3 C1 | A4 C1 |
|---|---|---|---|
| taker 6 bp to maker 2 bp (rolls and top-ups) | 4 bp per side | +0.07 | +0.44 |
| taker 6 bp to maker 0 bp (upper bound) | 6 bp per side | +0.11 | +0.67 |
| fee tier, -2 bp per side | 2 bp | +0.04 | +0.22 |
| fee 0 bp (stored D2 run) | 0 bp | +0.10 (9.16 vs 9.06) | HG +0.59 (2.59 vs 2.00) |
| collateral yield y on idle share | idle 50.2% (A3), ~50% (A4) | +0.50 per 1% y; +1.5 at 3%; +2.5 at 5% | same |
| roll frequency (stored D2 runs) | A3 semiannual 10.16% (77 G4 breaches); monthly 7.78% | +1.10 / -1.28 | HG monthly 1.06, semiannual 1.45 (vs 2.00) |
| perp-only vs dated-quarterly roll | not stored; no dated-quarterly series in any result | not computed | not computed |

Arithmetic only: 0 bp maker plus 3% collateral yield on A4 gives 7.42 + 0.67 + 1.5 = about 9.6%/yr. Collateral yield at 2.0% or higher lifts A4 HG (2022-23) from 2.00% to 3.0%, which is the stored floor (0.5 x 2.0 = 1.0 pt). This uses the idle share from 2020-23 and assumes the yield is earned on that share in 2022-23.

## 3. Exposure-shape levers

### 3a. Simulations (daily close-to-close; no leverage; cost 6 bp coin and 5 bp SPY per side on |change in e|)

Sim B&H includes a 6 bp entry cost, so it differs slightly from section 0.

| series / window | strategy | CAGR % | vol % | MDD % | turnover /yr | mean e |
|---|---|---|---|---|---|---|
| BTC 2020-07..2023-10 | B&H | 49.1 | 63.9 | -76.6 | 0.30 | 1.00 |
| | const 0.5 | 28.5 | 32.0 | -48.8 | 0.15 | 0.50 |
| | binary (prior 90d > 0) | 50.9 | 47.9 | -57.7 | 14.1 | 0.57 |
| | vol target 40% | 35.3 | 42.2 | -64.7 | 5.4 | 0.71 |
| ETH 2020-07..2023-10 | B&H | 86.7 | 84.3 | -79.4 | 0.30 | 1.00 |
| | const 0.5 | 49.5 | 42.2 | -52.1 | 0.15 | 0.50 |
| | binary (prior 90d > 0) | 68.7 | 69.2 | -68.6 | 12.0 | 0.62 |
| | vol target 40% | 56.6 | 42.7 | -57.1 | 5.0 | 0.59 |
| SPY 2002-07..2018-10 | B&H | 8.3 | 22.5 | -55.2 | 0.09 | 1.00 |
| | const 0.5 | 4.5 | 11.2 | -31.3 | 0.04 | 0.50 |
| | binary (prior 90d > 0) | 3.7 | 13.1 | -27.9 | 15.8 | 0.73 |
| | vol target 10% | 5.7 | 10.5 | -20.7 | 5.0 | 0.66 |

Reading: binary exposure beats B&H on BTC by +1.8 pt but trails on ETH by -18.1 pt, so the sign is not stable across assets. Vol targeting and half exposure cut MDD but cost 13.8 to 30 pt of CAGR (coin) or 2.6 pt (SPY). Drawdown saved is return forgone, as in the registry (rows 48, 278).

### 3b. Leverage on market-neutral carry, limited by margin (closed form)

A short perp with notional N and collateral C is liquidated when price rises by r >= C/N - m, with m = 5.5% (D2 convention). The largest notional per unit equity is therefore L_max = 1 / (r + m).
- r = 114.5% (A3 short rally): L_max = 0.83.
- r = 173% (BTC one-quarter rally, D2): L_max = 0.56.

Equity return = L x (f - c_notional), with f from section 0 and c_notional = 1.34%/yr:
- L = 0.56: 2021 16.4%, 2022 1.6%, 2023 2.7% per year.
- L = 0.83: 2021 24.4%, 2022 2.4%, 2023 4.1% per year.

Leverage scales carry linearly, but the cap is set by margin and the funding regime. At the 2022 funding level, no admissible L reaches the 3% HG floor.

### 3c. Partial hedge

Strategy = (1 - h) x R + edge - T x c. To beat B&H: edge >= h x R (plus T x c, at most 0.1 pt for T <= 1.7).
- h = 0.25 / 0.50 / 0.75 needed edge: BTC sideways 1.7 / 3.5 / 5.2; BTC bull 37.6 / 75.3 / 112.9; ETH sideways 14.0 / 28.1 / 42.1; SPY bull 4.0 / 8.0 / 12.0; SPY sideways 3.8 / 7.6 / 11.4.

## 4. Ranked approaches (5)

Ranking is by net gain versus B&H in the regime where it matters. Every entry is descriptive.

1. **Margin-capped delta-neutral funding carry with top-up (A4 structure, L about 0.56).** Expected net: +7.4%/yr full sample; +2.0%/yr in 2022-23. Versus B&H: about +0.4 pt over BTC sideways, far below in bull. Evidence: A4 C1 7.42% (registry 373), HG 2.00% (374). Confirmation needs a funding regime not yet consumed. The 2023-11+ holdout is closed, so this means forward accumulation or a new pre-registered window; the stored sample has one high-funding regime (2020H2-2021 carries 81% of BTC funding in the trade window). Failure reason: the return is funding-regime dependent (2022-23 at 2.0% is below the 3.0% floor).

2. **Maker execution on carry rolls and top-ups.** Expected: +0.44 pt/yr (A4, 2 bp maker); +0.07 (A3). Evidence: 0.111 pt/yr per bp on A4 (stored cost 2.227% over 3.34 yr at 6 bp). Confirmation needs maker fill rates and adverse-selection data. Fill logs or order-book data are required, since 1m bars cannot resolve queue position. The fee-tier schedule is not stored. Failure reason: maker fills on roll and top-up dates may fill adversely. Maker fills are not modelled in D1, L1R3 or D2.

3. **Interest-bearing collateral (USDC/USDT yield).** Expected: +0.50 pt/yr per 1% of yield on idle collateral (about 50%). Lifting A4 HG to the 3.0% floor needs about 2.0% yield. Evidence: idle share 50.2% (A3 C1), 0.5 x y arithmetic. Confirmation needs venue yield history and margin-eligibility terms. These are not in the stored data, and buying them needs approval. Failure reason: yield on margin-eligible collateral may be zero or tied to the same funding regime, and it adds counterparty risk.

4. **Volatility-target exposure on SPY (or BTC): a drawdown reducer, not a return raiser.** Expected: SPY CAGR 5.7% vs B&H 8.3% (-2.6 pt), MDD -20.7% vs -55.2%. Evidence: simulation above, plus registry row 48 (15% target: CAGR 22.4 to 14.4 on the mom126 base). Confirmation needs a fresh US window: D3 gives about 17 years at 5% vol for a 3%/yr edge, and the US DEV range is consumed. Failure reason: bull opportunity cost. SPY bull rate is 15.9%/yr, and the drawdown saved is the return given up.

5. **Binary trend exposure on BTC (prior 90d > 0).** Expected: BTC +1.8 pt over B&H in-sample, ETH -18.1 pt. Evidence: simulation above (turnover 14.1/yr at 6 bp, already in the numbers). Confirmation needs a fresh asset and time window. The TRAIN window has been used by about 376 cells in the shared denominator. Failure reason: the sign flips across ETH, and the rule was picked inside a consumed window.

Bottom line: on stored numbers, nothing beats buy and hold in a bull regime. The break-even is 151% for BTC bull and 16% for SPY bull, against carry at 7-9%/yr. Carry is the only gross-positive, non-bull return stream, and it sits at 7.4-9.1% full-sample and 1.4-2.0% in 2022-23. The cost and collateral levers add about 0.5 pt per 1% of yield and 0.1 to 0.7 pt from fees. Exposure overlays lower drawdown but also lower return. So nothing in these data beats buy and hold on return. The only levers that move risk are overlays, and they cost return.

## 5. Limits

- Regime labels are ex-post and classify the same days used to compute R. They describe the regime; they do not forecast it.
- Simulations use adj_close, no spread, no slippage, no funding in the daily simulations (funding is in the section 0 and 3b numbers only). Results are descriptive and are not candidates.
- Turnover for A4 is derived from cost and may not match its rebalance count.
- No CONFIRM-class or closed-holdout data was read. Only the TRAIN and DEV ranges were used, and only as descriptive statistics.
