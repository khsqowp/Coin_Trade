# V30 PREREG — Point-in-time retest of frozen NEWI-38 / NEWI-06 rules (registry #271, #277, #288)

Status: written before any V30 computation. Scope: TRAIN only. Data strictly before 2023-11-06T00:00Z (last day 2023-11-05). No TEST, no hold-out, no registry write, no AWS, no G promotion.

## 1. Question

The three registry rows report promising results, but on fixed (survivor) coin lists, and all three are VALIDATION_REQUIRED:
- #271 NEWI-38: 3/5/7-day channel breakout + ATR trailing stop, centre cell (5 days, ATR x 3.0).
- #277 NEWI-06: Amihud illiquidity ratio x quote-volume acceleration, centre cell I06-05 = (vol_accel_min 1.25, ami_ratio_max 0.85).
- #288 NEWI-06 variant: centre I06-05 plus 20-day ATR x 3 close trailing stop (A9-ATR).

This retest asks whether the frozen centre cell and its grid neighbours survive on a point-in-time USDT-M universe that includes delisted coins.

## 2. Frozen rules (unchanged)

Signals, state machines, parameters and grids are exactly those in:
- `scratchpad/strategy_bt/aws_sprint/PREREG_I_CRYPTO_STAGE1_20261205.md` section 3 (NEWI-38), with the channel/ATR/exit definitions as written there.
- `scratchpad/strategy_bt/aws_sprint/PREREG_I_CRYPTO_LANE_S_20261206.md` section 3 (NEWI-06), including the exit rule (close below 10-day low), the 20-day breakout entry, the same-day re-entry ban, the daily cap of 2 and the concurrency cap of 6.
- The ATR stop of #288 is the A9-ATR definition in `scratchpad/strategy_bt/aws_sprint/a9_crypto_drawdown.py` (stop = close - 3 x ATR20 at entry; each day the stop is max(previous stop, close - 3 x ATR20); exit when close <= previous stop).

Cells per rule: centre plus at most 4 grid neighbours (orthogonal, one step on the 3x3 grid).
- #271: axis bar_days in (3, 5, 7) x atr_mult in (2.0, 3.0, 4.0). Centre (5, 3.0). Neighbours (3, 3.0), (7, 3.0), (5, 2.0), (5, 4.0). channel_bars = 10, atr_bars = 14.
- #277: axis vol_accel_min in (1.10, 1.25, 1.50) x ami_ratio_max in (0.70, 0.85, 1.00). Centre (1.25, 0.85). Neighbours (1.10, 0.85), (1.50, 0.85), (1.25, 0.70), (1.25, 1.00).
- #288: centre (1.25, 0.85) with ATR stop; the same 4 neighbours, each with the ATR stop.
Total: 15 cell-settings (3 rules x 5 cells). Each cell is run under 4 execution scenarios (section 5).

## 3. Venue and universe (the only intentional change of venue)

The original rules ran on fixed lists (8 spot coins for NEWI-38, 15 UM coins for NEWI-06). This retest replaces them with a point-in-time universe:
- Source: `trading_data/cache/v26_train/C/panel.pkl` built by `scratchpad/strategy_bt/harness/V26_C.py`. Its `member` matrix is the PIT top-45 by 30-day rolling median quote volume (min 200 real bars), delisted symbols included, with the V26_C exclusion set (index, stable/FX, non-crypto list from V11_pit.py, plus `ROT_orderlevel.why_excluded`). This is a superset of the V25_panel.py exclusion (`RO.why_excluded`); it is accepted as the panel's frozen definition.
- The runner asserts `max(index) <= 2023-11-05` for every frame and the stored `last == 2023-11-05` before use.
- Entries: a symbol may be entered on signal day t only if `member[t, s]` is True and the symbol has a real bar on t.
- Existing positions are not forced out when a symbol leaves the top 45; they follow the frozen exit rules.
- Delisting: after the last real bar L, the panel holds a flat pad row (Close = last close, zero volume). The runner treats pad days as non-real. A held position is closed at the next open after L, which is the pad open (= last close), with exit fee.
- Funding: UM funding is applied for all three rules (the venue is UM). Signed funding: long pays when rate > 0.

