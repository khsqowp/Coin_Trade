# M4 result: frozen M2 on 2017-2018 BTC-quoted pairs (2026-12-23)

FAIL. It counts against M2, as the prereg said it would. Window 2017-10-15 to 2018-12-31, 158 assets, about 50 eligible, the 50 configurations M2 stored for its last quarter, 20 bp per side.

Strategy 1.01x, BTC 0.63x; drawdown -61 against -84 percent; 2017 part +64 against +130, 2018 -39 against -73. Criteria: growth p 0.31 (fail), selection null p 0.48 (fail), 40 bp and four-hour lag stresses positive (pass), without coins that also had a USDT pair -0.35 log (fail), 2018 loss 34 points smaller (pass).

Reading (descriptive): the whole advantage over BTC came with mean exposure of 25 percent, that is from the market gate sitting in cash through 2018. Picking coins by momentum added nothing over random picks here (null median -0.00, strategy 0.01 log). The coin-selection edge seen in 2019-2023 (selection null p 0.003) did not reproduce in this season.

Audit note: the prereg was committed before the download (12ae854). The runner itself was not committed before it ran, because the commit command failed; it was committed unchanged afterwards as XS4_backward.py, because M4_run.py differs only in case from an older tracked m4_run.py (core.ignorecase is true here); the older file was not changed. The result file is trading_data/cache/m1_krk_20261223/m4_results.json.
