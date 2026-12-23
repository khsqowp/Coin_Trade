# V28 forward power: how long the frozen F4-F16 records must run

Runner: `scratchpad/strategy_bt/harness/V28_power.py` (output `scratchpad/strategy_bt/harness/V28_power.out.txt`).
Data used: `trading_data/cache/v25_train/panel.pkl` only, daily C, Q, F, 2020-01-01..2023-11-05. Noise sample 2020-08-01..2023-11-05 (1192 days). Nothing after 2023-11-05 was loaded. US data is not used: every candidate is crypto. No prereg or scorer was edited.

## Method
- Proxy daily streams per candidate (see "Proxies"). Each stream is demeaned, so expected gross return is zero.
- Candidate stream = demeaned gross + edge/365 on its alpha stream, minus bp/1e4 times turnover. Edge is annual gross alpha, shown at 0, 10, 20 and 40 percent.
- BTC hold benchmark has zero drift. Moving block bootstrap, block 30 days, paired across streams, 1000 paths, up to 1830 days.
- For each N the written pass rule is evaluated on the first N days. N80 is the first N with pass probability at least 0.8.
- Months = days / 30.44. The planned window is 373 days (2026-12-24..2027-12-31), so one review at window end.
- Analytic reference: the one-sided 5% test on the mean excess return, N = ((1.645+0.842) * sd_daily / mu_daily)^2, with sd taken from the proxy excess over BTC.

## Self-check (asserts in the runner)
- Stats prefix check: total return and drawdown on a known path.
- Lag-2 position check for the F4 share.
- iid normal, mu 1%/day, sd 3%/day, N=56: one-sided 5% mean test power 0.803 (accepted 0.77-0.83).
- Rotation guard: a short rising 2%/day closes at close 36, stays flat, and re-enters at the next rebalance.
- Demeaned streams have zero sample mean.

## Results
Sample BTC ann. vol 0.649; BTC zero-edge geometric drag -0.210/yr. Turnover/day: F4 0.043, 8/3 rotation 0.263, 12/2 rotation 0.277, F9 proxy 0.407.

| Cand. | Benchmark | Written pass rule (short) | N80 at 10% / 20% / 40% edge (months) | Pass at zero edge, 373 d | Pass at 20% edge, 373 d | Analytic 5% mean test at 10 / 20 / 40% (months) |
|---|---|---|---|---|---|---|
| F4 | BTC hold | DD>40% in window; MDD 15 pts smaller; final >= 75% of BTC | >60 / >60 / 15.5 | 0.41 | 0.61 | 1279 / 320 / 80 |
| F9 | none | net positive at 6 and 12 bp | >60 / >60 / 23.6 | 0.24 | 0.46 | 372 / 93 / 23 |
| F10 | BTC hold | BTC+0.5 sleeve beats BTC at 12 bp, MDD not larger | >60 / >60 / 60.1 | 0.16 | 0.33 | 267 / 67 / 17 |
| F11 | BTC hold | CAGR above BTC, MDD not worse | 18.5 / 11.5 / 5.2 (zero-edge N80 48.3, drag artifact) | 0.68 | 0.81 | 1616 / 404 / 101 |
| F12 | none | net CAGR > 0 at 10 and 20 bp; BTC+0.5 sleeve >= BTC | >60 / >60 / 58.2 | 0.20 | 0.39 | 4476 / 1119 / 280 |
| F13 | none | F12 rule and MDD below F12 (both bp) | >60 / >60 / >60 | 0.02 | 0.06 | 4477 / 1119 / 280 |
| F14 | none | as F12 (design C) | >60 / >60 / 34.6 | 0.18 | 0.40 | 4008 / 1002 / 251 |
| F15 | BTC hold | total > BTC and |MDD| < BTC at 10 and 20 bp | >60 / >60 / 22.3 | 0.57 | 0.64 | 2242 / 561 / 140 |
| F16 | BTC hold | as F15 | 54.0 / 35.5 / 15.8 | 0.60 | 0.67 | 1775 / 444 / 111 |

Read with the 373-day window. Any N80 above about 12.3 months means the single review at 2027-12-31 cannot reach 80% power at that edge. Monte Carlo standard error on each pass probability is about 1.5 points (1000 paths).

## Reading the table
- Written rules versus a real test. Only the analytic row is a 5% test. The written rules are not 5% tests. F9, F10, F12, F14 pass at zero edge 16-24% of the time, F4 41%, F11/F15/F16 57-68%. Under the zero-edge convention those rates are upper bounds from volatility drag, not evidence of skill (see caveats).
- F11, F15, F16 are the weak rules. Their pass rates at zero edge are high because a hedged book has less volatility than BTC, so its zero-mean stream compounds less negatively (BTC drag -21%/yr). The N80 numbers for F11, F15, F16 mostly reflect this and should not be read as power.
- F13 almost never passes in the proxy (2-6% at 0-20% edge, 10% at 40%). The MDD condition on the proxy guard is the binding part. The real guard may differ; the proxy should not be taken as a verdict on F13.
- Even the ideal 5% mean test needs 80+ months at 40% excess edge and over 250 months for the rotation sleeves at 40%. A 12-month record cannot confirm a 20% excess edge on these proxies with 80% power.
- At a 40% edge, F4, F9, F15 and F16 reach 80% power in 16-24 months (F11 in 5, but drag-driven). F10, F12 and F14 need 35-60 months.

## Proxies (nearest stand-ins, not the scorers' data)
- F4: exact formula on BTC closes from the panel (not spot). 20 bp per unit traded, weight lagged 2 days.
- F9: funding-2d not reproduced. Stand-in: dollar-neutral top/bottom 10 of top-30 by volume, ranked on funding, rebalanced every 2 days, price return less funding. Turnover is assumed; power is unreliable.
- F10: the five V9 rules are not reproduced. Stand-in: 0.5 of the F12 sleeve (14/3/8) on BTC, costs 12 bp.
- F11: exact in construction (long BTC 1.0, short 0.5 across the top 30 alts by 30-day median volume, monthly rebalance, 10 bp). Funding ignored.
- F12/F13: 14/3/8 rotation on the top 45 by 30-day median volume, close-to-close, single offset, 1x gross. F13 guard is applied at the close (the prereg says next open). Stablecoins and listed index/non-crypto names excluded by name only.
- F14: K=12, R=2 on the same engine. The non-PERPETUAL exclusion cannot be applied: the panel has no contract type.
- F15/F16: BTC core (F4 share, lag 2) plus the F12 stand-in sleeve. F16 scales longs by the F4 share at decision.

## Caveats
1. Convention. Zero edge means zero arithmetic mean gross return. Compounding then gives BTC a -21%/yr geometric drag and a hedged book less. That favours low-volatility candidates in "beats BTC" rules, so the zero-edge false pass rates for F11, F15, F16 are overstated. A drag-matched null was not run.
2. Sample. 2020-08..2023-11 has BTC vol 65% and a bear phase, and excludes 2024-26. Forward volatility could differ.
3. Block bootstrap of 30 days assumes stationarity over 3.3 years of data.
4. The one-year window (373 days) is short for every rule here.
5. No trading, no orders, no AWS, no container work. No prereg or scorer was edited.
