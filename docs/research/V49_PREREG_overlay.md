# V49_PREREG_overlay: BTC hold plus market-neutral overlay on margin (TRAIN only, pre-registered)

Status: frozen before any V49 computation. Written 2026-12-24 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). Runner: scratchpad/strategy_bt/harness/V49_overlay.py. Output: trading_data/cache/v49_train/results.json. Result note: docs/research/V49_RESULT.md. No registry write, no commit, no AWS, no paid data, no holdout read. Gate G stays 0.

## 0. Data guard and stop date
- Stop date END = 2023-10-31. Price data are read only from Binance UM daily klines and funding zips whose YYYY-MM (file name) is <= 2023-10, chosen by file name before any read (same loader as V44_taker_attack.py).
- Not opened: trading_data/cache/v25_train/panel.pkl and trading_data/cache/v26_train/C/panel.pkl. Both hold rows dated 2023-11-05 (see V33_RESULT.md). The V42 and V33 runs used those panels; V49 does not, so V49 numbers for the sleeves will not equal V33's.
- Everything in this run is dated <= 2023-10-31. The 2023-10-31 open is the last price used. The return dated 2023-10-31 needs the 2023-11-01 open, which is not read, so returns end on 2023-10-30 (see section 6).

## 1. Selection disclosure (read before the rules)
- The two overlay sleeves were chosen BECAUSE they were positive in both TRAIN halves in earlier runs: A = V42 C_W28_K10_s+ (docs/research/V42_RESULT.md, V44_RESULT.md with addendum), F = funding-2d (docs/research/V33_RESULT.md, funding-2d centre, H1 +195% and H2 +5.5% at 6bp). Selecting on positive results uses the same data that V49 then evaluates. V49 is therefore a re-estimate on selected sleeves, not an out-of-sample test. A pass here is a TRAIN screen. Confirmation needs data after 2023-11-06, which requires the user's approval.
- Other sleeves that were negative or failed in V33 and V42 were not carried forward.

