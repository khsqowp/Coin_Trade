# V37 PREREG: maker (limit) execution for daily-rebalanced carry and rotation

Status: written before any V37 fill simulation or result. Data acquisition (1h USDT-M monthly klines, 2020-01..2023-10) is done under this prereg; no result has been computed yet.

## Question
How far can all-in trading cost be cut with limit (maker) orders for the daily-rebalanced rules B00, B05 and ROT14_L8S8_R3, without assuming fills that would not happen? Context: docs/research/V27_RESULT.md (cost is the binding issue for carry).

## Scope and data
- Configs: B00 and B05 from trading_data/cache/v26_train/B/grid.json (positions via V26_B.positions, unchanged); ROT14_L8S8_R3 via V27_cost.rot_positions (unchanged).
- Universe: the 237 panel columns of trading_data/cache/v25_train/panel.pkl (unchanged).
- Intraday data: USDT-M 1h klines, monthly zips 2020-01..2023-10 from data.binance.vision, saved to trading_data/external/crypto/binance_um_1h_train/ with manifest and checksums.
- Halves: SELECT 2020-03-01..2021-12-31 (unchanged). CHECK is shortened to 2022-01-01..2023-10-31 because 1h archive data stops at 2023-10-31 (no 2023-11 request is made). Dates 2023-11-01..05 are not used.
- Coins without a 1h archive for a day (not listed, or 404 month) are not given any maker benefit: their turnover is charged the taker baseline below. This is the conservative rule.

## Decision timing (same as V27)
Positions P[t] are decided at the close of day t (data through t). Under the V26 convention the change in holdings H is booked at open of day t+1 (lag 1, primary) or t+2 (lag 2, robustness). Reference price r = daily open of the execution day (panel O).

## Fill model (conservative, 1h bars)
- Maker order: at the execution day open, a limit order at r for the full daily order size dH_i (per coin, per execution day).
- Buy fills if a 1h bar in the wait window has low < r (strict). Sell fills if high > r (strict). A limit at r is filled only by strict trade-through; touches do not fill. Filled at r with maker fee 2 bp. Full size is filled on first trade-through (optimistic within the model: no queue position is modelled).
- Unfilled remainder: market at the close of the last bar in the wait window, M, plus taker fee 5 bp and stated slippage s_slip on the adverse side.
- Achieved one-way cost per order: c = fee + side * (exec_price - r) / r, in bp. Filled orders: c = 2 bp. Remainder: c = 5 bp + side*(M - r)/r + s_slip.
- Charged as cost on |dH_i| for that day. The strategy return path is unchanged (daily open-to-open returns from r); the post-fill drift is therefore in the strategy P&L, not in the cost (adverse selection enters through the return path and through the unfilled remainder's move from r to M).

## Execution variants (at most 6)
Wait window W in {1h, 4h, 12h} x slippage on remainder s_slip in {2 bp, 5 bp}. These are the only variants.

## Reference baseline (not a variant)
Taker at the next open r with 5 bp, no slippage: the V27 model at 5 bp. Validation: the baseline lag-1 net at 5 bp must reproduce the V27 stored values within 1e-9 for B00, B05 and ROT14 (ROT14 from V27 table).

## Outputs
- Achieved all-in one-way cost (volume-weighted bp) for each variant and the baseline.
- Fill rate (share of |dH| filled by maker).
- Adverse-selection measure: volume-weighted post-fill drift to window end, side*(close_end - r)/r in bp, on filled orders; and the same on unfilled orders.
- Compounded net return on SELECT and CHECK (lag 1 primary; lag 2 as robustness) per variant vs baseline and vs gross.
- Coverage: share of turnover on coins with 1h data.

## Assumptions (not fetched, stated)
Binance USDT-M maker fee 2 bp per side, taker 5 bp per side (base tier). Slippage on remainder 2 or 5 bp. Neither fee was fetched from exchange documentation.

## Decision rule
No pass/fail. The result reports achieved cost and net return per variant, with the coverage share. A variant is 'cost cut' if achieved all-in cost is below the 5 bp baseline on the covered turnover, and the net result is reported with its coverage share.

## Not done
No new signal, no parameter search, no AWS, no registry write, no commit.
