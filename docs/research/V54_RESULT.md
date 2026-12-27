# V54_RESULT: BTC core with volatility-targeted weight plus taker sleeve A, walk-forward weights (TRAIN only)

Prereg: docs/research/V54_PREREG_vol_core.md (committed 04922de before the run; sha256 prefix 3eb3971adf6246b4). Runner: scratchpad/strategy_bt/harness/V54_portfolio.py. Output: trading_data/cache/v54_train/results.json (log: trading_data/cache/v54_run.log).
Run: 2026-12-27, server only, one run, rc 0. Files opened: UM klines and funding zips with YYYY-MM <= 2023-10 (chosen by name). No panel pickle, no 1h file, no holdout read, no registry write, no AWS, no paid data.
Checks in the run: sleeve A at 20bp reproduces V42 (H1 155.2%, H2 40.2%; all four cells match). BTC price-only CAGR 46.3%, MDD -76.7%, matching V49.

## Verdict
NO_PASS under the pre-registered rule. 0 of 12 fixed configurations pass. The walk-forward path fails P2 (drawdown gap) by 0.2 percentage points: its OOS MDD is 9.8 points shallower than BTC, the rule needs 10. This is a near miss, not a pass. Gate G stays 0. All numbers are TRAIN, and sleeve A was chosen on this data, so none of this is a confirmation.

## Benchmark (same costs and funding as the grid)
BTC perp hold with funding and entry cost: FULL (2020-03 to 2023-10-30) CAGR 27.3%, MDD -78.9%, H2 -19.0%. The V49 benchmark (46.3%) excluded funding. BTC funding cost about 19 points of CAGR over this period, so V49's BTC-relative excess numbers were overstated.

## Fixed grid (20bp, FULL window; rule P1 to P6 in order)
| config (vol target S, sleeve gross g) | CAGR | MDD | excess pp | p | H2 CAGR | BTC-leg turn/yr | sleeve turn/yr | P1-P6 |
|---|---|---|---|---|---|---|---|---|
| BTC hold (benchmark) | 27.3% | -78.9% | 0 | 1.00 | -19.0% | 0.27 | 0 | - |
| S 0.50, g 0 | 17.4% | -71.2% | -10.0 | 0.95 | -12.5% | 1.91 | 0 | 001011 |
| S 0.75, g 0 | 15.8% | -78.8% | -11.5 | 0.99 | -19.3% | 0.97 | 0 | 000011 |
| S 1.00, g 0 | 20.9% | -78.8% | -6.4 | 0.97 | -19.0% | 0.53 | 0 | 000011 |
| none, g 0.5 | 53.1% | -76.7% | +25.7 | 0.007 | -10.7% | 0.27 | 12.1 | 101110 |
| none, g 1.0 | 81.1% | -75.7% | +53.8 | 0.007 | -2.6% | 0.27 | 24.3 | 101110 |
| S 0.50, g 0.5 | 41.1% | -69.3% | +13.7 | 0.49 | -3.5% | 1.91 | 12.1 | 101010 |
| S 0.50, g 1.0 | 66.9% | -68.0% | +39.6 | 0.148 | +5.3% | 1.91 | 24.3 | 111010 |
| S 0.75, g 1.0 | 64.9% | -75.9% | +37.5 | 0.048 | -2.9% | 0.97 | 24.3 | 101110 |
| S 1.00, g 1.0 | 72.1% | -75.7% | +44.7 | 0.020 | -2.6% | 0.53 | 24.3 | 101110 |

The fixed-grid passes are 0 (P6 fails for all eight configs with g of 0.5 or more: at least one day where the conservative daily margin bound shows a liquidation; the date is not in the output, probably the March 2020 crash). Full table at 10bp and H1/OOS windows: results.json.

