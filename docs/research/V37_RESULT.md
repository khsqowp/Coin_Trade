# V37 RESULT: maker (limit) execution for carry B00, B05 and ROT14 (1h fill model)

Scope: TRAIN only. Prereg: docs/research/V37_PREREG_maker.md. Runner: scratchpad/strategy_bt/harness/V37_maker.py. Output: trading_data/cache/v37_train/results.json (run log trading_data/cache/v37_run.log). Data: trading_data/external/crypto/binance_um_1h_train/ (MANIFEST.csv, SHA256SUMS, fetch_log.tsv). CHECK ends 2023-10-31 because 1h archive stops there; 2023-11-01..05 unused.

## Data
- Fetched USDT-M 1h monthly klines 2020-01..2023-10 from data.binance.vision: 5453 zips OK (each matched Binance's CHECKSUM), 5449 HTTP 404 (months before listing), 0 HTTP 403 or 429. 232 of 237 panel coins have contiguous data from listing to 2023-10. 5 coins have none (CAKE, MEME, SNT, TOKEN, TWT) and are charged taker.
- Turnover on coins with 1h data: 99.6-100% in every cell.
- Validation: daily open vs 1h open match 0.99999. Taker-5bp baseline reproduces V27 stored SELECT net for B00, B05, ROT14 (both lags) to 1.3e-15.

## Model (as pre-registered)
Order at the execution-day open at the daily open reference. Buy fills if a 1h bar in the wait window trades strictly below it; sell if strictly above. Filled full size at maker 2 bp. Remainder goes to market at the window-end close plus taker 5 bp plus slippage (2 or 5 bp). Unfilled orders on uncovered coins pay 5 bp. Cost is charged on |dH| per coin per day. The return path is unchanged.

## Results, lag 1 (primary). All-in one-way cost is volume-weighted, including adverse selection.
| config | variant | SELECT all-in bp | SELECT net | CHECK all-in bp | CHECK net |
|---|---|---|---|---|---|
| B00 | taker next open 5bp (ref) | 5.00 | +207.6% | 5.00 | -7.8% |
| B00 | maker W1h, slip 2 / 5 | 5.91 / 5.98 | +191.9 / +190.8% | 5.01 / 5.09 | -7.8 / -8.2% |
| B00 | maker W4h, slip 2 / 5 | 5.95 / 5.98 | +191.1 / +190.5% | 4.82 / 4.86 | -6.9 / -7.1% |
| B00 | maker W12h, slip 2 / 5 | 5.83 / 5.85 | +193.0 / +192.6% | 4.76 / 4.79 | -6.6 / -6.7% |
| B05 | taker next open 5bp (ref) | 5.00 | +242.6% | 5.00 | +1.6% |
| B05 | maker W1h, slip 2 / 5 | 6.05 / 6.12 | +238.9 / +238.7% | 4.20 / 4.26 | +2.4 / +2.3% |
| B05 | maker W4h, slip 2 / 5 | 5.36 / 5.40 | +241.3 / +241.2% | 4.02 / 4.06 | +2.6 / +2.5% |
| B05 | maker W12h, slip 2 / 5 | 5.93 / 5.95 | +239.3 / +239.2% | 4.23 / 4.26 | +2.4 / +2.3% |
| ROT14 | taker next open 5bp (ref) | 5.00 | +270.4% | 5.00 | +19.1% |
| ROT14 | maker W1h, slip 2 / 5 | 5.33 / 5.39 | +268.3 / +268.0% | 4.51 / 4.56 | +20.2 / +20.1% |
| ROT14 | maker W4h, slip 2 / 5 | 4.83 / 4.86 | +271.4 / +271.2% | 4.84 / 4.88 | +19.5 / +19.4% |
| ROT14 | maker W12h, slip 2 / 5 | 5.98 / 6.00 | +264.5 / +264.4% | 4.97 / 4.99 | +19.2 / +19.2% |

Lag 2 (robustness) gives the same pattern: the all-in saving is at most about 1 bp on CHECK and negative on SELECT for most variants.

## Adverse selection (lag 1, slip 2bp)
- Maker fills: 97-99% of volume. Maker share of the order is therefore not the limit.
- Remainder (1-3% of volume) moves against the order: median 80-450 bp, growing with W (1h: ~80-140 bp; 12h: ~200-450 bp). These are the rallies or drops that never traded through the limit, so the unfilled orders are the ones that run away.
- Post-fill drift to window end on filled orders: about -5 to +3 bp, small.
- Net: the 3 bp fee saving on fills is offset by the remainder tail. Best all-in is 4.0 bp (B05 CHECK W4h), a saving of about 1 bp on a 5 bp baseline. On SELECT every B00 and B05 maker variant has a higher all-in cost than taker; ROT14 W4h is about 0.2 bp better.

## Reading
- Limit orders at the decision price do not cut all-in cost materially for these rules. The best saving is about 1 bp (about 20%) on CHECK for B05, and the net effect is +0.1 to +1.2 pp on CHECK. SELECT net is slightly lower or unchanged.
- The carry configs stay negative on CHECK for B00 at every variant. B05 stays slightly positive. ROT14 is unchanged.

## Caveats
- The fill model is optimistic (full size on first trade-through, no queue position, no partial fills). The true maker cost can only be higher, so the saving above is an upper bound.
- 1h bars cannot show intra-hour order paths, so the wait window is coarse.
- Realised fill and adverse-selection rates on live orders need an execution test, not this study.
- No new signal, no parameter search, no registry write, no commit.