## 2. Sleeves (per unit of sleeve gross, net of costs and funding)
- A taker (V42 C_W28_K10_s+, as implemented in V44): UM USDT perpetual klines; universe = symbols with why_excluded() None (ROT_orderlevel); PIT top 45 by 30-day median quote volume (BTCUSDT included, as in V44). Signal = 28-day mean of taker-buy quote share (tbqv/qv). Decisions every 7 days on the grid (t - 2020-03-01) mod 7 == 0. Long top 10 at +0.5/10 each, short bottom 10 at -0.5/10 each. Fewer than 20 valid names: hold zero.
- F funding-2d (V33 centre): score = -(trailing 7-day mean of daily funding sum), using only days with at least one print and a close. Universe = PIT top 45 by 30-day median quote volume, BTCUSDT excluded (as in V33). Decisions every 2 days on the grid (t - 2020-03-01) mod 2 == 0. Tail k = max(count // 3, 1) names per side. Fewer than 10 valid names: hold zero (assumed minimum, not checked against V33's CF.MIN_NAMES). Long the top k by score (lowest funding), short the bottom k, equal weight, dollar neutral.
  - Deviation: V33 used beta-neutral weights (CR2_factors.portfolio, mode neutral). Those weights were not reproduced, because the beta inputs come from the V33 panel that reaches 2023-11-05. V49 F is therefore dollar-neutral equal-weight and is not identical to V33 F.

## 3. Execution and cost
- Decision at close t. Fill at the open of t + L, L in {1, 2} days. Weights constant between rebalances. Sleeve return dated d = sum_i w_i (open_{d+1,i} / open_{d,i} - 1) for L=1 (same convention as V44; L=2 shifts the fill by one more day).
- Cost = c x sum |w_new - w_prev| at each effective rebalance, c in {10bp, 20bp} one way.
- Funding = -sum_i w_i F_i,d, F = daily sum of funding prints by UTC date; missing = 0.
- Missing or non-positive open on a held name: contributes 0 that day (counted, as in V44).

## 4. Overlay mix and margin accounting
- Account equity E. BTC leg: 1.0 x E held in BTCUSDT (UM perpetual price as the BTC proxy). BTC is never rebalanced. Its daily return is open-to-open. Entry and exit costs on the BTC leg are ignored (one trade each way, under 0.1 percent of the total at these costs).
- Overlay: gross g x E in the sleeve weights, with g in {0.25, 0.5, 1.0}, resized daily to g x E at the start of each day.
- Mix equity: E_{k+1} = E_k (1 + r_BTC,k + g s_k), where s_k is the sleeve net return (section 3).
- Total gross leverage = (BTC notional + overlay gross) / E = 1 + g, limit 2.0 (always satisfied since g <= 1.0; checked and reported).
- Collateral: BTC units are posted to the overlay margin account. Collateral haircut h = 20 percent (collateral value = 0.8 x BTC value). Initial margin = 50 percent of overlay gross (max 2x on the overlay). Maintenance margin = 5 percent of overlay gross.
- Daily margin check at the day start: (0.8 V_k + U_k) >= 0.5 g E_k, where V_k is BTC value and U_k the cumulative overlay P&L. Failing this is a margin failure (cell fails).
- Daily liquidation check on the intraday worst point using daily high and low: BTC leg low = V_k (1 + low/open - 1); overlay adverse excursion per name = w_i (low/open - 1) if w_i > 0, and w_i (high/open - 1) if w_i < 0, summed and multiplied by g E_k. Liquidation if 0.8 V_k (1 + btc_adv_k) + U_k + overlay_adv_k < 0.05 g E_k. Any liquidation fails that cell.
- Report the minimum margin ratio per cell.

## 5. Mixes (at most 6)
- The brief's full grid (3 gross levels x 2 sleeves alone and the pair = 9) exceeds the cap of 6. Run 5 mixes; BTC-only is the benchmark, not counted:
  - M1: BTC + 1.0 x A alone
  - M2: BTC + 1.0 x F alone
  - M3: BTC + 0.25 x (A + F)/2
  - M4: BTC + 0.5 x (A + F)/2
  - M5: BTC + 1.0 x (A + F)/2
- Not run: the alone sleeves at 0.25 and 0.5 gross (dropped to stay under the cap). Recorded here so they are not added later.

## 6. Halves, metrics and pass rule
- H1 = 2020-03-01..2021-12-31; H2 = 2022-01-01..2023-10-30 (returns; prices read through 2023-10-31). Full = 2020-03-01..2023-10-30.
- CAGR per half = (compounded)^(365 / calendar days) - 1. Max drawdown per half, equity starting at 1 on the first day of the half. Excess = CAGR_mix - CAGR_BTC in the same half.
- Pass rule P (per mix). Pass iff ALL hold:
  - (a) for every cell in {10bp, 20bp} x {L=1, L=2} x {H1, H2}: CAGR_mix > CAGR_BTC in that half;
  - (b) for every such cell: |MDD_mix| <= |MDD_BTC| in that half (not worse);
  - (c) no margin or liquidation failure in any cell;
  - (d) block bootstrap p of the excess over BTC, on the full period at 20bp L=1, < 0.01 (0.05 divided by 5 mixes). Method: daily excess g s_k, centred to mean zero; 7-day circular blocks; 5000 resamples; seed 49; p = share of resampled means >= the observed mean. p for every cell is reported.
- Full-period CAGR is reported but not used in the pass rule.

## 7. Minimum capital
- Assume the exchange minimum notional is 5 USDT per order (assumption; not checked against each symbol's Binance rule). Overlay order = E_k x |change in overlay weight of a name| on any day where the overlay weight changes (union of both sleeves' decision days).
- Minimum starting equity E0 = max over all overlay orders of 5 / (R_k |Delta w|), where R_k = E_k / E_0 along the mix path. Reported per mix and per gross level. Trades at fill lag 1 are used for the minimum.

## 8. Reproduction check (not a pass rule)
- Sleeve A is run through the V44 engine. Its numbers are compared with V42 C_W28_K10_s+ (10bp next open H1 165.8 / H2 47.1; 20bp 155.2 / 40.2; 10bp plus 1 day 147.1 / 62.0; 20bp plus 1 day 137.3 / 54.5, all percent). Any mismatch is reported as a reproduction failure of the sleeve and does not change the rules here.

## 9. What would change the verdict
- No parameter is tuned after seeing results. A pass is a TRAIN screen only. A pass does not open the 2023-11-06 holdout and does not change gate G.
