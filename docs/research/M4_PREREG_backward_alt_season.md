# M4 prereg: frozen M2 on the 2017-2018 alt season, BTC-quoted pairs (2026-12-23)

Purpose: M2 failed because its profit over BTC came from one alt season (2021). Binance BTC-quoted pairs give a second one that M2 barely saw: its own panel had about 5 eligible coins at the start of 2018. No parameter is chosen here. The 50 configurations are the last ones M2 stored (results_m2/oos.npz, picks[-1], selected on data to 2023-09-29). Data after 2023-10-31 is not touched. Written before any return of these pairs was computed.

Data: every Binance spot pair quoted in BTC, delisted ones included, 1-hour bars 2017-07 to 2018-12, sha256 checked, priced in USDT through BTCUSDT. M1 exclusions apply. A gap of more than 72 hours ends the asset at its last close. No price-jump rule. Eligibility (31 days, 1M USDT median volume), 4-hour bars, one-hour lag, 20 bp per side: as M2. BTC itself stays in the universe.

Test window 2017-10-15 to 2018-12-31, 50 equal sub-accounts, no rebalancing.
Criteria, all required: (1) growth above BTC, 30-day stationary bootstrap, 20,000 draws, one-sided p <= 0.05; (2) selection null p <= 0.05, 500 draws, frozen configurations; (3) growth above BTC at 40 bp and at four-hour lag; (4) growth above BTC when every coin that had a USDT pair in the M2 panel before 2019 is removed, BTC excepted; (5) 2018 loss at least 15 points smaller than BTC.

Limits stated in advance: 14 months is short, so criterion 1 has low power; the 50 configurations were trained on a period that includes these months, though on few coins; the 2017-2018 period was read by earlier rows (Z51, Z60, Z64) for other rules. A pass supports M2 as a candidate and does not overturn its REJECT. A failure counts against M2. Trials added: 1. PROVISIONAL, G pass 0.
