# M4 result: frozen M2 on 2017-2018 BTC-quoted pairs (2026-12-23, corrected 16:35 KST)

FAIL. It counts against M2, as the prereg said it would. Window 2017-10-15 to 2018-12-31, 158 assets, about 50 eligible, the 50 configurations M2 stored for its last quarter, 20 bp per side.

Strategy 1.33x, BTC 0.63x; drawdown -73 against -84 percent; 2017 part +200 against +130, 2018 -56 against -73. Criteria: growth p 0.23 (fail), selection null p 0.39 (fail), 40 bp and four-hour lag stresses positive (pass), without coins that also had a USDT pair +0.24 log (pass), 2018 loss 17 points smaller (pass).

Reading (descriptive): mean exposure was 32 percent, so much of the gain over BTC is the market gate holding cash through 2018. Picking coins by momentum was not distinguishable from random picks (strategy 0.28 log, null median 0.18, 95th percentile 0.78). The selection edge seen in 2019-2023 (null p 0.003) did not reproduce in this season.

Correction. The first run is void (m4_results_VOID_memory_layout.json). The panel arrays were column-major and the C kernel read them as row-major, which scrambled which coins existed on which bar. It reported 1.01x, selection p 0.48 and a failed no-overlap test; those numbers are wrong. The kernel wrapper now forces row-major order and test_engine.py checks it. M1, M2 and M3 loaded row-major arrays; rerunning the stored M2 data with the fixed wrapper reproduces the stored series to 4e-16. Found by the parity gate of M5.

Audit note: the prereg was committed before the download (12ae854). The first run happened before the runner was committed, because M4_run.py differs only in case from an older tracked m4_run.py (core.ignorecase is true here); the file is now XS4_backward.py and the older file was not changed. Result file trading_data/cache/m1_krk_20261223/m4_results.json.
