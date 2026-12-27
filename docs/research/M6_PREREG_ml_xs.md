# M6 PREREG: cross-sectional ML ranking on USDT-M perps (TRAIN only, AWS)

Frozen 2026-12-27 KST before any M6 computation. Changes after this commit need a dated amendment written before results are seen.
User order 2026-12-27: resume the research goal and run it on AWS. Deadline assumed 2026-12-28 14:00 KST.

## Honest status
TRAIN (to 2023-10-31) has been reused by hundreds of experiments. The feature list includes the V42 winner (taker buy share), so M6 is not independent of V42. A pass is a screen, not a confirmation; confirmation is forward only. No post-2023-11-06 data is opened.

## Data (files of month <= 2023-10 only; filtered by file name before opening)
- Universe symbols: the V42 list (V25 non-crypto exclusion), delisted included.
- 1h klines `binance_um_1h_train`, daily klines `binance_um_klines_1d_all` (2019-12..2023-10), funding, `binance_um_premium_1d_v46`, `binance_um_metrics_train` (about 2021-12 onward, NaN before).

## Panel interface: trading_data/cache/m6/panel.npz
- `t` int64 [T]: 4h decision times, UTC epoch seconds (00,04,..), from 2020-01-01 04:00 to the last t whose fill price exists (all data <= 2023-10-31 23:59).
- `sym` str [N].
- `X` float32 [T,N,F]: features using only information available at t (bars closed at or before t; metrics rows with create_time <= t-5min; daily premium/klines only for completed UTC days; funding prints with time <= t). NaN allowed. Raw values (ranking is done by the runner).
- `feat` str [F], `group` str [F] in {price, flow, funding, positioning, intraday}.
- `elig100`, `elig45` bool [T,N]: point-in-time top 100 / 45 by 30-day median daily quote volume over completed days, >= 30 days of history, 1h bar present at t.
- `px` float64 [T,N]: open of the 1h bar starting at t+1h (fill price for decision t). NaN if missing.
- `fund` float64 [T,N]: sum of funding rates with settlement time in (t+1h, t+5h] (rate paid by longs over the holding step).
- `btc` int: column index of BTCUSDT.
- Prefix invariance: recomputing with the data cut at any date must give identical X, elig, for all t before the cut.

## Model and walk-forward
- Features are rank-transformed per t within elig100 to [-0.5, 0.5] (NaN kept).
- Target, horizon h in {24h, 72h, 168h}: px[t+h]/px[t]-1, rank-transformed within elig100 at t.
- Models: (a) LightGBM regression: num_leaves 15, max_depth 4, learning_rate 0.03, 200 trees, min_data_in_leaf 2000, feature_fraction 0.7, bagging_fraction 0.7, bagging_freq 1, lambda_l2 10, seed 1, 1 thread, deterministic. (b) Ridge (closed form, NaN as 0, alpha 100). No tuning on results.
- Training rows: all 4h t, elig100 names. Refit every 60 days from 2021-01-01, expanding window from 2020-01-31. Embargo: a row is used only if t+h+1h <= refit time.
- Primary signal: at each t the mean of the cross-sectional ranks (within elig45) of the 6 predictions (2 models x 3 horizons).
- Primary portfolio: rebalance at 00:00 UTC; long top 10 / short bottom 10 of elig45, equal weight +0.5/-0.5; the held weight is the mean of the last 3 daily targets. Weights constant between rebalances. Daily net = w.(px_next/px-1) - w.funding(day) - c*sum|w-w_prev|. Missing px contributes 0 and is counted.
- Test window 2021-01-01..last full day (2023-10). Halves split at 2022-06-01.

## Pass rule (primary only, all must hold)
1. Net > 0 in both halves at c = 10bp and 20bp.
2. Net > 0 in both halves at 10bp with the whole signal delayed 24h.
3. One-sided 7-day block test on full-period net at 10bp, p < 0.05.
4. Refit label-permutation null, 200 replicates: targets reassigned among elig100 names at each t with a random key order fixed per 7-day block, whole walk-forward refit, portfolio built the same way on real returns. Statistic: Sharpe of gross minus funding (no cost, so turnover does not help the real run). p = (1+#null>=real)/201 < 0.05.
5. BTC + 1.0 x sleeve (BTC held without funding, sleeve at 10bp): CAGR above BTC hold and max drawdown not more than 5 points worse.
Verdict: PASS / REJECT. NOT_EVALUABLE if a gate below fails.

## Gates before the real run
- Synthetic oracle: planted predictive feature is found (null p < 0.05); pure noise features give sleeve gross Sharpe near 0 and no leak (shifting targets past the embargo must not change training rows).
- Prefix invariance test on the real panel.

## Secondary (reported, no pass role)
Each model x horizon alone; elig100 with K=20; drop-one-group (5) and single-group (5); 4 LightGBM variants (num_leaves 7/31, trees 100/500); alpha of the primary sleeve over the F17 rule (28d taker share top10/bottom10 weekly) in the same window; yearly returns; turnover.

## AWS
ap-northeast-2, c7i.16xlarge (about 3.23 USD/h), one instance, shutdown = terminate, hard stop at 8h (cap about 26 USD), results synced to s3://coin-sprint-302263081555-apne2/z12/m6_20261227/. All instances verified gone afterwards.

## Amendments (all written before any M6 performance was computed)
- A1 (2026-12-27): metrics rows are used only if create_time <= t-1h (was t-5min); the publication lag of the archive is unknown.
- A2 (2026-12-27): reported, no pass role: missing-price held names charged -50% once, missing funding count, mean BTC weight inside the sleeve.
- Known limit: the permutation null is conditional on the frozen design (6 models x 3 horizons, features chosen on a reused TRAIN span including V42's); it is not a correction for the whole research search.
