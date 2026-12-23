# V38 preregistration: BTC exposure scaling between 0 and 2x

Frozen 2026-12-24, before any V38 run. Scope: BTC only (coin-level extension is out of scope here).

## Question
Does scaling BTC exposure (volatility targeting, four-signal gating, or both, with exposure above 1 funded by perpetual funding) beat BTC buy-and-hold on CAGR without a worse max drawdown, after costs? Registry check: see docs/research/V38_RESULT.md section 1 (near duplicates: rows 48-49 stock vol target, 377 SPY vol target, 332 and 361 BTC trend and regime leverage, 356 stock vol-managed, 383 XS6 four-signal descriptive, 408 US four-signal). None of them tests BTC exposure in 0..2x for coins with a frozen grid.

## Data (strictly before 2023-11-06)
- Train: trading_data/cache/v25_train/panel.pkl. Series C['BTCUSDT'] (daily close) and F['BTCUSDT'] (daily funding rate, longs pay when positive; median 0.00029/day). Index 2020-01-01 to 2023-11-05 (1405 rows; all rows precede the cutoff). Only rows dated before 2023-11-06 are used.
- Early (not used to choose anything): Binance spot BTCUSDT 1d monthly klines 2017-08 to 2019-12 from trading_data/external/crypto/binance_spot_1d_all/zip. Only these months are read; close column used; rows after 2019-12-31 dropped on load.
- Returns: r_t = C_t / C_(t-1) - 1 (close to close).

## Signals and exposure (e_t computed from data through close t, clipped to [0, 2])
- Volatility scaler: sigma_t = std of the last 30 daily r, annualised by sqrt(365). VS_t = clip(sigma* / sigma_t, 0, cap).
- Four-signal share: share_t = mean of four indicators at close t: C > SMA50, C > SMA100, C > SMA200, C > C(t-30). Share in {0, 0.25, 0.5, 0.75, 1}.
- Warm-up: while a lookback is not yet available (SMA200 needs 200 closes, sigma needs 30 returns), the indicator counts as on (share term = 1, vol scaler = 1). Applies identically to all configs and to the benchmark path.

## Applied exposure and P&L
- Applied exposure a_s = e_(s-L), with lag L in {1, 2} days (signal at close s-L earns the return on day s).
- Daily P&L: pnl_s = a_s * r_s - c * |a_s - a_(s-1)| - max(a_s - 1, 0) * f_s.
  - c = 0.0010 or 0.0020 per unit of weight traded (one way).
  - f_s = panel funding rate F_s on 2020+ data. For early 2017-08..2019-12, f_s = 0.10/365 (assumed 10% per year borrow or funding on exposure above 1; cash earns 0; spot exposure at or below 1 costs nothing extra).
  - Before the first signal, a_(s-1) = 1 with no cost, so a pure hold pays no entry cost.
- Benchmark: spot BTC buy and hold, pnl = r_s, no cost.

## Configurations (12)
| id | family | rule | cap |
|---|---|---|---|
| VT_40_c2 | VT | e = VS with sigma* = 40% | 2 |
| VT_60_c2 | VT | sigma* = 60% | 2 |
| VT_80_c2 | VT | sigma* = 80% | 2 |
| VT_40_c1 | VT | sigma* = 40% | 1 |
| VT_60_c1 | VT | sigma* = 60% | 1 |
| VT_80_c1 | VT | sigma* = 80% | 1 |
| GATE_m1 | GATE | e = 1 * share | 1 |
| GATE_m2 | GATE | e = 2 * share | 2 |
| CMB_60_c2 | CMB | e = share * VS(sigma* = 60%) | 2 |
| CMB_80_c2 | CMB | e = share * VS(sigma* = 80%) | 2 |
| CMB_60_c1 | CMB | e = share * VS(sigma* = 60%) | 1 |
| CMB_80_c1 | CMB | e = share * VS(sigma* = 80%) | 1 |

## Evaluation grid
Every config is run at lag L in {1, 2} and cost c in {10 bp, 20 bp}. Primary cell: L = 2, c = 20 bp. The other three cells are reported as sensitivity and do not decide the verdict.

## Periods (each rebased to 1.0 at its start; CAGR on 365-day basis; max drawdown on the period equity path)
- P1 = 2020-03-01 .. 2021-12-31
- P2 = 2022-01-01 .. 2023-11-05
- P3 = 2017-08-17 .. 2019-12-31 (earlier period, held out)

## Pass rule (config-level, primary cell)
1. Criterion C per period: CAGR_cfg > CAGR_BTC AND MDD_cfg >= MDD_BTC (MDD is negative; "not worse" means as shallow or shallower). Must hold in P1, P2 and P3.
2. Neighbours: at least 70% of the neighbours of the config satisfy criterion C in P1, P2 and P3. Neighbours = adjacent sigma* step within the same family and cap (VT_*_c2, VT_*_c1, CMB_*_c2, CMB_*_c1), or the other GATE member.
3. Bootstrap: daily excess d_s = strategy_s - BTC_s over P1 union P2 (2020-03-01..2023-11-05). Centred moving-block bootstrap, block length 30 days, B = 5000, seed 20261224. p = share of bootstrap means of the centred series >= the observed mean of d. Bonferroni over K = 12 configs: p_adj = min(1, 12 * p). Must have p_adj < 0.05. P3 p reported, not a gate.
- Config PASS = rules 1, 2 and 3 all hold. Verdict = PASS if at least one config passes, otherwise REJECT.
- A PASS would still need a new prereg for forward evidence. No registry write, no AWS, no orders.

## Outputs
- Runner: scratchpad/strategy_bt/harness/V38_btc_scale.py (server).
- Results: trading_data/cache/v38_train/results.json. Write doc: docs/research/V38_RESULT.md.
