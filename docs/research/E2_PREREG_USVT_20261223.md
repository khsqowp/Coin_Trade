# E2_PREREG_USVT_20261223: volatility-target and drawdown-scaled SPY exposure, property test (lane E2)

Status: frozen before any real read of this lane. Written 2026-12-23 (KST). Server only (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). No AWS, no paid data, no paid API, no Codex. PROVISIONAL. G pass stays 0. Any change after the commit of this file is a new lane.
Module (frozen): scratchpad/strategy_bt/harness/E2_usvt.py, sha256 a2e8c91c59a8d1a61ab4f0e96bb7aeb359464932a91f5c2d89095239004a8e91.

## Erratum (2026-12-23, before any real read; no criterion changed)
- The first module (sha c319e6a0...) loaded SPY from its 1993 start. This lane's window is DEV 2002-07-30..2018-10-26 (section 1). A loader dry run caught the missing lower bound. The module now filters date >= 2002-07-30 and raises if the first row is earlier (sha a2e8c91c...).
- Effect: the window is now as written in section 1 (4092 sessions, 2002-07-30 to 2018-10-26). Synthetic MDE and X are unchanged (they used no real data).
- No strategy, gate or oracle was evaluated on real data before this erratum.

## 0. Why a property and not a return edge
- Registry 360 (US-L2) and D3_ROOT_CAUSE.md: US timing that beats SPY on drawdown does so by sitting in cash through 2008, and gives up the bull return (rows 48, 278, 360). Return edges are underpowered: MDE 3.1 to 5.0 %/yr against plausible 0 to 3 %/yr (POWER_MDE_20261222).
- This lane asks a different question: does a continuous-exposure rule cut max drawdown (MDD) by at least X pp at a return ratio of at least 0.90 of buy-and-hold, after costs, with few trades. It makes no alpha claim.
- Section 5 reports a result that changes the premise: under a GARCH-clustered null the MDD-reduction MDE is 15 to 26 pp, not smaller than the return-gap MDE (2.4 to 4.5 pp) as first assumed. The premise holds only under i.i.d. returns. The clustered null is the one used for X.

## 1. Data and window (read-only, DEV only)
- Prices: trading_data/external/equities/us/yahoo_daily_us_etf.parquet, ticker SPY only, column adj_close. Filtered to date <= 2018-10-26 at read time; the loader raises (exit 3) on any row after 2018-10-26.
- Cash: Ken French daily RF, trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv, read up to 2018-10-26 (percent / 100). Cash earns RF.
- Window: DEV 2002-07-30 .. 2018-10-26, consumed by older US families (Z42, Z52-Z54, Z65-Z70, Z73-Z74, US-L2). This is a screen-level result only. A PASS cannot be a confirmation and cannot open the holdout. The closed holdout (after 2018-10-26) and CONFIRM-class data (2026-12 onward) are not read.
- Burn-in: first 252 sessions. Evaluation: decisions from session 252 to the last DEV session, about 2003-08 to 2018-10.

## 2. Rules (fixed)
- Decision at close t uses data dated <= t. Weight w_t earns the return of session t+1. Start: w = 1.
- Vol target V(L, T): sigma_t = sd of the last L simple daily returns (ddof 1) x sqrt(252). target_t = min(1, T / sigma_t). Cap 1.0, no leverage.
- Drawdown-scaled D(W, S): dd_t = P_t / max(P over last W sessions incl t) - 1. target_t = clip(1 - |dd_t| / S, 0, 1).
- No-trade band (both): the held weight moves to target_t only when |target_t - held| > 0.10; otherwise held weight is unchanged.
- Return: r_p = w_t x r_SPY(t+1) + (1 - w_t) x RF(t+1) - cost x |w_t - w_{t-1}|, with w_{-1} = 1, so the first move from 1 is charged.
- Costs: base 5 bp per unit turnover. Stress 10 bp (used in gate P4 only).
- Buy and hold (benchmark): w = 1 on the same sessions, no cost.

## 3. Metrics
- CAGR = (prod(1 + r))^(252/n) - 1. Depth = max drawdown of the equity curve from the evaluation start (equity starts at 1).
- Reduction_pp = 100 x (Depth_BH - Depth_rule). Changes per year = number of sessions where the held weight changes, divided by evaluation years.

## 4. Candidates, cells and X (pre-set from synthetic MDE, section 5)
Two candidates, 8 cells in total (4 + 4). Family for Holm = these 8 cells.

| cell | X (pp) = ceil clustered MDE_80 |
|---|---|
| V(20, 0.15) | 20 |
| V(20, 0.20) | 17 |
| V(63, 0.15) | 19 |
| V(63, 0.20) | 16 |
| D(126, 0.25) | 25 |
| D(126, 0.40) | 20 |
| D(252, 0.25) | 27 |
| D(252, 0.40) | 21 |

