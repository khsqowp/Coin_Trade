# V39 prereg: equal-weight ensemble of the preregistered crypto sleeves, TRAIN only (2026-12-24, written before the run)

Question: does an ensemble built without choosing winners beat spot BTC hold after costs on TRAIN?

Disclosure: the four families below were already run on these same data (V25 A-D, V26 A-C; results in `V25_RESULT.md`, `V26_RESULT.md`, `V26_AUDIT.md`). Their centre configurations are fixed by grid position, not by performance, so no winner is picked here.

Data: strictly before 2023-11-06. Panels `trading_data/cache/v25_train/panel.pkl` (ends 2023-11-05) and `trading_data/cache/v26_train/C/panel.pkl` (cut at 2023-11-05). The V26 C funding is rebuilt from the panel's daily funding sum and settlement count, because the raw 2023-11 funding file also holds rows dated 2023-11-06 or later and is not opened. No raw file or row dated 2023-11-06 or later is opened.

Sleeves (centre = lower-middle grid index on every dimension; each sleeve is a unit-capital daily return stream):
- S1 V26 A trend, long/flat: `A_L60_LF_V30` (lookback 60 of [14,30,60,90,120,180]; inverse-vol window 30 of [30,90]). Runner `V26_A.py`.
- S2 V26 B funding carry, dollar neutral: `B10` (L_funding_days 7 of [1,7,21]; leg_frac 0.2 of [0.2,0.3]; alpha 0.25 of [0.25,1.0]; rebalance 1 of [1,7]). Runner `V26_B.py`.
- S3 V26 C catalog leaders, long only: equal weight of the three grid centres `vol_C` (volume surge), `don_C` (Donchian 70, hold 25), `dt_C` (Dual Thrust K 0.5, period 4, hold 20). Runner `V26_C.py` (its frozen rule code, with the funding reconstruction above).
- S4 V25 base rotation: `K8_H3` (14-day momentum, long 8 / short 8, rebalanced every 3 days with three offsets, drifting, F12 rules). Runner `V25_A.py` / `ROT_orderlevel.py`.

Sleeve returns follow each runner's stored convention: S1, S2, S4 are one full-span run sliced into the halves; S3 is run separately in each half, as V26 C did.

Costs: 10bp and 20bp one way on every trade, plus funding (sleeves S1-S4 charge funding as their runners do).
Fill: base lag (fill at the open after the decision) and one extra day of delay (lag 2).
Halves: H1 2020-03-01..2021-12-31 and H2 2022-01-01..2023-11-05.

Mixes (four, fixed in advance; nothing else is run):
- M1 equal weight of S1..S4 (25% each, rebalanced daily).
- M2 0.5 spot BTC + 0.5 x M1.
- M3 spot BTC 1.0 + 0.5 x mean(S2, S4), the two market-neutral sleeves overlaid with margin.
- M4 inverse-volatility weights over S1..S4, w_i,t proportional to 1/sigma_i,t, where sigma_i,t is the std of the sleeve's daily returns over the 90 days before t, inside the same half. Equal weight until 90 past days exist in the half.

Benchmark: spot BTC hold within each half. Entry at the open of the half's first day plus (lag - 1) days, one fee at entry, no funding (spot), hold to the half's end.
Mix costs: the sleeves' own costs are used; rebalancing between sleeves and the BTC leg is not charged beyond the single BTC entry fee (disclosed limit).

Pass rule, per mix: in BOTH halves, at BOTH costs and BOTH fill lags, CAGR(mix) > CAGR(spot BTC) AND |max drawdown(mix)| <= |max drawdown(spot BTC)|.
CAGR = prod(1+r)^(365/days) - 1 on daily returns; MDD from the daily NAV starting at 1.

Multiplicity: 4 mixes, 2 halves, 2 costs, 2 lags, reported in full. No mix is frozen by this run. A pass is a candidate for a new prereg, not a result to trade. TEST stays closed.

Verification before combining: each sleeve's per-half CAGR at 10bp, base lag, must reproduce its stored result. S1, S2, S4 must match to 1e-9. S3 is allowed a difference from the funding reconstruction; the observed difference is reported.

Output: `trading_data/cache/v39_train/results.json`; verdict in `docs/research/V39_RESULT.md`.
