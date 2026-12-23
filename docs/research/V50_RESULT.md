# V50_RESULT: execution realism for sleeve A and mix M1 (TRAIN only, diagnostic)

Prereg: docs/research/V50_PREREG_execution.md (sha256 prefix 28051830d510d4ab, frozen before the run). Runner: scratchpad/strategy_bt/harness/V50_exec.py. Output: trading_data/cache/v50_train/results.json.
Run: 2026-12-24, server only, one successful run (about 6.5 min). Two earlier runs failed on a runner bug (a numpy .to_numpy call) before any output was written; their output was not used.
Files opened: UM klines 5,453 and funding 5,410 zips (max YYYY-MM 2023-10); 1h klines 5,453 monthly zips (manifest months <= 2023-10, 232 symbols, 3,884,663 rows, 0 off-grid, 0 rows past the grid). Panel pickles: none. No holdout, no registry write, no commit, no AWS, no download.
Reproduction: sleeve A at 20bp next open H1 155.2% and H2 40.2% matches V42 exactly (both cells True).
Verdict: DIAGNOSTIC, no pass rule.

## Q1 Fills: average price of the first 1h, 4h, 24h (sleeve A, 20bp)
Cost is paid versus the next daily open (positive = worse than open). Fill model: first-order mark at the window VWAP (quote volume / base volume).

| fill | trade-weighted cost (bp) | p50 / p90 (bp) | CAGR H1 | CAGR H2 | CAGR full | MDD full |
|---|---|---|---|---|---|---|
| next open (baseline) | 0 | 0 / 0 | 66.5% | 20.3% | 41.5% | -19.8% |
| first 1h | 2.4 | 2.0 / 147.6 | 65.5% | 19.6% | 40.7% | -20.1% |
| first 4h | 5.6 | 3.6 / 254.7 | 63.8% | 19.0% | 39.7% | -20.5% |
| first 24h | 5.8 | 0.7 / 529.1 | 62.5% | 19.9% | 39.6% | -19.1% |

- M1 (BTC + 1.0 x A): baseline H1 321.1%, H2 2.5%, full 108.1%. With fills: 1h H1 318.6%, H2 2.1%, full 107.0%; 4h 314.4% / 1.6% / 105.5%; 24h 311.2% / 2.2% / 105.4%.
- Median cost is small but the tails are fat (p90 up to 529bp on the 24h window). 8 trades (0.4% of weight) lacked a complete window and were left at the open.

## Q2 Short squeeze (1h highs and lows against the entry open)
- 186 holdings (weekly rebalances; 6 decisions held zero names).
- Short leg, upper bound (sum of each name's worst hourly high within the holding): median 5.2%, p90 13.1%, max 38.7% of sleeve equity (2021-02-08).
- Whole book, upper bound: median 11.3%, p90 19.2%, max 41.1% (2021-02-08). Same-hour book (not a strict bound): max 16.4% (2020-11-23).
- Realized doublings (a short's 1h high reached 2 x entry within the holding), 6 holdings: 2020-11-23 XLMUSDT (6.1% of equity); 2020-12-28 RSRUSDT (5.7%); 2021-02-01 EGLDUSDT and MKRUSDT (11.8%); 2021-02-08 FILUSDT, RSRUSDT, VETUSDT (16.9%); 2023-01-09 APTUSDT (6.3%); 2023-07-10 XRPUSDT (5.3%).
- M1 margin at 1h (BTC haircut 20%, maintenance 5% of gross, gross 1.0): 32,136 hours checked. Liquidation hours: 0. Minimum hourly ratio 0.438 (2020-03-12, hour 23). The V49 daily-resolution method gives 0.2569 on 2021-05-19, which reproduces the V49 M1 value exactly. Analytically, with no overlay move, a BTC drop of -93.75% within an hour would liquidate M1.

## Q3 Per-name slippage (square-root impact, Y = 1.0)
Impact fraction = 1.0 x sigma_1h x sqrt(Q / V_1h). sigma_1h is the std of 1h log returns over the 168 bars before the decision. V_1h is the median 1h quote volume over the same bars. Q = account x |delta weight|. 1,744 of 1,752 trades priced.

| account | mean impact (bp) | p90 (bp) | max (bp, name, date) | trades with participation > 10% | impact drag per year H1 / H2 | 20bp fee drag per year H1 / H2 |
|---|---|---|---|---|---|---|
| 10k USD | 1.8 | 3.6 | 13.2 (DOGEUSDT, 2021-01-04) | 0% | 0.56% / 0.33% | 4.43% / 5.28% |
| 100k USD | 5.7 | 11.4 | 41.7 (DOGEUSDT) | 0.3% | 1.76% / 1.04% | 4.43% / 5.28% |
| 1m USD | 17.9 | 36.0 | 132.0 (DOGEUSDT) | 7.2% (0.3% above 100%) | 5.57% / 3.30% | 4.43% / 5.28% |

At 1m USD the impact drag is larger than the 20bp fee drag in H1 (5.6% against 4.4% a year). The highest-impact names are small caps (BZRX, BAT, IOTA, IOST, DENT).

## Q4 Stress: one short name doubles within a day (M1, gross 1.0)
- Largest short weight in the run is 5% of equity (2020-04-13). Loss = 5.0% of equity. Post-shock margin ratio 0.75 against maintenance 0.05: not liquidated.
- Bound (not the asked stress): all shorts of one holding double the same day (short gross 50%). Loss 50% of equity, post-shock ratio 0.30: not liquidated, but a 50% drawdown day.

## Caveats
- Y = 1.0 is a stated coefficient, not fitted. Treat the impact numbers as order-of-magnitude.
- The fill model is first-order (mark at the window VWAP, not a path). Excursion sums are upper bounds only where labelled.
- Margin parameters (haircut 20%, IM 50%, maintenance 5%) are assumptions, not exchange-verified. The hourly check is joint per hour and is less conservative than the daily method.
- Selection bias is inherited from V49: sleeve A was chosen for positive results on this same TRAIN data. Nothing here opens the 2023-11-06 holdout.
- Gate G stays 0. Any further use needs a new prereg.
