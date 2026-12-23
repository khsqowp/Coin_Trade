# V50_PREREG_execution: execution realism for sleeve A and mix M1 (TRAIN only, pre-registered)

Status: frozen before any V50 computation. Written 2026-12-24 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). Runner: scratchpad/strategy_bt/harness/V50_exec.py. Output: trading_data/cache/v50_train/results.json. Result note: docs/research/V50_RESULT.md. No parameter changes, no new signals, no registry write, no commit, no AWS, no downloads, no holdout read. Gate G stays 0.

## 0. Data guard and stop date
- END = 2023-10-31. Daily klines and funding: UM zips with YYYY-MM (file name) <= 2023-10, chosen by name before any read (V44/V49 loaders). 1h klines: only MANIFEST.csv rows with month <= 2023-10 (the manifest holds no later month; the filter is applied in code anyway). Any 1h row with open time after 2023-10-31 23:00 UTC is dropped and counted.
- Not opened: any panel pickle (v25, v26 panels hold rows dated 2023-11-05). V42 results JSON is read only for the reproduction check (it is a result file, not data).
- Returns are dated <= 2023-10-30, as in V49 (the 2023-11-01 open is never read).

## 1. Objects under test
- Sleeve A = V42 C_W28_K10_s+ through the V44 engine (V49 definitions, section 2 there): PIT top 45 universe, 28-day mean taker-buy quote share, weekly decisions (t - 2020-03-01) mod 7 == 0, long top 10 at +0.5/10, short bottom 10 at -0.5/10, decision at close of day t, fill at next daily open (lag 1), cost 20bp one way, funding from UM funding zips.
- Mix M1 = BTC hold (1.0 x equity, UM BTCUSDT) plus 1.0 x sleeve A (V49 M1), daily-resized BTC leg as in V49 section 4.
- Reproduction gate (not a pass rule): sleeve A at 20bp next open must match V42 C_W28_K10_s+ (V49 reported all 8 cells matching). If not, the run stops and reports the failure.

## 2. Q1 fills: average price of the first 1h, 4h and 24h after the decision
- Decision time tau = 00:00 UTC of day t+1 (the close of day t, the same instant as the next daily open). Baseline fill = daily open O_{t+1} (V49 next-open).
- Window average P_i(W) for W in {1h, 4h, 24h} = sum(quote volume) / sum(base volume) over the 1h bars that start at tau, tau+1h, ... (W bars). Each name needs all W bars present; otherwise the name's trade is marked missing for that window and is excluded from that window's fill statistics (the missing share of |delta w| is reported).
- Fill cost in bp for a trade i = sign(delta_i) * (P_i / O_j - 1) * 1e4 (O_j = baseline open at the rebalance day j).
- Adjusted sleeve return on rebalance day j: net_adj[j] = net[j] - sum_i delta_i * (P_i / O_j - 1), where delta_i is the signed weight change (entries and exits both at the window average). This is the first-order mark difference of the trade at the window average versus the open. Missing-window names keep the baseline (no adjustment) and this share is reported.
- Output per window: mean |delta|-weighted fill cost in bp, p50 and p90 by trade, and the sleeve H1 / H2 / full CAGR and MDD at 20bp, next open, compared with the baseline.

## 3. Q2 short squeeze: intraday adverse excursions (1h highs and lows) and M1 margin
- For each holding period (fill day j to the next rebalance), entry price = O_j of each name. Hourly adverse excursion per name: short side = max over the holding hours of (high_h / O_j - 1); long side = min over the holding hours of (low_h / O_j - 1).
- Leg worst: (a) upper bound = sum over the leg's names of their per-name worst excursion times |w_i| (names can peak at different hours, so this is a strict upper bound); (b) same-hour = max over holding hours of sum_i |w_i| * (high_h,i / O_j - 1) for shorts, and the same for longs with lows. Whole book worst: (a) and (b) as above with both legs combined (book adverse = short leg + long leg, equity fraction for sleeve gross 1.0).
- Report the worst holding (date, names), the median holding worst, and the number of holdings where any short name's 1h high reached >= 2 x its entry open within the holding (realized doubling events).
- M1 margin at 1h: collateral = BTC leg at 0.8 (haircut 20 percent), overlay gross g = 1.0, maintenance 5 percent of gross, initial margin 50 percent (checked at day start). Daily-resized BTC value V_k = E_k (V49). Hourly check: coll_h = 0.8 E_k (low_btc,h / open_btc,k) + g E_k adv_h, where adv_h = sum_i w_i (low_i,h / O_i - 1) for w_i > 0 and sum_i w_i (high_i,h / O_i - 1) for w_i < 0. Liquidation at hour h if coll_h < 0.05 g E_k. Report the minimum margin ratio coll_h / (g E_k) over all hours, the number of liquidation hours, and the daily-resolution ratio from V49 for comparison (the daily check uses each leg's own daily worst, so it is more conservative).
- Analytic threshold: with no overlay adverse move, the BTC drop that liquidates M1 within an hour is b where 0.8 (1 + b) = 0.05, i.e. b = -93.75 percent. Reported as a number, not tested.

## 4. Q3 per-name slippage from 1h quote volume (square-root impact)
- Model: impact fraction = Y * sigma_1h * sqrt(Q / V_1h), with Y = 1.0 (coefficient, stated, not fitted), sigma_1h = standard deviation of 1h log returns over the 168 bars before tau, V_1h = median 1h quote volume over the 168 bars before tau (causal, from bars starting before tau). Q = account size x |delta w_i| for M1 at g = 1.0 (the overlay notional change in USD).
- Account sizes: 10,000, 100,000 and 1,000,000 USD. Per trade: impact in bp, participation Q / V_1h (share of the 1h quote volume). Per rebalance cost = sum_i |delta w_i| * impact_i (fraction of equity). Report the mean and p90 of impact per trade, the worst name, the share of trades with participation > 10 percent, and the total cost in percent of equity per year and per half, compared with the 20bp fee.
- Names with fewer than 168 valid prior bars or zero 1h volume are excluded and their share reported.

## 5. Q4 stress: one short name doubling within a day
- Shock: one short name's price doubles (high = 2 x open) within the day, while held at its sleeve weight w_i (negative). Equity loss = |w_i| g E_k. Worst case over all holdings = max |w_i| (the largest short weight in the run).
- Margin after the shock: coll = 0.8 E_k - g E_k |w_i| (BTC leg unchanged), compared with maintenance 0.05 g E_k. Reported with the equity loss and the M1 equity path effect.
- Extra bound (not the asked stress): all shorts of one holding doubling in the same day (equity loss = short gross, and the margin check).

## 6. Halves, metrics and reporting
- H1 = 2020-03-01..2021-12-31; H2 = 2022-01-01..2023-10-30; full = 2020-03-01..2023-10-30. CAGR and MDD as V49.
- No pass rule. This is a diagnostic. Verdict field reports only the measured numbers.
- Output: trading_data/cache/v50_train/results.json. Result note: docs/research/V50_RESULT.md.

## 7. What would change this
- Any follow-up (a different fill model, a different impact coefficient, or a new margin rule) needs its own prereg. No parameter is tuned after results.