## Walk-forward (main test)
Quarterly reselection by trailing 365-day CAGR/|MDD| at 20bp, data before the decision day only. First reselection 2020-10-01 (the quarter start after 180 days of history). Until then the account holds BTC.
- Choices: BTC hold to 2021-04; S 0.50 g 1.0 from 2021-07 to 2023-01; S 0.50 g 0 in 2023-04; S 1.00 g 1.0 in 2023-07; S 0.75 g 1.0 in 2023-10.
- OOS (2020-09-01 to 2023-10-30), 20bp: CAGR 69.0% against BTC 22.1%, excess +46.9 pp, MDD -69.1% against BTC -78.9%, Sharpe 1.13, block p 0.041. At 10bp: CAGR 73.4%, p 0.031.
- H2 (2022-01 to 2023-10-30), 20bp: CAGR -3.2% against BTC -19.0%, MDD -60.0% against -68.1%.
- Rule: P1 yes, P2 no (9.8 against 10 points), P3 yes, P4 yes (p 0.041), P5 yes (BTC-leg turnover 1.26/yr), P6 yes (0 liquidation days, minimum margin ratio 0.26 against 0.05).
- Survival: WF OOS CAGR 69.0% is 89% of the in-hindsight best fixed config (S none, g 1.0, OOS 77.4%) and above the grid average (48.1%). The oracle uses future data and is not eligible.
- Sleeve turnover is 24 per year (weekly rebalance of sleeve A). The vol-target BTC leg trades about 1.3 per year. "Trades little" holds for the BTC leg only.

## What the numbers say
- The volatility target alone (g 0) cuts MDD by about 8 points and costs about 10 points of CAGR (S 0.50: 17.4% against 27.3%). That is a drawdown-return trade, not a return increase.
- Almost all the return comes from sleeve A. V50 reports sleeve A alone at 20bp: CAGR 41.5%, MDD -19.8%, H2 +20.3% (V50_RESULT.md). It is not in the V54 grid (b must be 0 there), so this is a reference from the earlier run.
- Adding BTC to sleeve A at full weight gives high CAGR but almost no drawdown relief (81.1% against -75.7% MDD). Drawdown control in the grid came only from the vol target combined with the sleeve.
- Reachable TRAIN frontier inside the grid (20bp, FULL): about 65 to 70% CAGR at -68 to -76% MDD (the S 0.50, g 1.0 row is the best MDD among the high-CAGR rows, but fails P4 and P6). BTC hold is 27% at -79%.

## Clarifications made in the runner before the run (no outcome was seen)
- Walk-forward selection score uses 20bp returns for both cost cases. The prereg did not say which cost to use.
- The prereg said reselection "about 2020-09-01". The rule gives 2020-10-01. The OOS window was kept at 2020-09-01 as written; BTC is held in September.
- Initial margin (IM, 50%) is not part of P6 (the prereg rule uses liquidation only). IM shortfall is reported: with the cash not credited as collateral, the walk-forward path has 60 IM-short days (fixed S 0.50 g 1.0 has 253). Cash credit would change this; it was not tested.
- Where the 60-day volatility is undefined the target is 1.0. The BTC data starts in 2020-01, so the window is complete at the first decision.
- The sleeve's gross and turnover cost uses max(g x unit turnover, |delta g|), so the entry is not double counted.

## Not checked (this run)
- Exact 1h path margin. The daily bound is stricter than a 1h check (the daily low is at or below every 1h low inside the day), so liquidation results here are conservative; a 1h run is still needed before anything is traded.
- Sleeve A's out-of-sample record: V44 T8 (spot 2018-19) was BROKEN for sleeve A's spot version. That test is not a pass for the sleeve.
- No 2023-11 or later data. The holdout is not read. Any confirmation needs the user's approval.
- Sleeve F and standalone funding carry were excluded (reasons in the prereg section 1). No cash interest. No slippage beyond 10 and 20bp.
- US equities: not tested. The only grade-3 US lead in docs/research/Z_NETWORK_20261223.md is US sector momentum on 1927 to 1992 data, and it scored 0 of 11 on tradable ETFs. The TRAIN US data was not opened. My view is that it is low priority.

## Next (needs a new prereg, not done)
- Credit cash as collateral and rerun the margin check; run the exact 1h path for the best WF path.
- Consider a grid of BTC weight between 0 and 1 with sleeve A as the core (not in V54). Any such test needs its own prereg and must not reuse the V54 result as its selection.
- No further use of sleeve A without a new confirmation set; the user decides whether to unlock data after 2023-11-06.
