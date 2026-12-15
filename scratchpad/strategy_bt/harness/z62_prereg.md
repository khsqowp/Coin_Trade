# Z62 preregistration: can the Z53 defensive edge be told apart from luck? (spot BTC/ETH, frozen before any Z62 result)

Written and committed before any Z62 computation. No Z62 number exists when this file is committed. No change after commit; any deviation is reported as a deviation.

## 0. Frozen inputs
- Rules and blend are reused unchanged. Import, do not copy:
  - `z52_run`: `load_windows`, `metrics`, `path_metrics`, `regime`, `FEE` (6 bp one-way), `CUMULATIVE`.
  - `z44_z47_run`: `FAMILY` (18 cells), `signals`, `sharp`, `test_p`.
  - `z53_run`: `rule_positions` (per-rule post-trade weights, NAV asserted equal to Z52 `simulate`), `portfolio_targets`, `build_window`.
- Object under test: **S9+BTCfallback9** = daily mean of the 18 rules' post-trade (BTC, ETH) weights, daily rebalanced, 6 bp per net trade (the Z53 definition). Benchmark: **B1** = BTC spot buy-and-hold. Secondary benchmark: **EW** = 50/50 BTC/ETH buy-and-hold at the first open, no rebalance, same costs.
- Windows (as in `load_windows`): A = 2017-08-17..2019-12-31 (anchor = first day both closes are finite), B = 2020-01-01..2020-10-31 (anchor 2020-01-01 close, row 0), C = 2020-11-01..2023-10-31 (anchor 2020-11-01 close). Nothing after 2023-10-31 is read. Holdout not opened. G pass stays 0.
- Path statistic: Z52 `path_metrics` convention (concatenate the daily log returns of A, B, C; days = C end minus A start).
- Gate G2 (reproduction): the observed blend numbers must match `z53_result.json` (window nets and path CAGR 33.6%, MDD 48.1%, Calmar 0.70; B1 40.0%, 83.2%, 0.48) to 1e-9. Mismatch means stop.

## 1. Statistics
- Per window and pooled: D_cal = Calmar(blend) − Calmar(B1). D_mdd = MDD(B1) − MDD(blend). Positive = defensive advantage.
- Calmar = CAGR / MDD, CAGR = NAV^(365/calendar days) − 1, MDD = max(1 − NAV/running max), as in `z52_run.metrics`.
- Secondary (reported, not in verdict): the same D against EW.

