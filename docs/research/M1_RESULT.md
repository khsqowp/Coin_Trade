# M1 result: daily momentum rotation, nested walk-forward (2026-12-23)

Verdict: REJECT. Criteria 3 (drawdown) and 6 (selection null) pass; 1, 2, 4 and 5 fail. Data after 2023-10-31 was not opened. G pass 0.

Validity gate PASS: false-pass 0.015 with no planted signal; recovery 0.04, 0.84 and 1.00 at planted drifts of 0.3, 0.6 and 1.0 percent a day (200 draws each).

OOS 2019-01-01 to 2023-10-31, 20 bp per side: 28.3x against 9.3x for BTC, CAGR 99.6 against 58.7 percent, maximum drawdown -69.3 against -76.6 percent. Excess 0.23 log a year, tracking volatility 0.88, bootstrap p 0.268. Beta 0.45, alpha 0.48 log a year, p 0.088. Years (strategy, BTC): 2019 +52, +94; 2020 +128, +302; 2021 +1889, +60; 2022 -54, -64; 2023 to October -11, +109.

Stress, total log excess: base +1.11; 40 bp +0.02; one extra day of delay -1.56; 10 percent extra end-of-life loss +1.14. Selection null p 0.021, timing null p 0.001 (1,000 draws each): the signal and the gate carry information, but not enough to beat BTC reliably.

Why it fails (descriptive, M1_diagnose.py): the excess is one alt season, 2021 +2.52 log against -1.42 for the other four periods together. Only 21 percent of the 87,552 configurations beat BTC over the window, and only 2.8 percent did in 2023. The selector kept choosing one-coin portfolios with a 14-day lookback and about 60 times yearly turnover. With zero cost and one extra day of delay the excess is still negative (-0.31), so the value sits in the first day after the signal. BNB is the largest single contributor.

Artifacts: trading_data/cache/m1_krk_20261223/results/ (hashes verified against the instance), instance i-0df38e3ca3b6fd5c1, terminated 2026-12-23 14:34 KST.