## 5. Minimum detectable effect (synthetic only, no real data read)
- Method: 300 synthetic paths of 4343 sessions. Clustered null: GARCH(1,1) a=0.08, b=0.90, mean 0.03%/day, unconditional sd 1%/day, t(5) shocks. I.i.d. null: same mean and sd, no clustering. The rules are not tuned on these paths.
- MDE_80 = (1.645 + 0.842) x SD across paths of the statistic, under the named null.
- Values (pp). Columns: MDE_DD clustered (sets X), MDE_DD iid, mean reduction under clustered null (mechanical, no edge), CAGR-gap MDE clustered.

| cell | MDE_DD clustered | MDE_DD iid | mean reduction, clustered null | CAGR-gap MDE clustered |
|---|---|---|---|---|
| V(20, 0.15) | 19.45 | 4.23 | 8.53 | 3.56 |
| V(20, 0.20) | 16.71 | 2.41 | 5.63 | 2.67 |
| V(63, 0.15) | 18.25 | 3.76 | 7.44 | 3.15 |
| V(63, 0.20) | 15.14 | 1.53 | 4.45 | 2.36 |
| D(126, 0.25) | 24.81 | 14.37 | 10.91 | 4.30 |
| D(126, 0.40) | 19.49 | 8.92 | 8.18 | 3.19 |
| D(252, 0.25) | 26.18 | 18.75 | 12.28 | 4.52 |
| D(252, 0.40) | 20.69 | 12.77 | 9.40 | 3.34 |

- Reading: the DD-reduction MDE under clustering is 15 to 26 pp. The mechanical reduction under the same null is 4 to 12 pp, so X is above the typical mechanical effect. A PASS needs more reduction than clustering alone produces on average. This is the intended bar, not a tuning.
- Trade cap: MAX_CHG_YR = 24 changes per year (about two per month). Pre-set.

## 6. Verdict gates (decided now)
Per cell, all must hold:
- P1 return: CAGR_rule >= 0.90 x CAGR_BH.
- P2 drawdown: Reduction_pp >= X (table above).
- P3 trades: changes per year <= 24.
- P4 stress: at 10 bp, CAGR_rule >= 0.90 x CAGR_BH and Reduction_pp >= X.
- P5 statistic: Holm-adjusted circular-shift p < 0.05 over the 8 cells. Null: circular shift of the held-weight path (keeps exposure level and persistence, breaks the link to returns), B = 2000 draws, shift j uniform in [63, m - 63], one-sided, p = (1 + #{null >= observed}) / (1 + B).

Verdicts:
- PASS_DEV_SCREEN (cell): P1 to P5 all hold.
- FAIL (cell): any gate fails.
- SCREEN_CANDIDATE (family): at least one cell PASS_DEV_SCREEN. Requires a new prereg on fresh data before any claim; G pass stays 0.
- REJECT (family): no cell passes.

## 7. Oracle gate (run before the real read; job exit 2 on failure, and then no real data is loaded)
- O1 selftest: vol window matches a naive loop; causality (changing prices after t0 leaves targets at <= t0 unchanged); earn() alignment fixture; drawdown exposure matches analytic value on a fixture with a 40% trough for S in {0.25, 0.40}; date guard rejects rows after 2018-10-26; Holm check.
- O2 recovery (V cells only, planted clustered GARCH, N = 200 paths): mean reduction of the rule / mean reduction of the oracle that uses the true next-day sigma with the same T, band and cost must be >= 0.80 for every V cell. (D cells have no mechanism-level oracle; their check is O1, disclosed.)
- O3 null false-pass (iid null, N = 200 paths, B = 500 for the shift test): fraction of paths where any of the 8 cells passes P1 to P4 must be <= 0.10. This check omits P5 (no p-value), which is the stricter direction.
- Any oracle failure: verdict E2_NONE, no real read, no criteria change.

## 8. Denominator (disclosed)
- Registry: 376 rows. US-family cells in the cumulative count are about 373 to 376 (D3_ROOT_CAUSE.md section 1; rows 360, 365, 366).
- This lane: 8 cells (2 candidates x 4), Holm family 8. Cumulative US cells after this lane: about 384, disclosed.
- MDE and oracle runs: 300 + 200 + 200 synthetic paths, not counted as strategy trials (no real data).

## 9. Failure and handling rules (decided now)
- No criterion is relaxed or re-fit after a result. A failing cell is not replaced by another X, window or cost.
- If no cell passes P1 to P5, the family is REJECT on this DEV window.
- A PASS is input to a new prereg on fresh data (forward observation or a newly opened window, with user approval). It is not a confirmation.

## 10. Known limits
- One SPY path. Burn-in drops 2002-07 to 2003-07. 2008 is inside the window and dominates the MDD. The shift null keeps path-specific dependence.
- RF cash, no taxes, no financing, no slippage beyond the flat rate. The first position move is charged.
- MDE assumes GARCH(1,1) with a=0.08, b=0.90. Real SPY clustering may differ; the clustered MDE is an assumption, not an estimate from data.

## 11. Outputs
- Job source: trading_data/cache/goal_20261223/jobsrc/E2_usvt01 (E2_usvt.py, run.sh). Results: out/E2_oracle.json, E2_results.json, E2_cells.csv. MDE: trading_data/cache/goal_20261223/E2_mde_20261223.json.
- Registry row via scripts/research/registry.py after results, phase E2-USVT, with the cumulative denominator.