## 2. Null A: stationary block bootstrap (primary, as specified)
- Resample days jointly for BTC and ETH (same day index for both coins). Stationary bootstrap, mean block length 20 days (restart probability 1/20 each step, wrap-around within the window).
- Per window, 10,000 paths. `numpy.random.default_rng(20261215)`, windows drawn in order A, B, C.
- Decomposition, per coin, for day i ≥ 1: g_i = ln(O_i / C_{i−1}) (overnight gap) and r_i = ln(C_i / O_i) (intraday). Synthetic path: C_0 = real anchor close, ln C_i = ln C_0 + Σ_{j≤i}(g_j + r_j), O_i = C_{i−1}·exp(g_i). This keeps within-day structure and cross-coin correlation.
- Apply the frozen blend and B1 to each synthetic path to get D*.
- p_w = (1 + #{D* ≥ D_obs}) / 10,001 (one-sided, "advantage at least as large as observed").
- Pooled: path = concatenation of the k-th independent draws of A, B, C, same statistic.
- Limitation (stated up front): 20-day blocks keep in-block trend and short memory. Signals on 10–40 day scales therefore keep part of their value. Null A tests "a return process with this marginal distribution and ~20-day memory", not "no timing skill". Null B is the direct timing test.

## 3. Null B: timing scramble (added here, pre-registered, the luck test)
- Keep the observed daily blend target weights x_t (t ≥ 1) and the real window prices. Shift the weight sequence circularly against the returns: x^(k)_t = x_{1+((t−1+s_k) mod (T−1))}, with s_k uniform on {1,…,T−2}.
- Exposure distribution is identical to the observed blend. Alignment with returns is destroyed.
- 10,000 draws per window, `numpy.random.default_rng(20261216)`, windows drawn in order A, B, C. Pooled: independent shifts per window, concatenated.
- p = (1 + #{D^(k) ≥ D_obs}) / 10,001.

## 4. Verdict (fixed now)
- Primary tests: T1 = pooled Null-B Calmar p. T2 = pooled Null-B MDD p. T3 = pooled Null-A Calmar p. Holm adjustment over 3.
- **"DISTINGUISHABLE FROM LUCK"** only if Holm3 p < 0.05 for T1, T2 and T3.
- Otherwise **"CANNOT DISTINGUISH FROM LUCK at this sample size"**. This is the default.
- Per-window p values, EW results and the sensitivity rows are reported but do not enter the verdict.
- Even a "DISTINGUISHABLE" result is in-sample: 2 to 4 episodes, selected blend (see §8). It is not trading evidence.

## 5. Effective number of bear episodes (descriptive, rule fixed now)
- BTC daily-close drawdown episode: from a running-high close to the next close at or above that high (or window end if unrecovered).
- Count episodes with max drawdown > 30%, per window and in total, and list their start/trough/end dates.
- Also report the Z52 regime set (2018, 2022) separately, so the difference between "2 named regimes" and "all >30% episodes" is visible.
- Minimum detectable MDD reduction per window = 95th percentile of the window's Null-B D_mdd distribution (one-sided p ≤ 0.05 threshold), compared with the observed D_mdd.

## 6. Forward-looking range (descriptive, no p-values)
- Every 365-day window that fits inside A and inside C, at every start day (deterministic, overlapping). B is 306 days long, so it has no full 1-year window and is excluded.
- Each window is re-anchored at its start close. The frozen 40-day warm-up in cash applies per window (the Z52 convention).
- Report 5/25/50/75/95 percentiles of CAGR and MDD for the blend and for B1, the share of windows with blend MDD < B1 MDD, and the share with blend Calmar > B1 Calmar. Report counts per window set.

## 7. Engineering gates (stop if failed)
- G1: vectorized engine (across many paths at once) equals the scalar frozen code (`z52_run.simulate`, `z53_run.rule_positions`, `z53_run.portfolio_targets`) on the real windows: NAV within 1e-12 for all 18 rules and the blend.
- G2: Z53 reproduction (above).
- G3: `z62_test.py` passes. It covers: closed-form NAV; look-ahead truncation test on the frozen signals; a mutant rule that uses future data (signal on close shifted by −1) must be flagged by the truncation test; scramble and bootstrap shape checks (mean block ≈ 20, cyclic shift range); seeds fixed.
- G4: loader asserts the last date read is ≤ 2023-10-31.
- Memory: peak < 3 GB. Work in chunks of 2,000 paths. Run via `/home/noroot/bin/safe_run --mem 3G --cpu 200`, `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data`, Python `/home/noroot/CODE/Coin_Trade/.venv/bin/python`, 1 process.

## 8. Limitations (stated before results)
- Only two named bear regimes (2018, 2022) in Z52. The >30% episode count (§5) likely includes more events in C (for example 2020-03 in B, and the 2021-05 crash in C), so the effective N may be larger than 2 but is not independent.
- The blend was chosen after seeing the Z52 window results (Z53 §0, conditional). Z62 cannot correct this selection bias. It only quantifies luck around the chosen blend.
- Spot BTC/ETH daily bars only, 6 bp costs, no funding, no survivorship beyond these two coins.
- The 304-day window B makes Calmar unstable. Pooled statistics are dominated by A and C in length.

## 9. Deliverables
- Code: `z62_run.py` (one-shot, refuses to run if the output exists), `z62_test.py`. Output: `trading_data/external/binance_vision_2017_2019/z62/z62_result.json` (outside the repo).
- Report: `REPORT_Z62_20261215.md`. Top line = one-line result. Ends with `LANE_DONE Z62`.
- No AWS, no paid data, no approval tokens, no live services, no holdout data, no Mac trading files.