Known deviations, pre-registered:
- Quote volume: the panel stores base Volume, not quote volume. The runner re-reads the QV column (index 7) from the same UM 1d zips under `trading_data/external/crypto/binance_um_klines_1d_all/zip`, keeps only rows before the cutoff, and uses it for qvol and Amihud exactly as the frozen rule states. Zip rows at or after the cutoff are dropped at parse time.
- Funding: daily approximation. Payment on UTC day d = qty x close[d-1] x (sum of last_funding_rate rows with calc_time in day d). Rows at or after the cutoff are dropped at parse time.
- NEWI-38 slots: the original has 8 fixed coins, each NAV/8. With the PIT universe the runner keeps 8 concurrent slots of NAV/8 and ranks candidates by (-(close - chan_high)/ATR20, symbol), the same ranking as NEWI-06. Candidates are restricted to members.

## 4. Halves and simulation

- H1 = 2020-03-01 .. 2021-12-31. H2 = 2022-01-01 .. 2023-11-05.
- Each half is an independent run starting at NAV 1.0 with no positions. Indicators (ATR, Amihud, QV averages, block history) use all history before the half, but no trade is taken before the half start.
- Signals are generated on window days. Execution at day t + lag open. Events with t + lag > final day are absorbed: ENTER is dropped; EXIT is absorbed into the final-day liquidation.
- Daily order (follows the frozen accounting): (1) funding for held positions; (2) final day: liquidate at open, NAV = cash; (3) scheduled EXITs and forced delisting exits at open; (4) NAV after exits at open; (5) scheduled ENTERs, margin = NAV / K (K = 6 for NEWI-06 rules, K = 8 for NEWI-38), scaled down to available cash, skipped if margin <= 1e-12; (6) NAV at close; NAV <= 0 or non-finite: NAV_FAIL (metrics null).
- Long only, 1x margin: qty = margin / entry_price; position value = margin + qty x (p - entry_price).
- Fees: entry_fee = margin x fee; exit_fee = |qty| x exit_price x fee; cash -= margin x (1 + fee) on entry; trade pnl = qty x (exit - entry) - funding - entry_fee - exit_fee.

## 5. Scenarios

Four execution scenarios per cell and half: one-way cost 10bp or 20bp, fill lag 1 (next open) or 2 (one day later).
- base = 10bp, lag 1. cost_2x = 20bp, lag 1. delay_1bar = 10bp, lag 2. cost_2x_delay = 20bp, lag 2.

## 6. Metrics (per cell, half, scenario)

trades; pf = sum(pnl > 0) / -sum(pnl < 0) (null if no loss); ev_bp = mean(pnl / margin) x 10000 (null if no trades); mdd = max drawdown of the daily NAV series including the initial 1.0; net_return = final NAV - 1; btc_hold = BTCUSDT UM open of the half's first day to close of the last day minus 1; btc_2022 = BTCUSDT 2022-01-01 open to 2022-12-31 close minus 1 (H2 only); strat_2022 = NAV at 2022-12-31 close - 1 (H2 only); neighbour flatness per half = share of grid neighbours (of the 4 max) whose base net_return >= 0.5 x centre base net_return.

## 7. Pass rule (applied to each rule's centre cell, both halves)

The rule PASSES the retest only if ALL hold:
- (a) H1 base net_return > H1 btc_hold, and H2 base net_return > H2 btc_hold (BTC hold benchmark).
- (b) H2 strat_2022 > H2 btc_2022 (original benchmark: 2022 relative to BTC). H1 has no 2018 benchmark and is not judged on it.
- (c) Per half: base trades >= 20 and base pf >= 1.3. Pooled over both halves: trades >= 60 and ev_bp >= 15 (base scenario).
- (d) Per half: base mdd <= 0.40.
- (e) Cost stress: cost_2x and delay_1bar and cost_2x_delay each have net_return > 0 in both halves.
- (f) Neighbour flatness >= 0.70 in both halves.

Anything else is FAIL. A PASS is a retest result only: it does not close the registry row, does not promote to G, does not authorise TEST or hold-out, and does not replace the forward validation the rows already require. The retest reserves 15 cell-settings in the denominator; the registry write is left to the coordinator.

## 8. Outputs

- Runner: `scratchpad/strategy_bt/harness/V30_newi06_38.py`.
- Output: `trading_data/cache/v30_train/results.json` with per rule, cell, half and scenario metrics, pass decisions, the panel SHA-256 and max date, and the runner SHA-256.
- Result note: `docs/research/V30_RESULT.md`.
